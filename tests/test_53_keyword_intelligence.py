"""Keyword evidence and draft plans: private SQLite, no HTTP/AI/CMS calls."""
import json
from collections import Counter
from datetime import datetime,timedelta,timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from core.config import settings
from core.db import DatabaseManager
from connectors.woocommerce_categories import digest
from services.content_matcher import ContentMatcherService
from services.incremental_sync import IncrementalSync,gsc_scope,ga4_scope
from services.internal_links import InternalLinkService
from services.keyword_intelligence import KeywordIntelligence,SCOPES,scope_for,parsed

NOW=datetime(2026,11,12,12,tzinfo=timezone.utc)
CAMERA,ANDROID,TPMS,VINFAST,PUMP=list(SCOPES)
GUIDE='https://htd.net.vn/camera-hanh-trinh-4k/'


@pytest.fixture
def db(tmp_path,monkeypatch):
    db=DatabaseManager(tmp_path/'keywords.db');db.init_db()
    monkeypatch.setattr(settings,'gsc_site_url','https://htd.net.vn/')
    monkeypatch.setattr(settings,'ga4_property_id','12345')
    monkeypatch.setattr(settings,'autonomous_daily_article_limit',3)
    return db


def page(db,url,title,body='D14 thông tin được xác minh.',*,status=200,stamp='2026-11-11 12:00:00 UTC',canonical=None):
    path='/'+url.split('htd.net.vn/',1)[-1]
    db.execute('INSERT INTO crawled_pages (url,normalized_url,canonical_path,http_status,title,body_text,canonical_url,crawled_at) VALUES (?,?,?,?,?,?,?,?)',
        (url,url,path,status,title,body,canonical or url,stamp))
    db.execute('INSERT OR IGNORE INTO sitemap_urls (url,normalized_url,canonical_path) VALUES (?,?,?)',(url,url,path))


