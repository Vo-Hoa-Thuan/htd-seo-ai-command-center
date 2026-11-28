"""Runtime reliability with synthetic jobs, mock HTTP and isolated SQLite."""
import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock,patch

import pytest

from core.automation_runtime import RuntimeStore
from core.config import settings
from core.db import utc_now_iso
from tests.test_23_scheduler_restart import db,worker,scheduler


def expire(db,job):
    db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC' WHERE resource=?",('job:'+job,))


def draft(db):
    return db.execute("INSERT INTO article_drafts (primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action) VALUES ('test','Test','Test','test','test','Definition','<p>Test</p>','NEW')")


def test_saved_running_is_unknown_without_runtime_evidence(db):
    store=RuntimeStore(db);store.set_state('RUNNING',True)
    before=store.state();assert store.worker_health()['status']=='UNKNOWN'
    assert store.state()==before and not db.fetch_all('SELECT * FROM automation_leases')


def test_unavailable_health_evidence_is_unknown_and_does_not_leak_error(db):
    with patch.object(db,'fetch_all',side_effect=RuntimeError('private-diagnostic')):
        result=RuntimeStore(db).worker_health()
    assert result['status']=='UNKNOWN' and 'private-diagnostic' not in json.dumps(result)


@pytest.mark.parametrize('fault',['expired','stale','future','malformed','wrong_owner'])
def test_worker_health_rejects_stale_or_invalid_evidence(db,fault):
    store=RuntimeStore(db);store.set_state('RUNNING');store.worker_heartbeat('one')
    assert store.worker_health()['status']=='HEALTHY'
    if fault=='expired':db.execute("UPDATE automation_leases SET expires_at='2000-01-01 00:00:00 UTC'")
    elif fault=='wrong_owner':db.execute("UPDATE automation_leases SET owner='other'")
    else:db.execute('UPDATE automation_leases SET heartbeat_at=?',({'stale':'2000-01-01 00:00:00 UTC','future':'2099-01-01 00:00:00 UTC','malformed':'invalid'}[fault],))
    assert store.worker_health()['status']=='STALE'


def test_clean_stop_preserves_running_intent_but_reports_stopped(db):
    store=RuntimeStore(db);store.set_state('RUNNING',True);store.worker_heartbeat('one');store.worker_stopped('one')
    assert store.worker_health()['status']=='STOPPED' and store.state()['mode']=='RUNNING'


def test_periodic_worker_heartbeat_continues_during_long_job(db,monkeypatch):
    monkeypatch.setattr('core.automation_runtime.WORKER_HEARTBEAT_SECONDS',.03)
    orch=worker(db);job=orch.submit_job('mock');entered,release,beats=threading.Event(),threading.Event(),threading.Event()
    original=RuntimeStore.worker_heartbeat;calls=[]
    def beat(self,owner):
        value=original(self,owner);calls.append(owner)
        if len(calls)>=2:beats.set()
        return value
    def handler(*a):entered.set();assert release.wait(3);return {'status':'SUCCESS'}
    with patch.object(RuntimeStore,'worker_heartbeat',beat),patch.object(orch,'_dispatch_handler',side_effect=handler):
        try:
            orch.start_worker();assert entered.wait(2);assert beats.wait(2)
            assert RuntimeStore(db).worker_health()['status']=='HEALTHY'
        finally:release.set();orch.stop_worker()
    assert orch.get_job_status(job)['status']=='COMPLETED'
    assert RuntimeStore(db).worker_health()['status']=='STOPPED'


def test_concurrent_claim_has_exactly_one_owner_and_attempt(db):
    orch=worker(db);job=orch.submit_job('mock');barrier=threading.Barrier(3);claimed=[]
    def claim(owner):barrier.wait();claimed.append(RuntimeStore(db).claim_job(job,owner))
    threads=[threading.Thread(target=claim,args=(n,)) for n in ('one','two')]
    for t in threads:t.start()
    barrier.wait()
    for t in threads:t.join(3);assert not t.is_alive()
    assert sum(x is not None for x in claimed)==1
    assert orch.get_job_status(job)['attempts']==1


def test_concurrent_scheduler_tick_is_fenced(db):
    orch=worker(db);clock=scheduler(db,orch);RuntimeStore(db).set_state('RUNNING',True)
    entered,release=threading.Event(),threading.Event()
    def tick(token):entered.set();assert release.wait(3);return []
    with patch.object(clock,'_check_and_trigger',side_effect=tick) as call:
        thread=threading.Thread(target=clock.check_and_trigger);thread.start()
        try:assert entered.wait(2);assert clock.check_and_trigger()==[];assert call.call_count==1
        finally:release.set();thread.join(3)
    assert not db.fetch_all("SELECT * FROM automation_leases WHERE resource='scheduler-tick'")


