"""Distribution drafts/consent/receipts and GA4 attribution, offline only."""
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.parse import parse_qs,urlparse

import pytest
import requests

from connectors.distribution import DistributionConnections,CHANNELS
from connectors.ga4 import GA4Connector
from connectors.woocommerce_categories import digest
from core.automation_runtime import RuntimeStore
from core.config import settings
from services.distribution import DistributionEngine,DistributionAttribution,build_utm,traffic_bucket
from services.keyword_intelligence import SCOPES,parsed
from services.qa_pipeline import Advanced15LayerQAPipeline
from services.independent_reviewer import IndependentReviewer
from tests.test_41_groq_free_review import finish,transport
from tests.test_52_category_growth import native_fixture
from tests.test_53_keyword_intelligence import db,NOW,CAMERA,ANDROID,TPMS,VINFAST,PUMP,page,gsc

SOURCE='https://htd.net.vn/huong-dan-camera-hanh-trinh/'


@pytest.fixture(autouse=True)
def config(monkeypatch,tmp_path,db):
    monkeypatch.setattr(settings,'secrets_dir',tmp_path/'secrets')
    monkeypatch.setattr(settings,'app_secret_key','test-only-long-fernet-secret-for-distribution')
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq')
    monkeypatch.setattr(settings,'groq_free_review_mode',True)
    monkeypatch.setattr(settings,'groq_api_key','mock-free-key')
    monkeypatch.setattr(settings,'groq_model_name','openai/gpt-oss-120b')
    monkeypatch.setattr(settings,'qa_reviewer_model','')
    monkeypatch.setattr(settings,'qa_independent_review_required',True)
    monkeypatch.setattr(settings,'qa_independent_review_enabled',True)
    monkeypatch.setattr(settings,'writer_provider','ollama')
    RuntimeStore(db).set_state('RUNNING',False)


def seed(db,scope=CAMERA):
    paragraph='Khi lựa chọn thiết bị cho xe, người dùng cần đối chiếu thông tin có nguồn với nhu cầu sử dụng. Những thuộc tính chưa được xác nhận cần hỏi lại trước khi đưa ra quyết định. Hãy xem tài liệu sản phẩm, điều kiện phù hợp và cách thao tác để lựa chọn có cơ sở. '
    source=SOURCE if scope==CAMERA else scope.replace('/danh-muc-san-pham/','/huong-dan/')
    page(db,source,'Cách chọn '+SCOPES[scope]['name'],paragraph*9)
    page(db,scope,SCOPES[scope]['name'],paragraph*3)
    for code in ('D14','D15'):
        db.execute("INSERT INTO products (product_code,product_name,product_group,product_url,source_file,source_sheet) VALUES (?,?,?,?, 'test','sheet')",(code,code,SCOPES[scope]['roots'][0],'https://htd.net.vn/'+code.lower()+'/'))
        for value,status,cell in [('WiFi','VERIFIED','A1'),('999 tháng','NOT_VERIFIED','A2')]:
            db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES (?,'hardware','Kết nối',?,'test','sheet',?,?)",(code,value,cell,status))
    return DistributionEngine(db,now=NOW),source


def client(channel='facebook_page',account='page_one'):
    c=MagicMock()
    c.inspect_account.return_value={'verified':True,'data_mode':'MOCK','channel':channel,'account':account,
        'oauth_authorized':True,'publish_permission_verified':True,'scopes':CHANNELS[channel]['scopes']}
    return c


def connect(engine,channel='facebook_page',account='page_one'):
    c=client(channel,account)
    result=engine.connections.register_mock(channel,account,c,{'access_token':'mock-private-distribution-token'})
    assert result['status']=='CONNECTED',result
    return c


def item(engine,source=SOURCE,channel='facebook_page',**kw):
    return engine.create_campaign(CAMERA,source,channels=[channel],accounts={channel:'page_one'},**kw)['items'][0]


