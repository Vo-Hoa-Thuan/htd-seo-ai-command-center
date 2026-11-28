"""Agent consent boundary, actual tool dispatch and persistence; no real API."""
import json
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.config import settings
from core.db import DatabaseManager
from core.automation_runtime import RuntimeStore
from core.orchestrator import WorkflowOrchestrator
from services import seo_agent as agent


@pytest.fixture
def db(tmp_path, monkeypatch):
    db = DatabaseManager(tmp_path / 'agent.db'); db.init_db()
    RuntimeStore(db).set_state('RUNNING', False)
    monkeypatch.setattr(settings, 'writer_provider', 'ollama')
    monkeypatch.setattr(settings, 'groq_free_review_mode', True)
    monkeypatch.setattr(settings, 'qa_reviewer_provider', 'groq')
    monkeypatch.setattr(settings, 'groq_api_key', 'mock-only')
    db.execute("INSERT INTO sitemap_urls (url,normalized_url,canonical_path) VALUES ('https://htd.net.vn/test/','https://htd.net.vn/test/','/test/')")
    return db


def step(tool='inspect', args=None, depends=None):
    return {'title': 'Analyze saved data', 'tool': tool, 'args': args or {}, 'reason': 'Use verified evidence', 'depends_on': depends or []}


def plan(steps=None):
    return {'analysis': 'Evidence must be checked before drawing conclusions.', 'options': [
        {'label': 'Check saved data', 'benefit': 'No network required', 'limitations': 'May be outdated'}],
        'questions': [], 'steps': steps or [step()]}


def engine(db):
    value = object.__new__(WorkflowOrchestrator)
    value._initialized = True; value.db = db; value.worker_id = 'mock-agent-worker'
    value._execution = threading.local(); value._pause_event = threading.Event(); value._pause_event.set()
    value._stop_event = threading.Event()
    return value


def analyzed(db, value=None):
    rid = agent.request_analysis(db, 'Analyze the SEO problem')
    # Legacy execution tests start with an explicitly selected method. Separate
    # proposal/selection tests exercise the production request_execution_plan API.
    context = json.loads(agent.detail(db, rid)['context_json'])
    context.update(phase='EXECUTION_PLAN', selected_option=(value or plan())['options'][0])
    db.execute('UPDATE agent_requests SET context_json=? WHERE request_id=?', (json.dumps(context), rid))
    jid = db.fetch_one('SELECT analysis_job_id FROM agent_requests WHERE request_id=?', (rid,))['analysis_job_id']
    assert RuntimeStore(db).claim_job(jid, 'analysis-owner')
    llm = MagicMock()
    llm.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(value or plan())}
    result = agent.analyze(db, rid, jid, llm)
    assert result['status'] == 'SUCCESS', result
    RuntimeStore(db).finish_job(jid, 'analysis-owner', 'COMPLETED', result)
    return rid, result['plan_hash']


def run_step(db, rid, number=1, eng=None):
    eng = eng or engine(db)
    row = db.fetch_one('SELECT j.* FROM agent_steps a JOIN workflow_jobs j ON j.job_id=a.job_id WHERE a.request_id=? AND a.step_number=?', (rid, number))
    eng._execute_job(row)
    return db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (row['job_id'],))


def test_analysis_is_only_plan_never_executes_tools_or_wordpress(db):
    with patch('services.page_auditor.PageAuditorService.crawl_live_url', side_effect=AssertionError('No execution')), patch('requests.sessions.Session.request', side_effect=AssertionError('No API')):
        rid, key = analyzed(db, plan([step('audit_pages', {'ids': [1]})]))
    assert agent.detail(db, rid)['status'] == 'PLAN_READY'
    assert not db.fetch_all('SELECT * FROM agent_steps')
    assert not db.fetch_all('SELECT * FROM approval_queue')
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_compact_local_output_restores_server_owned_descriptions(db):
    rid = agent.request_analysis(db, 'Check the configured website page')
    jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'compact-owner')
    compact = plan()
    compact['steps'] = [{'tool': 'audit_pages', 'args': {'ids': [1]}, 'depends_on': []}]
    ai = MagicMock()
    ai.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(compact)}
    result = agent.analyze(db, rid, jid, ai)
    assert result['status'] == 'SUCCESS'
    ai.generate_with_evidence.assert_called_once()
    call = ai.generate_with_evidence.call_args.kwargs
    assert call['max_output_tokens'] == 4096
    properties = call['response_schema']['properties']
    assert properties['analysis']['maxLength'] == 800
    for branch in properties['steps']['items']['oneOf']:
        assert set(branch['required']) == {'tool', 'args', 'depends_on'}
        assert 'title' not in branch['properties'] and 'reason' not in branch['properties']
    saved = agent.detail(db, rid)['plan']['steps'][0]
    assert saved['title'] == agent.TOOLS['audit_pages'][0] + ': https://htd.net.vn/test/'
    assert saved['reason'] == agent.TOOLS['audit_pages'][1]
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_consent_hash_and_double_click_enqueue_exactly_once(db):
    rid, key = analyzed(db)
    with pytest.raises(ValueError, match='AGENT_PLAN_CHANGED'): agent.approve(db, rid, 'different')
    first = agent.approve(db, rid, key)
    assert agent.approve(db, rid, key) == first
    assert len(first) == 1
    assert db.fetch_one("SELECT COUNT(*) AS n FROM audit_logs WHERE action_type='APPROVE_AGENT_PLAN'")['n'] == 1
    assert run_step(db, rid)['status'] == 'COMPLETED'
    assert agent.detail(db, rid)['status'] == 'COMPLETED'


