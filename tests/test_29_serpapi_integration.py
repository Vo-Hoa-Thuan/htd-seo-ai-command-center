import json
from unittest.mock import MagicMock
import pytest
import requests
from core.config import settings
from core.db import DatabaseManager
from connectors.serpapi import SerpApiConnector,SEARCH_URL,ACCOUNT_URL
from services.competitor_monitor import CompetitorIntelligenceService


@pytest.fixture
def db(tmp_path,monkeypatch):
    value=DatabaseManager(tmp_path/'serp.db');value.init_db()
    monkeypatch.setattr(settings,'serpapi_api_key','mock-serpapi-private-credential')
    monkeypatch.setattr(settings,'serp_provider','serpapi')
    return value


def session(status=200,body=None):
    http=MagicMock()
    def get(url,**kwargs):
        response=MagicMock(status_code=status)
        response.text='<title>Competitor product</title><h1>Verified product information</h1><p>Actual page snapshot.</p>'
        response.json.return_value=body if body is not None else {'search_metadata':{'status':'Success'},'data_label':'MOCK',
            'search_parameters':{'api_key':'mock-serpapi-private-credential'},'organic_results':[{'link':'https://competitor.example/product/','position':2}]}
        return response
    http.get.side_effect=get
    return http


def targets():return [{'keyword':'android box','htd_url':'https://htd.net.vn/test/','competitor_url':'https://competitor.example/product/'}]


@pytest.mark.parametrize('overview,expected', [
    (None, 'NOT_PRESENT_IN_RESPONSE'),
    ({'references':[{'link':'https://htd.net.vn/camera/','index':7}]}, 'VERIFIED_REFERENCES'),
    ({'page_token':'mock-private-page-token','serpapi_link':'https://serpapi.com/?api_key=mock-serpapi-private-credential'}, 'NOT_VERIFIED'),
    ({'error':'not available'}, 'NOT_VERIFIED'),
    ({'references':[{'link':'http://htd.net.vn/camera/'}]}, 'NOT_VERIFIED'),
    ({'references':[{'link':'https://[broken'}]}, 'NOT_VERIFIED'),
    ({'references':[{'link':'https://htd.net.vn/?key=mock-serpapi-private-credential'}]}, 'NOT_VERIFIED'),
])
def test_ai_overview_only_uses_verified_included_references(overview, expected):
    body = {} if overview is None else {'ai_overview':overview}
    result = SerpApiConnector(db=MagicMock(),api_key='mock-serpapi-private-credential')._ai_evidence(body)
    assert result['status'] == expected
    if expected == 'VERIFIED_REFERENCES':
        assert result['references'] == [{'url':'https://htd.net.vn/camera/','reference_order':1}]
        assert 'position' not in result['references'][0]
    assert 'mock-private-page-token' not in json.dumps(result)
    assert 'mock-serpapi-private-credential' not in json.dumps(result)


def test_capture_ai_upgrades_legacy_cache_once_without_following_provider_links(db):
    body={'search_metadata':{'status':'Success'},'organic_results':[{'link':'https://other.example/','position':1}],
          'ai_overview':{'page_token':'mock-page-token','serpapi_link':'https://untrusted.example/?api_key=mock-serpapi-private-credential'}}
    http=session(body=body); service=SerpApiConnector(db,http)
    first=service.search('camera')
    legacy=dict(first);legacy.pop('ai_overview_evidence')
    db.execute('UPDATE serp_search_cache SET response_json=?',(json.dumps(legacy),))
    second=service.search('camera',capture_ai=True)
    assert http.get.call_count == 2
    assert second['ai_overview_evidence']['reason'] == 'SEPARATE_AI_REQUEST_REQUIRED'
    assert service.search('camera',capture_ai=True)['from_cache']
    assert http.get.call_count == 2
    assert all(c.args[0] == SEARCH_URL for c in http.get.call_args_list)


def test_ai_capture_limit_keeps_verified_organic_cache_without_extra_call(db,monkeypatch):
    http=session(); service=SerpApiConnector(db,http)
    first=service.search('camera');legacy=dict(first);legacy.pop('ai_overview_evidence')
    db.execute('UPDATE serp_search_cache SET response_json=?',(json.dumps(legacy),))
    monkeypatch.setattr(settings,'serpapi_monthly_request_limit',1)
    result=service.search('camera',capture_ai=True)
    assert result['verified'] and result['from_cache']
    assert result['checked_at'] == first['checked_at']
    assert result['ai_overview_evidence']['status'] == 'NOT_VERIFIED'
    http.get.assert_called_once()


def test_key_alone_does_not_create_fake_competitors_or_success(db):
    http=session()
    assert CompetitorIntelligenceService(db,http).audit_configured()['status']=='BLOCKED_BY_CONFIGURATION'
    http.get.assert_not_called()


