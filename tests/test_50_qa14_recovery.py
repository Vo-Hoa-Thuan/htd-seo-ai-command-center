"""QA14 recovery with synthetic content, private SQLite and mock providers only."""
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests

from core.config import settings
from core.db import utc_now_iso
from core.approvals import approve_draft
from services.independent_reviewer import IndependentReviewer
from services.groq_free_review import MAX_QUOTA_REJECTIONS, packet_plan, valid_proof
from services.qa_recovery import eligible, run as recover
from tests.test_41_groq_free_review import db, transport, tick, finish, product_data


def test_partial_registers_every_scope_and_only_full_result_can_pass(db):
    product_data(db); http=transport(); html='<p>D14 D15 verified facts</p>'
    first=IndependentReviewer(db,http).review(html,'D14 D15')
    rows=db.fetch_all('SELECT * FROM qa_review_parts')
    assert sorted(r['status'] for r in rows)==['PASS','PENDING']
    assert first['status']=='NOT_VERIFIED' and first['completed_parts']==1
    assert not db.fetch_all('SELECT * FROM independent_reviews')
    tick(db); full=finish(db,http,html,'D14 D15')
    assert full['status']=='PASS' and full['completed_parts']==full['total_parts']==2
    assert full['reviewed_at'] and full['independence']=='SEPARATE_REVIEW_REQUEST'
    assert full['model']==settings.groq_model_name and valid_proof(db,full)
    assert finish(db,http,html,'D14 D15')['from_cache'] and http.post.call_count==2


@pytest.mark.parametrize('fault',['json','binding','expiry'])
def test_corrupt_or_expired_pass_part_is_rereviewed_without_repeating_good_part(db,fault):
    product_data(db); http=transport(); html='<p>D14 D15 verified facts</p>'
    full=finish(db,http,html,'D14 D15'); key=full['parts_manifest'][0]['part_key']
    if fault=='json':db.execute("UPDATE qa_review_parts SET response_json='{}' WHERE part_key=?",(key,))
    elif fault=='binding':db.execute("UPDATE qa_review_parts SET content_hash='wrong' WHERE part_key=?",(key,))
    else:db.execute("UPDATE qa_review_parts SET expires_at='2000-01-01 00:00:00 UTC' WHERE part_key=?",(key,))
    assert IndependentReviewer(db,http).cached(full['review_key']) is None
    tick(db); repaired=finish(db,http,html,'D14 D15')
    assert repaired['status']=='PASS' and http.post.call_count==3


@pytest.mark.parametrize('fault',['json','binding','old_protocol','missing_checks'])
def test_parent_cache_is_fail_closed_and_can_reassemble_from_verified_parts(db,fault):
    http=transport(); full=finish(db,http); proof=dict(full)
    if fault=='binding':proof['content_hash']='wrong'
    elif fault=='old_protocol':proof['protocol']='qa14-groq-free-v3'
    elif fault=='missing_checks':proof['checks']={}
    db.execute('UPDATE independent_reviews SET response_json=?',('bad-json' if fault=='json' else json.dumps(proof),))
    assert IndependentReviewer(db,http).cached(full['review_key']) is None
    assert finish(db,http)['status']=='PASS' and http.post.call_count==1


def test_invalid_response_has_exponential_backoff_and_persistent_limit(db):
    http=transport(mutation=lambda p:p.update(checks={}))
    waits=[]
    for _ in range(3):
        result=IndependentReviewer(db,http).review('<p>Article</p>','test')
        assert result['status']=='NOT_VERIFIED'
        from datetime import datetime
        row=db.fetch_one('SELECT * FROM qa_review_parts')
        waits.append((datetime.strptime(row['retry_after'],'%Y-%m-%d %H:%M:%S UTC')-
                      datetime.strptime(row['updated_at'],'%Y-%m-%d %H:%M:%S UTC')).total_seconds())
        tick(db)
    assert waits==[65,130,260]
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['reason']=='QA14_RETRY_LIMIT' and result['terminal']
    assert http.post.call_count==3 and not db.fetch_all('SELECT * FROM independent_reviews')


def test_quota_exhaustion_is_bounded_separately_and_keeps_unknown_history(db):
    http=transport(status=429)
    for _ in range(MAX_QUOTA_REJECTIONS):
        result=IndependentReviewer(db,http).review('<p>Article</p>','test')
        assert result['reason']=='HTTP_429'; tick(db)
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['reason']=='QA14_QUOTA_RETRY_LIMIT' and result['terminal']
    assert http.post.call_count==MAX_QUOTA_REJECTIONS
    assert db.fetch_one('SELECT SUM(total_tokens) n FROM token_usage_log')['n']==0


