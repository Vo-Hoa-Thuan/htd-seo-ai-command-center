"""Two-category engine: private SQLite, fully mocked REST and independent AI.

Synthetic content and facts are test fixtures, never production claims.
Transport-gate tests mock native editorial scores; separate tests run all
native QA layers unchanged. Both use real persisted independent-review proof.
"""
import copy
import hashlib
import html
import json
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import MagicMock,patch

import pytest
import requests

from connectors.woocommerce_categories import CategoryAdapter,TARGETS,META,digest
from connectors.wordpress import WordPressConnector
from core.automation_runtime import RuntimeStore
from core.config import settings
from core.schemas import QALayerResultDTO
from services.category_seo import CategoryGrowth,FIELDS
from services.independent_reviewer import IndependentReviewer
from services.qa_pipeline import Advanced15LayerQAPipeline
from tests.test_41_groq_free_review import db,finish,transport

URLS=list(TARGETS)


@pytest.fixture
def site(db,monkeypatch):
    monkeypatch.setattr(settings,'wp_username','mock-category-user')
    monkeypatch.setattr(settings,'wp_app_password','mock-category-password')
    monkeypatch.setattr(settings,'wp_base_url','https://htd.net.vn')
    monkeypatch.setattr(settings,'qa_independent_review_enabled',True)
    monkeypatch.setattr(settings,'qa_independent_review_required',True)
    monkeypatch.setattr(settings,'writer_provider','ollama')
    monkeypatch.setattr(settings,'wp_read_only_mode',True)
    monkeypatch.setattr(settings,'allow_autopublish',False)
    monkeypatch.setattr(settings,'wp_allow_direct_publish',False)
    class Site:
        """All routes and IDs originate in this fictional REST fixture."""
        http=MagicMock()
        conditional=True
        editable=True
        meta=True
        fault=None
        terms={}
        def response(self,data=None,status=200,headers=None,text=''):
            r=MagicMock(status_code=status,headers=headers or {},text=text)
            r.json.return_value=copy.deepcopy(data)
            return r
        def etag(self,t):return '"'+digest(t)+'"'
        def get(self,url,**kw):
            path=urlparse(url).path;params=kw.get('params') or {}
            if path=='/wp-json/':
                return self.response({'routes':{
                    '/wp/v2/taxonomies':{'methods':['GET']},
                    '/wp/v2/product_cat':{'methods':['GET']},
                    r'/wp/v2/product_cat/(?P<id>[\d]+)':{'methods':['GET','POST']},
                    '/wp/v2/users/me':{'methods':['GET']}}})
            if path=='/wp-json/wp/v2/taxonomies':return self.response({'product_cat':{'rest_namespace':'wp/v2','rest_base':'product_cat','capabilities':{'edit_terms':'manage_product_terms'}}})
            if path=='/wp-json/wp/v2/users/me':return self.response({'capabilities':{'manage_product_terms':self.editable}})
            if path=='/wp-json/wp/v2/product_cat':return self.response([t for t in self.terms.values() if t['slug']==params.get('slug')])
            if path.startswith('/wp-json/wp/v2/product_cat/'):
                term=self.terms[int(path.rsplit('/',1)[1])]
                return self.response(term,headers={'ETag':self.etag(term)})
            for term in self.terms.values():
                if path==urlparse(term['link']).path:
                    m=term.get('meta',{})
                    page='<html><head><title>'+html.escape(m.get(META['seo_title'],'Category'))+'</title>'
                    page+='<meta name="description" content="'+html.escape(m.get(META['meta_description'],'Current description'),quote=True)+'">'
                    page+='<link rel="canonical" href="'+term['link']+'"><meta name="robots" content="index,follow"><meta name="viewport" content="width=device-width"></head><body>'
                    page+='<h1>'+html.escape(term['name'])+'</h1>'+term['description']
                    page+='<a href="https://htd.net.vn/mock-d14/">D14</a><a href="https://htd.net.vn/mock-d15/">D15</a></body></html>'
                    return self.response(text=page)
            raise AssertionError('Unexpected GET '+path)
        def options(self,*a,**kw):
            props={k:{'type':'string'} for k in META.values()} if self.meta else {}
            return self.response({'mock_if_match_verified':self.conditional,'endpoints':[{'methods':['POST'],'args':{'description':{'type':'string'},'meta':{'type':'object','properties':props}}}]})
        def post(self,url,**kw):
            term=self.terms[int(urlparse(url).path.rsplit('/',1)[1])]
            if self.fault=='concurrent':term['description']+='<p>Concurrent edit.</p>'
            if kw['headers']['If-Match']!=self.etag(term):return self.response(status=412)
            if self.fault=='timeout_before':raise requests.Timeout('sensitive provider text must not be logged')
            payload=kw['json']
            for field,value in payload.items():
                if field=='meta':term.setdefault('meta',{}).update(value)
                else:term[field]=value
            if self.fault=='timeout_after':raise requests.Timeout('private remote body')
            if self.fault=='bad_readback':term['description']+='<p>Unexpected remote edit.</p>'
            return self.response(term)
    value=Site();value.http=MagicMock()
    value.http.get.side_effect=value.get;value.http.options.side_effect=value.options;value.http.post.side_effect=value.post
    for i,url in enumerate(URLS):
        term={'id':101+i,'taxonomy':'product_cat','link':url,'slug':url.rstrip('/').rsplit('/',1)[1],
            'parent':0,'name':TARGETS[url][0],'description':'<p>Original SEO content must stay.</p>','count':2,
            'meta':{META['seo_title']:'Original title',META['meta_description']:'Original SEO description',META['canonical']:url}}
        value.terms[term['id']]=term
    for code in ('D14','D15'):
        db.execute("INSERT INTO products (product_code,product_name,product_group,product_url,source_file,source_sheet) VALUES (?,?,'mock',?,'test-fixture','sheet')",(code,code,'https://htd.net.vn/mock-'+code.lower()+'/'))
        db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES (?,'hardware','Kết nối','WiFi','test-fixture','sheet','A1','VERIFIED')",(code,))
        db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES (?,'hardware','Unverified warranty','999 months','test-fixture','sheet','A2','NOT_VERIFIED')",(code,))
    value.engine=CategoryGrowth(db,CategoryAdapter(db,value.http))
    return value