def ready(engine,p,native=False):
    _,content,context=engine._review_packet(p)
    assert finish(engine.db,transport(),content,SCOPES[CAMERA]['roots'][0],context)['status']=='PASS'
    qa=Advanced15LayerQAPipeline(engine.db)
    if not native:native_fixture(qa)
    engine.qa=qa;p=engine.run_qa(p['id'])
    assert p['state']=='READY_FOR_APPROVAL',p['qa']
    return p


def scheduled(engine,p):
    p=ready(engine,p)
    engine.approve(p['id'],actor='mock-approver',binding_hash=digest(engine._binding(p)),user_confirmed=True,action='MOCK_PUBLISH')
    engine.schedule(p['id']);p=engine.item(p['id'])
    engine.fixed_now=parsed(p['scheduled_at'])+timedelta(seconds=1)
    return p


def publisher(c,p):
    c.publish.return_value={'status':'PUBLISHED','external_id':'mock_post_1'}
    c.inspect_publication.return_value={'verified':True,'data_mode':'MOCK','status':'PUBLISHED','external_id':'mock_post_1',
        **{k:p[k] for k in ('channel','account','content_hash','destination_url')}}


@pytest.mark.parametrize('channel',list(CHANNELS))
def test_channel_detection_never_assumes_connection(channel,db):
    status=DistributionConnections(db,NOW).status(channel)
    assert status['status']==('NOT_CONNECTED' if CHANNELS[channel]['mock_publish'] else 'NOT_SUPPORTED')
    assert status['draft_supported'] and not status['live_publishing_supported']


def test_mock_connection_reuses_fernet_and_does_not_store_plain_credentials(db):
    engine,_=seed(db);connect(engine)
    row=db.fetch_one('SELECT * FROM distribution_channels')
    assert 'mock-private-distribution-token' not in json.dumps(row)
    path=settings.secrets_dir/'distribution'/row['secret_ref']
    assert path.exists() and b'mock-private-distribution-token' not in path.read_bytes()
    assert engine.connections.status('facebook_page')['data_mode']=='MOCK'


@pytest.mark.parametrize('fault',['account','permission','oauth','expiry','credential_changed','api_error'])
def test_capability_errors_and_expiry_are_not_connected(db,fault):
    engine,_=seed(db);c=client()
    if fault=='account':c.inspect_account.return_value['account']='wrong'
    elif fault=='permission':c.inspect_account.return_value['publish_permission_verified']=False
    elif fault=='oauth':c.inspect_account.return_value['oauth_authorized']=False
    elif fault=='api_error':c.inspect_account.side_effect=RuntimeError('mock-private-distribution-token')
    result=engine.connections.register_mock('facebook_page','page_one',c,{'access_token':'mock-private-distribution-token'})
    if fault=='expiry':
        db.execute("UPDATE distribution_channels SET expires_at='2000-01-01 00:00:00 UTC'");result=engine.connections.status('facebook_page')
    elif fault=='credential_changed':
        row=db.fetch_one('SELECT secret_ref FROM distribution_channels');engine.connections._store(row['secret_ref']).save_token({'access_token':'different'})
        result=engine.connections.status('facebook_page')
    assert result['status'] in ('ERROR','NOT_CONNECTED') and 'mock-private-distribution-token' not in json.dumps(result)
    c.publish.assert_not_called()


@pytest.mark.parametrize('channel',list(CHANNELS))
def test_utm_is_encoded_controlled_and_has_no_personal_data(db,channel):
    url=build_utm(CAMERA,channel,digest('campaign'),digest('content'))
    q=parse_qs(urlparse(url).query)
    assert set(q)=={'utm_source','utm_medium','utm_campaign','utm_content'}
    assert q['utm_source']==[CHANNELS[channel]['source']] and '@' not in url
    assert q['utm_campaign'][0].startswith('htd_') and 'actor' not in url


@pytest.mark.parametrize('destination',[CAMERA+'?email=user@example.test','https://other.example/x/','http://htd.net.vn/x/','https://htd.net.vn@evil.example/x/'])
def test_utm_rejects_existing_personal_query_or_external_destination(destination):
    with pytest.raises(ValueError):build_utm(destination,'facebook_page',digest('c'),digest('i'))


def test_freeform_person_name_or_email_cannot_be_utm_identifier():
    with pytest.raises(ValueError):build_utm(CAMERA,'email','user@example.test','name')


