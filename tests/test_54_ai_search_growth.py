"""AI Overviews, local writer/proofs/queue: synthetic data, no external calls."""
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock,patch

import pytest

from connectors.serpapi import SerpApiConnector,normalize_citation_url
from connectors.woocommerce_categories import digest
from core.config import settings
from services.ai_search import AISearchGrowth,approval_queue
from services.content_generator import ContentGeneratorService
from services.keyword_intelligence import SCOPES
from services.page_auditor import PageAuditorService
from services.qa_pipeline import Advanced15LayerQAPipeline
from services.independent_reviewer import IndependentReviewer
from tests.test_41_groq_free_review import finish,transport
from tests.test_52_category_growth import native_fixture,site as category_site
from tests.test_53_keyword_intelligence import db,NOW,CAMERA,ANDROID,TPMS,VINFAST,PUMP,page,gsc


@pytest.fixture(autouse=True)
def free_review(monkeypatch):
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq')
    monkeypatch.setattr(settings,'groq_free_review_mode',True)
    monkeypatch.setattr(settings,'groq_api_key','mock-free-review-key')
    monkeypatch.setattr(settings,'groq_model_name','openai/gpt-oss-120b')
    monkeypatch.setattr(settings,'qa_reviewer_model','')
    monkeypatch.setattr(settings,'qa_independent_review_enabled',True)
    monkeypatch.setattr(settings,'qa_independent_review_required',True)
    monkeypatch.setattr(settings,'writer_provider','ollama')


def facts(db,scope=CAMERA):
    group=SCOPES[scope]['roots'][0]
    for code in ('D14','D15'):
        db.execute("INSERT INTO products (product_code,product_name,product_group,product_url,source_file,source_sheet) VALUES (?,?,?,?, 'test','sheet')",(code,code,group,'https://htd.net.vn/mock-'+code.lower()+'/'))
        for name,value,cell,status in [('Kết nối','WiFi','A1','VERIFIED'),('Mã dữ liệu','TEST','A2','VERIFIED'),('Bảo hành giả','999 tháng','A3','NOT_VERIFIED')]:
            db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES (?,'hardware',?,?,'test','sheet',?,?)",(code,name,value,cell,status))


def seed(db,scope=CAMERA):
    facts(db,scope);page(db,scope,SCOPES[scope]['name'],'Nội dung HTD có nguồn. Hướng dẫn cần được xem lại trước khi chọn thiết bị.')
    return AISearchGrowth(db,now=NOW)


def cache(db,*,raw_ai=None,query='camera hành trình 4K',label='MOCK',device='desktop',engine='google'):
    body={'provider':'serpapi','verified':True,'data_label':label,'keyword':query,'gl':'vn','hl':'vi','device':device,'source_engine':engine,
        'results':[{'url':CAMERA,'position':1}],'checked_at':'2026-11-12 11:00:00 UTC'}
    if raw_ai is not None:body['ai_overview_evidence']=SerpApiConnector(db=MagicMock(),api_key='mock-key')._ai_evidence({'ai_overview':raw_ai})
    key=digest(body);db.execute('INSERT OR REPLACE INTO serp_search_cache VALUES (?,?,?,?)',(key,json.dumps(body),'2026-11-12 11:00:00 UTC','2026-11-13 11:00:00 UTC'))
    return body


def ready(engine,p,*,native=False):
    context=engine._guard(p)
    assert finish(engine.db,transport(),p['html_content'],p['query'],context)['status']=='PASS'
    qa=Advanced15LayerQAPipeline(engine.db)
    if not native:native_fixture(qa)
    engine.qa=qa
    result=engine.run_qa(p['id']);assert result['state']=='READY_FOR_APPROVAL',result['qa']
    return result


def approved(engine,p):
    p=ready(engine,p)
    return engine.approve(p['id'],actor='mock-reviewer',proposal_hash=p['proposal_hash'],user_confirmed=True)


@pytest.mark.parametrize('state,explicit,expected',[('PRESENT',False,'PRESENT'),('ABSENT',True,'ABSENT'),('ABSENT',False,'UNKNOWN'),('UNKNOWN',False,'UNKNOWN')])
def test_present_absent_unknown_require_explicit_measurement(db,state,explicit,expected):
    engine=AISearchGrowth(db,now=NOW)
    engine.ingest_mock(CAMERA,'camera hành trình',state=state,explicit_absence=explicit)
    o=engine.observations(CAMERA,'MOCK')[0]
    assert o['overview_state']==expected and o['htd_cited']=='UNKNOWN'
    assert o['provenance']=='MOCK' and o['ai_mode']=='NOT_SUPPORTED'