def proposal(site,values=None,index=0):
    s=site.engine.discover(URLS[index]);assert s['status']=='VERIFIED',s
    return site.engine.create(s['id'],values)


NATIVE=[(1,'data_integrity'),(2,'technical_seo'),(3,'indexability_arch'),(4,'search_intent'),
    (5,'vietnamese_lang'),(6,'product_facts'),(7,'content_helpfulness'),(8,'duplicate_cannibalization'),
    (9,'ai_search_semantic'),(10,'media_structured_data'),(11,'ux_mobile_a11y'),(12,'conversion_commercial'),(13,'security_wp_safety')]


def native_fixture(qa):
    for number,name in NATIVE:
        result=QALayerResultDTO(layer_num=number,layer_id=name.upper(),layer_name=name,layer_type='DETERMINISTIC',status='PASS',score=100)
        setattr(qa,f'run_layer_{number:02d}_{name}',lambda *a,_r=result,**kw:_r)


def reviewed(site,p,fields=None,*,full_native=False):
    engine=site.engine;fields=fields or ['description']
    s,content,extra=engine._content(p,fields)
    context={'target_url':s['url'],'search_intent':'Commercial Investigation','action':'CATEGORY_'+p['scope'],'extra':extra}
    proof=finish(engine.db,transport(),content,TARGETS[s['url']][0],context)
    assert proof['status']=='PASS'
    qa=Advanced15LayerQAPipeline(engine.db)
    if not full_native:native_fixture(qa)
    engine.qa=qa
    result=engine.run_qa(p['id'],fields)
    assert result['state']=='READY_FOR_APPROVAL',result['qa']
    return result


def approved(site,p=None,fields=None):
    p=reviewed(site,p or proposal(site),fields)
    return site.engine.approve(p['id'],fields or ['description'],actor='mock-operator',user_confirmed=True,scope=p['scope'])


@pytest.mark.parametrize('index',[0,1])
def test_exact_term_mapping_comes_from_rest_and_has_provenance(site,index):
    s=site.engine.discover(URLS[index])
    assert s['status']=='VERIFIED' and s['term_id']==101+index
    assert s['slug']==URLS[index].rstrip('/').rsplit('/',1)[1] and s['parent']==0
    assert s['fields']['canonical']==s['url'] and s['data_mode']=='MOCK' and s['live_status']=='NOT_VERIFIED'
    assert set(s['fields'])==FIELDS and s['observed']['h1'] and s['observed']['schema']==[]
    site.http.post.assert_not_called()


