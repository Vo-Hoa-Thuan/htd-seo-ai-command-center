import json
from pathlib import Path
from unittest.mock import MagicMock,patch
import pytest
import requests
from bs4 import BeautifulSoup
from streamlit.testing.v1 import AppTest
from core.config import settings
from core.db import DatabaseManager,db_manager
from core.automation_runtime import RuntimeStore
from core.provider_diagnostics import record_gemini_diagnostic
from connectors.gemini_llm import GeminiLLMConnector
from services.autonomous_planner import AutonomousPlanner
from services.workflow_status import workflow_snapshot
from ui.workflow_visuals import build_workflow_board,build_activity_timeline
from tests.test_31_autonomous_planning import db
from tests.test_23_scheduler_restart import worker


def transport(status=403,message='The Gemini API free tier is not available for this project. mock-private-response',text='Valid output',finish='STOP'):
    http=MagicMock();http.post.return_value.status_code=status
    http.post.return_value.json.return_value={'error':{'message':message}} if status!=200 else {'candidates':[{'content':{'parts':[{'text':text}]},'finishReason':finish}]}
    return http


@pytest.mark.parametrize('status,message,expected',[
    (403,'The Gemini API free tier is not available for this project. mock-private-response','GEMINI_FREE_TIER_UNAVAILABLE'),
    (403,'Permission denied mock-private-response','GEMINI_PERMISSION_DENIED'),
    (401,'Bad key mock-private-response','GEMINI_INVALID_CREDENTIAL'),
    (429,'Quota mock-private-response','GEMINI_RATE_LIMITED'),
    (404,'Model missing mock-private-response','GEMINI_MODEL_UNAVAILABLE'),
])
def test_provider_failure_remains_unverified_with_safe_reason_and_no_repeated_call(db,status,message,expected):
    http=transport(status,message)
    connector=GeminiLLMConnector(db,api_key='mock-private-key',http_session=http)
    planner=AutonomousPlanner(db,connector)
    result=planner.run('mock-plan')
    assert result['status']=='NOT_VERIFIED' and result['reason']==expected
    assert planner.run('retry')['reason']==expected
    assert http.post.call_count==1
    assert not db.fetch_all('SELECT * FROM autonomous_plan_items')
    saved=db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='gemini_llm_api'")['config_json']
    assert json.loads(saved)['last_generation_error']['code']==expected
    assert 'mock-private-response' not in saved and 'mock-private-key' not in saved


def test_success_clears_previous_generation_error_without_erasing_configuration(db):
    db.execute("UPDATE integration_settings SET config_json=? WHERE service_name='gemini_llm_api'",(json.dumps({'existing_setting':True}),))
    assert record_gemini_diagnostic(db,settings.gemini_model_name,'GEMINI_FREE_TIER_UNAVAILABLE',403)
    result=GeminiLLMConnector(db,api_key='mock',http_session=transport(200)).generate_with_evidence('system','prompt')
    assert result['status']=='LIVE_GEMINI'
    config=json.loads(db.fetch_one("SELECT config_json FROM integration_settings WHERE service_name='gemini_llm_api'")['config_json'])
    assert config['last_generation_error'] is None and config['existing_setting'] is True


@pytest.mark.parametrize('fault,expected',[
    ('timeout','GEMINI_TIMEOUT'),('empty','GEMINI_EMPTY_OUTPUT'),('truncated','GEMINI_INCOMPLETE_OUTPUT'),
])
def test_incomplete_or_failed_output_never_logs_live_success(db,fault,expected):
    http=transport(200,text='' if fault=='empty' else 'Partial',finish='MAX_TOKENS' if fault=='truncated' else 'STOP')
    if fault=='timeout':http.post.side_effect=requests.Timeout('mock-private-response')
    result=GeminiLLMConnector(db,api_key='mock',http_session=http).generate_with_evidence('system','prompt')
    assert result['status']=='FALLBACK_DETERMINISTIC' and result['error_code']==expected
    assert not db.fetch_all("SELECT * FROM audit_logs WHERE action_type='GENERATE_CONTENT_LIVE'")
    assert 'mock-private-response' not in json.dumps(result)


def seed_stages(db):
    orch=worker(db)
    for kind in ('gsc_ga4_sync','sitemap_crawl','technical_audit','competitor_audit','opportunity_scoring','content_optimization_proposals'):
        job=orch.submit_job(kind)
        orch.update_job_status(job,'NOT_VERIFIED' if kind=='content_optimization_proposals' else 'COMPLETED',result={'reason':'AI_OUTPUT_NOT_VERIFIED'} if kind=='content_optimization_proposals' else {'status':'SUCCESS'})
    record_gemini_diagnostic(db,settings.gemini_model_name,'GEMINI_FREE_TIER_UNAVAILABLE',403,source='RECORDED_APP_LOG')