@pytest.mark.parametrize('scope',[CAMERA,ANDROID,PUMP,VINFAST,TPMS])
def test_five_scopes_repurpose_seven_distinct_drafts_with_verified_facts(db,scope):
    engine,source=seed(db,scope);campaign=engine.create_campaign(scope,source)
    assert len(campaign['items'])==7 and len({p['content_hash'] for p in campaign['items']})==7
    for p in campaign['items']:
        assert p['state']=='DRAFT' and '999 tháng' not in json.dumps(p['payload'],ensure_ascii=False)
        assert p['metadata']['source_url']==source and p['metadata']['audience'] and p['metadata']['search_intent']
        assert p['metadata']['fact_references'] and p['destination_url'].startswith(scope+'?utm_')
    assert not db.fetch_all('SELECT * FROM article_drafts') and not db.fetch_all('SELECT * FROM seo_tasks')


@pytest.mark.parametrize('horizon',[7,14,30])
def test_campaign_calendar_is_idempotent_and_never_a_runtime_schedule(db,horizon):
    engine,source=seed(db);a=engine.create_campaign(CAMERA,source,horizon=horizon);b=engine.create_campaign(CAMERA,source,horizon=horizon)
    assert a['id']==b['id'] and len(db.fetch_all('SELECT * FROM distribution_campaigns'))==1
    assert all(not r['execution_enabled'] and r['approval_status']=='PENDING' for r in a['calendar'])
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def test_missing_source_or_unverified_facts_never_create_campaign(db):
    engine,_=seed(db);db.execute("UPDATE product_facts SET verification_status='NOT_VERIFIED'")
    with pytest.raises(ValueError,match='VERIFIED_PRODUCT'):item(engine)
    assert not db.fetch_all('SELECT * FROM distribution_campaigns')


@pytest.mark.parametrize('channel',['youtube','tiktok','email','facebook_group','partner'])
def test_missing_media_consent_or_agreement_stays_pending(db,channel):
    engine,_=seed(db);p=item(engine,channel=channel)
    result=engine.run_qa(p['id'])
    assert result['state']=='QA_PENDING' and result['qa']['status']=='NOT_VERIFIED'
    assert not db.fetch_all('SELECT * FROM qa_evaluations')


def test_complete_native_qa_packet_and_independent_review_are_required(db):
    engine,_=seed(db);connect(engine);p=ready(engine,item(engine),native=True)
    assert len(p['qa']['layers'])==15 and p['qa']['layers']['INDEPENDENT_REVIEW']['status']=='PASS'
    assert p['qa']['layers']['POST_DEPLOYMENT']['status']=='NOT_APPLICABLE'
    assert p['qa']['payload_hash']==p['content_hash']


def test_partial_review_cannot_be_used_as_content_plan_or_publish_consent(db):
    engine,_=seed(db);connect(engine);p=item(engine)
    qa=Advanced15LayerQAPipeline(db,IndependentReviewer(db,transport()));native_fixture(qa);engine.qa=qa
    p=engine.run_qa(p['id']);assert p['state']=='QA_PENDING'
    with pytest.raises(PermissionError):engine.approve(p['id'],actor='plan-approver',binding_hash='plan-hash',user_confirmed=True)
    assert not db.fetch_all('SELECT * FROM approval_queue')


@pytest.mark.parametrize('fault',['missing_consent','wrong_hash','no_actor','account','content','destination','time','expiry','qa14','qa15'])
def test_approval_is_scoped_to_account_content_destination_time_and_full_proof(db,fault):
    engine,_=seed(db);connect(engine);p=ready(engine,item(engine));binding=digest(engine._binding(p))
    if fault=='account':db.execute("UPDATE distribution_items SET account='another'")
    elif fault=='content':db.execute("UPDATE distribution_items SET content_hash='changed'")
    elif fault=='destination':db.execute("UPDATE distribution_items SET destination_url='https://htd.net.vn/another/'")
    elif fault=='time':db.execute("UPDATE distribution_items SET scheduled_at='2026-11-14 10:00:00 UTC'")
    elif fault=='qa14':db.execute("UPDATE qa_layer_results SET status='PENDING' WHERE layer_num=14")
    elif fault=='qa15':db.execute("UPDATE qa_layer_results SET status='PASS' WHERE layer_num=15")
    with pytest.raises((ValueError,PermissionError)):
        engine.approve(p['id'],actor='' if fault=='no_actor' else 'test',binding_hash='wrong' if fault=='wrong_hash' else binding,user_confirmed=fault!='missing_consent',ttl_seconds=1 if fault=='expiry' else 86400,action='MOCK_PUBLISH')


