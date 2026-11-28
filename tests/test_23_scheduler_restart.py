import json
import threading
import time
from unittest.mock import patch, MagicMock
import pytest

from core.db import DatabaseManager
from core.automation_runtime import RuntimeStore, restore_automation
from core.orchestrator import WorkflowOrchestrator
from core.scheduler import JobScheduler, DEFAULT_SCHEDULE


@pytest.fixture
def db(tmp_path):
    value=DatabaseManager(tmp_path/'restart.db')
    value.init_db()
    return value


def worker(db):
    value=object.__new__(WorkflowOrchestrator)
    value._initialized=False
    value.__init__(db)
    return value


def scheduler(db, orch):
    value=object.__new__(JobScheduler)
    value._initialized=False
    value.__init__()
    value.db=db
    value.worker=orch
    return value


def test_restart_restores_controls_without_new_workflow(db):
    first=worker(db)
    with patch.object(first,'start_worker'):
        first.start_all_seo_automation()
    ids=[j['job_id'] for j in db.fetch_all('SELECT job_id FROM workflow_jobs')]
    second=worker(db)
    clock=scheduler(db,second)
    with patch.object(second,'start_worker') as start, patch.object(clock,'start_background_scheduler') as schedule:
        assert restore_automation(db,second,clock)
        assert restore_automation(db,second,clock)
        assert start.call_count==2  # The actual start methods are independently idempotent.
        assert schedule.call_count==2
    assert [j['job_id'] for j in db.fetch_all('SELECT job_id FROM workflow_jobs')]==ids
    second.pause_all()
    third=worker(db)
    with patch.object(third,'start_worker'), patch.object(clock,'start_background_scheduler'):
        restore_automation(db,third,clock)
    assert not third._pause_event.is_set()
    second.safe_stop()
    assert not restore_automation(db,third,clock)


def test_atomic_claim_prevents_two_dispatches(db):
    a,b=worker(db),worker(db)
    job_id=a.submit_job('mock')
    entered,release=threading.Event(),threading.Event()
    calls=[]
    def handler(*args):
        calls.append(1)
        entered.set()
        assert release.wait(3)
        return {'status':'SUCCESS'}
    with patch.object(a,'_dispatch_handler',side_effect=handler),patch.object(b,'_dispatch_handler',side_effect=handler):
        thread=threading.Thread(target=a._execute_job,args=(a.get_job_status(job_id),))
        thread.start()
        assert entered.wait(2)
        b._execute_job(b.get_job_status(job_id))
        assert calls==[1]
        assert b.recover_on_startup()==0
        release.set(); thread.join(timeout=3)
    assert a.get_job_status(job_id)['status']=='COMPLETED'


def test_crash_expiry_checkpoint_retry_and_stale_owner(db):
    orch=worker(db); store=RuntimeStore(db)
    job=orch.submit_job('mock',max_attempts=2)
    assert store.claim_job(job,'dead-owner')
    assert store.checkpoint_job(job,'dead-owner',{'completed_urls':['one']})
    assert orch.recover_on_startup()==0
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    assert orch.recover_on_startup()==1
    assert json.loads(orch.get_job_status(job)['result_json'])=={'completed_urls':['one']}
    assert store.claim_job(job,'replacement')
    assert not store.finish_job(job,'dead-owner','COMPLETED')
    assert not store.checkpoint_job(job,'dead-owner',{'bad':True})
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    assert orch.recover_on_startup()==1
    assert orch.get_job_status(job)['status']=='FAILED'


def test_heartbeat_renewal_and_owner_fencing(db):
    store=RuntimeStore(db)
    assert store.acquire('resource','a')
    assert not store.acquire('resource','b')
    assert store.renew('resource','a')
    assert not store.renew('resource','b')
    store.release('resource','b')
    assert not store.acquire('resource','b')
    store.release('resource','a')
    assert store.acquire('resource','b')


def test_double_worker_start_and_shutdown_preserve_intent(db):
    orch=worker(db)
    with patch.object(orch,'_fetch_next_executable_job',return_value=None):
        orch.start_worker()
        first=orch._worker_thread
        orch.start_worker()
        assert orch._worker_thread is first
        orch.stop_worker()
    assert not first.is_alive()
    assert RuntimeStore(db).state()['mode']=='RUNNING'
    orch.safe_stop()
    assert RuntimeStore(db).state()['mode']=='STOPPED'


def test_scheduler_sqlite_lease_and_persistent_schedule(db):
    orch=worker(db)
    first,second=scheduler(db,orch),scheduler(db,orch)
    store=RuntimeStore(db)
    assert len(store.schedules(DEFAULT_SCHEDULE))==8
    db.execute("UPDATE automation_schedules SET enabled=0 WHERE name='competitor_check_daily'")
    assert next(s for s in store.schedules(DEFAULT_SCHEDULE) if s['name']=='competitor_check_daily')['enabled']==0
    with patch.object(first,'check_and_trigger',return_value=[]),patch.object(second,'check_and_trigger',return_value=[]):
        first.start_background_scheduler()
        try:
            second.start_background_scheduler()
            assert second._scheduler_thread is None
            first.start_background_scheduler()
            assert first._scheduler_thread.is_alive()
        finally:
            first.stop_background_scheduler(); second.stop_background_scheduler()
    assert not first._scheduler_thread.is_alive()
    assert not db.fetch_all("SELECT * FROM automation_leases WHERE resource='scheduler'")


def test_durable_pause_and_stop_override_scheduler_ticks(db):
    orch=worker(db); clock=scheduler(db,orch)
    RuntimeStore(db).set_state('PAUSED',True)
    assert clock.check_and_trigger()==[]
    RuntimeStore(db).set_state('STOPPED',False)
    assert clock.check_and_trigger()==[]
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_task_scheduler_entry_is_bounded_and_does_not_start_all(db):
    from scripts.automation_worker import run_worker
    orch=worker(db); clock=scheduler(db,orch)
    RuntimeStore(db).set_state('RUNNING',True)
    with patch.object(orch,'_fetch_next_executable_job',return_value=None),patch.object(clock,'check_and_trigger',return_value=[]),patch.object(orch,'start_all_seo_automation') as start_all:
        assert run_worker(db,orch,clock,threading.Event(),run_seconds=.1)==0
        start_all.assert_not_called()
    assert not orch._worker_thread.is_alive()
    assert not clock._scheduler_thread.is_alive()