def test_user_tool_scope_is_enforced_in_schema_validation_and_execution(db):
    rid = agent.request_analysis(db, 'Only inspect saved data', allowed_tools=['inspect'])
    row = agent.detail(db, rid); context = json.loads(row['context_json'])
    assert set(context['tools']) == {'inspect', 'unsupported'}
    with pytest.raises(ValueError, match='UNSUPPORTED_AGENT_TOOL'):
        agent.validate(plan([step('audit_pages', {'ids': [1]})]), context)
    jid = row['analysis_job_id']; RuntimeStore(db).claim_job(jid, 'a')
    llm = MagicMock(); llm.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
    assert agent.analyze(db, rid, jid, llm)['status'] == 'SUCCESS'
    branches = llm.generate_with_evidence.call_args.kwargs['response_schema']['properties']['steps']['items']['oneOf']
    assert {b['properties']['tool']['enum'][0] for b in branches} == {'inspect', 'unsupported'}
    assert all(b['properties']['args']['properties'] == {} and not b['properties']['args']['additionalProperties'] for b in branches)


def test_model_output_schema_limits_target_ids_to_supplied_catalog(db):
    rid = agent.request_analysis(db, 'Analyze the real supplied pages')
    jid = agent.detail(db, rid)['analysis_job_id']; RuntimeStore(db).claim_job(jid, 'a')
    llm = MagicMock(); llm.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
    assert agent.analyze(db, rid, jid, llm)['status'] == 'SUCCESS'
    branches = llm.generate_with_evidence.call_args.kwargs['response_schema']['properties']['steps']['items']['oneOf']
    by_tool = {b['properties']['tool']['enum'][0]: b for b in branches}
    assert by_tool['audit_pages']['properties']['args']['properties']['ids']['items']['enum'] == [1]
    assert 'generate_content' not in by_tool  # No topic ID exists in this fixture.


@pytest.mark.parametrize('mutation', [
    lambda p: p['steps'][0].update(tool='publish_wordpress'),
    lambda p: p['steps'][0].update(args={'command': 'run shell'}),
    lambda p: p['steps'][0].update(depends_on=[1]),
    lambda p: p['steps'][0].update(tool='audit_pages', args={'ids': [999]}),
    lambda p: p['steps'][0].update(tool='sync_google', args={'days': True}),
    lambda p: p['steps'][0].update(tool='sync_google', args={'days': 365}),
    lambda p: p['steps'][0].update(tool='audit_pages', args={'ids': [1, 1]}),
])
def test_invalid_or_unapproved_tools_and_args_are_rejected(db, mutation):
    p = plan(); mutation(p)
    with pytest.raises(ValueError): agent.validate(p, agent.snapshot(db))


def test_edited_persisted_plan_cannot_execute(db):
    rid, key = analyzed(db); agent.approve(db, rid, key)
    p = plan([step('sync_google', {'days': 28})])
    db.execute('UPDATE agent_requests SET plan_json=? WHERE request_id=?', (json.dumps(p), rid))
    result = run_step(db, rid)
    assert result['status'] == 'BLOCKED'
    assert json.loads(result['result_json'])['reason'] == 'AGENT_PLAN_CHANGED'


def test_missing_consent_and_foreign_job_are_denied(db):
    rid, key = analyzed(db); eng = engine(db)
    assert agent.execute(db, {'request_id': rid, 'plan_hash': key, 'step_number': 1}, 'fake', eng)['reason'] == 'AGENT_PLAN_NOT_APPROVED'
    agent.approve(db, rid, key)
    assert agent.execute(db, {'request_id': rid, 'plan_hash': key, 'step_number': 1}, 'foreign', eng)['reason'] == 'AGENT_JOB_NOT_OWNED'


