"""Standing draft-only policy is distinct from human approval. All HTTP mocked."""
import hashlib
import json
from unittest.mock import patch

import pytest
import requests

from core.config import settings
from core.db import utc_now_iso
from core.automation_runtime import RuntimeStore
from core.approvals import require_approval
from services.agent_draft_delivery import AgentDraftPolicy, AgentDraftDelivery, due, run
from services.qa_pipeline import RULESET_VERSION
from tests.test_41_groq_free_review import db, finish, transport
from tests.test_33_human_draft_delivery import remote, http_new, update_http


@pytest.fixture(autouse=True)
def wp_config(monkeypatch):
    monkeypatch.setattr(settings, 'wp_username', 'mock-user')
    monkeypatch.setattr(settings, 'wp_app_password', 'mock-password')
    monkeypatch.setattr(settings, 'allow_autopublish', False)
    monkeypatch.setattr(settings, 'wp_allow_direct_publish', False)


def enable(db):
    return AgentDraftPolicy(db).configure(True, actor='mock-user', user_confirmed=True)


def reviewed(db, action='NEW'):
    html = '<article><h1>Test</h1><p>Reviewed content</p></article>'
    proof = finish(db, transport(), html, 'test')
    assert proof['status'] == 'PASS'
    report = {'overall_status':'READY_FOR_APPROVAL', 'content_hash':hashlib.sha256(html.encode()).hexdigest(),
              'can_deploy_or_approve':True, 'independent_review':dict(proof, review_context={})}
    draft = db.execute("INSERT INTO article_drafts (primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action,qa_status,qa_report_json,target_existing_url,wp_post_id) VALUES ('test','Reviewed Title','Description','reviewed-test','test','Definition',?,?,'PASS',?,'https://htd.net.vn/reviewed-test/',?)", (html, action, json.dumps(report), 42 if action=='UPDATE' else None))
    db.execute("INSERT INTO approval_queue (draft_id,status) VALUES (?,'PENDING')", (draft,))
    evaluation = db.execute("INSERT INTO qa_evaluations (draft_id,target_url,content_hash,ruleset_version,overall_status,composite_score) VALUES (?,'https://htd.net.vn/reviewed-test/',?,?,'READY_FOR_APPROVAL',90)", (draft, report['content_hash'], RULESET_VERSION))
    for n in range(1, 16):
        db.execute('INSERT INTO qa_layer_results (evaluation_id,layer_num,layer_id,layer_name,layer_type,status,score) VALUES (?,?,?,?,?,?,100)', (evaluation,n,'TEST_'+str(n),'Mock layer','LLM_REVIEWED' if n==14 else 'DETERMINISTIC','NOT_APPLICABLE' if n==15 else 'PASS'))
    return draft


def optimization(db, draft):
    task = db.execute("INSERT INTO seo_tasks (phase_week,task_title,task_type,recommended_action,kanban_status) VALUES ('Mock','Test','CONTENT_OPTIMIZATION','NEW','Review')")
    db.execute("INSERT INTO content_optimization_runs (run_key,stt,target_url,input_hash,job_id,task_id,status,draft_id,created_at,updated_at) VALUES (?,1,'https://htd.net.vn/reviewed-test/','mock','mock-job',?,'APPROVAL_PENDING',?,?,?)", ('run-'+str(draft),task,draft,utc_now_iso(),utc_now_iso()))


def test_auto_new_draft_is_sent_once_without_fabricated_human_approval(db):
    enable(db); draft = reviewed(db); optimization(db, draft); http = http_new(db, draft)
    service = AgentDraftDelivery(db, http)
    assert due(db)
    result = run(db, 'delivery', service)
    assert result['status'] == 'SUCCESS' and result['public_post_changed'] is False
    assert http.post.call_args.kwargs['json']['status'] == 'draft'
    assert service.send(draft)['from_cache'] and http.post.call_count == 1
    assert not due(db)
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')
    assert not db.fetch_all("SELECT * FROM approval_queue WHERE status='APPROVED'")
    assert db.fetch_one('SELECT decided_by FROM approval_queue')['decided_by'] == 'agent-draft-policy'
    assert db.fetch_one('SELECT status FROM content_optimization_runs')['status'] == 'DRAFT_DELIVERED'


