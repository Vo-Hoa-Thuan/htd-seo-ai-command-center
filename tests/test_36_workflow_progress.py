import json
from pathlib import Path
from unittest.mock import patch
import pytest
from streamlit.testing.v1 import AppTest
from core.config import settings
from core.db import DatabaseManager,db_manager
from core.automation_runtime import RuntimeStore
from core.workflow_progress import progress_context,emit_progress
from services.workflow_status import workflow_snapshot,local_time
from tests.test_23_scheduler_restart import worker


@pytest.fixture
def db(tmp_path):
    value=DatabaseManager(tmp_path/'progress.db');value.init_db()
    RuntimeStore(value).set_state('RUNNING',True)
    return value


def claimed(db,kind='content_optimization_proposals'):
    orch=worker(db);job=orch.submit_job(kind)
    assert RuntimeStore(db).claim_job(job,'owner')
    return job


def test_progress_is_owner_fenced_bounded_and_redacts_secrets(db,monkeypatch):
    job=claimed(db);monkeypatch.setattr(settings,'groq_api_key','gsk_mock_private_progress_123456789')
    with progress_context(db,job,'wrong-owner'):assert not emit_progress('BAD','Must not write')
    with progress_context(db,job,'owner'):
        for i in range(35):assert emit_progress('WRITING',f'Checkpoint {i} gsk_mock_private_progress_123456789',target='https://user:password@htd.net.vn/test/?api_key=private-token#fragment')
    result=json.loads(db.fetch_one('SELECT result_json FROM workflow_jobs WHERE job_id=?',(job,))['result_json'])
    assert len(result['progress_events'])==30
    assert result['live_progress']['target']=='https://htd.net.vn/test/'
    assert 'gsk_mock_private' not in json.dumps(result) and 'private-token' not in json.dumps(result)
    assert not emit_progress('OUTSIDE','No job context')
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    with progress_context(db,job,'owner'):assert not emit_progress('STALE','Lost lease')


def test_status_read_is_read_only_and_reports_actual_activity_and_heartbeat(db):
    job=claimed(db)
    with progress_context(db,job,'owner'):emit_progress('AI_PLANNING','Đang chờ Gemini trả kế hoạch.',target='https://htd.net.vn/test/')
    with patch.object(db,'execute',side_effect=AssertionError('read-only monitor')):
        result=workflow_snapshot(db)
    assert 'Đang chờ Gemini' in result['headline']
    assert result['rows'][-1]['Trạng thái']=='Đang xử lý'
    assert not result['stale']
    assert result['running'][0]['heartbeat_at']
    assert local_time('2026-11-07 03:19:26 UTC')=='07/11 10:19:26'


def test_terminal_ai_failure_is_not_reported_as_current_work_or_success(db):
    job=claimed(db)
    RuntimeStore(db).finish_job(job,'owner','NOT_VERIFIED',{'status':'NOT_VERIFIED','reason':'AI_OUTPUT_NOT_VERIFIED'})
    result=workflow_snapshot(db)
    assert not result['running'] and result['severity']=='warning'
    assert 'Hiện không có tác vụ đang chạy' in result['headline']
    assert 'Gemini chưa trả kết quả' in result['headline']
    assert result['rows'][-1]['Trạng thái']=='Chưa xác minh'


def test_expired_worker_is_explicitly_unconfirmed(db):
    claimed(db)
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    assert len(workflow_snapshot(db)['stale'])==1


def test_finished_job_keeps_history_and_result_without_changing_qa_decision(db):
    orch=worker(db);job=orch.submit_job('content_optimization_proposals')
    def work(*args):
        assert emit_progress('AI_PLANNING','Đang lập kế hoạch AI.')
        return {'status':'NOT_VERIFIED','reason':'AI_OUTPUT_NOT_VERIFIED'}
    with patch.object(orch,'_dispatch_handler',side_effect=work):orch._execute_job(orch.get_job_status(job))
    saved=orch.get_job_status(job);result=json.loads(saved['result_json'])
    assert saved['status']=='NOT_VERIFIED' and result['reason']=='AI_OUTPUT_NOT_VERIFIED'
    assert [e['stage'] for e in result['progress_events']]==['STARTED','AI_PLANNING','FINISHED']
    assert result['live_progress']['stage']=='FINISHED'


