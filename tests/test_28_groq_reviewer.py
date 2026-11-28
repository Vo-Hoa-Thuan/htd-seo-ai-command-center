import hashlib
import json
from unittest.mock import MagicMock
import pytest
import requests

from core.config import settings
from core.db import DatabaseManager
from core.approvals import approve_draft
from connectors.groq_llm import GroqReviewerConnector,GROQ_API_BASE
from services.independent_reviewer import IndependentReviewer,CHECKS
from services.qa_pipeline import Advanced15LayerQAPipeline


@pytest.fixture
def db(tmp_path,monkeypatch):
    value=DatabaseManager(tmp_path/'groq.db');value.init_db()
    monkeypatch.setattr(settings,'qa_reviewer_provider','groq')
    monkeypatch.setattr(settings,'qa_reviewer_model','')
    monkeypatch.setattr(settings,'groq_api_key','mock-groq-credential')
    return value


def transport(verdict='PASS',status=200,finish='stop',mutate=None):
    http=MagicMock()
    def post(*args,**kwargs):
        payload=json.loads(kwargs['json']['messages'][1]['content'])
        result={'content_hash':payload['content_hash'],'evidence_hash':payload['evidence_hash'],'verdict':verdict,'checks':{k:verdict=='PASS' for k in CHECKS},
                'issues':[] if verdict=='PASS' else [{'severity':'HIGH','message':'Unverified claim','evidence':payload['article'][:32]}]}
        if mutate:mutate(result)
        response=MagicMock(status_code=status)
        response.json.return_value={'choices':[{'finish_reason':finish,'message':{'content':json.dumps(result)}}],'usage':{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30}}
        return response
    http.post.side_effect=post
    return http


@pytest.mark.parametrize('verdict',['PASS','FAIL'])
def test_groq_review_uses_bound_evidence_and_actual_verdict(db,verdict):
    http=transport(verdict);reviewer=IndependentReviewer(db,http)
    layer=Advanced15LayerQAPipeline(db,reviewer).run_layer_14_independent_review({},[],'<p>Article</p>','test')
    assert layer.status==verdict and layer.layer_type=='LLM_REVIEWED'
    assert layer.details['provider']=='groq'
    request=http.post.call_args
    assert request.args[0]==GROQ_API_BASE+'/chat/completions'
    assert request.kwargs['headers']['Authorization']=='Bearer mock-groq-credential'
    assert request.kwargs['json']['response_format']['json_schema']['strict'] is True
    assert request.kwargs['timeout']==(5,20) and request.kwargs['allow_redirects'] is False
    ledger=db.fetch_one('SELECT * FROM token_usage_log')
    assert ledger['model_name'].startswith('groq/') and ledger['total_tokens']>=30


@pytest.mark.parametrize('status',[401,403,429,500])
def test_http_errors_never_pass_or_fallback_to_gemini(db,status):
    http=transport(status=status)
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['status']=='NOT_VERIFIED' and result['reason']=='HTTP_'+str(status)
    assert not db.fetch_all('SELECT * FROM independent_reviews')
    assert http.post.call_count==1


@pytest.mark.parametrize('fault',[requests.Timeout('mock-private-key'),requests.ConnectionError('mock-private-key')])
def test_network_errors_are_unverified_and_sanitized(db,fault):
    http=transport();http.post.side_effect=fault
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['status']=='NOT_VERIFIED' and 'mock-private-key' not in json.dumps(result)


@pytest.mark.parametrize('mode',['credential','budget','provider'])
def test_preconditions_stop_before_http_and_do_not_bypass_qa(db,monkeypatch,mode):
    http=transport()
    if mode=='credential':
        monkeypatch.setattr(settings,'groq_api_key','')
        monkeypatch.setattr(settings,'gemini_api_key','mock-gemini-is-not-a-groq-key')
    elif mode=='budget':monkeypatch.setattr(settings,'daily_token_budget',1)
    else:monkeypatch.setattr(settings,'qa_reviewer_provider','unknown')
    result=IndependentReviewer(db,http).review('<p>Article</p>','test')
    assert result['status']=='NOT_VERIFIED'
    http.post.assert_not_called()


@pytest.mark.parametrize('fault',['truncated','hash','contradiction','schema'])
def test_invalid_groq_output_is_never_verified(db,fault):
    def mutate(result):
        if fault=='hash':result['content_hash']='wrong'
        if fault=='contradiction':result['checks']['seo']=False
        if fault=='schema':result['unexpected']='not allowed'
    http=transport(finish='length' if fault=='truncated' else 'stop',mutate=mutate)
    assert IndependentReviewer(db,http).review('<p>Article</p>','test')['status']=='NOT_VERIFIED'
    assert not db.fetch_all('SELECT * FROM independent_reviews')


def test_cache_and_approval_proof_are_scoped_to_provider(db,monkeypatch):
    html='<p>Article</p>';http=transport();reviewer=IndependentReviewer(db,http)
    result=reviewer.review(html,'test')
    assert reviewer.review(html,'test')['from_cache'] and http.post.call_count==1
    report={'overall_status':'PASS','content_hash':hashlib.sha256(html.encode()).hexdigest(),'independent_review':dict(result,review_context={})}
    draft=db.execute("INSERT INTO article_drafts (primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action,qa_status,qa_report_json) VALUES ('test','Title','Description','test','test','Definition',?,'NEW','PASS',?)",(html,json.dumps(report)))
    approve_draft(db,draft,actor='human-test',user_confirmed=True)
    groq_key=reviewer.prepare(html,'test')[0]
    monkeypatch.setattr(settings,'qa_reviewer_provider','gemini')
    monkeypatch.setattr(settings,'qa_reviewer_model',settings.groq_model_name)
    assert reviewer.prepare(html,'test')[0]!=groq_key
    with pytest.raises(ValueError,match='stale|expired|unverified'):
        approve_draft(db,draft,actor='human-test',user_confirmed=True)


def test_connection_probe_checks_model_only_and_missing_key_does_not_call(db):
    http=MagicMock();http.get.return_value.status_code=200
    http.get.return_value.json.return_value={'data':[{'id':settings.groq_model_name}]}
    assert GroqReviewerConnector(http).test_connection()[0]
    http.post.assert_not_called()
    http.get.reset_mock()
    assert not GroqReviewerConnector(http,api_key='').test_connection()[0]
    http.get.assert_not_called()
