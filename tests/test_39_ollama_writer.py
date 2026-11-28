"""Local writer integration, mock transports only; cloud and WP writes forbidden."""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests
from streamlit.testing.v1 import AppTest

from connectors.ollama_llm import OllamaLLMConnector, OllamaError, local_endpoint
from core.config import settings, reload_writer_settings
from core.automation_runtime import RuntimeStore
from core.db import db_manager
from services.autonomous_planner import AutonomousPlanner, ai_call
from services.content_generator import ContentGeneratorService
from services.writer_provider import make_writer
from services.workflow_status import workflow_snapshot
from tests.test_31_autonomous_planning import db, llm
from tests.test_32_autonomous_cycle import seed_page
from tests.test_26_daily_optimization import qa


def response(body, status=200):
    r=MagicMock(status_code=status);r.json.return_value=body
    return r


def transport():
    http=MagicMock();http.digest='mock-model-digest';http.calls=[]
    http.get.side_effect=lambda url,**kw:response({'models':[{'name':'qwen3:4b-instruct','digest':http.digest}]})
    def post(url,**kw):
        if url.endswith('/api/show'):
            return response({'capabilities':['completion'],'model_info':{'qwen3.context_length':262144}})
        assert url=='http://127.0.0.1:11434/api/chat'
        assert kw['allow_redirects'] is False and kw['timeout'][1]<=900
        payload=kw['json'];http.calls.append(payload)
        prompt=payload['messages'][-1]['content']
        try:public=json.loads(prompt)
        except ValueError:public={}
        if 'candidates' in public:
            c=public['candidates'][0]
            text=json.dumps({'items':[{'stt':c['stt'],'url':c['url'],'action':c['action'],'day_offset':0,
                                      'reason':'Existing opportunity','instructions':'Use verified evidence only'}]})
        else:text='<article><h1>Local draft</h1><p>Local verified response.</p></article>'
        return response({'model':payload['model'],'done':True,'done_reason':'stop',
                         'message':{'role':'assistant','content':text},'prompt_eval_count':300,'eval_count':100})
    http.post.side_effect=post
    return http


@pytest.fixture(autouse=True)
def local_config(monkeypatch):
    monkeypatch.setattr(settings,'writer_provider','ollama')
    monkeypatch.setattr(settings,'ollama_model_name','qwen3:4b-instruct')
    monkeypatch.setattr(settings,'ollama_base_url','http://127.0.0.1:11434')
    monkeypatch.setattr(settings,'ollama_context_length',32768)
    monkeypatch.setattr(settings,'ollama_max_output_tokens',8192)


def test_local_planning_caches_by_digest_and_retains_task_identity(db):
    http=transport();ai=OllamaLLMConnector(db,http)
    planner=AutonomousPlanner(db,ai)
    with patch('requests.post',side_effect=AssertionError('Cloud forbidden')):
        assert planner.run('local')['status']=='SUCCESS'
        assert planner.run('cache')['from_cache']
        assert len(http.calls)==1
        http.digest='new-model-digest'
        assert planner.run('model-changed')['status']=='SUCCESS'
    assert len(http.calls)==2 and http.calls[0]['format']['type']=='object'
    assert db.fetch_one('SELECT COUNT(*) AS n FROM seo_tasks')['n']==1
    records=db.fetch_all('SELECT * FROM token_usage_log')
    assert len(records)==2 and all(r['cost_usd']==0 and r['total_tokens']==400 for r in records)


def test_gemini_denial_and_cache_do_not_block_local_or_trigger_cloud_fallback(db):
    from core.provider_diagnostics import record_gemini_diagnostic,gemini_fingerprint
    record_gemini_diagnostic(db,settings.gemini_model_name,'GEMINI_FREE_TIER_UNAVAILABLE',403,
                            credential_fingerprint=gemini_fingerprint(settings.gemini_model_name,settings.gemini_api_key))
    http=transport()
    with patch('connectors.ollama_llm.requests.Session',return_value=http),patch('services.autonomous_planner.GeminiLLMConnector',side_effect=AssertionError('No Gemini')):
        assert AutonomousPlanner(db).run('local')['status']=='SUCCESS'
    assert len(http.calls)==1


@pytest.mark.parametrize('url',['https://ollama.com','http://example.com:11434','http://127.0.0.1:11434/api',
    'http://127.0.0.1:11434?key=secret','http://user:pass@127.0.0.1:11434','http://127.0.0.1:99999'])
def test_only_explicit_loopback_endpoint_is_allowed(url):
    with pytest.raises(OllamaError):local_endpoint(url)