def test_organic_rank_never_becomes_ai_overview_or_citation_evidence(db):
    cache(db);engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'MOCK')
    o=engine.observations(CAMERA,'MOCK')[0]
    assert o['overview_state']=='UNKNOWN' and o['htd_cited']=='UNKNOWN' and o['citation_urls']==[]
    assert not o['reference_order_is_rank']


def test_missing_citations_can_show_overview_present_but_htd_unknown(db):
    cache(db,raw_ai={'text_blocks':[{'type':'paragraph','snippet':'Observed overview, no references available.'}]})
    engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'MOCK');o=engine.observations(CAMERA,'MOCK')[0]
    assert o['overview_state']=='PRESENT' and o['htd_cited']=='UNKNOWN' and not o['references_complete']


@pytest.mark.parametrize('url,expected',[
    ('https://HTD.NET.VN:443/camera/?utm_source=x#section','https://htd.net.vn/camera/'),
    ('https://www.htd.net.vn/camera/?p=42&fbclid=x','https://www.htd.net.vn/camera/?p=42'),
    ('https://other.example/path#text','https://other.example/path')])
def test_citation_url_normalization_preserves_evidence_identity(url,expected):
    assert normalize_citation_url(url)==expected


@pytest.mark.parametrize('url',['http://htd.net.vn/x','https://htd.net.vn@evil.example/x','https://htd.net.vn:444/x',
    'javascript:alert(1)','https://htd.net.vn/x?api_key=private','https://htd.net.vn/x?access_token=private','https://[broken'])
def test_credential_or_invalid_citation_urls_are_rejected(url):
    with pytest.raises(ValueError):normalize_citation_url(url)


@pytest.mark.parametrize('url,expected',[('https://htd.net.vn/x/','CITED'),('https://www.htd.net.vn/x/','CITED'),
    ('https://htd.net.vn.evil.example/x/','NOT_CITED'),('https://evil.example/htd.net.vn/','NOT_CITED'),
    ('https://nothtd.net.vn/x/','NOT_CITED')])
def test_htd_domain_matching_uses_exact_hosts(db,url,expected):
    cache(db,raw_ai={'references':[{'link':url}]})
    engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'MOCK')
    assert engine.observations(CAMERA,'MOCK')[0]['htd_cited']==expected


def test_partial_references_never_claim_htd_not_cited(db):
    cache(db,raw_ai={'references':[{'link':'https://other.example/x/'}],'page_token':'mock-private-token','serpapi_link':'https://serpapi.com/?api_key=private'})
    engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'MOCK');o=engine.observations(CAMERA,'MOCK')[0]
    assert o['overview_state']=='PRESENT' and o['htd_cited']=='UNKNOWN' and not o['references_complete']
    assert 'mock-private-token' not in json.dumps(o) and 'api_key=private' not in json.dumps(o)


def test_device_locale_missing_fields_stay_unknown_and_ai_mode_is_not_supported(db):
    cache(db,device=None);engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'MOCK')
    assert engine.observations(CAMERA,'MOCK')[0]['device']=='UNKNOWN'
    cache(db,engine='google_ai_mode');engine.ingest_cache(CAMERA,'MOCK')
    assert len(engine.observations(CAMERA,'MOCK'))==1
    assert engine.analyze(CAMERA,'MOCK')['ai_mode']=='NOT_SUPPORTED'


def test_expired_observation_is_historical_and_does_not_score_current_citation_gap(db):
    engine=seed(db)
    engine.ingest_mock(CAMERA,'camera hành trình 4K',state='PRESENT',references=['https://other.example/x/'],complete=True,
        observed='2026-10-01 00:00:00 UTC',expires='2026-10-02 00:00:00 UTC')
    report=engine.analyze(CAMERA,'MOCK');o=report['observations'][0]
    assert o['freshness']=='STALE' and o['htd_cited']=='NOT_CITED'
    score=report['opportunities'][0]
    assert score['components']['citation_gap']['status']=='UNKNOWN' and score['ai_visibility_score'] is None