def test_real_adapter_params_audit_proof_and_no_secret_persistence(db):
    http=session();service=CompetitorIntelligenceService(db,http)
    assert service.save_targets(targets())==1
    result=service.audit_configured()
    assert result['status']=='SUCCESS' and result['data_label']=='MOCK' and result['verified_online']==0
    assert result['reports'][0]['serp_evidence']['position']==2
    request=next(c for c in http.get.call_args_list if c.args[0]==SEARCH_URL)
    assert request.kwargs['params']['api_key']=='mock-serpapi-private-credential'
    assert request.kwargs['params']['engine']=='google' and request.kwargs['params']['gl']=='vn' and request.kwargs['params']['hl']=='vi'
    assert request.kwargs['allow_redirects'] is False
    for table in ('integration_settings','serp_search_cache','competitor_audit_runs','sync_runs'):
        assert 'mock-serpapi-private-credential' not in json.dumps(db.fetch_all('SELECT * FROM '+table))


def test_cache_skips_http_and_keeps_original_check_time_and_locale_scope(db,monkeypatch):
    http=session();connector=SerpApiConnector(db,http)
    first=connector.search('android box');again=connector.search('android box')
    assert again['from_cache'] and again['checked_at']==first['checked_at'] and http.get.call_count==1
    assert connector.usage()['requests_reserved_this_month']==1
    monkeypatch.setattr(settings,'serpapi_gl','us')
    connector.search('android box')
    assert http.get.call_count==2
    db.execute("UPDATE serp_search_cache SET expires_at='2000-01-01 00:00:00 UTC'")
    connector.search('android box')
    assert http.get.call_count==3


def test_local_monthly_cap_and_credentials_stop_before_search(db,monkeypatch):
    http=session();connector=SerpApiConnector(db,http)
    monkeypatch.setattr(settings,'serpapi_monthly_request_limit',1)
    assert connector.search('one')['verified']
    assert connector.search('two')['reason']=='SERP_LOCAL_MONTHLY_LIMIT'
    assert http.get.call_count==1
    http.get.reset_mock()
    assert SerpApiConnector(db,http,api_key='').search('one')['reason']=='MISSING_SERPAPI_API_KEY'
    http.get.assert_not_called()


@pytest.mark.parametrize('status',[401,403,429,500])
def test_serp_http_errors_never_pass_or_cache(db,status):
    connector=SerpApiConnector(db,session(status=status))
    result=connector.search('keyword')
    assert not result['verified'] and result['reason']=='SERP_HTTP_'+str(status)
    assert not db.fetch_all('SELECT * FROM serp_search_cache')
    assert connector.usage()['requests_reserved_this_month']==1


@pytest.mark.parametrize('body',[{}, {'error':'provider-private-response'}, {'search_metadata':{'status':'Processing'}},
    {'search_metadata':{'status':'Success'},'organic_results':[]},
    {'search_metadata':{'status':'Success'},'organic_results':[{'link':'https://competitor.example/a','position':True}]}])
def test_invalid_and_pending_provider_responses_are_not_verified(db,body):
    result=SerpApiConnector(db,session(body=body)).search('keyword')
    assert not result['verified'] and 'provider-private-response' not in json.dumps(result)
    assert not db.fetch_all('SELECT * FROM serp_search_cache')


def test_timeout_does_not_log_key_or_invent_position(db):
    http=session();http.get.side_effect=requests.Timeout('URL with mock-serpapi-private-credential')
    result=SerpApiConnector(db,http).search('keyword')
    assert result['reason']=='SERP_TIMEOUT' and 'results' not in result
    assert 'mock-serpapi-private-credential' not in json.dumps(result)


def test_account_probe_sanitizes_provider_response_and_does_not_spend_searches(db):
    body={'account_status':'Active','api_key':'mock-serpapi-private-credential','account_email':'private@example.test','total_searches_left':250,'searches_per_month':250}
    http=session(body=body);connector=SerpApiConnector(db,http)
    result=connector.test_connection()
    assert result['status']=='SUCCESS' and result['quota']['total_searches_left']==250
    assert 'api_key' not in json.dumps(result) and 'private@example.test' not in json.dumps(result)
    assert http.get.call_args.args[0]==ACCOUNT_URL
    assert connector.usage()['requests_reserved_this_month']==0


@pytest.mark.parametrize('row',[{'keyword':'test','htd_url':'https://elsewhere.example/a','competitor_url':'https://competitor.example/a'},
    {'keyword':'test','htd_url':'https://htd.net.vn/a','competitor_url':'https://competitor.example/a?api_key=secret'},
    {'keyword':'test','htd_url':'https://htd.net.vn/a','competitor_url':'https://htd.net.vn/b'},None])
def test_target_editor_validation_is_atomic_and_preserves_old_targets(db,row):
    service=CompetitorIntelligenceService(db)
    service.save_targets(targets())
    with pytest.raises(ValueError):service.save_targets([targets()[0],row])
    assert service.configuration()['targets']==targets()
