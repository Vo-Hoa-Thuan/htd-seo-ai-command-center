"""Private SQLite and cached/mock measurement; no public operations."""
import json
from datetime import datetime,date,timedelta,timezone
from pathlib import Path
from unittest.mock import MagicMock,patch
import pytest
from tests.test_53_keyword_intelligence import db,gsc,CAMERA,ANDROID,TPMS,VINFAST,PUMP
from tests.test_55_distribution import ga4_body
from services.growth_measurement import GrowthMeasurement,KINDS
from services.distribution import DistributionAttribution
from services.ai_search import AISearchGrowth
from connectors.woocommerce_categories import digest

CLOCK=datetime(2026,11,13,12,tzinfo=timezone.utc)

def seed(db,scope=CAMERA,impressions=100):
    gsc(db,url=scope,end=date(2026,11,12),days=4,impressions=impressions)
    db.execute('UPDATE sync_day_coverage SET completed_at=?',(CLOCK.isoformat(),))
    for day in ('20261109','20261110','20261111','20261112'):
        body=ga4_body(day,source='facebook',medium='social',group='Organic Social')
        body['rows'][0]['dimensionValues'][5]['value']=scope.replace('https://htd.net.vn','')
        iso=datetime.strptime(day,'%Y%m%d').date().isoformat()
        DistributionAttribution(db).cache_report('12345',body,iso,iso,data_label='MOCK',captured_at=CLOCK.isoformat(),key_events_configured=True)
    e=GrowthMeasurement(db,CLOCK)
    return e,e.baseline(scope,'2026-11-09','2026-11-10',label='MOCK'),e.baseline(scope,'2026-11-11','2026-11-12',label='MOCK')

@pytest.mark.parametrize('scope',[CAMERA,ANDROID,TPMS,VINFAST,PUMP])
def test_missing_baseline_has_unknown_metrics_and_hold(db,scope):
    e=GrowthMeasurement(db,CLOCK);a=e.baseline(scope,'2026-11-09','2026-11-10',label='MOCK');b=e.baseline(scope,'2026-11-11','2026-11-12',label='MOCK')
    r=e.compare(a['id'],b['id'])
    assert a['gsc']['metrics'] is None and a['ga4']['traffic']=={}
    assert r['confidence']=='LOW' and r['recommendations'][0]['action']=='HOLD'

@pytest.mark.parametrize('sample',[1,2,3,4,5,30])
def test_low_samples_do_not_generate_strong_conclusions(db,sample):
    e,a,b=seed(db,impressions=sample);r=e.compare(a['id'],b['id'])
    assert r['confidence']=='LOW' and 'LOW_SAMPLE_MIN_100_IMPRESSIONS_PER_WINDOW' in r['warnings']
    assert not r['signals']

def test_click_sessions_separation_and_weighted_trends(db):
    e,a,b=seed(db);r=e.compare(a['id'],b['id'])
    assert a['gsc']['metrics']['clicks']==2 and a['ga4']['traffic']['ORGANIC_SOCIAL']['sessions']==20
    assert 'ORGANIC_GOOGLE_SEARCH' not in a['ga4']['traffic']
    assert r['trends']['impressions']['delta']==100 and r['trends']['impressions']['relative_change']==1
    assert not r['causal_claim'] and r['design']=='OBSERVATIONAL_BEFORE_AFTER_NOT_AB_TEST'

@pytest.mark.parametrize('field,value',[('device','mobile'),('country','VNM'),('search_type','image')])
def test_unsupported_segments_never_invent_data(db,field,value):
    with pytest.raises(ValueError,match='SEGMENT'):GrowthMeasurement(db,CLOCK).baseline(CAMERA,'2026-11-09','2026-11-10',**{field:value})

@pytest.mark.parametrize('start,end',[('2026-11-10','2026-11-09'),('2026-11-13','2026-11-13'),('2026-01-01','2026-11-01')])
def test_window_validation(db,start,end):
    with pytest.raises(ValueError):GrowthMeasurement(db,CLOCK).baseline(CAMERA,start,end)

def test_alignment_and_scope_rejected(db):
    e,a,b=seed(db)
    short=e.baseline(CAMERA,'2026-11-12','2026-11-12',label='MOCK')
    with pytest.raises(ValueError,match='UNALIGNED'):e.compare(a['id'],short['id'])
    with pytest.raises(ValueError,match='UNALIGNED'):e.compare(a['id'],a['id'])
    other=e.baseline(CAMERA,'2026-11-11','2026-11-12',cluster='camera',label='MOCK')
    with pytest.raises(ValueError,match='SCOPE'):e.compare(a['id'],other['id'])