def test_manual_export_approval_never_authorizes_mock_or_live_publish(db):
    engine,_=seed(db);c=connect(engine);p=ready(engine,item(engine))
    engine.approve(p['id'],actor='test',binding_hash=digest(engine._binding(p)),user_confirmed=True,action='MANUAL_EXPORT')
    engine.schedule(p['id']);engine.fixed_now=parsed(p['scheduled_at'])+timedelta(seconds=1)
    with pytest.raises(PermissionError):engine.publish_mock(p['id'],c)
    c.publish.assert_not_called()


def test_mock_delivery_has_fenced_receipt_and_no_real_traffic(db):
    engine,_=seed(db);c=connect(engine);p=scheduled(engine,item(engine));publisher(c,p)
    result=engine.publish_mock(p['id'],c)
    assert result['status']=='VERIFIED' and not result['receipt']['real_traffic_generated']
    assert not result['receipt']['live_publication_verified'] and result['data_mode']=='MOCK'
    assert engine.publish_mock(p['id'],c)['from_cache'] and c.publish.call_count==1
    states=[r['state'] for r in json.loads(engine.item(p['id'])['history_json'])]
    for state in ('DRAFT','QA_PENDING','QA_PASSED','READY_FOR_APPROVAL','APPROVED','SCHEDULED','PUBLISHED','VERIFIED'):assert state in states
    assert not db.fetch_all('SELECT * FROM distribution_attribution_snapshots')


@pytest.mark.parametrize('fault',['timeout','ambiguous','pending_verification','api_failure'])
def test_api_failure_and_unknown_receipt_never_retry_blindly(db,fault):
    engine,_=seed(db);c=connect(engine);p=scheduled(engine,item(engine));publisher(c,p)
    if fault=='timeout':c.publish.side_effect=requests.Timeout('mock-private-distribution-token')
    elif fault=='ambiguous':c.publish.return_value={}
    elif fault=='pending_verification':c.inspect_publication.return_value['status']='PENDING'
    else:c.publish.return_value={'status':'FAILED','http_status':403}
    result=engine.publish_mock(p['id'],c)
    assert result['status']==('FAILED' if fault=='api_failure' else 'NEEDS_RECONCILIATION')
    engine.publish_mock(p['id'],c);assert c.publish.call_count==1
    if fault!='api_failure':
        publisher(c,p);assert engine.reconcile_mock(result['receipt_id'],c)['status']=='VERIFIED'
        assert c.publish.call_count==1
    assert 'mock-private-distribution-token' not in db.fetch_one('SELECT error FROM distribution_receipts')['error']


@pytest.mark.parametrize('mode',['PAUSED','STOPPED'])
def test_pause_and_stop_never_execute_scheduled_content(db,mode):
    engine,_=seed(db);c=connect(engine);p=scheduled(engine,item(engine));publisher(c,p)
    RuntimeStore(db).set_state(mode,False)
    assert engine.run_due_mock({'facebook_page':c})==[]
    with pytest.raises(PermissionError):engine.publish_mock(p['id'],c)
    c.publish.assert_not_called()


def test_account_mismatch_is_blocked_before_external_action(db):
    engine,_=seed(db);connect(engine);p=scheduled(engine,item(engine));wrong=client(account='another')
    with pytest.raises(PermissionError):engine.publish_mock(p['id'],wrong)
    wrong.publish.assert_not_called()