def test_scheduler_without_saved_intent_cannot_create_jobs(db):
    orch=worker(db);clock=scheduler(db,orch)
    assert clock.check_and_trigger()==[] and not db.fetch_all('SELECT * FROM workflow_jobs')


def test_schedule_status_read_preserves_rows_and_intent(db):
    store=RuntimeStore(db);store.set_state('RUNNING',True);clock=scheduler(db,worker(db))
    before=store.state();assert clock.get_schedule_status()
    assert not db.fetch_all('SELECT * FROM automation_schedules') and store.state()==before


def test_crash_resume_preserves_checkpoint_and_approval(db):
    orch=worker(db);store=RuntimeStore(db);job=orch.submit_job('mock');id=draft(db)
    db.execute("INSERT INTO approval_queue (draft_id,status,notes) VALUES (?,'PENDING','unchanged')",(id,))
    store.claim_job(job,'old');checkpoint={'completed_urls':['one'],'content_wait':{'retry_at':'2099'}}
    store.checkpoint_job(job,'old',checkpoint);before=db.fetch_all('SELECT * FROM approval_queue')
    expire(db,job);assert store.recover()==1
    assert json.loads(orch.get_job_status(job)['result_json'])==checkpoint
    assert store.claim_job(job,'new') and not store.finish_job(job,'old','COMPLETED')
    assert db.fetch_all('SELECT * FROM approval_queue')==before


@pytest.mark.parametrize('checkpoint',['bad-json','[]'])
def test_invalid_recovery_checkpoint_is_not_executed(db,checkpoint):
    orch=worker(db);job=orch.submit_job('mock');store=RuntimeStore(db);store.claim_job(job,'old')
    db.execute('UPDATE workflow_jobs SET result_json=? WHERE job_id=?',(checkpoint,job));expire(db,job);store.recover()
    assert orch.get_job_status(job)['status']=='NOT_VERIFIED'
    assert orch.get_job_status(job)['error']=='INVALID_RECOVERY_CHECKPOINT'
    with patch.object(orch,'start_worker') as start:
        assert not orch.retry_job(job);start.assert_not_called()


def test_completed_job_never_claims_or_retries_again_and_exhaustion_fails(db):
    orch=worker(db);store=RuntimeStore(db);done=orch.submit_job('mock',max_attempts=1)
    store.claim_job(done,'one');store.finish_job(done,'one','COMPLETED')
    assert not store.claim_job(done,'two') and not orch.retry_job(done)
    failed=orch.submit_job('mock',max_attempts=1);store.claim_job(failed,'dead');expire(db,failed);store.recover()
    assert orch.get_job_status(failed)['status']=='FAILED' and not store.claim_job(failed,'new')


@pytest.mark.parametrize('with_marker',[False,True])
def test_unknown_wordpress_write_requires_reconciliation_and_cannot_be_requeued(db,with_marker):
    orch=worker(db);store=RuntimeStore(db);job=orch.submit_job('agent_draft_delivery',deduplicate_key='delivery')
    store.claim_job(job,'dead')
    if with_marker:store.checkpoint_job(job,'dead',{'external_write':{'kind':'WORDPRESS_DRAFT','draft_id':1,'delivery_key':'missing'}})
    expire(db,job);store.recover();assert orch.get_job_status(job)['status']=='NEEDS_RECONCILIATION'
    assert not orch.retry_job(job) and not store.claim_job(job,'new')
    assert orch.submit_job('agent_draft_delivery',deduplicate_key='delivery')==job
    with patch.object(orch,'start_worker') as start:assert orch.run_failed_tasks()==0;start.assert_not_called()


def test_only_bound_delivered_receipt_completes_interrupted_write(db):
    orch=worker(db);store=RuntimeStore(db);job=orch.submit_job('agent_draft_delivery');id=draft(db)
    store.claim_job(job,'dead');store.checkpoint_job(job,'dead',{'external_write':{'kind':'WORDPRESS_DRAFT','draft_id':id,'delivery_key':'receipt'}})
    expire(db,job);store.recover();assert orch.get_job_status(job)['status']=='NEEDS_RECONCILIATION'
    db.execute("INSERT INTO agent_wp_deliveries (delivery_key,draft_id,status,remote_id,created_at,updated_at) VALUES ('receipt',?,'DELIVERED',123,?,?)",(id,utc_now_iso(),utc_now_iso()))
    assert store.recover()==1 and orch.get_job_status(job)['status']=='COMPLETED'
    assert orch.get_job_status(job)['finished_at'] and not db.fetch_all('SELECT * FROM approval_queue')