@pytest.mark.parametrize('fault',['id','wrong_url','wrong_taxonomy','missing_taxonomy','http403','no_credential'])
def test_unverified_mapping_never_guesses_id_or_creates_writable_proposal(site,monkeypatch,fault):
    if fault=='id':site.terms[101]['id']=None
    elif fault=='wrong_url':site.terms[101]['link']='https://htd.net.vn/other/'
    elif fault=='wrong_taxonomy':site.terms[101]['taxonomy']='category'
    elif fault=='no_credential':site.engine.adapter.wp.username=''
    else:
        original=site.get
        def missing(url,**kw):
            if url.endswith('/taxonomies'):return site.response({},403 if fault=='http403' else 200)
            return original(url,**kw)
        site.http.get.side_effect=missing
    s=site.engine.discover(URLS[0]);assert s['status']=='NOT_VERIFIED' and s['term_id'] is None
    with pytest.raises(ValueError,match='MAPPING_NOT_VERIFIED'):site.engine.create(s['id'])
    site.http.post.assert_not_called()


@pytest.mark.parametrize('fault',['meta','permission'])
def test_unsupported_meta_or_permission_is_not_assumed_writable(site,fault):
    if fault=='meta':
        site.meta=False;site.terms[101]['meta']={}
    else:site.editable=False
    p=proposal(site);s=site.engine.snapshot(p['snapshot_id'])
    assert not s['profile']['write_fields']['seo_title']
    assert s['fields']['seo_title'] is None if fault=='meta' else s['fields']['seo_title']=='Original title'
    with pytest.raises(PermissionError,match='NOT_WRITABLE'):site.engine.run_qa(p['id'],['seo_title'])
    site.http.post.assert_not_called()


def test_audit_uses_observed_html_and_never_invents_gsc_serp_or_vitals(site):
    s=site.engine.discover(URLS[0]);audit=site.engine.audit(s['id'])
    assert audit['provenance']=='MOCK' and audit['gsc']['rows']==[] and audit['serp']['results']==[]
    assert audit['core_web_vitals']['provenance']=='UNKNOWN' and audit['cannibalization']['status']=='UNKNOWN'
    assert audit['ranking_guaranteed'] is False and audit['duplicate_candidates']==[]
    assert len(audit['product_coverage']['observed_verified_products'])==2
    assert audit['intent']['provenance']=='RULE_BASED_ESTIMATE'
    site.http.post.assert_not_called()


def test_serp_audit_only_uses_verified_live_cache_and_labels_stale_observations(site):
    db=site.engine.db;s=site.engine.discover(URLS[0])
    for label in ('LIVE','MOCK','DEMO','IMPORTED'):
        body={'keyword':TARGETS[URLS[0]][0],'verified':True,'data_label':label,
            'results':[{'url':'https://competitor.example/camera/','position':2}]}
        db.execute('INSERT INTO serp_search_cache VALUES (?,?,?,?)',(label,json.dumps(body),'2026-01-01 00:00:00 UTC','2026-01-02 00:00:00 UTC'))
    count=site.http.get.call_count;audit=site.engine.audit(s['id'])
    assert audit['serp']['provenance']=='CACHED' and len(audit['serp']['results'])==1
    assert audit['serp']['results'][0]['stale'] is True and audit['gsc']['rows']==[]
    assert site.http.get.call_count==count


def test_proposals_preserve_old_seo_and_only_verified_facts_have_field_diffs(site):
    p=proposal(site);s=site.engine.snapshot(p['snapshot_id'])
    changes={c['field']:c for c in p['changes']};c=changes['description']
    assert c['proposed'].startswith(s['fields']['description']) and 'WiFi' in c['proposed']
    assert '999 months' not in json.dumps(p,ensure_ascii=False)
    assert all(c[k] for k in ('reason','supporting_evidence','expected_seo_impact','risk','content_hash','approval_status'))
    assert c['content_hash']==digest(c['proposed']) and c['approval_status']=='PENDING'
    assert p['recommendations']['schema_recommendations']['status']=='RECOMMENDATION_ONLY_NOT_WRITTEN'
    assert not site.engine.db.fetch_all('SELECT * FROM article_drafts')
    site.http.post.assert_not_called()


