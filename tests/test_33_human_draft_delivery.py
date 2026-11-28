import hashlib
import json
from unittest.mock import MagicMock
import pytest
import requests
from core.config import settings
from core.db import DatabaseManager
from services.independent_reviewer import IndependentReviewer
from services.human_wp_delivery import HumanDraftDelivery
from tests.test_28_groq_reviewer import transport


@pytest.fixture
def db(tmp_path,monkeypatch):
    db=DatabaseManager(tmp_path/'delivery.db');db.init_db()
    monkeypatch.setattr(settings,'allow_human_approved_wp_drafts',True)
    monkeypatch.setattr(settings,'wp_username','mock-user')
    monkeypatch.setattr(settings,'wp_app_password','mock-password')
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq')
    monkeypatch.setattr(settings,'groq_api_key','mock-key')
    return db


def draft(db,action='NEW'):
    html='<article><h1>Test</h1><p>Reviewed content</p></article>'
    report={'overall_status':'PASS','content_hash':hashlib.sha256(html.encode()).hexdigest()}
    proof=IndependentReviewer(db,transport()).review(html,'test')
    report['independent_review']=dict(proof,review_context={})
    id=db.execute("INSERT INTO article_drafts (primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action,qa_status,qa_report_json,target_existing_url,wp_post_id) VALUES ('test','Reviewed Title','Description','reviewed-test','test','Definition',?,?,'PASS',?,'https://htd.net.vn/reviewed-test/',?)",(html,action,json.dumps(report),42 if action=='UPDATE' else None))
    db.execute("INSERT INTO approval_queue (draft_id,status) VALUES (?,'PENDING')",(id,))
    return id


def remote(db,id,remote_id=123,parent=None):
    d=db.fetch_one('SELECT * FROM article_drafts WHERE id=?',(id,))
    result={'id':remote_id,'status':'draft','slug':d['slug'],'title':{'raw':d['seo_title']},'content':{'raw':d['html_content']},'excerpt':{'raw':d['meta_description']}}
    if parent:result.update(parent=parent,status='inherit')
    return result


def http_new(db,id):
    http=MagicMock()
    http.get.return_value.status_code=200;http.get.return_value.json.return_value=[]
    http.post.return_value.status_code=201;http.post.return_value.json.return_value=remote(db,id)
    return http


def test_new_post_created_once_only_after_human_approval_and_never_published(db):
    id=draft(db);http=http_new(db,id);service=HumanDraftDelivery(db,http)
    assert settings.wp_read_only_mode and not settings.allow_autopublish
    with pytest.raises(PermissionError):service.approve_and_send(id)
    http.post.assert_not_called()
    result=service.approve_and_send(id,user_confirmed=True)
    assert result['status']=='DELIVERED' and result['delivery_type']=='DRAFT'
    assert http.post.call_args.kwargs['json']['status']=='draft'
    assert http.post.call_args.kwargs['allow_redirects'] is False
    assert service.approve_and_send(id,user_confirmed=True)['from_cache']
    assert http.post.call_count==1
    assert db.fetch_one('SELECT status FROM approval_queue ORDER BY id DESC LIMIT 1')['status']=='DELIVERED'


def test_missing_independent_proof_or_stale_content_blocks_before_post(db):
    id=draft(db);http=http_new(db,id)
    db.execute("UPDATE article_drafts SET html_content='<p>Changed after review</p>' WHERE id=?",(id,))
    result=HumanDraftDelivery(db,http).approve_and_send(id,user_confirmed=True)
    assert result['status']=='NOT_VERIFIED'
    http.post.assert_not_called()


def test_explicit_policy_disable_blocks_even_with_human_flag(db,monkeypatch):
    id=draft(db);http=http_new(db,id)
    monkeypatch.setattr(settings,'allow_human_approved_wp_drafts',False)
    with pytest.raises(PermissionError):HumanDraftDelivery(db,http).approve_and_send(id,user_confirmed=True)
    http.post.assert_not_called()


def test_new_slug_collision_never_creates_duplicate(db):
    id=draft(db);http=http_new(db,id)
    http.get.return_value.json.return_value=[{'id':999,'status':'publish','content':{'raw':'Existing public article'}}]
    assert HumanDraftDelivery(db,http).approve_and_send(id,user_confirmed=True)['reason']=='NEW_SLUG_ALREADY_EXISTS'
    http.post.assert_not_called()


def test_timeout_is_reconciled_by_get_without_duplicate_post(db):
    id=draft(db);http=http_new(db,id);http.post.side_effect=requests.Timeout('private-response')
    service=HumanDraftDelivery(db,http)
    assert service.approve_and_send(id,user_confirmed=True)['write_outcome']=='UNKNOWN'
    http.get.return_value.json.return_value=[remote(db,id)]
    result=service.approve_and_send(id,user_confirmed=True)
    assert result['status']=='DELIVERED' and http.post.call_count==1


def test_unresolved_timeout_is_never_blindly_reposted(db):
    id=draft(db);http=http_new(db,id);http.post.side_effect=requests.Timeout()
    service=HumanDraftDelivery(db,http)
    service.approve_and_send(id,user_confirmed=True)
    result=service.approve_and_send(id,user_confirmed=True)
    assert result['reason']=='UNKNOWN_DELIVERY_NOT_RECONCILED_NO_REPOST'
    assert http.post.call_count==1


def update_http(db,id,changed=False,existing_autosave=False):
    original='<p>Published original</p>'
    db.execute("INSERT INTO wordpress_posts (wp_post_id,is_mock,title,slug,url,status,content_html) VALUES (42,0,'Original','reviewed-test','https://htd.net.vn/reviewed-test/','publish',?)",(original,))
    baseline={'post_id':42,'basis':'raw','hash':hashlib.sha256(original.encode()).hexdigest()}
    db.execute("INSERT INTO article_versions (draft_id,version_number,html_content,change_reason,created_by) VALUES (?,1,?,?,'AUTONOMOUS_BASELINE')",(id,original,json.dumps(baseline)))
    parent={'id':42,'status':'publish','link':'https://htd.net.vn/reviewed-test/','content':{'raw':'Changed remotely' if changed else original}}
    http=MagicMock()
    def get(url,**kwargs):
        response=MagicMock(status_code=200)
        response.json.return_value=([{'id':444,'parent':42,'content':{'raw':'Someone else draft'}}] if existing_autosave else []) if url.endswith('/autosaves') else parent
        return response
    http.get.side_effect=get
    http.post.return_value.status_code=201;http.post.return_value.json.return_value=remote(db,id,remote_id=456,parent=42)
    return http


def test_published_update_creates_autosave_only_parent_is_unchanged(db):
    id=draft(db,'UPDATE');http=update_http(db,id)
    result=HumanDraftDelivery(db,http).approve_and_send(id,user_confirmed=True)
    assert result['status']=='DELIVERED' and result['delivery_type']=='AUTOSAVE_REVISION'
    assert http.post.call_args.args[0].endswith('/posts/42/autosaves')
    assert 'status' not in http.post.call_args.kwargs['json']
    assert result['public_post_changed'] is False


@pytest.mark.parametrize('fault',['changed','autosave'])
def test_changed_parent_or_existing_autosave_is_protected(db,fault):
    id=draft(db,'UPDATE');http=update_http(db,id,changed=fault=='changed',existing_autosave=fault=='autosave')
    assert HumanDraftDelivery(db,http).approve_and_send(id,user_confirmed=True)['status']=='NOT_VERIFIED'
    http.post.assert_not_called()
