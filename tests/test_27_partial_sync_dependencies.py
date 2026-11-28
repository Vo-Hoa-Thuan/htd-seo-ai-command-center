import json
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
import pytest

from core.db import DatabaseManager
from core.automation_runtime import RuntimeStore
from core.scheduler import DEFAULT_SCHEDULE
from tests.test_23_scheduler_restart import worker,scheduler
from connectors.gsc import GSCConnector
from connectors.ga4 import GA4Connector


@pytest.fixture
def db(tmp_path):
    value=DatabaseManager(tmp_path/'partial.db');value.init_db();return value


def test_gsc_success_ga4_failure_keeps_source_results_and_partial_job(db):
    orch=worker(db)
    with patch.object(GSCConnector,'test_connection',return_value=(True,'MOCK','mock')),patch.object(GA4Connector,'test_connection',return_value=(True,'MOCK','mock')),patch.object(GSCConnector,'sync_incremental',return_value={'status':'SUCCESS','rows_processed':2,'data_label':'MOCK'}),patch.object(GA4Connector,'sync_incremental',side_effect=TimeoutError):
        job=orch.submit_job('gsc_ga4_sync')
        orch._execute_job(orch.get_job_status(job))
    saved=orch.get_job_status(job);result=json.loads(saved['result_json'])
    assert saved['status']=='PARTIAL'
    assert result['source_statuses']=={'gsc':'SUCCESS','ga4':'FAILED'}
    assert result['rows_synced']==2 and result['details']['ga4']['rows_processed']==0
    assert orch.get_automation_stats()['partial']==1
    assert orch.get_automation_stats()['failed']==0


def test_gsc_exception_does_not_skip_ga4_attempt(db):
    orch=worker(db)
    with patch.object(GSCConnector,'test_connection',side_effect=RuntimeError),patch.object(GA4Connector,'test_connection',return_value=(True,'MOCK','mock')),patch.object(GA4Connector,'sync_incremental',return_value={'status':'SUCCESS','rows_processed':1,'data_label':'MOCK'}) as call:
        result=orch._handle_gsc_sync({})
    assert result['status']=='PARTIAL' and result['source_statuses']=={'gsc':'FAILED','ga4':'SUCCESS'}
    call.assert_called_once()


@pytest.mark.parametrize('raw,expected',[('SKIPPED','NOT_VERIFIED'),('BLOCKED_BY_CONFIGURATION','BLOCKED'),('FAILED','FAILED')])
def test_source_statuses_do_not_claim_success(raw,expected,db):
    orch=worker(db)
    with patch.object(GSCConnector,'test_connection',return_value=(True,'MOCK','mock')),patch.object(GA4Connector,'test_connection',return_value=(False,'CONFIG_REQUIRED','missing')),patch.object(GSCConnector,'sync_incremental',return_value={'status':raw}):
        result=orch._handle_gsc_sync({})
    assert result['source_statuses']=={'gsc':expected,'ga4':'BLOCKED'}
    assert result['status']!='SUCCESS'


def test_only_consumers_of_failed_source_are_blocked(db):
    orch=worker(db)
    sync=orch.submit_job('gsc_ga4_sync')
    orch.update_job_status(sync,'PARTIAL',result={'status':'PARTIAL','source_statuses':{'gsc':'SUCCESS','ga4':'FAILED'}})
    ga4=orch.submit_job('custom',input_data={'required_sources':['ga4']},dependencies=[sync],priority=1)
    gsc=orch.submit_job('opportunity_scoring',input_data={'required_sources':['gsc']},dependencies=[sync],priority=2)
    assert orch._fetch_next_executable_job()['job_id']==gsc
    assert orch.get_job_status(ga4)['status']=='BLOCKED'
    assert orch.get_job_status(sync)['status']=='PARTIAL'