def test_clarification_and_unsupported_only_plan_do_not_run(db):
    p = plan(); p['questions'] = ['Which URL?']
    rid, key = analyzed(db, p)
    with pytest.raises(ValueError, match='CLARIFICATION'): agent.approve(db, rid, key)
    agent.cancel(db, rid)
    rid, key = analyzed(db, plan([step('unsupported')]))
    with pytest.raises(ValueError, match='NO_EXECUTABLE'): agent.approve(db, rid, key)


def test_new_followup_does_not_inherit_execution_consent(db):
    rid, key = analyzed(db)
    new = agent.request_analysis(db, 'I mean a different URL', previous_id=rid)
    row = agent.detail(db, new)
    assert row['status'] == 'QUEUED' and not row['approved_at']
    assert json.loads(row['context_json'])['previous_exchange']['request'] == 'Analyze the SEO problem'
    assert not db.fetch_all('SELECT * FROM agent_steps')


@pytest.mark.parametrize('result', [{'status': 'NOT_VERIFIED', 'error_code': 'OLLAMA_TIMEOUT'}, {'status': 'LOCAL_OLLAMA', 'text': '{invalid'}, {'status': 'DEMO', 'text': json.dumps(plan())}])
def test_no_fake_plan_on_timeout_invalid_json_or_fallback(db, result):
    rid = agent.request_analysis(db, 'Analyze this problem')
    jid = agent.detail(db, rid)['analysis_job_id']; RuntimeStore(db).claim_job(jid, 'a')
    llm = MagicMock(); llm.generate_with_evidence.return_value = result
    assert agent.analyze(db, rid, jid, llm)['status'] == 'NOT_VERIFIED'
    assert agent.detail(db, rid)['status'] == 'NOT_VERIFIED'
    assert not agent.detail(db, rid)['plan_hash']
    assert not db.fetch_all('SELECT * FROM agent_steps')