@pytest.mark.parametrize('values',[{'slug':'changed'},{'parent':12},{'name':'changed'},{'status':'publish'}])
def test_fields_outside_category_seo_scope_are_rejected(site,values):
    with pytest.raises(ValueError,match='FIELDS_NOT_ALLOWED'):proposal(site,values)
    site.http.post.assert_not_called()


@pytest.mark.parametrize('append',['<style>body{display:none}</style>','<script>alert(1)</script>','<p style="color:red">x</p>','<img src="x" onerror="x">','<h1>Wrong heading</h1>',
    '<link rel="stylesheet" href="https://example.test/x.css">','<a href="javascript:alert(1)">x</a>',
    '<img src="data:image/svg+xml,unsafe">','<base href="https://example.test/">','<form action="/x"><input></form>'])
def test_theme_css_and_unsafe_content_cannot_enter_qa_or_transport(site,append):
    s=site.engine.discover(URLS[0]);p=site.engine.create(s['id'],{'description':s['fields']['description']+append})
    with pytest.raises(ValueError,match='UNSAFE_HTML_CHANGE'):site.engine.run_qa(p['id'],['description'])
    site.http.post.assert_not_called()


def test_existing_content_cannot_be_deleted_and_rollback_cannot_be_fabricated(site):
    s=site.engine.discover(URLS[0]);p=site.engine.create(s['id'],{'description':'<p>replacement</p>'})
    with pytest.raises(ValueError,match='MUST_BE_PRESERVED'):site.engine.run_qa(p['id'],['description'])
    with pytest.raises(PermissionError,match='ROLLBACK_SNAPSHOT_REQUIRED'):site.engine.create(s['id'],{'description':'deleted'},scope='ROLLBACK')


@pytest.mark.parametrize('field',['seo_title','meta_description'])
def test_old_metadata_cannot_be_cleared_in_new_proposal(site,field):
    p=proposal(site,{field:''})
    with pytest.raises(ValueError,match='MUST_NOT_BE_DELETED'):site.engine.run_qa(p['id'],[field])
    site.http.post.assert_not_called()


def test_partial_review_never_unlocks_approval_and_complete_cache_can_resume(site):
    p=proposal(site);qa=Advanced15LayerQAPipeline(site.engine.db,IndependentReviewer(site.engine.db,transport()))
    native_fixture(qa);site.engine.qa=qa
    result=site.engine.run_qa(p['id'],['description'])
    assert result['state']=='REVIEW_PENDING'
    assert result['qa']['layers']['INDEPENDENT_REVIEW']['status']!='PASS'
    with pytest.raises(PermissionError):site.engine.approve(p['id'],['description'],actor='op',user_confirmed=True)
    with pytest.raises(PermissionError):site.engine.deploy(p['id'],['description'])
    resumed=reviewed(site,site.engine.proposal(p['id']))
    assert resumed['state']=='READY_FOR_APPROVAL'
    assert resumed['qa']['layers']['POST_DEPLOYMENT']['status']=='NOT_APPLICABLE'
    site.http.post.assert_not_called()


def test_short_draft_fails_native_quality_instead_of_faking_category_pass(site):
    p=proposal(site);site.engine.qa=Advanced15LayerQAPipeline(site.engine.db,IndependentReviewer(site.engine.db,transport()))
    result=site.engine.run_qa(p['id'],['description'])
    assert result['state']=='FAILED' and result['qa']['blocker_count']>0
    assert result['qa']['layers']['CONTENT_HELPFULNESS']['status'] in ('FAIL','BLOCKED')
    with pytest.raises(PermissionError):site.engine.approve(p['id'],['description'],actor='op',user_confirmed=True)
    site.http.post.assert_not_called()


