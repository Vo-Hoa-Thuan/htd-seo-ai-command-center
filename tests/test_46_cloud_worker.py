"""Cloud worker lifecycle without opening a UI or making network requests."""
import threading
from pathlib import Path
from unittest.mock import patch, MagicMock

from core.automation_runtime import RuntimeStore
from scripts.automation_worker import run_service, main
from tests.test_23_scheduler_restart import db, worker, scheduler


def test_stopped_service_stays_available_and_exits_on_signal(db):
    orch = worker(db); clock = scheduler(db, orch); stop = threading.Event()
    RuntimeStore(db).set_state('STOPPED', False)
    with patch.object(orch, 'start_all_seo_automation') as start, patch.object(orch, 'start_worker') as boot:
        thread = threading.Thread(target=run_service, args=(db, orch, clock, stop), daemon=True)
        thread.start()
        assert thread.is_alive()
        stop.set(); thread.join(2)
        assert not thread.is_alive()
        start.assert_not_called(); boot.assert_not_called()
    assert RuntimeStore(db).state()['mode'] == 'STOPPED'
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_service_can_resume_saved_intent_without_start_all(db):
    orch = worker(db); clock = scheduler(db, orch); stop = threading.Event(); resumed = threading.Event()
    RuntimeStore(db).set_state('STOPPED', False)
    def start(*args, **kwargs): resumed.set()
    with patch.object(orch, 'start_all_seo_automation') as start_all, patch.object(orch, 'start_worker', side_effect=start), patch.object(clock, 'start_background_scheduler'):
        thread = threading.Thread(target=run_service, args=(db, orch, clock, stop), daemon=True)
        thread.start()
        RuntimeStore(db).set_state('RUNNING', False)
        assert resumed.wait(2)
        stop.set(); thread.join(3)
        assert not thread.is_alive()
        start_all.assert_not_called()
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_service_run_seconds_is_finite_when_stopped(db):
    orch = worker(db); clock = scheduler(db, orch)
    RuntimeStore(db).set_state('STOPPED', False)
    assert run_service(db, orch, clock, threading.Event(), run_seconds=.01) == 0


def test_service_cli_selects_daemon_without_changing_legacy_entry(db):
    with patch('core.db.db_manager', db), patch('scripts.automation_worker.run_service', return_value=0) as service, patch('scripts.automation_worker.signal.signal'):
        assert main(['--service', '--restore', '--run-seconds', '0.1']) == 0
        assert service.call_args.args[-1] == .1


def test_cloud_build_has_no_database_seed_or_private_build_inputs():
    root = Path(__file__).resolve().parents[1]
    dockerfile = (root / 'Dockerfile').read_text()
    ignored = set((root / '.dockerignore').read_text().splitlines())
    assert 'seed_real_data.py' not in dockerfile and 'scripts/init_db.py' not in dockerfile
    assert {'.env', '.env.*', 'secrets', 'data', 'logs', 'exports', 'sample_data', '.aws', '.codex'} <= ignored
    compose = (root / 'docker-compose.cloud.yml').read_text()
    assert '--service' in compose and 'network_mode: host' in compose
    assert '--server.address=127.0.0.1' in compose and '8501:8501' not in compose
    assert "ALLOW_AUTOPUBLISH: 'false'" in compose
    assert "WP_ALLOW_DIRECT_PUBLISH: 'false'" in compose
    assert 'restart: unless-stopped' in compose and 'scripts/automation_worker.py' in compose