def test_cancel_during_analysis_discards_late_plan(db):
    rid = agent.request_analysis(db, 'Analyze data'); jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'a')
    llm = MagicMock()
    def reply(**kw):
        agent.cancel(db, rid)
        return {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
    llm.generate_with_evidence.side_effect = reply
    assert agent.analyze(db, rid, jid, llm)['status'] == 'BLOCKED'
    assert not agent.detail(db, rid)['plan_hash']


def test_expired_and_replaced_lease_cannot_commit_plan(db):
    rid = agent.request_analysis(db, 'Analyze data'); jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'a'); llm = MagicMock()
    def reply(**kw):
        db.execute("UPDATE automation_leases SET owner='other-owner' WHERE resource=?", ('job:' + jid,))
        return {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
    llm.generate_with_evidence.side_effect = reply
    assert agent.analyze(db, rid, jid, llm)['reason'] == 'AGENT_LEASE_LOST'
    assert not agent.detail(db, rid)['plan_hash']


def test_http_audit_uses_only_approved_urls_and_real_result(db):
    rid, key = analyzed(db, plan([step('audit_pages', {'ids': [1]})])); agent.approve(db, rid, key)
    with patch('services.page_auditor.PageAuditorService.crawl_live_url', return_value={'http_status': 200}) as http:
        result = run_step(db, rid)
        http.assert_called_once_with('https://htd.net.vn/test/')
    assert result['status'] == 'COMPLETED'
    assert json.loads(result['result_json'])['results'][0]['verified']


def test_audit_error_is_not_success_and_changed_url_never_requested(db):
    rid, key = analyzed(db, plan([step('audit_pages', {'ids': [1]})])); agent.approve(db, rid, key)
    with patch('services.page_auditor.PageAuditorService.crawl_live_url', return_value={'http_status': 0, 'error': 'timeout'}):
        assert run_step(db, rid)['status'] == 'NOT_VERIFIED'
    agent.cancel(db, rid)
    rid, key = analyzed(db, plan([step('audit_pages', {'ids': [1]})])); agent.approve(db, rid, key)
    db.execute("UPDATE sitemap_urls SET url='http://127.0.0.1/private' WHERE id=1")
    with patch('services.page_auditor.PageAuditorService.crawl_live_url') as http:
        assert run_step(db, rid)['status'] == 'BLOCKED'
        http.assert_not_called()


def test_partial_google_sync_keeps_independent_and_gsc_dependent_branches(db):
    p = plan([step('sync_google', {'days': 7}), step('inspect'), step('score_opportunities', depends=[1])])
    rid, key = analyzed(db, p); ids = agent.approve(db, rid, key); eng = engine(db)
    with patch.object(eng, '_handle_gsc_sync', return_value={'status': 'PARTIAL', 'source_statuses': {'gsc': 'SUCCESS', 'ga4': 'FAILED'}}):
        assert run_step(db, rid, 1, eng)['status'] == 'PARTIAL'
    assert eng._fetch_next_executable_job()['job_id'] == ids[1]
    assert run_step(db, rid, 2, eng)['status'] == 'COMPLETED'
    assert eng._fetch_next_executable_job()['job_id'] == ids[2]
    with patch.object(eng, '_handle_opportunity_scoring', return_value={'status': 'SUCCESS'}):
        assert run_step(db, rid, 3, eng)['status'] == 'COMPLETED'
    assert agent.detail(db, rid)['status'] == 'PARTIAL'


def test_failed_required_source_blocks_only_dependent_branch(db):
    rid, key = analyzed(db, plan([step('sync_google', {'days': 7}), step('inspect'), step('score_opportunities', depends=[1])]))
    ids = agent.approve(db, rid, key); eng = engine(db)
    with patch.object(eng, '_handle_gsc_sync', return_value={'status': 'PARTIAL', 'source_statuses': {'gsc': 'FAILED', 'ga4': 'SUCCESS'}}):
        run_step(db, rid, 1, eng)
    run_step(db, rid, 2, eng)
    assert eng._fetch_next_executable_job() is None
    assert db.fetch_one('SELECT status FROM workflow_jobs WHERE job_id=?', (ids[2],))['status'] == 'BLOCKED'


def test_restart_does_not_repeat_finished_steps_and_crash_is_not_auto_retried(db):
    rid, key = analyzed(db, plan([step(), step(depends=[1])]))
    ids = agent.approve(db, rid, key); run_step(db, rid)
    reopened = DatabaseManager(db.db_path); reopened.init_db(); reopened.init_db()
    assert agent.approve(reopened, rid, key) == ids
    assert agent.detail(reopened, rid)['steps'][0]['status'] == 'COMPLETED'
    RuntimeStore(reopened).claim_job(ids[1], 'crashed')
    reopened.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC' WHERE resource=?", ('job:' + ids[1],))
    assert RuntimeStore(reopened).recover() == 1
    assert agent.detail(reopened, rid)['steps'][1]['status'] == 'FAILED'
    assert reopened.fetch_one('PRAGMA integrity_check')['integrity_check'] == 'ok'


def test_pause_stop_cancel_do_not_dispatch_future_tools(db):
    rid, key = analyzed(db); ids = agent.approve(db, rid, key)
    agent.cancel(db, rid)
    assert agent.detail(db, rid)['status'] == 'CANCELLED'
    assert db.fetch_one('SELECT status FROM workflow_jobs WHERE job_id=?', (ids[0],))['status'] == 'CANCELLED'
    assert engine(db)._fetch_next_executable_job() is None


def test_crashed_analysis_allows_a_new_request_without_repeating_call(db):
    rid = agent.request_analysis(db, 'Analyze data'); jid = agent.detail(db, rid)['analysis_job_id']
    RuntimeStore(db).claim_job(jid, 'crashed')
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC' WHERE resource=?", ('job:' + jid,))
    RuntimeStore(db).recover()
    assert agent.detail(db, rid)['status'] == 'FAILED'
    new = agent.request_analysis(db, 'Retry analysis explicitly')
    assert new != rid and agent.detail(db, new)['status'] == 'QUEUED'


def test_missing_competitor_configuration_is_blocked_without_fake_evidence(db):
    rid, key = analyzed(db, plan([step('competitor_audit')]))
    with patch('requests.sessions.Session.request', side_effect=AssertionError('No API')):
        with pytest.raises(ValueError, match='PRECONDITIONS_CHANGED'):
            agent.approve(db, rid, key)
    assert not db.fetch_all('SELECT * FROM agent_steps')
    assert not db.fetch_all('SELECT * FROM competitor_audit_runs')


def test_no_cloud_fallback_or_setting_changes(db, monkeypatch):
    monkeypatch.setattr(settings, 'writer_provider', 'gemini')
    with pytest.raises(ValueError, match='REQUIRES_LOCAL'): agent.request_analysis(db, 'Analyze')
    assert settings.wp_read_only_mode and not settings.allow_autopublish


def test_content_tool_passes_only_explicit_topic_ids_and_keeps_gate(db, monkeypatch):
    db.execute("INSERT INTO content_master (stt,primary_keyword,normalized_keyword,wp_category,seo_cluster,search_intent,priority,source_file,source_sheet,source_row) VALUES (7,'VF3','vf3','Test','Test','Commercial','P0','mock','sheet',1)")
    db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES ('TEST','Test','Test','mock','sheet')")
    db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range) VALUES ('TEST','Test','x','y','mock','sheet','A1')")
    from tests.test_26_daily_optimization import fresh
    from tests.test_31_autonomous_planning import llm
    from tests.test_32_autonomous_cycle import seed_page
    from services.autonomous_planner import AutonomousPlanner
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,evidence_reason) VALUES (1,7,'VF3','UPDATE','https://htd.net.vn/test/','mock')")
    db.execute("INSERT INTO opportunities (master_id,stt,target_keyword,target_url,recommended_action,priority_tier,opportunity_score) VALUES (1,7,'VF3','https://htd.net.vn/test/','UPDATE','P1',80)")
    fresh(db); seed_page(db)
    assert AutonomousPlanner(db, llm()).run('mock-plan')['status'] == 'SUCCESS'
    rid, key = analyzed(db, plan([step('generate_content', {'ids': [7]})])); agent.approve(db, rid, key)
    with patch('services.autonomous_seo.run_cycle', return_value={'status': 'NOT_VERIFIED', 'reason': 'QA14_PARTS_PENDING'}) as cycle:
        assert run_step(db, rid)['status'] == 'NOT_VERIFIED'
        assert cycle.call_args.kwargs['selected_stts'] == [7]
        assert cycle.call_args.kwargs['max_proposals'] == 1
    assert not db.fetch_all('SELECT * FROM approval_queue')
    assert not db.fetch_all('SELECT * FROM human_wp_deliveries')