@pytest.mark.parametrize('status',[400,401,403,404,413,422])
def test_permanent_admission_error_does_not_retry_same_input(db,status):
    http=transport(status=status); first=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert first['reason']=='HTTP_'+str(status) and first['terminal']
    tick(db); second=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert second['reason']==first['reason'] and http.post.call_count==1


def test_resume_after_crash_reuses_pass_and_preserves_unknown_reservation(db):
    class Crash(BaseException):pass
    product_data(db); html='<p>D14 D15 verified facts</p>'; http=transport()
    IndependentReviewer(db,http).review(html,'D14 D15'); tick(db)
    passed=db.fetch_one("SELECT * FROM qa_review_parts WHERE status='PASS'")
    http.post.side_effect=Crash()
    with pytest.raises(Crash):IndependentReviewer(db,http).review(html,'D14 D15')
    assert db.fetch_one("SELECT COUNT(*) n FROM qa_review_parts WHERE status='RESERVED'")['n']==1
    tick(db); new_http=transport(); result=IndependentReviewer(db,new_http).review(html,'D14 D15')
    assert result['status']=='PASS' and new_http.post.call_count==1
    assert db.fetch_one('SELECT updated_at FROM qa_review_parts WHERE part_key=?',(passed['part_key'],))['updated_at']==passed['updated_at']
    assert db.fetch_one("SELECT COUNT(*) n FROM token_usage_log WHERE module='QA14_FREE_RESERVED'")['n']==1


def test_stale_callback_cannot_overwrite_reclaimed_part(db):
    http=transport(); response=http.post.side_effect
    def reclaimed(*a,**kw):
        value=response(*a,**kw)
        db.execute("UPDATE qa_review_parts SET reservation_id=-1,status='RESERVED'")
        db.execute("UPDATE automation_leases SET owner='new-owner' WHERE resource='groq-free-review-rate'")
        return value
    http.post.side_effect=reclaimed
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['reason']=='QA14_LEASE_LOST'
    assert db.fetch_one('SELECT reservation_id FROM qa_review_parts')['reservation_id']==-1
    assert not db.fetch_all('SELECT * FROM independent_reviews')


def test_recovery_deadline_is_absolute_not_extended_on_restart(db):
    http=transport(); http.post.side_effect=requests.Timeout()
    IndependentReviewer(db,http).review('<p>Article</p>','test'); tick(db)
    row=db.fetch_one('SELECT * FROM qa_review_parts'); checkpoint=json.loads(row['response_json'])
    checkpoint['_retry']['deadline_at']='2000-01-01 00:00:00 UTC'
    db.execute('UPDATE qa_review_parts SET response_json=?',(json.dumps(checkpoint),))
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['reason']=='QA14_RECOVERY_EXPIRED' and result['terminal'] and http.post.call_count==1


@pytest.mark.parametrize('change',['content','evidence','rules','policy','model'])
def test_binding_change_invalidates_review_and_part_plan_cache(db,monkeypatch,change):
    import services.independent_reviewer as independent
    import services.groq_free_review as free
    product_data(db); reviewer=IndependentReviewer(db); html='<p>D14 D15 verified</p>'
    key,payload=reviewer.prepare(html,'D14 D15'); packet_plan(payload,reviewer.model)
    if change=='content':html+='<p>changed</p>'
    elif change=='evidence':db.execute("UPDATE product_facts SET attribute_value='new verified value' WHERE id=1")
    elif change=='rules':monkeypatch.setattr(independent,'REVIEW_RULESET','test-new-rules')
    elif change=='policy':monkeypatch.setattr(free,'POLICY',free.POLICY+' Additional review rule.')
    else:monkeypatch.setattr(settings,'qa_reviewer_model','test-new-review-model')
    assert reviewer.prepare(html,'D14 D15')[0]!=key


def test_hash_mismatch_never_creates_proof(db):
    http=transport(mutation=lambda p:p.update(evidence_hash='wrong'))
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['reason']=='REVIEW_HASH_MISMATCH' and result['status']=='NOT_VERIFIED'
    assert not db.fetch_all('SELECT * FROM independent_reviews')