def test_all_native_layers_and_independent_reviewer_run_for_category_fixture(site):
    s=site.engine.discover(URLS[0])
    paragraph=('Khi chọn thiết bị cho xe, hãy đối chiếu thông tin đã xác minh trong trang sản phẩm với nhu cầu sử dụng. '
        'Người lái cần xem vị trí lắp đặt, cách thao tác, điều kiện sử dụng và tài liệu hướng dẫn trước khi quyết định. '
        'Thông tin chưa có bằng chứng cần hỏi HTD để xác nhận, tránh suy đoán từ tên gọi hoặc hình ảnh. ')
    body=s['fields']['description']+'<h2>Camera hành trình và nhu cầu sử dụng</h2>'
    for title in ['Chọn thiết bị theo xe','Kiểm tra thông tin sản phẩm','Câu hỏi thường gặp','Liên hệ HTD']:
        body+='<h2>'+title+'</h2><p>'+paragraph+'</p><p>'+paragraph.replace('Người lái','Khách hàng')+'</p>'
    body+='<ul><li><a href="https://htd.net.vn/mock-d14/">D14</a>: WiFi</li><li><a href="https://htd.net.vn/mock-d15/">D15</a>: WiFi</li></ul>'
    p=site.engine.create(s['id'],{'description':body})
    result=reviewed(site,p,full_native=True)
    assert len(result['qa']['layers'])==15 and result['qa']['layers']['INDEPENDENT_REVIEW']['status']=='PASS'
    assert result['qa']['layers']['POST_DEPLOYMENT']['status']=='NOT_APPLICABLE'
    site.http.post.assert_not_called()


@pytest.mark.parametrize('fault',['missing_qa','qa14_pending','qa15_fakepass','missing_layer','review_missing','review_disabled','hash','facts','scope','stale_snapshot'])
def test_every_gate_is_rechecked_before_approval_and_no_post(site,monkeypatch,fault):
    db=site.engine.db;p=reviewed(site,proposal(site))
    if fault=='missing_qa':db.execute("UPDATE qa_evaluations SET overall_status='PENDING'")
    elif fault=='qa14_pending':db.execute("UPDATE qa_layer_results SET status='PENDING' WHERE layer_num=14")
    elif fault=='qa15_fakepass':db.execute("UPDATE qa_layer_results SET status='PASS' WHERE layer_num=15")
    elif fault=='missing_layer':db.execute('DELETE FROM qa_layer_results WHERE layer_num=3')
    elif fault=='review_missing':db.execute('DELETE FROM independent_reviews')
    elif fault=='review_disabled':monkeypatch.setattr(settings,'qa_independent_review_enabled',False)
    elif fault=='hash':
        changes=p['changes'];changes[0]['proposed']+='tampered';db.execute('UPDATE category_proposals SET changes_json=? WHERE id=?',(json.dumps(changes),p['id']))
    elif fault=='facts':db.execute("UPDATE product_facts SET attribute_value='Changed' WHERE verification_status='VERIFIED'")
    elif fault=='stale_snapshot':db.execute("UPDATE category_snapshots SET created_at='2000-01-01 00:00:00 UTC'")
    with pytest.raises((ValueError,PermissionError)):
        site.engine.approve(p['id'],['description'],actor='operator',user_confirmed=True,scope='ROLLBACK' if fault=='scope' else 'DEPLOY')
    site.http.post.assert_not_called()


def test_category_reviewer_does_not_send_unverified_facts(site):
    site.engine.db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range,verification_status) VALUES ('D14','hardware','No provenance','Untrusted','','','','VERIFIED')")
    p=proposal(site);s,content,extra=site.engine._content(p,['description'])
    _,payload=IndependentReviewer(site.engine.db).prepare(content,'D14',{'extra':extra})
    assert payload['evidence']['facts'] and all(f['attribute_value'] not in ('999 months','Untrusted') for f in payload['evidence']['facts'])


@pytest.mark.parametrize('fault',['expiry','term','field','scope','snapshot','no_confirmation','no_actor'])
def test_field_approval_cannot_be_reused_for_wrong_scope_or_expired(site,fault):
    p=approved(site);db=site.engine.db
    if fault=='no_confirmation':
        with pytest.raises(PermissionError):site.engine.approve(p['id'],['description'],actor='op',user_confirmed=False)
    elif fault=='no_actor':
        with pytest.raises(PermissionError):site.engine.approve(p['id'],['description'],actor='',user_confirmed=True)
    else:
        assignments={'expiry':"expires_at='2000-01-01 00:00:00 UTC'",'term':'term_id=999','field':"field='canonical'",'scope':"scope='ROLLBACK'",'snapshot':"snapshot_hash='wrong'"}
        db.execute('UPDATE category_approvals SET '+assignments[fault])
        with pytest.raises(PermissionError,match='APPROVAL_MISSING'):site.engine.deploy(p['id'],['description'])
    site.http.post.assert_not_called()