def test_policy_cannot_authorize_ordinary_wordpress_write_path(db):
    enable(db); draft = reviewed(db); AgentDraftDelivery(db, http_new(db, draft)).send(draft)
    row = db.fetch_one('SELECT * FROM article_drafts WHERE id=?', (draft,))
    with pytest.raises(PermissionError, match='human approval'): require_approval(db, row)


def test_policy_disabled_by_default_and_requires_explicit_consent(db):
    policy = AgentDraftPolicy(db)
    assert not policy.enabled()
    with pytest.raises(PermissionError): policy.configure(True, actor='not-confirmed')
    draft = reviewed(db); http = http_new(db, draft)
    with pytest.raises(PermissionError): AgentDraftDelivery(db, http).send(draft)
    http.post.assert_not_called()


def test_policy_is_forward_only_old_drafts_are_not_exported(db):
    draft = reviewed(db); enable(db); http = http_new(db, draft)
    result = AgentDraftDelivery(db, http).send(draft)
    assert result['status'] == 'NOT_VERIFIED'
    http.post.assert_not_called()


@pytest.mark.parametrize('mode', ['PAUSED', 'STOPPED'])
def test_pause_stop_and_policy_revocation_block_http(db, mode):
    enable(db); draft = reviewed(db); http = http_new(db, draft)
    RuntimeStore(db).set_state(mode)
    with pytest.raises(PermissionError): AgentDraftDelivery(db, http).send(draft)
    http.get.assert_not_called(); http.post.assert_not_called()
    RuntimeStore(db).set_state('RUNNING')
    AgentDraftPolicy(db).configure(False, actor='mock-user', user_confirmed=True)
    with pytest.raises(PermissionError): AgentDraftDelivery(db, http).send(draft)


@pytest.mark.parametrize('fault', ['stale_html', 'missing_layer', 'qa14_pending', 'qa15_pass', 'missing_qa15', 'missing_evaluation', 'no_qa_permission'])
def test_incomplete_or_stale_qa_never_sends(db, fault):
    enable(db); draft = reviewed(db); http = http_new(db, draft)
    if fault=='stale_html': db.execute("UPDATE article_drafts SET html_content='<p>Changed</p>' WHERE id=?", (draft,))
    elif fault=='missing_layer': db.execute('DELETE FROM qa_layer_results WHERE layer_num=6')
    elif fault=='qa14_pending': db.execute("UPDATE qa_layer_results SET status='PENDING' WHERE layer_num=14")
    elif fault=='qa15_pass': db.execute("UPDATE qa_layer_results SET status='PASS' WHERE layer_num=15")
    elif fault=='missing_qa15': db.execute('DELETE FROM qa_layer_results WHERE layer_num=15')
    elif fault=='missing_evaluation': db.execute('DELETE FROM qa_layer_results'); db.execute('DELETE FROM qa_evaluations')
    elif fault=='no_qa_permission':
        row=db.fetch_one('SELECT qa_report_json FROM article_drafts WHERE id=?', (draft,)); report=json.loads(row['qa_report_json']); report.pop('can_deploy_or_approve')
        db.execute('UPDATE article_drafts SET qa_report_json=? WHERE id=?', (json.dumps(report),draft))
    assert AgentDraftDelivery(db,http).send(draft)['status']=='NOT_VERIFIED'
    http.get.assert_not_called(); http.post.assert_not_called()


def test_update_uses_autosave_and_never_updates_public_post(db):
    enable(db); draft = reviewed(db, 'UPDATE'); http = update_http(db, draft)
    result = AgentDraftDelivery(db, http).send(draft)
    assert result['status']=='DELIVERED' and result['delivery_type']=='AUTOSAVE_REVISION'
    assert http.post.call_args.args[0].endswith('/posts/42/autosaves')
    assert 'status' not in http.post.call_args.kwargs['json']
    assert result['public_post_changed'] is False


def test_uncertain_timeout_reconciles_without_duplicate_post(db):
    enable(db); draft = reviewed(db); http = http_new(db,draft); http.post.side_effect=requests.Timeout()
    service=AgentDraftDelivery(db,http)
    assert service.send(draft)['write_outcome']=='UNKNOWN'
    http.get.return_value.json.return_value=[remote(db,draft)]
    assert service.send(draft)['status']=='DELIVERED' and http.post.call_count==1