def test_duplicate_observations_and_tracking_reference_variants_are_idempotent(db):
    cache(db,raw_ai={'references':[{'link':'https://htd.net.vn/x/?utm_source=a'},{'link':'https://htd.net.vn/x/#part'}]})
    engine=AISearchGrowth(db,now=NOW);a=engine.ingest_cache(CAMERA,'MOCK');b=engine.ingest_cache(CAMERA,'MOCK')
    assert a['ids']==b['ids'] and len(engine.observations(CAMERA,'MOCK'))==1
    assert engine.observations(CAMERA,'MOCK')[0]['citation_urls']==['https://htd.net.vn/x/']


def test_locale_device_and_timestamp_define_distinct_observations(db):
    engine=AISearchGrowth(db,now=NOW)
    for device in ('desktop','mobile'):
        engine.ingest_mock(CAMERA,'camera hành trình',state='PRESENT',references=[CAMERA],complete=True,device=device)
    engine.ingest_mock(CAMERA,'camera hành trình',state='PRESENT',references=[CAMERA],complete=True,device='desktop',locale={'gl':'us','hl':'en'})
    assert len(engine.observations(CAMERA,'MOCK'))==3


def test_cache_touch_cannot_make_old_provider_observation_fresh(db):
    body=cache(db,raw_ai={'references':[{'link':CAMERA}]});body['checked_at']='2026-09-01 00:00:00 UTC'
    db.execute('UPDATE serp_search_cache SET response_json=?',(json.dumps(body),))
    engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'MOCK')
    assert engine.observations(CAMERA,'MOCK')[0]['freshness']=='STALE'


def test_optional_null_search_parameters_do_not_discard_verified_serp(db):
    http=MagicMock();r=MagicMock(status_code=200)
    r.json.return_value={'search_metadata':{'status':'Success'},'search_parameters':None,'data_label':'MOCK','organic_results':[{'position':1,'link':CAMERA}]}
    http.get.return_value=r
    result=SerpApiConnector(db,http,api_key='mock-key').search('camera hành trình')
    assert result['verified'] and result['device']=='UNKNOWN' and result['source_engine']=='google'


def test_live_cached_source_remains_cached_and_not_a_new_live_measurement(db):
    cache(db,label='LIVE',raw_ai={'references':[{'link':CAMERA}]})
    engine=AISearchGrowth(db,now=NOW);engine.ingest_cache(CAMERA,'LIVE')
    o=engine.observations(CAMERA,'LIVE')[0]
    assert o['data_label']=='LIVE' and o['provenance']=='CACHED' and o['htd_cited']=='CITED'
    assert not engine.observations(CAMERA,'MOCK')


def test_corrupt_observation_hash_never_becomes_a_citation_claim(db):
    engine=AISearchGrowth(db,now=NOW)
    id=engine.ingest_mock(CAMERA,'camera hành trình',state='PRESENT',references=[CAMERA],complete=True)
    row=db.fetch_one('SELECT observation_json FROM ai_search_observations WHERE id=?',(id,));data=json.loads(row['observation_json'])
    data['citation_urls']=['https://invented.example/']
    db.execute('UPDATE ai_search_observations SET observation_json=? WHERE id=?',(json.dumps(data),id))
    o=engine.observations(CAMERA,'MOCK')[0]
    assert not o['evidence_valid'] and o['htd_cited']=='UNKNOWN' and o['citation_urls']==[]


def test_htd_capture_content_change_invalidates_local_approval(db):
    engine=seed(db);p=ready(engine,engine.create_proposal(CAMERA,'camera hành trình','MOCK'))
    db.execute("UPDATE crawled_pages SET body_text='Changed evidence, do not reuse previous approval'")
    with pytest.raises(ValueError,match='EVIDENCE_CHANGED'):
        engine.approve(p['id'],actor='test',proposal_hash=p['proposal_hash'],user_confirmed=True)


