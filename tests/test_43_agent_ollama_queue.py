"""Contention is admission waiting, not failed inference; mock HTTP only."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from connectors.ollama_llm import OllamaLLMConnector
from core.automation_runtime import RuntimeStore
from core.config import settings
from core.db import DatabaseManager
from services import agent_wait
from services import seo_agent as agent
from tests.test_39_ollama_writer import transport, response
from tests.test_42_seo_agent import db, engine, plan


@pytest.fixture(autouse=True)
def local_settings(monkeypatch):
    monkeypatch.setattr(settings, 'ollama_model_name', 'qwen3:4b-instruct')
    monkeypatch.setattr(settings, 'ollama_base_url', 'http://127.0.0.1:11434')
    monkeypatch.setattr(settings, 'ollama_context_length', 32768)
    monkeypatch.setattr(settings, 'ollama_max_output_tokens', 8192)


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        def stamp(self, seconds=0):
            return (self.now + timedelta(seconds=seconds)).strftime('%Y-%m-%d %H:%M:%S UTC')
        def advance(self, seconds): self.now += timedelta(seconds=seconds)
    value = Clock()
    monkeypatch.setattr(agent_wait, 'utc_now_iso', lambda: value.stamp())
    monkeypatch.setattr(agent_wait, 'deadline', value.stamp)
    return value


def request(db):
    rid = agent.request_analysis(db, 'Analyze the camera keywords')
    return rid, agent.detail(db, rid)['analysis_job_id']


def mock_writer(db):
    http = transport(); original = http.post.side_effect
    def post(url, **kwargs):
        if url.endswith('/api/chat'):
            http.calls.append(kwargs['json'])
            return response({'model': 'qwen3:4b-instruct', 'done': True, 'done_reason': 'stop',
                'message': {'role': 'assistant', 'content': json.dumps(plan())}, 'prompt_eval_count': 300, 'eval_count': 100})
        return original(url, **kwargs)
    http.post.side_effect = post
    return OllamaLLMConnector(db, http), http


def test_busy_queue_skips_inference_without_spending_attempts_and_runs_other_jobs(db, clock):
    rid, jid = request(db); store = RuntimeStore(db)
    assert store.acquire('ollama-local-inference', 'writing-another-draft', 3600)
    eng = engine(db)
    other = eng.submit_job('db_backup', priority=8)
    with patch('requests.sessions.Session.request', side_effect=AssertionError('No network while busy')):
        assert eng._fetch_next_executable_job()['job_id'] == other
        assert agent.detail(db, rid)['status'] == agent_wait.WAIT_STATUS
        for _ in range(5): assert eng._fetch_next_executable_job()['job_id'] == other
    job = db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (jid,))
    assert job['status'] == 'PENDING' and job['attempts'] == 0
    assert not db.fetch_all('SELECT * FROM token_usage_log')
    assert store.db.fetch_one("SELECT owner FROM automation_leases WHERE resource='ollama-local-inference'")['owner'] == 'writing-another-draft'


def test_release_resumes_same_request_once_and_stops_at_plan_not_execution(db, clock):
    rid, jid = request(db); store = RuntimeStore(db); store.acquire('ollama-local-inference', 'other', 3600)
    eng = engine(db); assert eng._fetch_next_executable_job() is None
    store.release('ollama-local-inference', 'other')
    assert eng._fetch_next_executable_job() is None  # Persistent 5s admission backoff.
    clock.advance(6)
    selected = eng._fetch_next_executable_job(); assert selected['job_id'] == jid
    ai, http = mock_writer(db)
    with patch('services.seo_agent.make_writer', return_value=ai): eng._execute_job(selected)
    assert len(http.calls) == 1 and agent.detail(db, rid)['status'] == 'PLAN_READY'
    assert not db.fetch_all('SELECT * FROM agent_steps') and not db.fetch_all('SELECT * FROM approval_queue')
    assert eng._fetch_next_executable_job() is None


def test_busy_race_after_job_claim_requeues_without_counting_an_ai_attempt(db, clock):
    rid, jid = request(db); eng = engine(db); selected = eng._fetch_next_executable_job()
    RuntimeStore(db).acquire('ollama-local-inference', 'won-the-race', 3600)
    ai, http = mock_writer(db)
    with patch('services.seo_agent.make_writer', return_value=ai): eng._execute_job(selected)
    row = db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (jid,))
    assert row['status'] == 'PENDING' and row['attempts'] == 0 and row['finished_at'] is None
    assert agent.detail(db, rid)['status'] == agent_wait.WAIT_STATUS
    http.get.assert_not_called(); http.post.assert_not_called()
    assert not db.fetch_all('SELECT * FROM token_usage_log')
    assert eng._fetch_next_executable_job() is None


def test_busy_is_not_recorded_as_a_broken_connection_and_never_releases_other_owner(db):
    ai, http = mock_writer(db); ai.record()
    before = db.fetch_one("SELECT * FROM integration_settings WHERE service_name='ollama_llm_api'")
    RuntimeStore(db).acquire('ollama-local-inference', 'another-owner', 3600)
    assert ai.generate_with_evidence('system', 'prompt')['error_code'] == 'OLLAMA_BUSY'
    assert db.fetch_one("SELECT * FROM integration_settings WHERE service_name='ollama_llm_api'") == before
    assert db.fetch_one("SELECT owner FROM automation_leases WHERE resource='ollama-local-inference'")['owner'] == 'another-owner'
    http.get.assert_not_called(); http.post.assert_not_called()


def test_wait_deadline_survives_restart_and_is_never_extended(db, clock):
    rid, jid = request(db); RuntimeStore(db).acquire('ollama-local-inference', 'other', 3600)
    assert engine(db)._fetch_next_executable_job() is None
    initial = agent.detail(db, rid)['ollama_wait']['deadline']
    reopened = DatabaseManager(db.db_path); reopened.init_db()
    clock.advance(60)
    assert RuntimeStore(reopened).recover() == 0
    assert engine(reopened)._fetch_next_executable_job() is None
    assert agent.detail(reopened, rid)['ollama_wait']['deadline'] == initial
    assert reopened.fetch_one('SELECT attempts FROM workflow_jobs WHERE job_id=?', (jid,))['attempts'] == 0
    with pytest.raises(ValueError, match='ALREADY_PENDING'): agent.request_analysis(reopened, 'Duplicate request')


def test_wait_timeout_is_finite_and_does_not_call_ai_even_after_model_frees(db, clock):
    rid, jid = request(db); store = RuntimeStore(db); store.acquire('ollama-local-inference', 'other', 3600)
    eng = engine(db); assert eng._fetch_next_executable_job() is None
    clock.advance(agent_wait.WAIT_SECONDS + 1)
    store.release('ollama-local-inference', 'other')
    with patch('requests.sessions.Session.request', side_effect=AssertionError('No expired inference')):
        assert eng._fetch_next_executable_job() is None
    row = agent.detail(db, rid)
    assert row['status'] == 'NOT_VERIFIED' and row['error'] == 'OLLAMA_WAIT_TIMEOUT'
    assert db.fetch_one('SELECT status FROM workflow_jobs WHERE job_id=?', (jid,))['status'] == 'NOT_VERIFIED'
    assert not db.fetch_all('SELECT * FROM token_usage_log')


def test_cancel_wait_does_not_restart_or_cancel_the_other_writer(db, clock):
    rid, jid = request(db); RuntimeStore(db).acquire('ollama-local-inference', 'writer', 3600)
    eng = engine(db); assert eng._fetch_next_executable_job() is None
    agent.cancel(db, rid); clock.advance(6)
    assert eng._fetch_next_executable_job() is None
    assert agent.detail(db, rid)['status'] == 'CANCELLED'
    assert db.fetch_one("SELECT owner FROM automation_leases WHERE resource='ollama-local-inference'")['owner'] == 'writer'


@pytest.mark.parametrize('mode', ['PAUSED', 'STOPPED'])
def test_pause_and_stop_do_not_claim_or_generate_waiting_analysis(db, clock, mode):
    rid, jid = request(db); store = RuntimeStore(db); store.acquire('ollama-local-inference', 'writer', 3600)
    eng = engine(db); assert eng._fetch_next_executable_job() is None
    store.release('ollama-local-inference', 'writer'); clock.advance(6); store.set_state(mode)
    ai, http = mock_writer(db)
    with patch('services.seo_agent.make_writer', return_value=ai):
        eng._execute_job(db.fetch_one('SELECT * FROM workflow_jobs WHERE job_id=?', (jid,)))
    http.get.assert_not_called(); http.post.assert_not_called()
    assert agent.detail(db, rid)['status'] == agent_wait.WAIT_STATUS


@pytest.mark.parametrize('checkpoint', ['[]', '{"ollama_wait":[]}', '{"ollama_wait":{"deadline":"never"}}'])
def test_corrupt_wait_checkpoint_is_blocked_instead_of_retrying_forever(db, checkpoint):
    rid, jid = request(db); db.execute('UPDATE workflow_jobs SET result_json=? WHERE job_id=?', (checkpoint, jid))
    assert engine(db)._fetch_next_executable_job() is None
    assert agent.detail(db, rid)['error'] == 'INVALID_AGENT_WAIT_CHECKPOINT'
    assert not db.fetch_all('SELECT * FROM token_usage_log')


def legacy_busy(db):
    rid, jid = request(db)
    db.execute("UPDATE agent_requests SET status='NOT_VERIFIED',error='OLLAMA_BUSY' WHERE request_id=?", (rid,))
    db.execute("UPDATE workflow_jobs SET status='NOT_VERIFIED',attempts=1,result_json=? WHERE job_id=?", (json.dumps({'status': 'NOT_VERIFIED', 'reason': 'OLLAMA_BUSY'}), jid))
    return rid, jid


def test_legacy_busy_recovers_same_job_once_with_audit_and_without_new_request(db):
    rid, jid = legacy_busy(db)
    assert agent_wait.retry_busy(db, rid) == jid
    assert agent_wait.retry_busy(db, rid) == jid
    assert agent.detail(db, rid)['status'] == agent_wait.WAIT_STATUS
    assert db.fetch_one('SELECT COUNT(*) AS n FROM agent_requests')['n'] == 1
    assert db.fetch_one('SELECT COUNT(*) AS n FROM workflow_jobs')['n'] == 1
    assert db.fetch_one("SELECT COUNT(*) AS n FROM audit_logs WHERE action_type='RECOVER_PRE_INFERENCE_BUSY'")['n'] == 1


def test_uncertain_consumption_is_not_automatically_requeued(db):
    rid, jid = legacy_busy(db)
    db.execute("INSERT INTO token_usage_log (job_id,module,model_name,total_tokens) VALUES (?,'OLLAMA_LOCAL_FAILED','mock',100)", (jid,))
    with pytest.raises(ValueError, match='NOT_SAFE'): agent_wait.retry_busy(db, rid)
    assert agent.detail(db, rid)['status'] == 'NOT_VERIFIED'


def test_busy_wait_cannot_overwrite_cancelled_request_after_race(db):
    rid, jid = request(db); store = RuntimeStore(db); store.claim_job(jid, 'old-owner')
    agent.cancel(db, rid)
    assert agent_wait.admission(db, jid, owner='old-owner', force=True)['status'] == 'BLOCKED'
    assert agent.detail(db, rid)['status'] == 'CANCELLED'


def test_busy_wait_cannot_overwrite_a_new_job_lease_owner(db):
    rid, jid = request(db); RuntimeStore(db).claim_job(jid, 'old-owner')
    db.execute("UPDATE automation_leases SET owner='replacement' WHERE resource=?", ('job:' + jid,))
    assert agent_wait.admission(db, jid, owner='old-owner', force=True)['reason'] == 'AGENT_JOB_NOT_OWNED'
    assert agent.detail(db, rid)['status'] == 'QUEUED'


def test_busy_ui_queues_saved_request_and_shows_waiting_not_configuration_error(db):
    from streamlit.testing.v1 import AppTest
    from core.db import db_manager
    db_manager.init_db(); RuntimeStore(db_manager).set_state('RUNNING', False)
    rid, jid = legacy_busy(db_manager)
    path = Path(__file__).resolve().parents[1] / 'pages/01_SEO_Agent.py'
    with patch('core.orchestrator.WorkflowOrchestrator.start_worker'), patch('core.scheduler.JobScheduler.start_background_scheduler'), patch('requests.sessions.Session.request', side_effect=AssertionError('No real HTTP')):
        app = AppTest.from_file(str(path)).run(timeout=8)
        assert not app.exception and not app.error
        next(b for b in app.button if b.label == 'Đưa yêu cầu vào hàng chờ').click().run(timeout=8)
        assert not app.exception and not app.error
        assert any('Không cần gửi lại' in item.value for item in app.info)
        assert agent.detail(db_manager, rid)['status'] == agent_wait.WAIT_STATUS
        app.run(timeout=8)
        assert len(db_manager.fetch_all('SELECT * FROM agent_requests')) == 1
        assert len(db_manager.fetch_all('SELECT * FROM workflow_jobs')) == 1
        assert not db_manager.fetch_all('SELECT * FROM human_wp_deliveries')