def test_unresolved_timeout_has_only_three_readback_attempts_and_no_repost(db):
    enable(db); draft=reviewed(db); http=http_new(db,draft); http.post.side_effect=requests.Timeout()
    service=AgentDraftDelivery(db,http); service.send(draft)
    for _ in range(3): assert service.send(draft)['status']=='NOT_VERIFIED'
    reads=http.get.call_count
    assert service.send(draft)['reason']=='RECONCILIATION_LIMIT_REACHED_NO_REPOST'
    assert http.get.call_count==reads and http.post.call_count==1


@pytest.mark.parametrize('fault',['destination','publish_flag','credentials'])
def test_changed_destination_publish_flag_or_missing_credentials_blocks(db,monkeypatch,fault):
    enable(db); draft=reviewed(db); http=http_new(db,draft)
    if fault=='destination':monkeypatch.setattr(settings,'wp_base_url','https://elsewhere.example')
    elif fault=='publish_flag':monkeypatch.setattr(settings,'allow_autopublish',True)
    else:monkeypatch.setattr(settings,'wp_app_password','')
    with pytest.raises(PermissionError):AgentDraftDelivery(db,http).send(draft)
    http.post.assert_not_called()


def test_auto_delivery_does_not_reset_daily_article_limit(db,monkeypatch):
    from services.agent_contracts import inventory
    enable(db); draft=reviewed(db); optimization(db,draft)
    AgentDraftDelivery(db,http_new(db,draft)).send(draft)
    monkeypatch.setattr(settings,'autonomous_daily_article_limit',1)
    _,capacity=inventory(db,[])
    assert capacity==0


def test_pending_cross_flow_write_is_never_blindly_reposted(db):
    enable(db); draft=reviewed(db); http=http_new(db,draft)
    db.execute("INSERT INTO human_wp_deliveries (delivery_key,draft_id,status,created_at,updated_at) VALUES ('uncertain',?,'UNKNOWN',?,?)",(draft,utc_now_iso(),utc_now_iso()))
    result=AgentDraftDelivery(db,http).send(draft)
    assert result['reason']=='UNKNOWN_DELIVERY_NOT_RECONCILED_NO_REPOST'
    http.post.assert_not_called()


@pytest.mark.parametrize('fault',['changed','autosave'])
def test_auto_update_preserves_changed_parent_or_existing_editor_draft(db,fault):
    enable(db); draft=reviewed(db,'UPDATE'); http=update_http(db,draft,changed=fault=='changed',existing_autosave=fault=='autosave')
    assert AgentDraftDelivery(db,http).send(draft)['status']=='NOT_VERIFIED'
    http.post.assert_not_called()


def test_policy_revoked_during_readback_is_checked_again_before_post(db):
    enable(db); draft=reviewed(db); http=http_new(db,draft)
    original=http.get
    def get(*args,**kwargs):
        AgentDraftPolicy(db).configure(False,actor='mock-user',user_confirmed=True)
        return original.return_value
    http.get.side_effect=get
    assert AgentDraftDelivery(db,http).send(draft)['status']=='NOT_VERIFIED'
    http.post.assert_not_called()


def test_sender_lease_is_shared_with_manual_delivery_and_blocks_double_start(db):
    enable(db); draft=reviewed(db); http=http_new(db,draft); service=AgentDraftDelivery(db,http)
    key='wp-draft:'+hashlib.sha256(json.dumps([draft,None,service.wp.base_url]).encode()).hexdigest()
    assert RuntimeStore(db).acquire(key,'another-sender',180)
    assert service.send(draft)['reason']=='DELIVERY_ALREADY_OWNED'
    http.get.assert_not_called(); http.post.assert_not_called()


def test_scheduler_requires_active_policy_and_an_eligible_reviewed_draft(db):
    from core.scheduler import runtime_schedules
    from tests.test_23_scheduler_restart import worker, scheduler
    clock=scheduler(db,worker(db))
    assert not any(s['job_type']=='agent_draft_delivery' for s in runtime_schedules(db))
    enable(db)
    schedule=next(s for s in runtime_schedules(db) if s['job_type']=='agent_draft_delivery')
    assert not clock._should_run(schedule)
    draft=reviewed(db); optimization(db,draft)
    assert clock._should_run(schedule)
    AgentDraftPolicy(db).configure(False,actor='mock-user',user_confirmed=True)
    assert not clock._should_run(schedule)