def test_start_all_sitemap_and_audit_independent_of_google_and_competitor(db):
    orch=worker(db)
    with patch.object(orch,'start_worker'):orch.start_all_seo_automation()
    jobs={j['job_type']:j for j in db.fetch_all('SELECT * FROM workflow_jobs')}
    assert json.loads(jobs['sitemap_crawl']['dependencies_json'])==[]
    orch.update_job_status(jobs['gsc_ga4_sync']['job_id'],'PARTIAL',result={'source_statuses':{'gsc':'SUCCESS','ga4':'FAILED'}})
    assert orch._fetch_next_executable_job()['job_type']=='sitemap_crawl'
    orch.update_job_status(jobs['sitemap_crawl']['job_id'],'COMPLETED')
    assert orch._fetch_next_executable_job()['job_type']=='technical_audit'
    orch.update_job_status(jobs['technical_audit']['job_id'],'COMPLETED')
    orch.update_job_status(jobs['competitor_audit']['job_id'],'NOT_VERIFIED')
    assert orch._fetch_next_executable_job()['job_type']=='opportunity_scoring'
    orch.update_job_status(jobs['gsc_ga4_sync']['job_id'],'FAILED',result={'source_statuses':{'gsc':'FAILED','ga4':'FAILED'}})
    assert orch._fetch_next_executable_job() is None
    assert orch.get_job_status(jobs['opportunity_scoring']['job_id'])['status']=='BLOCKED'


def test_scheduler_persists_daily_optimization_and_dependency_chain(db):
    RuntimeStore(db).set_state('RUNNING',True)
    orch=worker(db);clock=scheduler(db,orch)
    with patch.object(orch,'start_worker'):
        assert len(clock.check_and_trigger())==8
        assert clock.check_and_trigger()==[]
    jobs={j['job_type']:j for j in db.fetch_all('SELECT * FROM workflow_jobs')}
    def deps(kind):return json.loads(jobs[kind]['dependencies_json'])
    assert deps('sitemap_crawl')==[]
    assert deps('technical_audit')==[jobs['sitemap_crawl']['job_id']]
    assert deps('opportunity_scoring')==[jobs['gsc_ga4_sync']['job_id'],jobs['technical_audit']['job_id']]
    assert json.loads(jobs['opportunity_scoring']['input_json'])['required_sources']==['gsc']
    assert deps('content_optimization_proposals')==[jobs['opportunity_scoring']['job_id']]
    assert len(RuntimeStore(db).schedules(DEFAULT_SCHEDULE))==8


def test_pending_human_approval_does_not_starve_next_day_optimization(db):
    RuntimeStore(db).set_state('RUNNING',True)
    orch=worker(db);clock=scheduler(db,orch)
    RuntimeStore(db).schedules(DEFAULT_SCHEDULE)
    db.execute("UPDATE automation_schedules SET enabled=0 WHERE name!='daily_content_optimization'")
    old=orch.submit_job('content_optimization_proposals')
    orch.update_job_status(old,'APPROVAL_PENDING')
    yesterday=(datetime.now(timezone.utc)-timedelta(hours=25)).strftime('%Y-%m-%d %H:%M:%S UTC')
    db.execute('UPDATE workflow_jobs SET created_at=?,started_at=?,finished_at=? WHERE job_id=?',(yesterday,yesterday,yesterday,old))
    with patch.object(orch,'start_worker'):
        assert len(clock.check_and_trigger())==1
        assert clock.check_and_trigger()==[]
    new=db.fetch_one('SELECT * FROM workflow_jobs ORDER BY id DESC LIMIT 1')
    assert new['job_id']!=old
    assert json.loads(new['dependencies_json'])==['missing:opportunity_scoring']
    assert orch._fetch_next_executable_job() is None
    assert orch.get_job_status(new['job_id'])['status']=='BLOCKED'


def test_partial_attempt_is_on_schedule_cooldown(db):
    orch=worker(db);clock=scheduler(db,orch)
    job=orch.submit_job('gsc_ga4_sync');orch.update_job_status(job,'PARTIAL')
    assert not clock._should_run(next(s for s in DEFAULT_SCHEDULE if s['job_type']=='gsc_ga4_sync'))