@pytest.mark.parametrize('fault',['timeout','connection','missing','remote','metadata','empty','length','json','budget','context','busy'])
def test_unavailable_or_incomplete_local_ai_never_creates_plan_or_approval(db,monkeypatch,fault):
    http=transport();ai=OllamaLLMConnector(db,http)
    if fault=='timeout':http.get.side_effect=requests.Timeout('private-body')
    if fault=='connection':http.get.side_effect=requests.ConnectionError('private-body')
    if fault=='missing':http.get.side_effect=None;http.get.return_value=response({'models':[]})
    if fault=='remote':http.get.side_effect=None;http.get.return_value=response({'models':[{'name':ai.model_name,'digest':'d','remote_host':'https://ollama.com'}]})
    if fault=='metadata':http.get.side_effect=None;http.get.return_value=response({'models':None})
    if fault in ('empty','length','json'):
        original=http.post.side_effect
        def broken(url,**kw):
            if url.endswith('/api/show'):return original(url,**kw)
            if fault=='json':
                r=response({});r.json.side_effect=ValueError('private-body');return r
            return response({'model':ai.model_name,'done':True,'done_reason':'length' if fault=='length' else 'stop',
                'message':{'role':'assistant','content':'partial text' if fault=='length' else ''},'prompt_eval_count':1,'eval_count':1})
        http.post.side_effect=broken
    if fault=='budget':monkeypatch.setattr(settings,'daily_token_budget',1)
    if fault=='context':ai.context=2048;ai.output_tokens=2000
    if fault=='busy':assert RuntimeStore(db).acquire('ollama-local-inference','other',300)
    result=AutonomousPlanner(db,ai).run('failure')
    assert result['status'] in ('NOT_VERIFIED','BLOCKED_BY_CONFIGURATION')
    assert not db.fetch_all('SELECT * FROM autonomous_plan_items')
    assert not db.fetch_all('SELECT * FROM article_drafts')
    assert not db.fetch_all('SELECT * FROM approval_queue')
    assert 'private-body' not in json.dumps(result)


def test_missing_local_model_keeps_gemini_key_and_never_uses_it(db,monkeypatch):
    monkeypatch.setattr(settings,'gemini_api_key','mock-preserved-key')
    http=transport();http.get.side_effect=None;http.get.return_value=response({'models':[]})
    with patch('requests.post',side_effect=AssertionError('Cloud forbidden')):
        assert OllamaLLMConnector(db,http).test_connection()[0] is False
    assert settings.gemini_api_key=='mock-preserved-key'
    assert not db.fetch_all('SELECT * FROM token_usage_log')


def test_local_repair_obeys_pause_and_token_budget_without_api_cost(db,monkeypatch):
    http=transport();ai=OllamaLLMConnector(db,http)
    RuntimeStore(db).set_state('PAUSED')
    assert ai_call(db,ai,'system',{},'job','REPAIR')['error']=='AUTOMATION_NOT_RUNNING'
    assert not http.calls
    RuntimeStore(db).set_state('RUNNING')
    assert ai_call(db,ai,'system',{},'job','REPAIR')['status']=='LOCAL_OLLAMA'
    assert db.fetch_one('SELECT SUM(cost_usd) AS c FROM token_usage_log')['c']==0


def test_local_probe_requires_inference_and_rotates_only_explicit_recovery(db):
    http=transport();ai=OllamaLLMConnector(db,http)
    first=ai.cache_identity()
    assert ai.test_connection()[0]
    second=ai.cache_identity()
    assert second!=first
    ai.generate_with_evidence('system','prompt')
    assert ai.cache_identity()==second
    assert not db.fetch_all('SELECT * FROM independent_reviews')
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_writer_reload_preserves_secrets_security_and_can_switch_back(tmp_path,monkeypatch):
    monkeypatch.setattr(settings,'gemini_api_key','preserved')
    env=tmp_path/'sample.env'
    env.write_text('WRITER_PROVIDER=ollama\nOLLAMA_MODEL_NAME=qwen3:4b-instruct\nWP_READ_ONLY_MODE=false\nALLOW_AUTOPUBLISH=true\n',encoding='utf-8-sig')
    reload_writer_settings(env)
    assert settings.writer_provider=='ollama' and settings.gemini_api_key=='preserved'
    assert settings.wp_read_only_mode and not settings.allow_autopublish
    env.write_text('WRITER_PROVIDER=gemini\nGEMINI_API_KEY=restored-mock\n')
    reload_writer_settings(env)
    assert settings.writer_provider=='gemini' and settings.gemini_api_key=='restored-mock'