def test_no_real_http_or_smtp_client_can_be_used(db):
    engine,_=seed(db);connect(engine);p=scheduled(engine,item(engine))
    with pytest.raises(PermissionError):engine.publish_mock(p['id'],requests)
    with pytest.raises(PermissionError):engine.publish_mock(p['id'],MagicMock(wraps=requests))


def test_worker_restart_does_not_duplicate_or_register_core_jobs(db):
    engine,_=seed(db);c=connect(engine);p=scheduled(engine,item(engine));publisher(c,p)
    assert engine.run_due_mock({'facebook_page':c})[0]['status']=='VERIFIED'
    restarted=DistributionEngine(db,now=engine.now)
    assert restarted.run_due_mock({'facebook_page':c})==[] and c.publish.call_count==1
    assert not db.fetch_all('SELECT * FROM workflow_jobs')


def ga4_body(day='20261111',*,source='google',medium='organic',group='Organic Search',campaign='(organic)',content='(not set)',sessions=10,events=2):
    dims=['date','sessionSource','sessionMedium','sessionCampaignName','sessionManualAdContent','landingPagePlusQueryString','sessionDefaultChannelGroup']
    vals=[day,source,medium,campaign,content,'/danh-muc-san-pham/camera-hanh-trinh-o-to/',group]
    return {'dimensionHeaders':[{'name':d} for d in dims],'metricHeaders':[{'name':m} for m in ('sessions','engagedSessions','keyEvents')],
        'rows':[{'dimensionValues':[{'value':v} for v in vals],'metricValues':[{'value':str(v)} for v in (sessions,5,events)]}],'rowCount':1}


@pytest.mark.parametrize('source,medium,group,expected',[
    ('google','organic','Organic Search','ORGANIC_GOOGLE_SEARCH'),('bing','organic','Organic Search','OTHER_ORGANIC_SEARCH'),
    ('facebook','social','Organic Social','ORGANIC_SOCIAL'),('youtube','organic_video','Organic Video','ORGANIC_VIDEO'),
    ('partner','referral','Referral','REFERRAL'),('newsletter','email','Email','EMAIL'),
    ('(direct)','(none)','Direct','DIRECT'),('facebook','social','Paid Social','PAID'),('google','cpc','Paid Search','PAID')])
def test_ga4_channels_are_not_social_equals_google_organic(source,medium,group,expected):
    assert traffic_bucket({'source':source,'medium':medium,'channel_group':group})==expected


def test_attribution_retries_overlap_and_late_corrections_never_double_count(db):
    cache=DistributionAttribution(db);body=ga4_body()
    a=cache.cache_report('12345',body,'2026-11-11','2026-11-11',data_label='MOCK',key_events_configured=True,captured_at='2026-11-12 01:00:00 UTC')
    assert a==cache.cache_report('12345',body,'2026-11-11','2026-11-11',data_label='MOCK',key_events_configured=True)
    later=ga4_body(sessions=20)
    cache.cache_report('12345',later,'2026-11-10','2026-11-11',data_label='MOCK',key_events_configured=True,captured_at='2026-11-12 02:00:00 UTC')
    report=cache.report('12345','2026-11-10','2026-11-11',data_label='MOCK')
    assert report['sessions_total']==20 and report['organic_google_sessions']==20 and report['traffic_generated'] is False
    assert len(db.fetch_all('SELECT * FROM distribution_attribution_snapshots'))==2


def test_missing_ga4_days_events_and_labels_remain_unknown(db):
    cache=DistributionAttribution(db);cache.cache_report('12345',ga4_body(),'2026-11-11','2026-11-11',data_label='MOCK')
    report=cache.report('12345','2026-11-11','2026-11-11',data_label='MOCK')
    assert report['traffic_types']['ORGANIC_GOOGLE_SEARCH']['key_events'] is None
    assert cache.report('12345','2026-11-10','2026-11-11',data_label='MOCK')['sessions_total'] is None
    assert cache.report('12345','2026-11-11','2026-11-11',data_label='LIVE')['sessions_total'] is None
    assert cache.report('different','2026-11-11','2026-11-11',data_label='MOCK')['sessions_total'] is None


