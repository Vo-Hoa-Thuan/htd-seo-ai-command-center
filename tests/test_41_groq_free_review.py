"""Free-tier review coverage, accounting, restart and approval proof (HTTP mocks)."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock,patch

import pytest
import requests

from core.config import settings
from core.db import DatabaseManager,utc_now_iso
from core.automation_runtime import RuntimeStore
from services.independent_reviewer import IndependentReviewer,CHECKS
from services.groq_free_review import packet_plan,PROTOCOL,LIMIT,valid_proof,enable_resume
from services.qa_recovery import run as recover,eligible,due


@pytest.fixture
def db(tmp_path,monkeypatch):
    value=DatabaseManager(tmp_path/'free.db');value.init_db()
    RuntimeStore(value).set_state('RUNNING',True)
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq')
    monkeypatch.setattr(settings,'groq_free_review_mode',True)
    monkeypatch.setattr(settings,'groq_api_key','mock-free-key')
    monkeypatch.setattr(settings,'groq_model_name','openai/gpt-oss-120b')
    monkeypatch.setattr(settings,'qa_reviewer_model','')
    return value


def transport(verdict='PASS',status=200,mutation=None):
    http=MagicMock()
    def post(*args,**kw):
        p=json.loads(kw['json']['messages'][1]['content'])
        out={'content_hash':p['content_hash'],'evidence_hash':p['evidence_hash'],'verdict':verdict,
             'checks':{k:verdict=='PASS' for k in CHECKS},'issues':[]}
        if verdict=='FAIL':out['issues']=[{'severity':'HIGH','message':'Unsupported claim','evidence':p['article'][:15]}]
        if mutation:mutation(out)
        r=MagicMock(status_code=status);r.headers={'retry-after':'120'}
        r.json.return_value={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(out)}}],
                             'usage':{'prompt_tokens':400,'completion_tokens':100,'total_tokens':500}}
        return r
    http.post.side_effect=post
    return http


def tick(db):
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC' WHERE resource='groq-free-review-rate'")
    db.execute("UPDATE qa_review_parts SET retry_after='2000-01-01 00:00:00 UTC'")


def finish(db,http,html='<p>Article</p>',keyword='test',context=None):
    for _ in range(160):
        result=IndependentReviewer(db,http).review(html,keyword,context)
        if result['status'] in ('PASS','FAIL'):return result
        assert result['reason'] in ('QA14_PARTS_PENDING','QA14_RATE_WAIT'),result
        tick(db)
    pytest.fail('Bounded mock review did not finish')


def product_data(db):
    for code in ('D14','D15'):
        db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES (?,?,'test','mock','sheet')",(code,code))
        for i in range(12):
            db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range) VALUES (?,'hardware',?,?,'mock','sheet',?)",(code,'field '+str(i),'verified '+str(i),'B'+str(i)))


def test_lossless_full_html_and_every_fact_are_covered_by_bounded_packets(db):
    product_data(db);html='<article>'+('<p>D14 D15 '+('Vietnamese content, verified data. '*10)+'</p>')*120+'</article>'
    _,payload=IndependentReviewer(db).prepare(html,'D14 D15')
    with patch('requests.sessions.Session.request',side_effect=AssertionError('Offline tokenizer only')):
        parts=packet_plan(payload,settings.groq_model_name)
    spans=sorted({(p['start'],p['end']) for p in parts})
    assert ''.join(html[a:b] for a,b in spans)==html
    assert len(parts)>2 and all(p['bound']<=LIMIT for p in parts)
    for a,b in spans:
        restored=[]
        for p in parts:
            if (p['start'],p['end'])!=(a,b):continue
            t=p['packet']['evidence']['facts_table']
            restored.extend(dict(zip(t['columns'],[t['strings'][i] for i in row])) for row in t['rows'])
        assert sorted(map(json.dumps,restored))==sorted(map(json.dumps,payload['evidence']['facts']))


def test_all_parts_required_then_restart_cache_avoids_repeated_calls(db):
    product_data(db);http=transport();html='<p>D14 D15 facts</p>'
    first=IndependentReviewer(db,http).review(html,'D14 D15')
    assert first['status']=='NOT_VERIFIED' and first['completed_parts']==1 and first['total_parts']==2
    assert not db.fetch_all('SELECT * FROM independent_reviews')
    assert IndependentReviewer(db,http).review(html,'D14 D15')['reason']=='QA14_RATE_WAIT'
    assert http.post.call_count==1
    tick(db);result=finish(db,http,html,'D14 D15')
    assert result['status']=='PASS' and result['llm_reviewed'] and valid_proof(db,result)
    assert IndependentReviewer(db,http).review(html,'D14 D15')['from_cache']
    assert http.post.call_count==2
    db.execute('DELETE FROM qa_review_parts WHERE part_key=?',(result['parts_manifest'][0]['part_key'],))
    assert IndependentReviewer(db,http).cached(result['review_key']) is None


def test_partial_failure_is_real_fail_never_pass(db):
    product_data(db);http=transport('FAIL');result=IndependentReviewer(db,http).review('<p>D14 D15 unsupported warranty</p>','D14 D15')
    assert result['status']=='FAIL' and result['llm_reviewed'] and valid_proof(db,result)
    assert not db.fetch_all('SELECT * FROM approval_queue')


@pytest.mark.parametrize('status',[401,403,413,429,500])
def test_api_rejection_has_no_pass_and_retains_unknown_usage(db,status):
    http=transport(status=status);result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['status']=='NOT_VERIFIED' and result['reason']=='HTTP_'+str(status)
    assert not db.fetch_all('SELECT * FROM independent_reviews')
    row=db.fetch_one('SELECT * FROM token_usage_log')
    assert row['cost_usd']==0
    if status in (401,403,413,429):
        assert row['total_tokens']==0 and row['module']=='QA14_FREE_REJECTED'
        assert db.fetch_one("SELECT COUNT(*) AS n FROM audit_logs WHERE action_type='RELEASE_REJECTED_RESERVATION'")['n']==1
    else:assert row['total_tokens']>0 and row['module']=='QA14_FREE_NOT_VERIFIED'
    assert result['next_retry_at']>utc_now_iso()


@pytest.mark.parametrize('fault',['timeout','hash','contradiction','quote','json'])
def test_invalid_output_or_timeout_never_creates_review_proof(db,fault):
    def mutate(out):
        if fault=='hash':out['content_hash']='wrong'
        if fault=='contradiction':out['checks']['seo']=False
        if fault=='quote':out.update(verdict='FAIL',checks={k:False for k in CHECKS},issues=[{'severity':'HIGH','message':'bad','evidence':'invented quote'}])
    http=transport(mutation=mutate)
    if fault=='timeout':http.post.side_effect=requests.Timeout('private-secret')
    if fault=='json':
        r=MagicMock(status_code=200);r.json.side_effect=ValueError('private-secret');http.post.side_effect=None;http.post.return_value=r
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['status']=='NOT_VERIFIED' and 'private-secret' not in json.dumps(result)
    assert not db.fetch_all('SELECT * FROM independent_reviews')


@pytest.mark.parametrize('fault',['credential','budget','paused','unsupported'])
def test_preconditions_do_not_call_or_fake_free_quota(db,monkeypatch,fault):
    http=transport()
    if fault=='credential':monkeypatch.setattr(settings,'groq_api_key','')
    if fault=='budget':monkeypatch.setattr(settings,'daily_token_budget',1)
    if fault=='paused':RuntimeStore(db).set_state('PAUSED')
    if fault=='unsupported':monkeypatch.setattr(settings,'groq_model_name','unknown-model')
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['status']=='NOT_VERIFIED'
    http.post.assert_not_called()
    assert not db.fetch_all('SELECT * FROM token_usage_log')


def test_three_attempt_limit_is_persistent(db):
    http=transport();http.post.side_effect=requests.Timeout('private')
    for _ in range(3):
        assert IndependentReviewer(db,http).review('<p>Article</p>','test')['status']=='NOT_VERIFIED';tick(db)
    assert IndependentReviewer(db,http).review('<p>Article</p>','test')['reason']=='QA14_RETRY_LIMIT'
    assert http.post.call_count==3


def test_rate_limit_wait_is_shared_across_drafts_and_not_a_generation_retry(db):
    http=transport(status=429)
    first=IndependentReviewer(db,http).review('<p>One</p>','test')
    assert first['reason']=='HTTP_429'
    second=IndependentReviewer(db,http).review('<p>Two</p>','test')
    assert second['reason']=='QA14_RATE_WAIT' and http.post.call_count==1
    assert db.fetch_one('SELECT attempts FROM qa_review_parts')['attempts']==0
    assert db.fetch_one('SELECT SUM(total_tokens) AS n FROM token_usage_log')['n']==0


def test_confirmed_usage_settles_only_new_reservation_and_preserves_history(db):
    old=db.execute("INSERT INTO token_usage_log (module,model_name,total_tokens,cost_usd,created_at) VALUES ('QA14_RESERVATION','groq/old',312897,.1,?)",(utc_now_iso(),))
    http=transport();result=finish(db,http)
    assert result['status']=='PASS'
    assert db.fetch_one('SELECT total_tokens FROM token_usage_log WHERE id=?',(old,))['total_tokens']==312897
    row=db.fetch_one("SELECT * FROM token_usage_log WHERE module='QA14_FREE_REVIEW'")
    assert row['total_tokens']==500 and row['cost_usd']==0


def test_cached_child_tampering_or_expiry_blocks_approval_proof(db):
    http=transport();result=finish(db,http);key=result['review_key']
    db.execute("UPDATE qa_review_parts SET response_json='{}'")
    assert IndependentReviewer(db,http).cached(key) is None


def test_content_evidence_or_credential_change_has_new_binding(db,monkeypatch):
    product_data(db);r=IndependentReviewer(db);key=r.prepare('<p>D14</p>','D14')[0]
    assert r.prepare('<p>D14 changed</p>','D14')[0]!=key
    db.execute("UPDATE product_facts SET attribute_value='updated' WHERE rowid=1")
    changed=r.prepare('<p>D14</p>','D14')[0];assert changed!=key
    monkeypatch.setattr(settings,'groq_api_key','different-mock-key')
    assert r.prepare('<p>D14</p>','D14')[0]!=changed


def test_scheduler_is_opt_in_and_recovery_has_no_writer_or_wp_side_effect(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db)
    assert eligible(db) and not due(db)
    enable_resume(db);assert due(db)
    qa=MagicMock();qa.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=False,overall_status='PENDING')
    before=db.fetch_all('SELECT id,html_content FROM article_drafts')
    with patch('services.content_generator.ContentGeneratorService.generate_html_draft',side_effect=AssertionError('Do not rewrite')),patch('connectors.wordpress.WordPressConnector.push_or_update_draft',side_effect=AssertionError('No WP')):
        assert recover(db,'qa-only',qa)['review_only']
    assert db.fetch_all('SELECT id,html_content FROM article_drafts')==before
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_pending_recovery_records_respect_resume_time(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db)
    report={'independent_review':{'protocol':PROTOCOL,'reason':'BUDGET_EXCEEDED','next_retry_at':'2099-01-01 00:00:00 UTC'}}
    db.execute('UPDATE article_drafts SET qa_report_json=?',(json.dumps(report),))
    enable_resume(db);assert not eligible(db) and not due(db)


def test_scheduler_deduplicates_review_jobs_and_pause_blocks_them(db):
    from core.scheduler import JobScheduler,runtime_schedules
    from tests.test_23_scheduler_restart import worker
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db);enable_resume(db)
    sched=object.__new__(JobScheduler);sched.db=db;sched.worker=worker(db)
    schedule=next(s for s in runtime_schedules() if s['job_type']=='qa_review_pending')
    assert sched._should_run(schedule)
    job=sched.worker.submit_job('qa_review_pending',deduplicate_key='pending_qa_review')
    assert sched.worker.submit_job('qa_review_pending',deduplicate_key='pending_qa_review')==job
    assert sched._has_active_job('qa_review_pending','pending_qa_review')
    RuntimeStore(db).set_state('PAUSED')
    assert sched.check_and_trigger()==[]


def test_recovery_promotes_only_verified_saved_drafts_to_gate_without_rewriting(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    parent=job_with_drafts(db);http=transport();reviewer=IndependentReviewer(db,http)
    class QA:
        def __init__(self):self.reviewer=reviewer
        def evaluate_15_layers(self,**kw):
            context={'target_url':kw['target_url'],'search_intent':kw['search_intent'],'action':kw['rec_action']}
            result=self.reviewer.review(kw['html_content'],kw['primary_keyword'],context)
            sha=hashlib.sha256(kw['html_content'].encode()).hexdigest()
            report={'overall_status':'PASS' if result['status']=='PASS' else 'PENDING','content_hash':sha,
                    'independent_review':dict(result,review_context=context)}
            db.execute('UPDATE article_drafts SET qa_status=?,qa_report_json=? WHERE id=?',
                       ('PASS' if result['status']=='PASS' else 'WARNING',json.dumps(report),kw['draft_id']))
            return SimpleNamespace(can_deploy_or_approve=result['status']=='PASS',overall_status=report['overall_status'],content_hash=sha)
    before=db.fetch_all('SELECT id,html_content FROM article_drafts')
    with patch('connectors.wordpress.WordPressConnector.push_or_update_draft',side_effect=AssertionError('No WP')):
        recover(db,'qa-one',QA());tick(db);recover(db,'qa-two',QA())
    assert db.fetch_all('SELECT id,html_content FROM article_drafts')==before
    assert db.fetch_one('SELECT COUNT(*) AS n FROM approval_queue')['n']==2
    assert db.fetch_one('SELECT status FROM workflow_jobs WHERE job_id=?',(parent,))['status']=='APPROVAL_PENDING'
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_recovery_cannot_use_a_pass_flag_without_persisted_review_proof(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db)
    qa=MagicMock();qa.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=True,overall_status='PASS')
    with pytest.raises(ValueError):recover(db,'fake-pass',qa)
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_edit_during_recovery_cannot_enter_approval(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db);qa=MagicMock()
    def evaluate(**kw):
        db.execute("UPDATE article_drafts SET html_content='User edited' WHERE id=?",(kw['draft_id'],))
        return SimpleNamespace(can_deploy_or_approve=True,overall_status='PASS',content_hash=hashlib.sha256(kw['html_content'].encode()).hexdigest())
    qa.evaluate_15_layers.side_effect=evaluate
    assert recover(db,'changed',qa)['reason']=='DRAFT_CHANGED_DURING_REVIEW'
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_automatic_repair_limit_survives_pending_review_restarts(db):
    from services.autonomous_seo import RepairingQA
    from tests.test_26_daily_optimization import Generator
    generator=Generator(db);draft=generator.generate_html_draft(1)['draft_id']
    generator.llm=MagicMock()
    for n in range(1,4):
        db.execute("INSERT INTO article_versions (draft_id,version_number,html_content,created_by) VALUES (?,?,'Previous','AUTONOMOUS_REPAIR')",(draft,n))
    pipeline=MagicMock();bad=SimpleNamespace(can_deploy_or_approve=False,overall_status='BLOCKED',all_issues=[])
    pipeline.evaluate_15_layers.return_value=bad
    assert RepairingQA(db,generator,pipeline).evaluate_15_layers(html_content='<p>Article</p>',primary_keyword='test',draft_id=draft) is bad
    generator.llm.generate_with_evidence.assert_not_called()


def test_free_resume_ui_requires_explicit_click_and_queues_only_qa(db):
    from streamlit.testing.v1 import AppTest
    from core.db import db_manager
    from services.groq_free_review import resume_enabled
    db_manager.init_db();RuntimeStore(db_manager).set_state('RUNNING',True)
    path=Path(__file__).resolve().parents[1]/'pages/00_Automation_Center.py'
    with patch('core.orchestrator.WorkflowOrchestrator.start_worker'),patch('core.scheduler.JobScheduler.start_background_scheduler'),patch('requests.sessions.Session.request',side_effect=AssertionError('No real HTTP')):
        app=AppTest.from_file(str(path)).run(timeout=8)
        assert not app.exception and not resume_enabled(db_manager)
        next(b for b in app.button if b.label=='Tiếp tục QA bản thảo đã lưu').click().run(timeout=8)
        assert not app.exception and resume_enabled(db_manager)
        assert {r['job_type'] for r in db_manager.fetch_all('SELECT job_type FROM workflow_jobs')}=={'qa_review_pending'}
        assert not db_manager.fetch_all('SELECT * FROM human_wp_deliveries')