@pytest.mark.parametrize('receipt_status',['SENDING','UNKNOWN','FAILED','wrong_key'])
def test_unverified_or_unbound_receipt_cannot_complete_write(db,receipt_status):
    orch=worker(db);store=RuntimeStore(db);job=orch.submit_job('agent_draft_delivery');id=draft(db)
    store.claim_job(job,'dead');store.checkpoint_job(job,'dead',{'external_write':{'kind':'WORDPRESS_DRAFT','draft_id':id,'delivery_key':'expected'}})
    db.execute("INSERT INTO agent_wp_deliveries (delivery_key,draft_id,status,remote_id,created_at,updated_at) VALUES (?,?,?,123,?,?)",
        ('other' if receipt_status=='wrong_key' else 'expected',id,'DELIVERED' if receipt_status=='wrong_key' else receipt_status,utc_now_iso(),utc_now_iso()))
    expire(db,job);store.recover();assert orch.get_job_status(job)['status']=='NEEDS_RECONCILIATION'


def test_external_dispatch_exception_never_retries_automatically(db):
    orch=worker(db);job=orch.submit_job('agent_draft_delivery')
    with patch.object(orch,'_dispatch_handler',side_effect=RuntimeError('mock interruption')) as call:
        orch._execute_job(orch.get_job_status(job));orch._execute_job(orch.get_job_status(job))
    assert call.call_count==1 and orch.get_job_status(job)['status']=='NEEDS_RECONCILIATION'


def test_delivery_checkpoint_is_saved_before_dispatch_and_unknown_is_held(db):
    from services.agent_draft_delivery import run
    orch=worker(db);store=RuntimeStore(db);store.set_state('RUNNING');job=orch.submit_job('agent_draft_delivery');store.claim_job(job,'owner')
    service=MagicMock();service.delivery_key.return_value='receipt'
    def send(id):
        marker=json.loads(orch.get_job_status(job)['result_json'])['external_write']
        assert marker['draft_id']==42 and marker['delivery_key']=='receipt'
        assert service.job_guard()
        return {'status':'NOT_VERIFIED','write_outcome':'UNKNOWN'}
    service.send.side_effect=send
    with patch('services.agent_draft_delivery.due',return_value=True),patch('services.agent_draft_delivery.candidates',return_value=[{'id':42}]):
        assert run(db,job,service,owner='owner')['status']=='NEEDS_RECONCILIATION'
    assert service.send.call_count==1


def test_safe_stop_drains_one_job_and_preserves_pending_work(db):
    orch=worker(db);first=orch.submit_job('first');second=orch.submit_job('second')
    entered,release=threading.Event(),threading.Event();calls=[]
    def handler(kind,*a):calls.append(kind);entered.set();assert release.wait(3);return {'status':'SUCCESS'}
    with patch.object(orch,'_dispatch_handler',side_effect=handler):
        try:orch.start_worker();assert entered.wait(2);orch.safe_stop()
        finally:release.set();orch.stop_worker()
    assert calls==['first'] and orch.get_job_status(first)['status']=='COMPLETED'
    assert orch.get_job_status(second)['status']=='PENDING' and RuntimeStore(db).state()['mode']=='STOPPED'


def test_pause_resume_and_emergency_stop_require_explicit_resume(db):
    orch=worker(db);job=orch.submit_job('mock');orch.pause_all()
    assert not RuntimeStore(db).claim_job(job,'paused')
    orch.resume_all();assert RuntimeStore(db).claim_job(job,'owner')
    orch.emergency_stop();assert orch.get_job_status(job)['status']=='CANCELLED'
    with pytest.raises(PermissionError):RuntimeStore(db).set_state('RUNNING')
    with pytest.raises(PermissionError):orch.start_all_seo_automation()
    with pytest.raises(PermissionError):orch.submit_job('another')
    with patch.object(orch,'_worker_loop') as loop:orch.start_worker();loop.assert_not_called()
    orch.resume_all();assert not RuntimeStore(db).emergency_active()


def test_agent_lease_loss_during_preflight_prevents_wordpress_post(db,monkeypatch):
    from services.agent_draft_delivery import AgentDraftDelivery,run
    from tests.test_47_agent_auto_draft import enable,reviewed
    from tests.test_33_human_draft_delivery import http_new
    for name,value in {'qa_reviewer_provider':'groq','groq_free_review_mode':True,'groq_api_key':'mock-free-key',
            'groq_model_name':'openai/gpt-oss-120b','qa_reviewer_model':'','wp_username':'mock-user','wp_app_password':'mock-password'}.items():
        monkeypatch.setattr(settings,name,value)
    store=RuntimeStore(db);store.set_state('RUNNING');enable(db);id=reviewed(db)
    orch=worker(db);job=orch.submit_job('agent_draft_delivery');store.claim_job(job,'owner')
    http=http_new(db,id);response=http.get.return_value
    def lost(*a,**kw):
        db.execute('DELETE FROM automation_leases WHERE resource=?',('job:'+job,));return response
    http.get.side_effect=lost
    with patch('services.agent_draft_delivery.due',return_value=True),patch('services.agent_draft_delivery.candidates',return_value=[db.fetch_one('SELECT * FROM article_drafts WHERE id=?',(id,))]):
        result=run(db,job,AgentDraftDelivery(db,http),owner='owner')
    assert result['status']=='NEEDS_RECONCILIATION' and result['reason']=='DELIVERY_JOB_LEASE_LOST'
    http.post.assert_not_called();store.recover()
    assert orch.get_job_status(job)['status']=='NEEDS_RECONCILIATION'