def test_citation_gap_only_compares_actual_reference_urls_and_labelled_snapshots(db):
    engine=seed(db);cache(db,raw_ai={'references':[{'link':'https://other.example/x/'}]})
    report=engine.analyze(CAMERA,'MOCK');gap=report['citation_gaps'][0]
    assert gap['htd_cited']=='NOT_CITED' and gap['competitor_citations'][0]['content']['status'].startswith('UNKNOWN')
    page_data={'verified':True,'http_status':200,'has_faq':True,'has_comparison_table':True,'content_hash':'mock-evidence'}
    db.execute("INSERT INTO competitor_audit_runs (keyword,htd_url,competitor_url,status,checked_at,evidence_json) VALUES (?,?,'https://other.example/x/','VERIFIED',?,?)",('camera hành trình 4K',CAMERA,'2026-11-12 11:00:00 UTC',json.dumps({'page':page_data,'serp':{'data_label':'MOCK'}})))
    observed=engine.analyze(CAMERA,'MOCK')['citation_gaps'][0]['competitor_citations'][0]['content']
    assert observed['status']=='MOCK_VERIFIED' and observed['has_faq'] is True
    db.execute("UPDATE competitor_audit_runs SET evidence_json=?",(json.dumps(page_data),))
    assert engine.analyze(CAMERA,'MOCK')['citation_gaps'][0]['competitor_citations'][0]['content']['status'].startswith('UNKNOWN')


def test_opportunity_scoring_has_eight_explained_components_not_ai_visibility(db):
    engine=seed(db);gsc(db);cache(db,raw_ai={'references':[{'link':'https://other.example/x/'}]})
    score=engine.analyze(CAMERA,'MOCK')['opportunities'][0]
    assert len(score['components'])==8 and score['priority']==round(sum(c['points'] or 0 for c in score['components'].values()),1)
    assert all(c['reason'] and 'evidence' in c for c in score['components'].values())
    assert score['score_type']=='LOCAL_WORK_PRIORITY_NOT_AI_VISIBILITY' and score['ai_visibility_score'] is None


@pytest.mark.parametrize('scope',[CAMERA,ANDROID,TPMS,VINFAST,PUMP])
def test_all_five_categories_get_scoped_verified_fact_proposals_without_cms(db,scope):
    engine=seed(db,scope);query=SCOPES[scope]['roots'][0]
    p=engine.create_proposal(scope,query,'MOCK')
    assert p['state']=='DRAFT' and '999 tháng' not in p['html_content']
    assert p['brief']['suggested_schema']=='NONE' and '<script' not in p['html_content']
    assert all(f['verification_status']=='VERIFIED' for f in p['brief']['used_facts'])
    assert p['brief']['missing_evidence']['demo_video'].startswith('NOT_VERIFIED')
    assert not db.fetch_all('SELECT * FROM article_drafts') and not db.fetch_all('SELECT * FROM seo_tasks')


def test_missing_or_unprovenanced_facts_cannot_be_made_into_verified_proposal(db):
    engine=AISearchGrowth(db,now=NOW)
    with pytest.raises(ValueError,match='VERIFIED_PRODUCT_FACTS_REQUIRED'):engine.create_proposal(CAMERA,'camera hành trình','MOCK')
    with pytest.raises(ValueError):ContentGeneratorService.compose_ai_search_fragment('camera hành trình',CAMERA,[{'product_code':'D14','attribute_value':'made up'}])


def test_schema_syntax_eligibility_and_appearance_stay_separate_and_no_insert():
    graph={'@context':'https://schema.org','@graph':[{'@type':'Organization','@id':'#org'},{'@type':'Product','@id':'#product','manufacturer':{'@id':'#org'}},{'@type':'BreadcrumbList'},{'@type':'ItemList'},{'@type':'FAQPage'}]}
    html='<script type="application/ld+json">'+json.dumps(graph)+'</script>'
    result=PageAuditorService.inspect_ai_structured_data(html)
    assert result['syntax']=='VALID_JSON' and not result['duplicates']
    assert result['eligible_for_rich_results']==result['actual_appearance']=='UNKNOWN'
    assert result['faq_rich_results'].startswith('NOT_SUPPORTED') and result['faq_schema_recommendation']=='NO_INSERT'
    assert all(x['recommendation']=='REVIEW_EXISTING_NO_INSERT' for x in result['type_checks'].values())
    duplicated=PageAuditorService.inspect_ai_structured_data(html+html)
    assert '#org' in duplicated['duplicates'] and not duplicated['insert_schema']
    assert PageAuditorService.inspect_ai_structured_data('<script type="application/ld+json">{bad</script>')['syntax']=='INVALID'
    assert PageAuditorService.inspect_ai_structured_data(None)['syntax']=='UNKNOWN'