def test_invalid_reload_is_atomic_and_offline_never_reads_actual_env(tmp_path,monkeypatch):
    env=tmp_path/'invalid.env';env.write_text('WRITER_PROVIDER=gemini\nOLLAMA_BASE_URL=http://remote.example\n')
    with pytest.raises(ValueError):reload_writer_settings(env)
    assert settings.writer_provider=='ollama'
    monkeypatch.setenv('HTD_OFFLINE_TESTING','1')
    with patch('dotenv.dotenv_values',side_effect=AssertionError('No private .env')):
        assert reload_writer_settings() is False


def test_old_gemini_failure_is_history_when_local_writer_selected(db):
    from tests.test_23_scheduler_restart import worker
    job=worker(db).submit_job('content_optimization_proposals')
    db.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',result_json=? WHERE job_id=?",(json.dumps({'reason':'GEMINI_FREE_TIER_UNAVAILABLE'}),job))
    view=workflow_snapshot(db)
    assert view['gemini_recovery']=='LOCAL_SELECTED' and not view['provider_issue']
    OllamaLLMConnector(db,transport()).record('OLLAMA_NOT_RUNNING')
    assert workflow_snapshot(db)['provider_issue']['code']=='OLLAMA_NOT_RUNNING'
    db.execute("UPDATE workflow_jobs SET result_json=? WHERE job_id=?",(json.dumps({'reason':'AI_OUTPUT_NOT_VERIFIED'}),job))
    assert 'Ollama chưa trả kết quả' in workflow_snapshot(db)['rows'][-1]['Đang làm / Kết quả']


def test_connections_never_calls_local_ai_until_explicit_click(monkeypatch):
    db_manager.init_db();RuntimeStore(db_manager).set_state('STOPPED',False)
    with patch.object(OllamaLLMConnector,'test_connection',return_value=(True,'LOCAL mock verified')) as probe,patch('requests.sessions.Session.request',side_effect=AssertionError('No HTTP on render')):
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/02_Connections.py')).run(timeout=8)
        assert not app.exception
        probe.assert_not_called()
        next(b for b in app.button if 'Kiểm tra tạo nội dung Ollama local' in b.label).click().run(timeout=8)
        assert not app.exception
        probe.assert_called_once()


@pytest.mark.parametrize('complete',[True,False])
def test_real_content_generator_accepts_local_html_but_never_fakes_fallback(db,complete):
    from services.import_excel import ExcelImportService
    from services.import_sitemap_md import SitemapMarkdownImporter
    from services.content_matcher import ContentMatcherService
    # Import into this test's private DB, never the production database.
    importer=ExcelImportService(db)
    importer.import_content_master_workbook(settings.sample_data_dir/'HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx')
    importer.import_product_master_workbook(settings.sample_data_dir/'MASTER_PRODUCT.xlsx')
    SitemapMarkdownImporter(db).import_markdown_snapshot(settings.sample_data_dir/'sitemap_snapshot.md')
    ContentMatcherService(db).match_all_master_keywords()
    http=transport();ai=OllamaLLMConnector(db,http)
    ai.context=65536
    if not complete:http.get.side_effect=requests.ConnectionError('private-body')
    before=db.fetch_one('SELECT COUNT(*) AS n FROM article_drafts')['n']
    result=ContentGeneratorService(db,llm=ai).generate_html_draft(stt=9)
    if complete:
        assert result['llm_mode']=='LOCAL_OLLAMA' and 'Local verified response' in result['html_content']
        assert db.fetch_one('SELECT COUNT(*) AS n FROM article_drafts')['n']==before+1
    else:
        assert result['status']=='NOT_VERIFIED'
        assert db.fetch_one('SELECT COUNT(*) AS n FROM article_drafts')['n']==before
    assert not db.fetch_all('SELECT * FROM approval_queue')


@pytest.mark.parametrize('ga4_failure',[False,True])
def test_start_all_local_planner_groq_review_stops_at_approval(tmp_path,monkeypatch,ga4_failure):
    from tests.test_24_final_mock_workflow import test_start_all_to_human_gate_without_wordpress_write
    # Existing end-to-end harness keeps SQLite, dependencies, 15-layer QA and gate real.
    # Replace only the writer's local HTTP transport; Google/SERP/Groq are HTTP mocks.
    with patch('connectors.ollama_llm.requests.Session',side_effect=lambda:transport()):
        test_start_all_to_human_gate_without_wordpress_write(tmp_path,monkeypatch,ga4_failure,'groq',True)