def test_visual_board_shows_six_cards_actual_provider_block_and_no_fake_percentage(db):
    seed_stages(db);view=workflow_snapshot(db)
    assert view['provider_issue']['code']=='GEMINI_FREE_TIER_UNAVAILABLE'
    html=build_workflow_board(view)
    soup=BeautifulSoup(html,'html.parser')
    assert len(soup.select('.wf-step'))==6
    assert len(soup.select('.wf-step.done'))==5
    assert soup.select('.wf-step')[-1].select_one('.wf-badge').text=='Cần cấu hình'
    assert 'chưa có quyền dùng miễn phí' in soup.get_text()
    assert not soup.select('progress')
    assert 'bước hoàn tất' in soup.get_text()
    assert soup.select_one('.wf-ring')['aria-label']=='5/6 công đoạn hoàn tất'
    assert len(soup.get_text(' ',strip=True).split())<150


def test_visual_cards_and_timeline_escape_untrusted_html(db):
    seed_stages(db);view=workflow_snapshot(db)
    view['stages'][0]['detail']='<img src=x onerror=alert(1)>'
    view['events']=[{'Thời gian (UTC+7)':'07/11 10:42:00','Công đoạn':'SEO','Hoạt động':'<script>alert(1)</script>','URL':'https://user:password@htd.net.vn/test/?api_key=private','stage':'ANY'}]
    soup=BeautifulSoup(build_workflow_board(view)+build_activity_timeline(view),'html.parser')
    assert not soup.select('script,img')
    assert '<script>alert(1)</script>' in soup.get_text()
    assert 'password' not in str(soup) and 'api_key=private' not in str(soup)


def test_page_refresh_keeps_one_board_and_one_timeline_without_http_or_worker_start(monkeypatch):
    db_manager.init_db();RuntimeStore(db_manager).set_state('STOPPED',False)
    monkeypatch.setattr(settings,'autonomous_mode',True)
    path=Path(__file__).resolve().parents[1]/'pages/00_Automation_Center.py'
    with patch('requests.sessions.Session.request',side_effect=AssertionError('UI must not call HTTP')),patch('core.orchestrator.WorkflowOrchestrator.start_worker') as worker_start,patch('core.scheduler.JobScheduler.start_background_scheduler') as scheduler_start:
        app=AppTest.from_file(str(path)).run(timeout=8)
        for _ in range(3):
            assert not app.exception,[e.message for e in app.exception]
            assert len([m for m in app.markdown if 'aria-label="Tiến độ SEO trực tiếp"' in str(m.value)])==1
            assert len([e for e in app.expander if e.label=='Chi tiết và lịch sử'])==1
            next(b for b in app.button if b.key=='refresh_workflow_monitor').click().run(timeout=8)
        worker_start.assert_not_called();scheduler_start.assert_not_called()


def test_spinner_tracks_live_worker_and_stops_after_completion(db):
    orch=worker(db);job=orch.submit_job('content_optimization_proposals')
    assert RuntimeStore(db).claim_job(job,'spinner-owner')
    soup=BeautifulSoup(build_workflow_board(workflow_snapshot(db)),'html.parser')
    assert soup.select('.wf-live .wf-spinner')
    assert soup.select('.wf-focus-icon .wf-spinner')
    assert soup.select('.wf-step.working .wf-spinner')
    RuntimeStore(db).finish_job(job,'spinner-owner','COMPLETED',{'status':'SUCCESS'})
    assert not BeautifulSoup(build_workflow_board(workflow_snapshot(db)),'html.parser').select('.wf-spinner')


@pytest.mark.parametrize('state',['paused','stale','blocked'])
def test_spinner_does_not_imply_work_while_paused_stale_or_blocked(db,state):
    orch=worker(db);job=orch.submit_job('content_optimization_proposals')
    assert RuntimeStore(db).claim_job(job,'spinner-owner')
    if state=='paused':RuntimeStore(db).set_state('PAUSED')
    if state=='stale':db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    if state=='blocked':RuntimeStore(db).finish_job(job,'spinner-owner','NOT_VERIFIED',{'reason':'GEMINI_FREE_TIER_UNAVAILABLE'})
    assert not BeautifulSoup(build_workflow_board(workflow_snapshot(db)),'html.parser').select('.wf-spinner')