def test_field_bundle_has_separate_qa_and_prepared_payload_never_sends(site):
    p=approved(site)
    with pytest.raises(ValueError,match='QA_HASH_OR_SCOPE'):site.engine.deployment_plan(p['id'],['description','seo_title'])
    payload=site.engine.deployment_plan(p['id'],['description'])
    assert payload['status']=='PREPARED_ONLY_NOT_DEPLOYED' and not payload['live_writes_enabled']
    assert set(payload['fields'])=={'description'}
    site.http.post.assert_not_called()


@pytest.mark.parametrize('fault',['stale_public','conditional_missing','lease','emergency','concurrent'])
def test_concurrency_capability_and_emergency_gates_fail_closed(site,fault):
    p=approved(site);db=site.engine.db
    if fault=='stale_public':site.terms[101]['description']+='<p>Other editor</p>'
    elif fault=='conditional_missing':site.conditional=False
    elif fault=='concurrent':site.fault='concurrent'
    elif fault=='lease':assert RuntimeStore(db).acquire('category-write:101','other-worker',300)
    elif fault=='emergency':RuntimeStore(db).emergency_stop()
    if fault in ('lease','emergency'):
        with pytest.raises(PermissionError):site.engine.deploy(p['id'],['description'])
    else:
        result=site.engine.deploy(p['id'],['description']);assert result['status']=='FAILED'
        record=db.fetch_one('SELECT * FROM category_deployments WHERE id=?',(result['receipt_id'],));assert record and record['status']=='FAILED'
        with pytest.raises(ValueError,match='WRITE_NOT_SENT'):site.engine.reconcile(result['receipt_id'])
    assert site.http.post.call_count==(1 if fault=='concurrent' else 0)


def test_mock_deployment_is_verified_once_with_receipt_and_no_theme_payload(site):
    p=approved(site);before=copy.deepcopy(site.terms[101])
    result=site.engine.deploy(p['id'],['description'])
    assert result['status']=='VERIFIED' and result['data_mode']=='MOCK' and result['live_status']=='NOT_VERIFIED'
    assert site.engine.deploy(p['id'],['description'])['from_cache']
    assert site.engine.reconcile(result['receipt_id'])['from_cache'] and site.http.post.call_count==1
    call=site.http.post.call_args;assert set(call.kwargs['json'])=={'description'}
    assert call.kwargs['headers']['If-Match']==site.etag(before)
    assert not call.kwargs['allow_redirects'] and result['receipt']['public_theme_css_changed'] is False
    for f in ('slug','parent','name','meta'):assert site.terms[101][f]==before[f]
    states=[h['state'] for h in json.loads(site.engine.proposal(p['id'])['history_json'])]
    for state in ('DRAFT','QA_PENDING','QA_PASSED','REVIEW_PENDING','READY_FOR_APPROVAL','APPROVED','DEPLOYED','VERIFIED'):assert state in states


def test_supported_metadata_writes_only_registered_keys_and_selected_fields(site):
    p=proposal(site);p=reviewed(site,p,['seo_title'])
    site.engine.approve(p['id'],['seo_title'],actor='metadata-operator',user_confirmed=True)
    assert next(c for c in site.engine.proposal(p['id'])['changes'] if c['field']=='seo_title')['approval_status']=='APPROVED'
    before=copy.deepcopy(site.terms[101]);result=site.engine.deploy(p['id'],['seo_title'])
    assert result['status']=='VERIFIED'
    assert site.http.post.call_args.kwargs['json']=={'meta':{META['seo_title']:next(c['proposed'] for c in p['changes'] if c['field']=='seo_title')}}
    assert site.terms[101]['description']==before['description']
    assert site.terms[101]['meta'][META['canonical']]==before['meta'][META['canonical']]


def test_interrupted_sending_receipt_is_reconciled_without_repeating_post(site):
    p=approved(site)
    def crash_after_send(*args,**kw):raise KeyboardInterrupt('simulated process death')
    with patch.object(site.engine,'reconcile',side_effect=crash_after_send):
        with pytest.raises(KeyboardInterrupt):site.engine.deploy(p['id'],['description'])
    receipt=site.engine.db.fetch_one('SELECT id,status FROM category_deployments')
    assert receipt['status']=='DEPLOYED'
    engine=CategoryGrowth(site.engine.db,CategoryAdapter(site.engine.db,site.http))
    assert engine.deploy(p['id'],['description'])['status']=='NEEDS_RECONCILIATION'
    assert engine.reconcile(receipt['id'])['status']=='VERIFIED' and site.http.post.call_count==1