def test_emergency_preserves_approval_and_holds_running_wordpress(db,monkeypatch):
    from services.human_wp_delivery import HumanDraftDelivery
    orch=worker(db);store=RuntimeStore(db);id=draft(db)
    db.execute("INSERT INTO approval_queue (draft_id,status,notes) VALUES (?,'APPROVED','preserve')",(id,))
    before=db.fetch_all('SELECT * FROM approval_queue');job=orch.submit_job('agent_draft_delivery');store.claim_job(job,'owner')
    orch.emergency_stop();assert orch.get_job_status(job)['status']=='NEEDS_RECONCILIATION'
    assert db.fetch_all('SELECT * FROM approval_queue')==before
    monkeypatch.setattr(settings,'allow_human_approved_wp_drafts',True)
    http=MagicMock();service=HumanDraftDelivery(db,http)
    with pytest.raises(PermissionError,match='EMERGENCY_STOP_ACTIVE'):service.approve_and_send(id,user_confirmed=True)
    http.get.assert_not_called();http.post.assert_not_called()


@pytest.mark.parametrize('value',[float('nan'),float('inf'),-1,0])
def test_service_rejects_unbounded_invalid_duration_before_start(db,value):
    from scripts.automation_worker import run_service,run_worker
    orch=worker(db);clock=scheduler(db,orch)
    with patch.object(orch,'start_worker') as start:
        for entry in (run_worker,run_service):
            with pytest.raises(ValueError,match='INVALID_RUN_DURATION'):entry(db,orch,clock,threading.Event(),value)
        start.assert_not_called()


def test_signalled_worker_entry_cannot_boot(db):
    from scripts.automation_worker import run_worker
    orch=worker(db);stop=threading.Event();stop.set();RuntimeStore(db).set_state('RUNNING',True)
    with patch.object(orch,'start_worker') as start:assert run_worker(db,orch,scheduler(db,orch),stop)==0;start.assert_not_called()


def test_opening_streamlit_never_restores_production_intent(db):
    from streamlit.testing.v1 import AppTest
    orch=worker(db);clock=scheduler(db,orch);RuntimeStore(db).set_state('RUNNING',True);job=orch.submit_job('mock')
    before=RuntimeStore(db).state()
    with patch('core.db.db_manager',db),patch('core.orchestrator.orchestrator',orch),patch('core.scheduler.scheduler',clock),\
         patch('core.automation_runtime.restore_automation') as restore,patch.object(orch,'start_worker') as start,\
         patch.object(clock,'start_background_scheduler') as schedule:
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/00_Automation_Center.py')).run(timeout=10)
        assert not app.exception;app.run(timeout=10);assert not app.exception
        restore.assert_not_called();start.assert_not_called();schedule.assert_not_called()
        assert any('Worker: UNKNOWN' in x.value for x in app.sidebar.caption)
    assert RuntimeStore(db).state()==before and orch.get_job_status(job)['status']=='PENDING'


def test_emergency_and_explicit_resume_buttons_do_not_bypass_controls(db):
    from streamlit.testing.v1 import AppTest
    orch=worker(db);clock=scheduler(db,orch);store=RuntimeStore(db);store.set_state('RUNNING',True)
    job=orch.submit_job('mock')
    with patch('core.db.db_manager',db),patch('core.orchestrator.orchestrator',orch),patch('core.scheduler.scheduler',clock),\
         patch.object(orch,'start_worker') as start,patch.object(clock,'start_background_scheduler') as schedule:
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/00_Automation_Center.py')).run(timeout=10)
        next(b for b in app.button if b.label=='Dừng khẩn cấp').click().run(timeout=10)
        assert not app.exception and store.emergency_active() and store.state()['mode']=='STOPPED'
        assert orch.get_job_status(job)['status']=='CANCELLED'
        start.assert_not_called();schedule.assert_not_called()
        next(b for b in app.button if b.label=='Tiếp tục').click().run(timeout=10)
        assert not app.exception and not store.emergency_active() and store.state()['mode']=='RUNNING'
        start.assert_called();schedule.assert_called()