@pytest.mark.parametrize('payload',['<script>alert(1)</script>','<link rel="stylesheet" href="/x.css">','<p style="display:none">hidden</p>','<a href="javascript:alert(1)">bad</a>'])
def test_proposal_editor_cannot_add_css_schema_script_or_unsafe_urls(db,payload):
    engine=seed(db)
    with pytest.raises(ValueError):engine.create_proposal(CAMERA,'camera hành trình','MOCK',html_content=payload)


def test_pending_partial_review_stays_in_local_queue_and_blocks_approval(db):
    engine=seed(db);p=engine.create_proposal(CAMERA,'camera hành trình','MOCK')
    qa=Advanced15LayerQAPipeline(db,IndependentReviewer(db,transport()));native_fixture(qa);engine.qa=qa
    p=engine.run_qa(p['id']);assert p['state']=='REVIEW_PENDING'
    assert p['qa']['layers']['POST_DEPLOYMENT']['status']=='NOT_APPLICABLE'
    with pytest.raises(PermissionError):engine.approve(p['id'],actor='test',proposal_hash=p['proposal_hash'],user_confirmed=True)
    assert approval_queue(db)[0]['id']==p['id'] and not db.fetch_all('SELECT * FROM approval_queue')


def test_complete_independent_proof_is_required_for_local_approval(db):
    engine=seed(db);p=approved(engine,engine.create_proposal(CAMERA,'camera hành trình','MOCK'))
    assert p['state']=='APPROVED_LOCAL_ONLY' and p['qa']['layers']['INDEPENDENT_REVIEW']['status']=='PASS'
    assert len(p['qa']['layers'])==15 and p['qa']['layers']['POST_DEPLOYMENT']['status']=='NOT_APPLICABLE'
    assert not db.fetch_all('SELECT * FROM article_drafts') and not db.fetch_all('SELECT * FROM approval_queue')


@pytest.mark.parametrize('fault',['missing_review','missing_layer','qa15_fakepass','content_hash','facts_changed','no_consent','wrong_hash','stale_observation'])
def test_qa_and_approval_hash_proof_gates_fail_closed(db,fault):
    engine=seed(db);engine.ingest_mock(CAMERA,'camera hành trình',state='PRESENT',references=['https://other.example/x/'],complete=True)
    p=ready(engine,engine.create_proposal(CAMERA,'camera hành trình','MOCK'))
    if fault=='missing_review':db.execute('DELETE FROM independent_reviews')
    elif fault=='missing_layer':db.execute('DELETE FROM qa_layer_results WHERE layer_num=5')
    elif fault=='qa15_fakepass':db.execute("UPDATE qa_layer_results SET status='PASS' WHERE layer_num=15")
    elif fault=='content_hash':db.execute("UPDATE ai_search_proposals SET html_content=html_content||' changed' WHERE id=?",(p['id'],))
    elif fault=='facts_changed':db.execute("UPDATE product_facts SET attribute_value='Changed' WHERE verification_status='VERIFIED'")
    elif fault=='stale_observation':engine.fixed_now=NOW+timedelta(days=2)
    with pytest.raises((ValueError,PermissionError)):
        engine.approve(p['id'],actor='test',proposal_hash='wrong' if fault=='wrong_hash' else p['proposal_hash'],user_confirmed=fault!='no_consent')
    assert not db.fetch_all('SELECT * FROM article_drafts')


def test_no_paid_provider_fallback_and_missing_credential_stays_not_verified(db,monkeypatch):
    engine=seed(db);p=engine.create_proposal(CAMERA,'camera hành trình','MOCK')
    monkeypatch.setattr(settings,'qa_reviewer_provider','gemini')
    with patch.object(Advanced15LayerQAPipeline,'evaluate_15_layers') as review:
        assert engine.run_qa(p['id'])['qa']['reason']=='FREE_INDEPENDENT_REVIEW_REQUIRED'
    review.assert_not_called()
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq');monkeypatch.setattr(settings,'groq_api_key','')
    qa=Advanced15LayerQAPipeline(db);native_fixture(qa);engine.qa=qa
    result=engine.run_qa(p['id'])
    assert result['state']=='REVIEW_PENDING' and result['qa']['layers']['INDEPENDENT_REVIEW']['status']=='NOT_VERIFIED'