def test_reviewer_is_separate_from_writer_and_no_paid_fallback(db,monkeypatch):
    monkeypatch.setattr(settings,'writer_provider','ollama'); http=transport()
    with patch('services.writer_provider.make_writer',side_effect=AssertionError('Reviewer must not invoke writer')):
        result=finish(db,http)
    assert result['provider']=='groq' and result['independence']=='SEPARATE_REVIEW_REQUEST'
    assert len(http.post.call_args.kwargs['json']['messages'])==2
    monkeypatch.setattr(settings,'qa_reviewer_provider','ollama')
    blocked=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert blocked['reason']=='UNSUPPORTED_REVIEWER_PROVIDER' and http.post.call_count==1


def test_pending_part_blocks_both_manual_approval_and_agent_wordpress(db,monkeypatch):
    from tests.test_47_agent_auto_draft import enable,reviewed
    from services.agent_draft_delivery import AgentDraftDelivery
    monkeypatch.setattr(settings,'wp_username','mock-user'); monkeypatch.setattr(settings,'wp_app_password','mock-password')
    enable(db); draft=reviewed(db)
    db.execute("UPDATE qa_review_parts SET status='PENDING'")
    with pytest.raises(ValueError):approve_draft(db,draft,actor='test',user_confirmed=True)
    http=MagicMock(); result=AgentDraftDelivery(db,http).send(draft)
    assert result['status']=='NOT_VERIFIED'
    http.get.assert_not_called(); http.post.assert_not_called()
    assert not db.fetch_all("SELECT * FROM approval_queue WHERE status='APPROVED'")


def test_pending_recovery_is_not_reported_as_success(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db); qa=MagicMock()
    qa.evaluate_15_layers.return_value=SimpleNamespace(can_deploy_or_approve=False,overall_status='PENDING')
    result=recover(db,'qa-recovery',qa)
    assert result['status']=='NOT_VERIFIED' and result['wordpress_writes']==0
    assert not db.fetch_all('SELECT * FROM approval_queue')


def test_terminal_review_does_not_starve_other_pending_drafts(db):
    from tests.test_40_qa_progress_status import job_with_drafts
    job_with_drafts(db); row=db.fetch_one('SELECT * FROM article_drafts ORDER BY id LIMIT 1')
    result=IndependentReviewer(db,transport(status=403)).review(row['html_content'],row['primary_keyword'],{})
    db.execute('UPDATE article_drafts SET qa_report_json=? WHERE id=?',
        (json.dumps({'independent_review':dict(result,review_context={})}),row['id']))
    assert all(x['draft_id']!=row['id'] for x in eligible(db))
    assert eligible(db)


def test_daily_quota_wait_does_not_call_again_before_next_day(db):
    http=transport(status=429)
    response=MagicMock(status_code=429,headers={})
    response.json.return_value={'error':{'message':'Tokens per day quota exhausted'}}
    http.post.side_effect=None; http.post.return_value=response
    first=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert first['reason']=='HTTP_429'
    from datetime import datetime,timedelta,timezone
    tomorrow=(datetime.now(timezone.utc)+timedelta(days=1)).strftime('%Y-%m-%d 00:01:00 UTC')
    assert first['next_retry_at']>=tomorrow
    second=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert second['reason']=='QA14_RETRY_WAIT' and http.post.call_count==1


@pytest.mark.parametrize('fault',['quota','deadline'])
def test_corrupt_retry_checkpoint_blocks_instead_of_crashing_or_resetting_budget(db,fault):
    http=transport(); http.post.side_effect=requests.Timeout()
    IndependentReviewer(db,http).review('<p>Article</p>','test'); tick(db)
    row=db.fetch_one('SELECT * FROM qa_review_parts'); checkpoint=json.loads(row['response_json'])
    checkpoint['_retry']['quota_rejections' if fault=='quota' else 'deadline_at']='invalid-private-value'
    db.execute('UPDATE qa_review_parts SET response_json=?',(json.dumps(checkpoint),))
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['terminal'] and result['status']=='NOT_VERIFIED'
    assert 'invalid-private-value' not in json.dumps(result) and http.post.call_count==1


def test_disabled_reviewer_cannot_reuse_cached_pass(db,monkeypatch):
    http=transport(); result=finish(db,http)
    monkeypatch.setattr(settings,'qa_independent_review_enabled',False)
    assert IndependentReviewer(db,http).cached(result['review_key']) is None
    assert IndependentReviewer(db,http).review('<p>Article</p>','test')['reason']=='REVIEW_DISABLED'
    assert http.post.call_count==1