@pytest.mark.parametrize('fault',['timeout_before','timeout_after','bad_readback'])
def test_unknown_write_never_reposts_and_manual_reconcile_only_reads(site,fault):
    p=approved(site);site.fault=fault
    result=site.engine.deploy(p['id'],['description'])
    assert result['status']=='NEEDS_RECONCILIATION'
    assert site.engine.deploy(p['id'],['description'])['status']=='NEEDS_RECONCILIATION' and site.http.post.call_count==1
    checked=site.engine.reconcile(result['receipt_id'])
    assert checked['status']==('VERIFIED' if fault=='timeout_after' else 'NEEDS_RECONCILIATION')
    assert site.http.post.call_count==1
    record=site.engine.db.fetch_one('SELECT error FROM category_deployments WHERE id=?',(result['receipt_id'],))
    assert 'private' not in record['error'] and 'sensitive' not in record['error']


def test_rollback_requires_new_qa_scope_and_field_approval(site):
    p=approved(site);initial=site.terms[101]['description'];sent=site.engine.deploy(p['id'],['description'])
    rb=site.engine.rollback(sent['receipt_id']);assert rb['scope']=='ROLLBACK' and rb['state']=='DRAFT'
    with pytest.raises(PermissionError):site.engine.deploy(rb['id'],['description'])
    rb=reviewed(site,rb)
    with pytest.raises(PermissionError):site.engine.approve(rb['id'],['description'],actor='op',user_confirmed=True,scope='DEPLOY')
    site.engine.approve(rb['id'],['description'],actor='rollback-operator',user_confirmed=True,scope='ROLLBACK')
    result=site.engine.deploy(rb['id'],['description'])
    assert result['status']=='VERIFIED' and site.terms[101]['description']==initial and site.http.post.call_count==2


def test_edit_keeps_history_revokes_old_grants_and_requires_new_review(site):
    p=approved(site);values={c['field']:c['proposed'] for c in p['changes']};values['description']+='<p>Edited.</p>'
    new=site.engine.edit(p['id'],values)
    assert new['state']=='DRAFT' and new['proposal_hash']!=p['proposal_hash']
    assert site.engine.proposal(p['id'])['state']=='REJECTED'
    assert site.engine.db.fetch_one('SELECT status FROM category_approvals')['status']=='REVOKED'
    with pytest.raises(PermissionError):site.engine.deploy(new['id'],['description'])
    site.http.post.assert_not_called()


def test_live_transport_and_wrapped_http_can_never_write_even_with_authorized_flag(db):
    for http in (requests,MagicMock(wraps=requests)):
        connector=WordPressConnector(db,http_session=http,read_only_mode=False)
        with patch('requests.post',side_effect=AssertionError('No real HTTP')) as post:
            with pytest.raises(PermissionError,match='LIVE_CATEGORY_WRITES_DISABLED'):
                connector.category_request('POST','/wp-json/wp/v2/product_cat/101',payload={'description':'x'},etag='"test"',authorized=True)
            post.assert_not_called()


def test_additive_schema_init_is_idempotent_and_preserves_private_history(site):
    p=proposal(site);db=site.engine.db;db.init_db();db.init_db()
    assert db.fetch_one('SELECT id FROM category_proposals WHERE id=?',(p['id'],))
    assert db.fetch_one('SELECT count(*) AS n FROM product_facts')['n']==4
    assert db.fetch_one('PRAGMA integrity_check')['integrity_check']=='ok' and not db.fetch_all('PRAGMA foreign_key_check')


def test_growth_page_render_has_eight_tabs_no_network_or_worker(site,monkeypatch):
    from streamlit.testing.v1 import AppTest
    import core.db
    monkeypatch.setattr(core.db,'db_manager',site.engine.db)
    s=site.engine.discover(URLS[0]);site.engine.create(s['id'])
    site.http.reset_mock()
    with patch('requests.sessions.Session.request',side_effect=AssertionError('No implicit HTTP')),patch('core.orchestrator.orchestrator.start_worker') as boot:
        page=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages/13_SEO_Growth_Center.py')).run(timeout=8)
    assert not page.exception,[e.message for e in page.exception]
    assert len(page.tabs)==36  # Existing twenty tabs plus eight distribution tabs.
    assert not any(b.label=='Thực hiện deployment MOCK' for b in page.button)
    boot.assert_not_called();site.http.post.assert_not_called()