@pytest.mark.parametrize('fault',['missing_dimension','truncated','api_error','sampled','thresholded','negative','duplicate'])
def test_invalid_or_organic_only_ga4_cannot_become_campaign_success(db,fault):
    body=ga4_body()
    if fault=='missing_dimension':body['dimensionHeaders'].pop();body['rows'][0]['dimensionValues'].pop()
    elif fault=='truncated':body['rowCount']=2
    elif fault=='api_error':body['error']={'message':'private'}
    elif fault=='sampled':body['metadata']={'samplingMetadatas':[{}]}
    elif fault=='thresholded':body['metadata']={'subjectToThresholding':True}
    elif fault=='negative':body['rows'][0]['metricValues'][0]['value']='-1'
    else:body['rows']*=2;body['rowCount']=2
    with pytest.raises(ValueError):DistributionAttribution(db).cache_report('12345',body,'2026-11-11','2026-11-11',data_label='MOCK')
    assert not db.fetch_all('SELECT * FROM distribution_attribution_snapshots')


def test_campaign_filter_uses_session_campaign_without_claiming_causal_growth(db):
    cache=DistributionAttribution(db)
    cache.cache_report('12345',ga4_body(source='facebook',medium='social',group='Organic Social',campaign='htd_test'),'2026-11-11','2026-11-11',data_label='MOCK')
    report=cache.report('12345','2026-11-11','2026-11-11',data_label='MOCK',campaign_name='htd_test')
    assert report['traffic_types']['ORGANIC_SOCIAL']['sessions']==10 and report['organic_google_sessions'] is None
    assert report['attribution_scope']=='SESSION_SOURCE_REPORT_NOT_CAUSAL_LIFT'
    assert cache.report('12345','2026-11-11','2026-11-11',data_label='MOCK',campaign_name='other')['sessions_total']==0


def test_repurposing_uses_actual_article_topic_and_verified_facts(db):
    engine,_=seed(db)
    p=item(engine)
    assert 'Chủ đề tài liệu: Cách chọn '+SCOPES[CAMERA]['name'] in p['payload']['post']
    assert '999 tháng' not in p['payload']['post']


def test_fractional_key_events_are_preserved_without_rounding(db):
    cache=DistributionAttribution(db)
    cache.cache_report('12345',ga4_body(events=1.5),'2026-11-11','2026-11-11',data_label='MOCK',key_events_configured=True)
    report=cache.report('12345','2026-11-11','2026-11-11',data_label='MOCK')
    assert report['traffic_types']['ORGANIC_GOOGLE_SEARCH']['key_events']==1.5


def test_empty_channels_and_invalid_metadata_are_rejected(db):
    engine,_=seed(db)
    with pytest.raises(ValueError,match='CHANNELS'):engine.create_campaign(CAMERA,SOURCE,channels=[])
    with pytest.raises(ValueError,match='METADATA'):engine.create_campaign(CAMERA,SOURCE,policies={'email':'unverified'})
    assert not db.fetch_all('SELECT * FROM distribution_campaigns')


def test_attribution_corruption_is_not_reported_as_real_traffic(db):
    cache=DistributionAttribution(db)
    id=cache.cache_report('12345',ga4_body(),'2026-11-11','2026-11-11',data_label='MOCK',captured_at='2026-11-12T18:00:00+07:00')
    row=db.fetch_one('SELECT * FROM distribution_attribution_snapshots WHERE id=?',(id,))
    assert row['captured_at']=='2026-11-12 11:00:00 UTC'
    report=json.loads(row['report_json']);report['rows'][0]['sessions']=999999
    db.execute('UPDATE distribution_attribution_snapshots SET report_json=? WHERE id=?',(json.dumps(report),id))
    report=cache.report('12345','2026-11-11','2026-11-11',data_label='MOCK')
    assert report['sessions_total'] is None and report['missing_days']==['2026-11-11']


def test_secret_like_api_exception_is_not_persisted(db):
    engine,_=seed(db);c=client();c.inspect_account.side_effect=ValueError('PRIVATE_SECRET_TOKEN')
    result=engine.connections.register_mock('facebook_page','page_one',c,{'access_token':'mock-secret'})
    assert result['status']=='ERROR'
    assert 'PRIVATE_SECRET_TOKEN' not in json.dumps(result)


