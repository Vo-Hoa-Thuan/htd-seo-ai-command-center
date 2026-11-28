import json
from unittest.mock import MagicMock
import pytest
import requests

from core.db import DatabaseManager
from services.competitor_monitor import CompetitorIntelligenceService


@pytest.mark.parametrize('url',['https://[broken','https://localhost/private','file:///private','https://127.0.0.1/private'])
def test_invalid_target_not_verified_without_http(db,url):
    http=MagicMock()
    result=CompetitorIntelligenceService(db,http).audit_competitor_url(url)
    assert result['verified'] is False and result['status']!='VERIFIED'
    http.get.assert_not_called()


@pytest.fixture
def db(tmp_path):
    value=DatabaseManager(tmp_path/'competitor.db');value.init_db();return value


def configure(db, serp=True):
    config={'targets':[{'keyword':'android box','htd_url':'https://htd.net.vn/test/','competitor_url':'https://competitor.example/product/'}]}
    if serp:config['serp_source']={'provider':'explicit-http-json','endpoint':'https://serp.example/search'}
    db.execute("INSERT INTO integration_settings (service_name,config_json) VALUES ('competitor_monitor',?)",(json.dumps(config),))


def session(page_status=200, serp_status=200, body=None):
    http=MagicMock()
    def get(url,**kwargs):
        response=MagicMock(status_code=serp_status if 'serp.example' in url else page_status)
        response.text='<html><title>Competitor product</title><h1>Android Box</h1><p>Verified page text.</p></html>'
        response.json.return_value=body if body is not None else {'data_label':'MOCK','organic_results':[{'link':'https://competitor.example/product/','position':3}]}
        return response
    http.get.side_effect=get;return http


def test_missing_configuration_does_not_fetch_or_succeed(db):
    http=session();result=CompetitorIntelligenceService(db,http).audit_configured()
    assert result['status']=='BLOCKED_BY_CONFIGURATION'
    http.get.assert_not_called()


def test_checks_configured_page_and_serp_with_persisted_evidence(db):
    configure(db);http=session();result=CompetitorIntelligenceService(db,http).audit_configured()
    assert result['status']=='SUCCESS' and result['data_label']=='MOCK'
    assert result['verified_pages']==1 and result['verified_online']==0
    report=result['reports'][0]
    assert report['evidence']['url']=='https://competitor.example/product/'
    assert report['evidence']['checked_at'] and report['evidence']['content_hash']
    assert report['serp_evidence']['position']==3
    assert report['serp_evidence']['source_url']=='https://serp.example/search'
    saved=db.fetch_all('SELECT * FROM competitor_audit_runs')
    assert saved and json.loads(saved[-1]['evidence_json'])['serp']['position']==3
    assert http.get.call_count==2
    assert all(call.kwargs['allow_redirects'] is False for call in http.get.call_args_list)


def test_no_serp_means_page_only_not_overall_success(db):
    configure(db,serp=False);result=CompetitorIntelligenceService(db,session()).audit_configured()
    assert result['status']=='NOT_VERIFIED' and result['page_status']=='VERIFIED'
    assert result['serp_status']=='NOT_VERIFIED'
    assert 'position' not in result['reports'][0]['serp_evidence']


@pytest.mark.parametrize('status',[429,500])
def test_page_http_errors_never_produce_success(db,status):
    configure(db);result=CompetitorIntelligenceService(db,session(page_status=status)).audit_configured()
    assert result['status']=='NOT_VERIFIED' and result['verified_pages']==0


@pytest.mark.parametrize('body',[{}, {'error':'provider failure'}, {'results':[]}, {'results':[{'url':'https://competitor.example/product','position':True}]}])
def test_invalid_serp_never_invents_positions(db,body):
    configure(db);result=CompetitorIntelligenceService(db,session(body=body)).audit_configured()
    assert result['status']=='NOT_VERIFIED'
    assert 'position' not in result['reports'][0]['serp_evidence']


def test_timeout_and_empty_or_challenge_pages_are_unverified(db):
    http=MagicMock();http.get.side_effect=requests.Timeout()
    service=CompetitorIntelligenceService(db,http)
    assert service.audit_competitor_url('https://competitor.example/a')['status']=='NOT_VERIFIED'
    http.get.side_effect=None;http.get.return_value.status_code=200
    for text in ('','<title>Just a moment</title><h1>Verify you are human</h1>'):
        http.get.return_value.text=text
        assert service.audit_competitor_url('https://competitor.example/a')['status']=='NOT_VERIFIED'