def gsc(db,query='camera hành trình 4K',url=GUIDE,*,label='MOCK',days=56,end=None,impressions=100,clicks=1,position=6,scope=None):
    end=end or NOW.date()-timedelta(days=1);start=end-timedelta(days=days-1)
    rows=[]
    for n in range(days):
        day=start+timedelta(days=n)
        rows.append({'metric_date':day.isoformat(),'query':query,'page_url':url,'clicks':clicks,
            'impressions':impressions if n>=days//2 else impressions//2,'ctr':.01,'average_position':position})
    store=IncrementalSync(db,'GSC',scope or gsc_scope('https://htd.net.vn/'),label)
    # Multiple keywords at one range must be committed together. This helper
    # retains existing rows so the real replace/upsert behavior is exercised.
    old=store.rows_for_window(start.isoformat(),end.isoformat()) or []
    old=[r for r in old if not (r['query']==query and r['page_url']==url)]
    store.commit(start.isoformat(),end.isoformat(),old+rows)
    return store


def ga4(db,url=GUIDE,*,label='MOCK',sessions=10,events=1):
    day=NOW.date()-timedelta(days=1)
    IncrementalSync(db,'GA4',ga4_scope('12345'),label).commit(day.isoformat(),day.isoformat(),[
        {'metric_date':day.isoformat(),'landing_page_path':'/'+url.split('htd.net.vn/',1)[-1],
         'sessions':sessions,'key_events':events,'engaged_sessions':5,'engagement_rate':.5,'channel_group':'Organic Search'}])


def serp(db,keyword='camera hành trình 4K',*,label='MOCK',expired=False,verified=True,provider='serpapi',results=None):
    body={'verified':verified,'provider':provider,'data_label':label,'keyword':keyword,
        'results':results if results is not None else [{'url':'https://competitor.example/camera/','position':1,'title':'Camera guide'}]}
    db.execute('INSERT INTO serp_search_cache VALUES (?,?,?,?)',(digest(body),json.dumps(body),'2026-11-11 12:00:00 UTC','2026-11-11 23:00:00 UTC' if expired else '2026-11-13 12:00:00 UTC'))


def seeded(db):
    page(db,CAMERA,'Camera hành trình ô tô');page(db,GUIDE,'Camera hành trình 4K')
    gsc(db);ga4(db)
    return KeywordIntelligence(db,NOW)


@pytest.mark.parametrize('scope',[CAMERA,ANDROID,TPMS,VINFAST,PUMP])
def test_all_five_scopes_empty_sources_do_not_fabricate_metrics_or_actions(db,scope):
    engine=KeywordIntelligence(db,NOW);report=engine.build(scope,'MOCK')
    assert report['sources']['gsc']['status']=='EMPTY' and report['sources']['ga4']['status']=='EMPTY'
    assert report['status']=='RESEARCH_ONLY' and not report['cms_write_authorized']
    for item in report['opportunities']:
        assert item['metrics'] is None and item['action']=='AUDIT'
        assert item['search_volume'] is item['cpc'] is item['keyword_difficulty'] is None
        assert item['priority']['components']['current_position']['status']=='UNKNOWN'
        assert item['priority']['components']['competition_evidence']['points'] is None
        assert item['priority']['components']['content_gap']['status']=='UNKNOWN'


@pytest.mark.parametrize('left,right',[('  CAMERA HÀNH TRÌNH  ','camera hanh trinh'),('Wi-Fi camera hành trình','wifi CAMERA HÀNH TRÌNH'),('Android Box ô tô!','android box o to')])
def test_keyword_normalization_retains_stable_identity(left,right):
    assert ContentMatcherService.normalize_keyword(left)==ContentMatcherService.normalize_keyword(right)


@pytest.mark.parametrize('query,intent',[
    ('lỗi camera hành trình không ghi hình','Troubleshooting'),('android box là gì','Informational Definition'),
    ('cách kết nối Wi-Fi camera hành trình','Informational Guide'),('nhật ký lắp đặt camera hành trình','Installation Case'),
    ('so sánh android box','Commercial Investigation'),('mua tpms giá bao nhiêu','Transactional'),('từ vô nghĩa xyz','UNKNOWN')])
def test_intent_classification_is_explicit_rule_not_llm_claim(query,intent):
    assert ContentMatcherService.classify_intent(query)==intent


def test_actual_gsc_query_aggregation_and_scoring_are_weighted_explainable(db):
    engine=seeded(db);gsc(db,'CAMERA HÀNH TRÌNH 4K',impressions=200,clicks=2,position=12)
    report=engine.build(CAMERA,'MOCK');item=next(i for i in report['opportunities'] if i['keyword_key']=='camera hanh trinh 4k')
    assert item['metrics']['impressions']==8400 and item['metrics']['clicks']==84
    assert item['metrics']['ctr']==.01 and item['metrics']['position']==10
    assert item['low_ctr'] and item['near_top3'] and not item['near_top10']
    assert len(item['variants'])==2 and item['impression_trend']==1
    assert item['action']=='UPDATE' and item['proposed_target_url']==GUIDE
    score=item['priority'];assert 0<score['score']<=100
    assert len(score['components'])==10
    assert score['score']==round(sum(c['points'] or 0 for c in score['components'].values()),1)
    assert all(c['reason'] and 'evidence' in c for c in score['components'].values())
    assert item['conversion']['attribution']=='LANDING_PAGE_NOT_QUERY'


@pytest.mark.parametrize('scope',[CAMERA,ANDROID,TPMS,VINFAST,PUMP])
def test_each_scope_can_use_observed_query_and_near_top10_evidence(db,scope):
    query=SCOPES[scope]['roots'][0];page(db,scope,query)
    gsc(db,query,scope,position=12)
    report=KeywordIntelligence(db,NOW).build(scope,'MOCK')
    item=next(i for i in report['opportunities'] if i['metrics'])
    assert item['near_top10'] is True and item['near_top3'] is False
    assert item['proposed_target_url']==scope and item['action']=='UPDATE'


def test_other_category_metrics_do_not_claim_analyzed_evidence_for_empty_scope(db):
    gsc(db)
    report=KeywordIntelligence(db,NOW).build(TPMS,'MOCK')
    assert report['status']=='RESEARCH_ONLY' and not any(i['metrics'] for i in report['opportunities'])


def test_stale_gsc_keeps_historical_values_but_no_current_opportunity_claim(db):
    gsc(db,end=NOW.date()-timedelta(days=30));engine=KeywordIntelligence(db,NOW)
    report=engine.build(CAMERA,'MOCK');item=next(i for i in report['opportunities'] if 'GSC_OBSERVED' in i['sources'])
    assert report['sources']['gsc']['status']=='STALE' and not item['metrics_fresh']
    assert item['metrics']['impressions']>0 and item['low_ctr'] is None and item['near_top3'] is None
    assert item['priority']['components']['current_position']['points'] is None and item['action']=='AUDIT'
    roadmap=engine.roadmap(report['run_id'],7)
    with pytest.raises(PermissionError,match='CURRENT_DEMAND'):engine.approve_roadmap(roadmap['id'],actor='test',plan_hash=roadmap['plan_hash'],user_confirmed=True)


def test_incomplete_daily_coverage_never_uses_legacy_demo_fallback(db):
    gsc(db);db.execute("DELETE FROM sync_day_coverage WHERE metric_date='2026-11-05'")
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    assert report['sources']['gsc']['status']=='INCOMPLETE_COVERAGE'
    assert all(i['metrics'] is None for i in report['opportunities'])


def test_data_label_and_property_are_not_mixed(db):
    gsc(db,label='LIVE',impressions=500);gsc(db,label='DEMO',impressions=900)
    gsc(db,label='MOCK',impressions=999,scope=gsc_scope('https://other.example/'))
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    assert report['sources']['gsc']['status']=='EMPTY'
    assert not any(i['metrics'] for i in report['opportunities'])


def test_zero_impressions_has_unknown_ctr_position_and_no_fake_ratio(db):
    gsc(db,impressions=0,clicks=0,position=0)
    item=next(i for i in KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')['opportunities'] if i['metrics'])
    assert item['metrics']['impressions']==0
    assert item['metrics']['ctr'] is None and item['metrics']['position'] is None
    assert item['low_ctr'] is None and item['impression_trend'] is None


def test_empty_ga4_is_unknown_not_zero_conversion(db):
    gsc(db);report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    item=next(i for i in report['opportunities'] if i['metrics'])
    assert item['conversion'] is None and item['priority']['components']['conversion_relevance']['status']=='UNKNOWN'


def test_missing_or_stale_serp_does_not_invent_competition_or_difficulty(db):
    gsc(db);serp(db,expired=True)
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    assert all(i['serp'] is None and i['keyword_difficulty'] is None for i in report['opportunities'])


@pytest.mark.parametrize('fault',['unverified','different_label','no_provider','invalid_url'])
def test_only_valid_matching_serp_cache_is_evidence(db,fault):
    kw={}
    if fault=='unverified':kw['verified']=False
    elif fault=='different_label':kw['label']='DEMO'
    elif fault=='no_provider':kw['provider']=''
    elif fault=='invalid_url':kw['results']=[{'url':'javascript:alert(1)','position':1}]
    serp(db,**kw);report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    assert not any(i['serp'] for i in report['opportunities'])


def test_serp_only_can_support_draft_gap_with_no_fake_volume(db):
    serp(db);engine=KeywordIntelligence(db,NOW);report=engine.build(CAMERA,'MOCK')
    item=next(i for i in report['opportunities'] if i['serp'])
    assert item['action']=='CREATE' and item['metrics'] is None
    assert item['search_volume'] is None and item['target_status']=='PROPOSED_NOT_CREATED'
    plan=engine.roadmap(report['run_id'],14)
    assert any(t['action']=='CREATE' for t in plan['plan']['tasks'])
    engine.approve_roadmap(plan['id'],actor='planner',plan_hash=plan['plan_hash'],user_confirmed=True)
    assert engine.validate_planning_approval(plan['id'])['execution_enabled'] is False


def test_existing_category_root_is_update_not_new_blog_url(db):
    page(db,CAMERA,'Thiết bị ghi hình HTD');gsc(db,'camera hành trình',CAMERA)
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    item=next(i for i in report['opportunities'] if i['keyword_key']=='camera hanh trinh')
    assert item['action']=='UPDATE' and item['proposed_target_url']==CAMERA


def test_existing_url_even_broken_or_mismatched_intent_blocks_duplicate_creation(db):
    page(db,GUIDE,'Camera hành trình 4K',status=404);gsc(db)
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    item=next(i for i in report['opportunities'] if i['metrics'])
    assert item['action']=='AUDIT' and item['proposed_target_url']==GUIDE


def test_gsc_ranking_url_without_coverage_requires_audit_not_new_article(db):
    gsc(db,url='https://htd.net.vn/unverified-landing/')
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    item=next(i for i in report['opportunities'] if i['metrics'])
    assert item['gap_status']=='RANKING_URL_REQUIRES_REVIEW' and item['action']=='AUDIT'


def test_gsc_demand_with_known_wrong_intent_can_propose_new_guide(db):
    page(db,ANDROID,'Android Box ô tô','Danh sách sản phẩm HTD được cung cấp tại cửa hàng.')
    gsc(db,'android box ô tô là gì',ANDROID)
    report=KeywordIntelligence(db,NOW).build(ANDROID,'MOCK')
    item=next(i for i in report['opportunities'] if i['metrics'])
    assert item['gap_status']=='RANKING_URL_INTENT_GAP' and item['action']=='CREATE'
    assert item['proposed_target_url']!=ANDROID and item['target_status']=='PROPOSED_NOT_CREATED'
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_cannibalization_flags_same_intent_with_two_actual_ranking_urls(db):
    other='https://htd.net.vn/camera-hanh-trinh-4k-2/'
    page(db,GUIDE,'Camera hành trình 4K');page(db,other,'Camera hành trình 4K loại nào')
    gsc(db);gsc(db,url=other)
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    assert report['cannibalization'][0]['status']=='RISK_SAME_INTENT'
    assert set(report['cannibalization'][0]['urls'])=={GUIDE,other}
    assert not report['cannibalization'][0]['auto_canonical']
    assert next(i for i in report['opportunities'] if i['metrics'])['action']=='AUDIT'


def test_canonical_aliases_and_different_intent_are_not_proven_cannibalization(db):
    other='https://htd.net.vn/camera-hanh-trinh-4k-2/'
    page(db,GUIDE,'Camera hành trình 4K');page(db,other,'Camera hành trình 4K',canonical=GUIDE)
    gsc(db);gsc(db,url=other)
    engine=KeywordIntelligence(db,NOW)
    assert not engine.build(CAMERA,'MOCK')['cannibalization']
    db.execute("UPDATE crawled_pages SET canonical_url=normalized_url,title='Cách lắp camera hành trình 4K' WHERE normalized_url=?",(other,))
    assert not engine.build(CAMERA,'MOCK')['cannibalization']


def test_brand_and_ai_suggestions_are_distinct_from_observed_queries(db):
    gsc(db,'camera hành trình HTD 4K')
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK',['camera hành trình 3 mắt','camera hành trình 3 mắt'])
    brand=next(i for i in report['opportunities'] if i['metrics'])
    assert brand['brand_class']=='BRAND' and brand['brand_token']=='htd'
    ai=next(i for i in report['opportunities'] if i['keyword_key']=='camera hanh trinh 3 mat')
    assert 'AI_SUGGESTION_NOT_VERIFIED' in ai['sources'] and ai['metrics'] is None and ai['brand_class']=='NON_BRAND'


def test_product_evidence_is_verified_provenanced_and_category_scoped(db):
    for code,group,status in [('D14','Camera hành trình','VERIFIED'),('D15','Android Box','VERIFIED'),('D16','Camera hành trình','NOT_VERIFIED')]:
        db.execute("INSERT INTO products (product_code,product_name,product_group,product_url,source_file,source_sheet) VALUES (?,?,?,?,'test','sheet')",(code,code,group,'https://htd.net.vn/'+code.lower()+'/'))
        db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES (?,'hardware','Test','Value','test','sheet','A1',?)",(code,status))
    report=KeywordIntelligence(db,NOW).build(CAMERA,'MOCK')
    assert {f['product_code'] for f in report['verified_product_evidence']}=={'D14'}


def test_duplicate_topics_and_same_target_roadmap_are_suppressed(db):
    engine=seeded(db);gsc(db,'camera hành trình',CAMERA)
    report=engine.build(CAMERA,'MOCK',['CAMERA HÀNH TRÌNH 4K','camera hanh trinh 4k'])
    assert len([i for i in report['opportunities'] if i['keyword_key']=='camera hanh trinh 4k'])==1
    assert len([t for t in report['content_clusters'] if t['target_url']==GUIDE])==1
    roadmap=engine.roadmap(report['run_id'],30)
    content=[t['target_url'] for t in roadmap['plan']['tasks'] if t['action'] in ('CREATE','UPDATE')]
    assert len(content)==len(set(content))
    assert not db.fetch_all('SELECT * FROM seo_tasks') and not db.fetch_all('SELECT * FROM article_drafts')


def test_requested_camera_and_android_cluster_themes_are_present_but_unverified(db):
    engine=KeywordIntelligence(db,NOW)
    camera=engine.build(CAMERA,'MOCK');android=engine.build(ANDROID,'MOCK')
    assert {'4K','trước/sau','3 mắt','cabin IR','ADAS','Wi-Fi','lỗi thường gặp','nhật ký lắp đặt','so sánh theo nhu cầu'}<={t['group'] for t in camera['content_clusters']}
    assert {'định nghĩa','hướng dẫn chọn','tương thích xe','CarPlay/Android Auto','SIM 4G','GPS','Vietmap Live','cài đặt','lỗi thường gặp','so sánh theo nhu cầu'}<={t['group'] for t in android['content_clusters']}
    assert all(t['status']=='RESEARCH_NEEDED' for t in camera['content_clusters'])


def test_links_require_fresh_cached_200_and_have_context_risk_approval(db):
    engine=seeded(db);other='https://htd.net.vn/camera-hanh-trinh-3-mat/'
    product='https://htd.net.vn/d14/'
    page(db,other,'Camera hành trình 3 mắt');gsc(db,'camera hành trình 3 mắt',other)
    page(db,product,'D14')
    db.execute("INSERT INTO products (product_code,product_name,product_group,product_url,source_file,source_sheet) VALUES ('D14','D14','Camera hành trình',?,'test','sheet')",(product,))
    db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES ('D14','hardware','Test','Verified','test','sheet','A1','VERIFIED')")
    report=engine.build(CAMERA,'MOCK');links=report['internal_links']
    assert {'CLUSTER_TO_CATEGORY','CATEGORY_TO_GUIDE','GUIDE_TO_PRODUCT','RELATED_TO_RELATED'}<={l['kind'] for l in links}
    assert len({(l['source_url'],l['target_url']) for l in links})==len(links)
    assert all(l['context'] and l['reason'] and l['risk'] and l['approval_status']=='PENDING' and not l['cms_write_authorized'] for l in links)
    db.execute('UPDATE crawled_pages SET http_status=404 WHERE normalized_url=?',(product,))
    assert not any(l['target_url']==product for l in engine.build(CAMERA,'MOCK')['internal_links'])


def test_link_service_rejects_external_unknown_stale_self_and_existing_links(db):
    pages=[{'url':CAMERA,'title':'Camera','http_status':200,'fresh':True,'links':[GUIDE]},
        {'url':GUIDE,'title':'Guide','http_status':200,'fresh':False}]
    assert InternalLinkService(db).propose_evidenced_links(CAMERA,pages,[{'url':GUIDE}],[])==[]
    pages[1]['fresh']=True
    links=InternalLinkService(db).propose_evidenced_links(CAMERA,pages,[{'url':GUIDE},{'url':'https://external.example/x'}],[])
    assert len(links)==1 and links[0]['source_url']==GUIDE


@pytest.mark.parametrize('horizon',[7,14,30,60,90])
def test_roadmap_horizons_have_prioritized_dependencies_qa_and_no_execution(db,horizon):
    engine=seeded(db);report=engine.build(CAMERA,'MOCK');row=engine.roadmap(report['run_id'],horizon)
    plan=row['plan'];assert not plan['cms_write_authorized'] and not plan['execution_enabled']
    assert plan['horizon_days']==horizon and row['status']=='DRAFT'
    ids={t['id'] for t in plan['tasks']};start=NOW.date()
    for task in plan['tasks']:
        assert set(task['dependencies'])<=ids and task['approval_status']=='PENDING'
        assert task['qa_requirements'] and task['evidence'] and task['expected_outcome'].startswith('Hypothesis:')
        if task['due_date']:assert 0<=(datetime.fromisoformat(task['due_date']).date()-start).days<horizon
    first_content=next(t for t in plan['tasks'] if t['action']=='UPDATE')
    assert first_content['target_url']==GUIDE and 'INDEPENDENT_REVIEW_COMPLETE' in first_content['qa_requirements']
    assert len({t['target_url'] for t in plan['tasks'] if t['action']=='UPDATE'})==len([t for t in plan['tasks'] if t['action']=='UPDATE'])


def test_roadmap_respects_existing_daily_content_cap(db,monkeypatch):
    engine=seeded(db);monkeypatch.setattr(settings,'autonomous_daily_article_limit',1)
    for n in range(12):serp(db,'camera hành trình so sánh sản phẩm '+str(n))
    report=engine.build(CAMERA,'MOCK');plan=engine.roadmap(report['run_id'],7)['plan']
    counts=Counter(t['due_date'] for t in plan['tasks'] if t['action'] in ('CREATE','UPDATE') and t['due_date'])
    assert all(n<=1 for n in counts.values())


@pytest.mark.parametrize('fault',['missing_consent','no_actor','hash','evidence','expiry'])
def test_roadmap_approval_scope_and_staleness_never_authorize_cms(db,fault):
    engine=seeded(db);report=engine.build(CAMERA,'MOCK');row=engine.roadmap(report['run_id'],7)
    if fault=='evidence':db.execute("UPDATE source_daily_metrics SET row_json=json_set(row_json,'$.clicks',20)")
    if fault!='expiry':
        with pytest.raises((PermissionError,ValueError)):
            engine.approve_roadmap(row['id'],actor='' if fault=='no_actor' else 'test',plan_hash='wrong' if fault=='hash' else row['plan_hash'],user_confirmed=fault!='missing_consent')
    else:
        approved=engine.approve_roadmap(row['id'],actor='test',plan_hash=row['plan_hash'],user_confirmed=True)
        assert approved['status']=='APPROVED_FOR_PLANNING_ONLY'
        db.execute("UPDATE keyword_editorial_roadmaps SET expires_at='2000-01-01 00:00:00 UTC'")
        with pytest.raises(PermissionError):engine.validate_planning_approval(row['id'])
    assert not db.fetch_all('SELECT * FROM approval_queue') and not db.fetch_all('SELECT * FROM agent_steps')


def test_approved_plan_rechecks_source_and_scope_before_planning_reuse(db):
    engine=seeded(db);report=engine.build(CAMERA,'MOCK');row=engine.roadmap(report['run_id'],7)
    engine.approve_roadmap(row['id'],actor='test',plan_hash=row['plan_hash'],user_confirmed=True)
    assert engine.validate_planning_approval(row['id'])['cms_write_authorized'] is False
    db.execute("UPDATE crawled_pages SET title='Changed cached evidence'")
    with pytest.raises(ValueError,match='EVIDENCE_CHANGED'):engine.validate_planning_approval(row['id'])


def test_analysis_and_roadmap_retry_are_idempotent_and_migration_preserves_rows(db):
    engine=seeded(db);first=engine.build(CAMERA,'MOCK');second=engine.build(CAMERA,'MOCK')
    assert second['from_cache'] and first['run_id']==second['run_id']
    a=engine.roadmap(first['run_id'],14);b=engine.roadmap(first['run_id'],14)
    assert a['id']==b['id'];db.init_db();db.init_db()
    assert db.fetch_one('SELECT count(*) AS n FROM keyword_intelligence_runs')['n']==1
    assert db.fetch_one('SELECT count(*) AS n FROM keyword_editorial_roadmaps')['n']==1
    assert db.fetch_one('PRAGMA integrity_check')['integrity_check']=='ok' and not db.fetch_all('PRAGMA foreign_key_check')


def test_existing_incremental_sync_harness_cannot_advance_live_with_mock_rows(db):
    engine=KeywordIntelligence(db,NOW);day='2026-11-11'
    row={'metric_date':day,'query':'camera hành trình','page_url':CAMERA,'clicks':1,'impressions':100,'average_position':9}
    with pytest.raises(PermissionError):engine.sync_cached_mock('GSC',[row],data_label='LIVE',days=1,end_date=day)
    result=engine.sync_cached_mock('GSC',[row],days=1,end_date=day)
    assert result['status']=='SUCCESS'
    engine.sync_cached_mock('GSC',[row],days=1,end_date=day)
    assert db.fetch_one('SELECT count(*) AS n FROM source_daily_metrics')['n']==1


def test_timestamp_offsets_do_not_invent_freshness():
    assert parsed('2026-11-12T19:00:00+07:00')==NOW and parsed('bad') is None


@pytest.mark.parametrize('with_report',[False,True])
def test_growth_center_keyword_tabs_render_without_http_or_worker(db,monkeypatch,with_report):
    from streamlit.testing.v1 import AppTest
    import core.db
    monkeypatch.setattr(core.db,'db_manager',db)
    if with_report:
        engine=seeded(db);report=engine.build(CAMERA,'LIVE');engine.roadmap(report['run_id'],7)
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No HTTP')),patch('core.orchestrator.orchestrator.start_worker') as start:
        page_ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/13_SEO_Growth_Center.py')).run(timeout=8)
        assert not page_ui.exception,[e.message for e in page_ui.exception]
        assert {'Keyword Opportunities','Content Clusters','Cannibalization','Internal Link Suggestions','Editorial Roadmap'}<={t.label for t in page_ui.tabs}
        page_ui.selectbox[0].set_value(PUMP).run(timeout=8)
        assert not page_ui.exception
    start.assert_not_called()