def test_stale_data_and_hash_tampering(db):
    e,a,b=seed(db);db.execute("UPDATE sync_day_coverage SET completed_at='2026-01-01 00:00:00 UTC'")
    stale=e.baseline(CAMERA,'2026-11-11','2026-11-12',label='MOCK')
    assert stale['gsc']['status']=='STALE' and e.compare(a['id'],stale['id'])['confidence']=='LOW'
    db.execute("UPDATE growth_baselines SET payload_json='{}' WHERE id=?",(a['id'],))
    with pytest.raises(ValueError,match='HASH'):e.get_baseline(a['id'])

def test_confounders_lower_confidence_without_causal_claim(db):
    e,a,b=seed(db);r=e.compare(a['id'],b['id'],['Seasonal promotion','Algorithm update'])
    assert r['confidence']=='LOW' and not r['causal_claim']
    assert 'Algorithm update' in r['warnings']
    assert all(x['approval_requirement']=='REQUIRED_SEPARATELY' and not x['execute_authorized'] for x in r['recommendations'])

def test_idempotency_and_attribution_deduplication(db):
    e,a,b=seed(db)
    assert e.baseline(CAMERA,'2026-11-11','2026-11-12',label='MOCK')['id']==b['id']
    assert e.compare(a['id'],b['id'])['id']==e.compare(a['id'],b['id'])['id']
    assert db.fetch_one('SELECT count(*) AS n FROM growth_comparisons')['n']==1
    assert b['ga4']['traffic']['ORGANIC_SOCIAL']['sessions']==20
    assert not db.fetch_all('SELECT * FROM workflow_jobs')

@pytest.mark.parametrize('kind',KINDS)
def test_experiment_types_need_own_approval_and_receipt(db,kind):
    e,a,b=seed(db);p=e.create_experiment(a['id'],kind,'Improve relevance','Proposed reviewed change','2026-11-11','2026-11-12')
    assert p['state']=='DRAFT' and not p['receipt']
    with pytest.raises(PermissionError):e.evaluate(p['id'],b['id'])
    with pytest.raises(PermissionError):e.attach_mock_receipt(p['id'],MagicMock())
    with pytest.raises(PermissionError):e.approve(p['id'],'tester',(CLOCK+timedelta(days=1)).isoformat())

def experiment(db):
    e,a,b=seed(db);p=e.create_experiment(a['id'],'SEO_TITLE','Improve relevance','A new title','2026-11-11','2026-11-12')
    e.approve(p['id'],'mock-owner',(CLOCK+timedelta(days=1)).isoformat(),True)
    c=MagicMock();c.read_deployment.return_value={'verified':True,'data_mode':'MOCK','experiment_hash':p['id'],'target_url':CAMERA,'deployed_at':'2026-11-11 10:00:00 UTC','deployment_approval_reference':'separate-mock-deploy-consent'}
    return e,p,b,c

def test_complete_mock_receipt_and_outcome_are_idempotent(db):
    e,p,b,c=experiment(db);assert e.attach_mock_receipt(p['id'],c)['state']=='MEASURING'
    e.attach_mock_receipt(p['id'],c);c.read_deployment.assert_called_once()
    r=e.evaluate(p['id'],b['id'],['Other changes possible'])
    assert not r['causal_claim'] and e.experiment(p['id'])['state']=='MEASURED'
    assert e.evaluate(p['id'],b['id'],['Other changes possible'])==r

@pytest.mark.parametrize('fault',['verified','hash','target','mode','approval','time','expiry'])
def test_bad_receipt_or_expiry_blocks_measurement(db,fault):
    e,p,b,c=experiment(db);proof=c.read_deployment.return_value
    key={'verified':'verified','hash':'experiment_hash','target':'target_url','mode':'data_mode','approval':'deployment_approval_reference','time':'deployed_at'}.get(fault)
    if key:proof[key]=False if fault=='verified' else ''
    else:e.now=CLOCK+timedelta(days=2)
    with pytest.raises((ValueError,PermissionError)):e.attach_mock_receipt(p['id'],c)
    assert not e.experiment(p['id'])['receipt']

def test_ai_observations_not_conversions_or_ai_mode(db):
    e,a,b=seed(db)
    AISearchGrowth(db,now=CLOCK).ingest_mock(CAMERA,'camera hành trình',state='UNKNOWN',observed='2026-11-11 10:00:00 UTC')
    fresh=e.baseline(CAMERA,'2026-11-11','2026-11-12',label='MOCK')
    assert fresh['integration']['ai_overviews'] and fresh['integration']['ai_mode']=='NOT_SUPPORTED'
    assert fresh['integration']['ai_conversion_attribution']=='UNKNOWN_NOT_MEASURED'