def test_selected_content_never_replans_or_substitutes_other_topics(db):
    from services.autonomous_seo import run_cycle
    planner = MagicMock(); planner.due_items.return_value = [{'stt': 999}]
    result = run_cycle(db, 'selected', selected_stts=[7], planner=planner)
    assert result['reason'] == 'SELECTED_TOPICS_NOT_DUE_OR_NOT_PLANNED'
    planner.run.assert_not_called()


def test_ui_analysis_then_execute_and_rerun_do_not_autorun(db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from core.db import db_manager
    db_manager.init_db(); RuntimeStore(db_manager).set_state('RUNNING', False)
    path = Path(__file__).resolve().parents[1] / 'pages/01_SEO_Agent.py'
    def complete(rid):
        row = agent.detail(db_manager, rid); jid = row['analysis_job_id']
        assert RuntimeStore(db_manager).claim_job(jid, 'ui-analysis')
        ai = MagicMock(); ai.generate_with_evidence.return_value = {'status': 'LOCAL_OLLAMA', 'text': json.dumps(plan())}
        result = agent.analyze(db_manager, rid, jid, ai)
        assert result['status'] == 'SUCCESS', result
        RuntimeStore(db_manager).finish_job(jid, 'ui-analysis', 'COMPLETED', result)
    with patch('core.orchestrator.WorkflowOrchestrator.start_worker'), patch('core.scheduler.JobScheduler.start_background_scheduler'), patch('requests.sessions.Session.request', side_effect=AssertionError('No real HTTP')):
        app = AppTest.from_file(str(path)).run(timeout=8)
        assert not app.exception
        next(t for t in app.text_area if t.label == 'Bạn muốn AI giải quyết việc gì?').set_value('Analyze my SEO issues')
        next(b for b in app.button if b.label == 'Phân tích & đề xuất').click().run(timeout=8)
        rid = db_manager.fetch_one('SELECT request_id FROM agent_requests ORDER BY rowid DESC LIMIT 1')['request_id']
        complete(rid); app.run(timeout=8)
        assert not app.exception and not db_manager.fetch_all('SELECT * FROM agent_steps')
        assert not any(b.label == 'Duyệt Plan & bắt đầu chạy' for b in app.button)
        next(b for b in app.button if b.label == 'Chọn phương án → Lập Plan').click().run(timeout=8)
        child = db_manager.fetch_one('SELECT request_id FROM agent_requests ORDER BY rowid DESC LIMIT 1')['request_id']
        assert child != rid and not db_manager.fetch_all('SELECT * FROM agent_steps')
        complete(child); app.run(timeout=8)
        assert not app.exception
        next(b for b in app.button if b.label == 'Duyệt Plan & bắt đầu chạy').click().run(timeout=8)
        assert not app.exception
        assert len(db_manager.fetch_all('SELECT * FROM agent_steps')) == 1
        app.run(timeout=8)
        assert not app.exception and len(db_manager.fetch_all('SELECT * FROM agent_steps')) == 1
        assert not db_manager.fetch_all('SELECT * FROM human_wp_deliveries')