@pytest.mark.parametrize('channel',['email','facebook_group','partner'])
def test_permission_attestation_must_match_account_and_expiry(db,channel):
    engine,_=seed(db)
    field={'email':'consent_list_hash','facebook_group':'group_permission_hash','partner':'agreement_hash'}[channel]
    permission={'authorized':True,'verified_by':'mock-owner',field:digest('synthetic-consent'),'account':'wrong',
                'verified_at':(NOW-timedelta(days=1)).isoformat(),'expires_at':(NOW+timedelta(days=1)).isoformat()}
    p=item(engine,channel=channel,policies={channel:permission})
    with pytest.raises(PermissionError,match='SCOPE_OR_EXPIRY'):engine._policy_guard(p)
    p['metadata']['policy']['account']='page_one'
    p['metadata']['policy']['expires_at']=(NOW-timedelta(seconds=1)).isoformat()
    with pytest.raises(PermissionError,match='SCOPE_OR_EXPIRY'):engine._policy_guard(p)


def test_lease_contention_and_expired_approval_never_publish(db):
    engine,_=seed(db);c=connect(engine);p=scheduled(engine,item(engine));publisher(c,p)
    store=RuntimeStore(db)
    assert store.acquire('distribution:'+p['id'],'other-worker',120)
    with pytest.raises(PermissionError,match='OWNED'):engine.publish_mock(p['id'],c)
    c.publish.assert_not_called()
    store.release('distribution:'+p['id'],'other-worker')
    engine.fixed_now=NOW+timedelta(days=2)
    with pytest.raises(PermissionError):engine.publish_mock(p['id'],c)
    c.publish.assert_not_called()
    assert not db.fetch_all('SELECT * FROM distribution_receipts')


def test_readback_content_mismatch_cannot_be_verified_or_republished(db):
    engine,_=seed(db);c=connect(engine);p=scheduled(engine,item(engine));publisher(c,p)
    c.inspect_publication.return_value['content_hash']=digest('other-content')
    assert engine.publish_mock(p['id'],c)['status']=='NEEDS_RECONCILIATION'
    assert engine.publish_mock(p['id'],c)['from_cache']
    c.publish.assert_called_once()


def test_due_runner_is_bounded_and_isolates_preflight_failure(db):
    engine,_=seed(db);connect(engine);p=scheduled(engine,item(engine))
    c=client(account='wrong')
    results=engine.run_due_mock({'facebook_page':c})
    assert results[0]['status']=='BLOCKED' and len(results)==1
    c.publish.assert_not_called()
    assert not db.fetch_all('SELECT * FROM distribution_receipts')
    with pytest.raises(ValueError):engine.run_due_mock({'facebook_page':c},limit=0)


def test_additive_migration_preserves_campaigns_and_private_history(db):
    engine,_=seed(db);c=engine.create_campaign(CAMERA,SOURCE)
    db.init_db();db.init_db()
    assert engine.campaign(c['id'])['id']==c['id']
    assert db.fetch_one('PRAGMA integrity_check')['integrity_check']=='ok' and not db.fetch_all('PRAGMA foreign_key_check')


@pytest.mark.parametrize('with_data',[False,True])
def test_distribution_ui_renders_without_live_clients_or_workers(db,monkeypatch,with_data):
    from streamlit.testing.v1 import AppTest
    import core.db
    monkeypatch.setattr(core.db,'db_manager',db)
    if with_data:
        engine,_=seed(db);engine.create_campaign(CAMERA,SOURCE,data_label='LIVE')
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No traffic/API')),patch('core.orchestrator.orchestrator.start_worker') as worker:
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/13_SEO_Growth_Center.py')).run(timeout=8)
        assert not ui.exception,[e.message for e in ui.exception]
        assert {'Distribution Overview','Channel Connections','Content Repurposing','Campaign Calendar','Approval Queue','UTM Builder','Traffic Attribution','Publishing Receipts'}<={t.label for t in ui.tabs}
    worker.assert_not_called()