def test_existing_audit_progress_preserves_events_and_url_counts(db):
    orch=worker(db);job=orch.submit_job('technical_audit',input_data={'rate_limit_seconds':0})
    db.execute("INSERT INTO sitemap_urls (url,normalized_url,canonical_path,is_active) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test/','/test/',1)")
    with patch('services.page_auditor.PageAuditorService.crawl_live_url',return_value={'http_status':200}):orch._execute_job(orch.get_job_status(job))
    result=json.loads(orch.get_job_status(job)['result_json'])
    assert result['status']=='SUCCESS' and result['urls_audited']==1
    event=next(e for e in result['progress_events'] if e['stage']=='AUDIT_URL')
    assert event['target']=='https://htd.net.vn/test/' and event['total']==1


def test_display_uses_latest_result_and_real_blocked_dependency(db):
    orch=worker(db)
    first=orch.submit_job('gsc_ga4_sync');orch.update_job_status(first,'FAILED')
    latest=orch.submit_job('gsc_ga4_sync');orch.update_job_status(latest,'COMPLETED',result={'source_statuses':{'gsc':'SUCCESS','ga4':'SUCCESS'}})
    blocked=orch.submit_job('opportunity_scoring',dependencies=[latest]);orch.update_job_status(blocked,'BLOCKED',error='Verified product facts missing')
    orch.submit_job('content_optimization_proposals',dependencies=[blocked])
    result=workflow_snapshot(db)
    assert result['rows'][0]['Trạng thái']=='Hoàn thành'
    assert 'GSC: SUCCESS' in result['rows'][0]['Đang làm / Kết quả']
    assert 'Verified product facts missing' in result['rows'][4]['Đang làm / Kết quả']
    assert 'Chấm cơ hội SEO' in result['rows'][5]['Đang làm / Kết quả']


def test_guided_stage_is_visible_when_an_explicit_job_exists(db):
    orch = worker(db)
    job = orch.submit_job('guided_seo_audit')
    orch.update_job_status(job, 'COMPLETED')
    snapshot = workflow_snapshot(db)
    assert snapshot['stages'][0]['kind'] == 'guided_seo_audit'
    assert snapshot['rows'][0]['Trạng thái'] == 'Hoàn thành'


def test_fragment_refresh_reads_new_checkpoint_without_apis_or_starting_workers():
    db_manager.init_db();RuntimeStore(db_manager).set_state('RUNNING',True)
    job=claimed(db_manager)
    script="from core.db import db_manager\nfrom ui.workflow_monitor import render_workflow_monitor\nrender_workflow_monitor(db_manager)"
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No HTTP from monitor')),patch('core.orchestrator.WorkflowOrchestrator.start_worker') as start,patch('core.scheduler.JobScheduler.start_background_scheduler') as schedule:
        app=AppTest.from_string(script).run(timeout=8)
        assert not app.exception,[e.message for e in app.exception]
        assert len(app.progress)==0
        with progress_context(db_manager,job,'owner'):emit_progress('QA14_REVIEW','Groq đang phúc khảo độc lập.',target='https://htd.net.vn/test/')
        next(b for b in app.button if 'Cập nhật tiến độ' in b.label).click().run(timeout=8)
        assert not app.exception,[e.message for e in app.exception]
        assert any('Groq đang phúc khảo' in str(i.value) for i in app.markdown)
        assert any('https://htd.net.vn/test/' in str(i.value) for i in app.markdown)
        start.assert_not_called();schedule.assert_not_called()
    RuntimeStore(db_manager).set_state('STOPPED',False)


def test_live_approval_refresh_never_delivers_without_a_human_click(monkeypatch):
    db_manager.init_db();RuntimeStore(db_manager).set_state('STOPPED',False)
    monkeypatch.setattr(settings,'autonomous_mode',True)
    draft=db_manager.execute("INSERT INTO article_drafts (primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action,qa_status) VALUES ('test','UI reviewed draft','Description','ui-test','test','Definition','<p>Preview</p>','NEW','PASS')")
    db_manager.execute("INSERT INTO approval_queue (draft_id,status) VALUES (?,'PENDING')",(draft,))
    path=Path(__file__).resolve().parents[1]/'pages/00_Automation_Center.py'
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No HTTP from page render')),patch('services.human_wp_delivery.HumanDraftDelivery.approve_and_send',return_value={'status':'DELIVERED','delivery_type':'DRAFT','remote_id':321}) as delivery:
        app=AppTest.from_file(str(path)).run(timeout=8)
        assert not app.exception,[e.message for e in app.exception]
        app.run(timeout=8)
        delivery.assert_not_called()
        next(b for b in app.button if b.key==f'appr_{draft}').click().run(timeout=8)
        assert not app.exception,[e.message for e in app.exception]
        delivery.assert_called_once_with(draft,actor='Admin',user_confirmed=True)
        app.run(timeout=8)
        assert delivery.call_count==1
