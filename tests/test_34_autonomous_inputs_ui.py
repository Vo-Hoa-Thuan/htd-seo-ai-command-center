import json
from pathlib import Path
from unittest.mock import MagicMock,patch
import pytest
from streamlit.testing.v1 import AppTest
from core.config import settings
from core.db import db_manager
from connectors.wordpress_reader import WordPressReadOnlyReader
from connectors.serpapi import SerpApiConnector
from services.competitor_monitor import CompetitorIntelligenceService
from tests.test_31_autonomous_planning import db


def response(posts,status=200,headers=None):
    r=MagicMock(status_code=status,headers=headers or {})
    r.json.return_value=posts
    return r


def post(id=42):
    return {'id':id,'link':'https://htd.net.vn/test/','status':'publish','slug':'test','title':{'raw':'Existing'},'content':{'raw':'Original'},'excerpt':{'rendered':''}}


def test_wordpress_reader_is_get_only_and_idempotent(db):
    http=MagicMock();http.get.return_value=response([post()])
    reader=WordPressReadOnlyReader(db,http)
    assert reader.sync_posts()['status']=='SUCCESS'
    assert reader.sync_posts()['status']=='SUCCESS'
    assert db.fetch_one('SELECT COUNT(*) AS n FROM wordpress_posts')['n']==1
    assert db.fetch_one('SELECT is_mock FROM wordpress_posts')['is_mock']==0
    http.post.assert_not_called();http.put.assert_not_called();http.delete.assert_not_called()


@pytest.mark.parametrize('fault',['http','identity','pagination'])
def test_unverified_wordpress_read_never_commits_partial_results(db,fault):
    http=MagicMock()
    if fault=='http':http.get.return_value=response([],403)
    if fault=='identity':http.get.return_value=response([post(),post(-1)])
    if fault=='pagination':http.get.return_value=response([post() for _ in range(100)],headers={'X-WP-TotalPages':'20'})
    assert WordPressReadOnlyReader(db,http).sync_posts(max_pages=1)['status']=='NOT_VERIFIED'
    assert not db.fetch_all('SELECT * FROM wordpress_posts')
    http.post.assert_not_called()


def test_competitor_discovery_uses_only_actual_serp_urls_and_caches_attempts(db,monkeypatch):
    monkeypatch.setattr(settings,'serp_provider','serpapi');monkeypatch.setattr(settings,'serpapi_api_key','mock')
    proof={'verified':True,'data_label':'LIVE','results':[{'url':'https://competitor.example/real-product/','position':1}]}
    with patch.object(SerpApiConnector,'search',return_value=proof) as search:
        service=CompetitorIntelligenceService(db)
        assert service.discover_targets()['targets_added']==1
        assert service.configuration()['targets'][0]['competitor_url']==proof['results'][0]['url']
        assert service.discover_targets()['status']=='SKIPPED'
        assert search.call_count==1


@pytest.mark.parametrize('missing_key',[False,True])
def test_no_competitor_targets_fabricated_when_serp_unverified(db,monkeypatch,missing_key):
    monkeypatch.setattr(settings,'serp_provider','serpapi');monkeypatch.setattr(settings,'serpapi_api_key','' if missing_key else 'mock')
    with patch.object(SerpApiConnector,'search',return_value={'verified':False,'results':[]}) as search:
        service=CompetitorIntelligenceService(db)
        result=service.discover_targets()
        assert result['status']==('BLOCKED_BY_CONFIGURATION' if missing_key else 'NOT_VERIFIED')
        assert not service.configuration().get('targets')
        if missing_key:search.assert_not_called()


@pytest.mark.parametrize('page',['00_Automation_Center.py','09_60_Day_Plan.py','02_Connections.py'])
def test_autonomous_pages_render_without_starting_work_or_writing_wordpress(monkeypatch,page):
    monkeypatch.setattr(settings,'autonomous_mode',True)
    db_manager.init_db()
    with patch('core.orchestrator.WorkflowOrchestrator.start_worker') as worker,patch('services.human_wp_delivery.HumanDraftDelivery.approve_and_send') as delivery,patch.object(SerpApiConnector,'search') as serp:
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'pages'/page)).run(timeout=8)
        assert not app.exception,[e.message for e in app.exception]
        worker.assert_not_called();delivery.assert_not_called();serp.assert_not_called()
