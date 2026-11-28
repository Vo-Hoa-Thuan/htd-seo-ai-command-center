"""Mock-only proof that Gemini configuration can recover without stale errors."""
import json
from pathlib import Path
from unittest.mock import MagicMock,patch
import pytest
import requests
from streamlit.testing.v1 import AppTest
from core.config import settings,reload_gemini_settings
from core.db import db_manager
from core.automation_runtime import RuntimeStore
from core.provider_diagnostics import gemini_fingerprint,record_gemini_diagnostic,mark_gemini_verified
from connectors.gemini_llm import GeminiLLMConnector
from services.autonomous_planner import AutonomousPlanner,ai_call
from services.workflow_status import workflow_snapshot
from tests.test_31_autonomous_planning import db,llm
from tests.test_26_daily_optimization import fresh
from tests.test_23_scheduler_restart import worker


def response(status=200,text='OK'):
    result=MagicMock(status_code=status)
    result.json.return_value={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':text}]}}],'usageMetadata':{'totalTokenCount':5}}
    if status==403:result.json.return_value={'error':{'message':'The Gemini API free tier is not available for this project. mock-private-response'}}
    return result


def plan_response(payload):
    data=json.loads(payload['contents'][0]['parts'][0]['text'])
    c=data['candidates'][0]
    return response(text=json.dumps({'items':[{'stt':c['stt'],'url':c['url'],'action':c['action'],'day_offset':0,'reason':'Improve verified article','instructions':'Use verified facts'}]}))


def test_known_permanent_denial_does_not_repeat_calls_after_cooldown_or_data_change(db):
    http=MagicMock();http.post.return_value=response(403)
    ai=GeminiLLMConnector(db,api_key='mock-private-key',http_session=http);planner=AutonomousPlanner(db,ai)
    assert planner.run('first')['status']=='NOT_VERIFIED'
    db.execute("UPDATE autonomous_plan_runs SET retry_after='2000-01-01 00:00:00 UTC'")
    fresh(db,clicks=20)
    assert planner.run('again')['status']=='BLOCKED_BY_CONFIGURATION'
    http.post.assert_called_once()
    assert db.fetch_one('SELECT COUNT(*) AS n FROM token_usage_log')['n']==1
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_changed_key_does_not_inherit_old_failure_cache(db):
    ai=llm();ai.generate_with_evidence.side_effect=None
    ai.generate_with_evidence.return_value={'status':'FALLBACK_DETERMINISTIC','text':'','error_code':'GEMINI_FREE_TIER_UNAVAILABLE'}
    planner=AutonomousPlanner(db,ai)
    assert planner.run('first')['status']=='NOT_VERIFIED'
    record_gemini_diagnostic(db,ai.model_name,'GEMINI_FREE_TIER_UNAVAILABLE',403,credential_fingerprint=gemini_fingerprint(ai.model_name,ai.api_key))
    ai.api_key='new-mock-project-key';ai.generate_with_evidence.side_effect=llm().generate_with_evidence.side_effect
    assert planner.run('new-project')['status']=='SUCCESS'
    assert db.fetch_one('SELECT COUNT(*) AS n FROM autonomous_plan_runs')['n']==2
    assert db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']==1


def test_cached_verified_plan_does_not_bypass_a_current_credential_denial(db):
    ai=llm();planner=AutonomousPlanner(db,ai)
    assert planner.run('valid')['status']=='SUCCESS'
    record_gemini_diagnostic(db,ai.model_name,'GEMINI_FREE_TIER_UNAVAILABLE',403,credential_fingerprint=gemini_fingerprint(ai.model_name,ai.api_key))
    assert planner.run('now-blocked')['status']=='BLOCKED_BY_CONFIGURATION'
    assert ai.generate_with_evidence.call_count==1
    assert db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']==1


def test_real_generation_verification_clears_block_and_error_cooldown_for_same_key(db):
    http=MagicMock();calls=[]
    def post(url,**kwargs):
        calls.append(kwargs['json'])
        if len(calls)==1:return response(403)
        if len(calls)==2:return response()
        return plan_response(kwargs['json'])
    http.post.side_effect=post
    ai=GeminiLLMConnector(db,api_key='mock-key',http_session=http);planner=AutonomousPlanner(db,ai)
    assert planner.run('blocked')['status']=='NOT_VERIFIED'
    assert ai.test_connection()[0] is True
    assert planner.run('recovered')['status']=='SUCCESS'
    assert planner.run('cached')['from_cache']
    assert len(calls)==3
    assert calls[1]['generationConfig']['maxOutputTokens']==64
    assert calls[1]['generationConfig']['thinkingConfig']['thinkingBudget']==0
    assert not db.fetch_all('SELECT * FROM independent_reviews')
    assert not db.fetch_all('SELECT * FROM article_drafts')
    assert db.fetch_one("SELECT COUNT(*) AS n FROM token_usage_log WHERE module='GEMINI_GENERATION_PROBE_VERIFIED'")['n']==1


def test_metadata_access_does_not_mean_generation_access(db):
    http=MagicMock();http.get.return_value.status_code=200;http.post.return_value=response(403)
    ok,message=GeminiLLMConnector(db,api_key='mock',http_session=http).test_connection()
    assert not ok and 'GEMINI_FREE_TIER_UNAVAILABLE' in message
    http.get.assert_not_called();http.post.assert_called_once()
    assert 'mock-private-response' not in message


@pytest.mark.parametrize('fault',['key','budget','timeout','json','empty'])
def test_probe_never_reports_ready_without_generation_evidence(db,monkeypatch,fault):
    http=MagicMock();http.post.return_value=response()
    ai=GeminiLLMConnector(db,api_key='' if fault=='key' else 'mock',http_session=http)
    if fault=='budget':monkeypatch.setattr(settings,'daily_token_budget',1)
    if fault=='timeout':http.post.side_effect=requests.Timeout('mock-private-response')
    if fault=='json':http.post.return_value.json.side_effect=ValueError('mock-private-response')
    if fault=='empty':http.post.return_value=response(text='')
    ok,message=ai.test_connection()
    assert not ok and 'mock-private-response' not in message
    if fault in ('key','budget'):http.post.assert_not_called()
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_explicit_verification_lease_prevents_double_start(db):
    http=MagicMock();ai=GeminiLLMConnector(db,api_key='mock',http_session=http)
    resource='gemini-verification:'+gemini_fingerprint(ai.model_name,ai.api_key)
    assert RuntimeStore(db).acquire(resource,'other-owner',60)
    assert ai.test_connection()[0] is False
    http.post.assert_not_called()


def test_reload_only_applies_gemini_key_and_model_without_changing_wordpress_policy(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,'gemini_api_key','old-key');monkeypatch.setattr(settings,'gemini_model_name','old-model')
    monkeypatch.setattr(settings,'wp_read_only_mode',True);monkeypatch.setattr(settings,'allow_autopublish',False)
    env=tmp_path/'sample.env';env.write_text('GEMINI_API_KEY=new-mock-key\nGEMINI_MODEL_NAME=models/new-mock-model\nWP_READ_ONLY_MODE=false\nALLOW_AUTOPUBLISH=true\n',encoding='utf-8-sig')
    assert reload_gemini_settings(env)
    assert settings.gemini_api_key=='new-mock-key' and settings.gemini_model_name=='new-mock-model'
    assert settings.wp_read_only_mode and not settings.allow_autopublish


def test_invalid_model_does_not_partially_apply_new_key(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,'gemini_api_key','old-key');monkeypatch.setattr(settings,'gemini_model_name','old-model')
    env=tmp_path/'bad.env';env.write_text('GEMINI_API_KEY=new-key\nGEMINI_MODEL_NAME=https://not-a-model.example/\n')
    with pytest.raises(ValueError,match='model ID'):reload_gemini_settings(env)
    assert settings.gemini_api_key=='old-key' and settings.gemini_model_name=='old-model'


def test_offline_checks_never_reload_real_env(monkeypatch):
    monkeypatch.setenv('HTD_OFFLINE_TESTING','1')
    with patch('dotenv.dotenv_values',side_effect=AssertionError('real .env must not load')):
        assert reload_gemini_settings() is False


def test_ui_does_not_show_old_key_error_after_configuration_changes_or_verification(db,monkeypatch):
    monkeypatch.setattr(settings,'gemini_api_key','old-mock-key')
    model=settings.gemini_model_name
    job=worker(db).submit_job('content_optimization_proposals')
    db.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',result_json=? WHERE job_id=?",(json.dumps({'reason':'GEMINI_FREE_TIER_UNAVAILABLE'}),job))
    record_gemini_diagnostic(db,model,'GEMINI_FREE_TIER_UNAVAILABLE',403,credential_fingerprint=gemini_fingerprint(model,'old-mock-key'))
    assert workflow_snapshot(db)['provider_issue']
    monkeypatch.setattr(settings,'gemini_api_key','new-mock-key')
    view=workflow_snapshot(db)
    assert not view['provider_issue'] and view['gemini_recovery']=='CONFIG_CHANGED'
    mark_gemini_verified(db,model,'new-mock-key')
    assert workflow_snapshot(db)['gemini_recovery']=='VERIFIED'
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_connections_generation_probe_is_only_called_after_user_click(monkeypatch):
    db_manager.init_db();RuntimeStore(db_manager).set_state('STOPPED',False)
    monkeypatch.setattr(settings,'gemini_api_key','mock-private-ui-key')
    path=Path(__file__).resolve().parents[1]/'pages/02_Connections.py'
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No real HTTP')),patch.object(GeminiLLMConnector,'test_connection',return_value=(True,'LIVE_GENERATION: mock verified')) as probe:
        app=AppTest.from_file(str(path)).run(timeout=8)
        assert not app.exception
        probe.assert_not_called()
        next(b for b in app.button if 'Xác minh quyền tạo nội dung Gemini' in b.label).click().run(timeout=8)
        assert not app.exception
        probe.assert_called_once()
        assert 'mock-private-ui-key' not in str(app)