@pytest.mark.parametrize('fault',['hash','window','real_client'])
def test_receipt_and_window_guards(db,fault):
    e,p,b,c=experiment(db)
    if fault=='real_client':
        with pytest.raises(PermissionError):e.attach_mock_receipt(p['id'],object())
        return
    e.attach_mock_receipt(p['id'],c)
    if fault=='hash':
        db.execute("UPDATE growth_experiments SET receipt_json='{}' WHERE id=?",(p['id'],))
        with pytest.raises(PermissionError):e.evaluate(p['id'],b['id'])
    else:
        wrong=e.baseline(CAMERA,'2026-11-12','2026-11-12',label='MOCK')
        with pytest.raises(ValueError,match='WINDOW'):e.evaluate(p['id'],wrong['id'])


def test_decay_loss_and_replanning_are_proposals_only(db):
    e,a,b=seed(db)
    rows=db.fetch_all("SELECT * FROM source_daily_metrics WHERE source='GSC'")
    for row in rows:
        value=json.loads(row['row_json']);value['clicks']=10 if value['metric_date']<='2026-11-10' else 0
        db.execute('UPDATE source_daily_metrics SET row_json=? WHERE source=? AND scope=? AND data_label=? AND metric_date=? AND entity_key=?',(json.dumps(value),row['source'],row['scope'],row['data_label'],row['metric_date'],row['entity_key']))
    a=e.baseline(CAMERA,'2026-11-09','2026-11-10',label='MOCK');b=e.baseline(CAMERA,'2026-11-11','2026-11-12',label='MOCK');r=e.compare(a['id'],b['id'])
    assert {'CLICKS_DECREASE','CONTENT_DECAY_RISK','LANDING_TRAFFIC_LOSS'}<=set(r['signals'])
    assert {'UPDATE','LINK','INVESTIGATE'}<={p['action'] for p in r['recommendations']}


def test_zero_ga4_days_replace_old_reports_without_fabricating_missing(db):
    e,a,b=seed(db)
    for day in ('2026-11-11','2026-11-12'):
        body=ga4_body(day.replace('-',''));body['rows']=[];body['rowCount']=0
        DistributionAttribution(db).cache_report('12345',body,day,day,data_label='MOCK',captured_at=(CLOCK+timedelta(seconds=1)).isoformat())
    e.now=CLOCK+timedelta(seconds=2)
    zero=e.baseline(CAMERA,'2026-11-11','2026-11-12',label='MOCK')
    assert zero['ga4']['traffic']=={} and zero['ga4']['freshness']=='FRESH'
    r=e.compare(a['id'],zero['id'])
    assert r['traffic_trends']['ORGANIC_SOCIAL']['sessions_delta']==-20


def test_one_stale_coverage_day_cannot_be_masked_by_fresh_day(db):
    e,a,b=seed(db)
    db.execute("UPDATE sync_day_coverage SET completed_at='2026-01-01 00:00:00 UTC' WHERE metric_date='2026-11-11'")
    assert e.baseline(CAMERA,'2026-11-11','2026-11-12',label='MOCK')['gsc']['status']=='STALE'


def test_future_receipt_and_wrong_duration_are_rejected(db):
    e,p,b,c=experiment(db)
    with pytest.raises(ValueError):e.create_experiment(p['baseline_id'],'FAQ','Hypothesis','Change','2026-11-11','2026-11-11')
    e.now=datetime(2026,11,11,9,tzinfo=timezone.utc)
    with pytest.raises(ValueError,match='RECEIPT'):e.attach_mock_receipt(p['id'],c)


def test_migration_preserves_records_and_policy_tables(db):
    e,a,b=seed(db);db.init_db();db.init_db()
    assert e.get_baseline(a['id'])['id']==a['id']
    assert db.fetch_one('PRAGMA integrity_check')['integrity_check']=='ok' and not db.fetch_all('PRAGMA foreign_key_check')
    assert not db.fetch_all('SELECT * FROM approval_queue') and not db.fetch_all('SELECT * FROM article_drafts')

@pytest.mark.parametrize('with_data',[False,True])
def test_growth_ui_no_network_or_worker(db,monkeypatch,with_data):
    import core.db
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(core.db,'db_manager',db)
    if with_data:
        e,a,b=seed(db);e.compare(a['id'],b['id'])
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No API')),patch('core.orchestrator.orchestrator.start_worker') as worker:
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/13_SEO_Growth_Center.py')).run(timeout=12)
        assert not ui.exception,[x.message for x in ui.exception]
        assert {'Growth Dashboard','Baseline Comparison','SEO Experiments','Traffic Trends','Conversion Overview','Growth Recommendations','Evidence & Confidence'}<={x.label for x in ui.tabs}
    worker.assert_not_called()