def test_native_fifteen_layers_run_on_synthetic_content_with_no_predeploy_qa15_pass(db):
    engine=seed(db);base=engine.create_proposal(CAMERA,'camera hành trình','MOCK')
    content=base['html_content']
    paragraph='Khi lựa chọn thiết bị cho xe, người dùng cần xem tài liệu sản phẩm và đối chiếu nhu cầu sử dụng. Những dữ liệu chưa được xác nhận cần được hỏi lại trước khi đưa vào nội dung. Không suy ra hiệu năng hoặc chất lượng từ một thuộc tính riêng lẻ. '
    content+='<h2>Hướng dẫn đối chiếu trước khi lựa chọn</h2>'+''.join('<p>'+paragraph+'</p>' for _ in range(4))
    p=engine.create_proposal(CAMERA,'camera hành trình','MOCK',html_content=content)
    ready(engine,p,native=True)
    assert engine.proposal(p['id'])['qa']['layers']['POST_DEPLOYMENT']['status']=='NOT_APPLICABLE'


def test_edit_revokes_old_consent_and_new_proposal_needs_review(db):
    engine=seed(db);p=approved(engine,engine.create_proposal(CAMERA,'camera hành trình','MOCK'))
    new=engine.edit(p['id'],p['html_content']+'<p>Bổ sung cần phúc khảo lại.</p>')
    assert new['state']=='DRAFT' and new['id']!=p['id']
    assert engine.proposal(p['id'])['actor'] is None and engine.proposal(p['id'])['state']=='SUPERSEDED'


def test_category_handoff_is_new_draft_with_separate_qa_approval_and_no_http(category_site):
    db=category_site.engine.db;db.execute("UPDATE products SET product_group='Camera hành trình'")
    category_site.engine.discover(CAMERA)
    engine=AISearchGrowth(db);p=approved(engine,engine.create_proposal(CAMERA,'camera hành trình','MOCK'))
    category_site.http.reset_mock()
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No real HTTP')):
        target=engine.category_handoff(p['id']);again=engine.category_handoff(p['id'])
    assert target['id']==again['id'] and target['state']=='DRAFT' and target['qa']=={}
    assert not db.fetch_all('SELECT * FROM category_approvals') and not db.fetch_all('SELECT * FROM article_drafts')
    assert target['changes'][0]['proposed'].startswith(target['changes'][0]['original'])
    category_site.http.post.assert_not_called()


def test_unverified_taxonomy_or_expired_local_consent_never_handoffs(db):
    engine=seed(db,TPMS);p=approved(engine,engine.create_proposal(TPMS,SCOPES[TPMS]['roots'][0],'MOCK'))
    with pytest.raises(PermissionError,match='CATEGORY_MAPPING'):engine.category_handoff(p['id'])
    db.execute("UPDATE ai_search_proposals SET approval_expires_at='2000-01-01 00:00:00 UTC'")
    with pytest.raises(PermissionError,match='EXPIRED'):engine.category_handoff(p['id'])


def test_migration_and_proposal_creation_are_idempotent_and_keep_private_history(db):
    engine=seed(db);a=engine.create_proposal(CAMERA,'camera hành trình','MOCK');b=engine.create_proposal(CAMERA,'camera hành trình','MOCK')
    assert a['id']==b['id'];db.init_db();db.init_db()
    assert db.fetch_one('SELECT count(*) AS n FROM ai_search_proposals')['n']==1
    assert db.fetch_one('PRAGMA integrity_check')['integrity_check']=='ok' and not db.fetch_all('PRAGMA foreign_key_check')


@pytest.mark.parametrize('with_data',[False,True])
def test_ai_search_and_approval_ui_render_without_network_or_worker(db,monkeypatch,with_data):
    from streamlit.testing.v1 import AppTest
    import core.db
    monkeypatch.setattr(core.db,'db_manager',db)
    if with_data:
        engine=seed(db);p=ready(engine,engine.create_proposal(CAMERA,'camera hành trình','LIVE'))
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No HTTP')),patch('core.orchestrator.orchestrator.start_worker') as start:
        ui=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/13_SEO_Growth_Center.py')).run(timeout=8)
        assert not ui.exception,[e.message for e in ui.exception]
        assert {'AI Search Overview','AI Overview Observations','Citation Gap','AI Content Opportunities','AI-Ready Proposals','Evidence & Freshness','Approval Status'}<={t.label for t in ui.tabs}
        drafts=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/08_WordPress_Drafts.py')).run(timeout=8)
        assert not drafts.exception,[e.message for e in drafts.exception]
    start.assert_not_called()
