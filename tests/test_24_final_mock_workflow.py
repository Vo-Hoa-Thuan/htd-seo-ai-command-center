"""START ALL -> daily sync -> audit -> scoring -> real QA -> human gate.

External transports/generation are explicit mocks. SQLite, job claims, QA-14
validation/cache/proof, dependency handling and approval are real application code.
"""
import threading
from unittest.mock import patch, MagicMock

from core.config import settings
from core.db import DatabaseManager
from core.orchestrator import WorkflowOrchestrator
from core.approvals import approve_draft
from core.normalization import get_rolling_date_range
from connectors.gsc import GSCConnector
from connectors.ga4 import GA4Connector
from connectors.wordpress import WordPressConnector
from services.content_generator import ContentGeneratorService
from services.sitemap_crawler import LiveSitemapCrawler
from services.page_auditor import PageAuditorService
import tests.test_18_production_e2e_regression as samples
from tests.test_21_independent_reviewer import transport
import pytest


@pytest.mark.parametrize('ga4_failure',[False,True])
@pytest.mark.parametrize('review_provider',['gemini','groq'])
@pytest.mark.parametrize('autonomous',[False,True])
def test_start_all_to_human_gate_without_wordpress_write(tmp_path, monkeypatch, ga4_failure, review_provider, autonomous):
    db=DatabaseManager(tmp_path/'e2e.db'); db.init_db()
    monkeypatch.setattr(settings,'autonomous_mode',autonomous)
    monkeypatch.setattr(settings,'qa_reviewer_api_key','mock-review-key')
    monkeypatch.setattr(settings,'qa_reviewer_provider',review_provider)
    if review_provider=='groq':
        monkeypatch.setattr(settings,'groq_api_key','mock-groq-credential')
        monkeypatch.setattr(settings,'serpapi_api_key','mock-serp-credential')
        monkeypatch.setattr(settings,'serp_provider','serpapi')
        from services.competitor_monitor import CompetitorIntelligenceService
        CompetitorIntelligenceService(db).save_targets([{'keyword':'android box','htd_url':'https://htd.net.vn/lap-android-box/','competitor_url':'https://competitor.example/product/'}])
    assert settings.qa_independent_review_required and settings.wp_read_only_mode and not settings.allow_autopublish
    db.execute("INSERT INTO products (product_code,product_name,product_group,source_file,source_sheet) VALUES ('D14-ULTRA','Android Box HTD D14 Ultra New','Android Box','mock','mock')")
    db.execute("INSERT INTO product_facts (product_code,fact_category,attribute_name,attribute_value,source_file,sheet_name,cell_or_range) VALUES ('D14-ULTRA','hardware','RAM / ROM','4GB / 64GB','mock','mock','B2')")
    db.execute("INSERT INTO content_master (stt,wp_category,seo_cluster,primary_keyword,normalized_keyword,search_intent,priority,source_file,source_sheet,source_row) VALUES (1,'HƯỚNG DẪN','Test','lắp đặt android box cho ô tô','lap dat android box cho o to','Informational','P1','mock','mock',1)")
    db.execute("INSERT INTO keyword_url_matches (master_id,stt,primary_keyword,recommended_action,primary_matched_url,confidence,evidence_reason) VALUES (1,1,'lắp đặt android box cho ô tô','NEW','https://htd.net.vn/lap-android-box/',.99,'mock')")
    orch=object.__new__(WorkflowOrchestrator); orch._initialized=False; orch.__init__(db)
    _,day=get_rolling_date_range()
    gsc_sync,ga4_sync=GSCConnector.sync_incremental,GA4Connector.sync_incremental
    def sync_gsc(self, **kwargs):
        return gsc_sync(self,**kwargs,data_label='MOCK',mock_rows=[{'metric_date':day,'query':'lắp đặt android box cho ô tô','page_url':'https://htd.net.vn/lap-android-box/','clicks':10,'impressions':100,'ctr':.1,'average_position':5}])
    def sync_ga4(self, **kwargs):
        if ga4_failure:
            raise TimeoutError('mock GA4 timeout')
        return ga4_sync(self,**kwargs,data_label='MOCK',mock_rows=[{'metric_date':day,'landing_page_path':'/lap-android-box/','channel_group':'Organic Search','sessions':20,'engaged_sessions':10,'engagement_rate':.5,'key_events':1}])
    original_sitemap=LiveSitemapCrawler.sync_live_sitemap
    def sitemap(self):
        return original_sitemap(self,xml_override='<urlset><url><loc>https://htd.net.vn/lap-android-box/</loc></url></urlset>')
    def audit(self,url):
        return self.audit_html_payload(url,200,'<html><title>Existing page</title><h1>Existing page</h1><p>Original snapshot.</p></html>')
    html=samples.Test18ProductionE2ERegression()._sample_valid_html()
    if autonomous:
        from services.content_matcher import ContentMatcherService
        from connectors.wordpress_reader import WordPressReadOnlyReader
        from tests.test_31_autonomous_planning import llm
        monkeypatch.setattr(ContentMatcherService,'match_all_master_keywords',lambda self: {'matched':1})
        monkeypatch.setattr('services.autonomous_planner.GeminiLLMConnector',lambda db:llm())
        def read_posts(self):
            db.execute("INSERT INTO wordpress_posts (wp_post_id,is_mock,title,slug,url,status,content_html,seo_meta_json) VALUES (42,0,'Existing','lap-android-box','https://htd.net.vn/lap-android-box/','publish','Original snapshot.','{\"content_basis\":\"raw\"}')")
            return {'status':'SUCCESS','rows_processed':1}
        monkeypatch.setattr(WordPressReadOnlyReader,'sync_posts',read_posts)
        db.execute("UPDATE keyword_url_matches SET recommended_action='UPDATE'")
    def generate(self,stt,**kwargs):
        d=db.execute("INSERT INTO article_drafts (stt,primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action,target_existing_url,word_count) VALUES (1,'lắp đặt android box cho ô tô','Hướng dẫn lắp đặt Android Box cho ô tô','Hướng dẫn kiểm tra kết nối','lap-android-box','HƯỚNG DẪN','Informational',?,'NEW','https://htd.net.vn/lap-android-box/',1000)",(html,))
        if autonomous:db.execute("UPDATE article_drafts SET recommended_action='UPDATE' WHERE id=?",(d,))
        return {'draft_id':d,'html_content':html,'recommended_action':'UPDATE' if autonomous else 'NEW'}
    http=transport()
    from tests.test_29_serpapi_integration import session as serp_transport
    serp_http=serp_transport()
    if review_provider=='groq':
        from tests.test_28_groq_reviewer import transport as groq_transport
        http=groq_transport()
    with patch.object(orch,'start_worker'), patch.object(GSCConnector,'test_connection',return_value=(True,'MOCK','explicit mock')), patch.object(GA4Connector,'test_connection',return_value=(True,'MOCK','explicit mock')), patch.object(GSCConnector,'sync_incremental',sync_gsc), patch.object(GA4Connector,'sync_incremental',sync_ga4), patch.object(LiveSitemapCrawler,'sync_live_sitemap',sitemap), patch.object(PageAuditorService,'crawl_live_url',audit), patch.object(ContentGeneratorService,'generate_html_draft',generate), patch('services.independent_reviewer.requests.post',side_effect=http.post), patch('services.competitor_monitor.requests.get',side_effect=serp_http.get), patch.object(WordPressConnector,'push_or_update_draft') as wp_write:
        first=orch.start_all_seo_automation()
        assert first['jobs_submitted']==6
        assert orch.start_all_seo_automation()['jobs_submitted']==0
        for _ in range(10):
            job=orch._fetch_next_executable_job()
            if not job:break
            orch._execute_job(job)
        jobs=db.fetch_all('SELECT job_type,status,error,result_json FROM workflow_jobs')
        assert sum(j['status']=='COMPLETED' for j in jobs)==4+int(review_provider=='groq')-int(ga4_failure), [(j['job_type'],j['status'],j['error'],j['result_json']) for j in jobs]
        assert next(j for j in jobs if j['job_type']=='gsc_ga4_sync')['status']==('PARTIAL' if ga4_failure else 'COMPLETED')
        assert next(j for j in jobs if j['job_type']=='competitor_audit')['status']==('COMPLETED' if review_provider=='groq' else 'BLOCKED')
        assert sum(j['status']=='APPROVAL_PENDING' for j in jobs)==1, jobs
        pending=orch.get_pending_approvals()
        assert len(pending)==1
        d=pending[0]['draft_id']
        with pytest.raises(PermissionError):
            orch.deploy_approved_draft(d,user_confirmed=True,mock_mode=True)
        wp_write.assert_not_called()
        assert http.post.call_count==1
    if autonomous:
        assert db.fetch_one('SELECT COUNT(*) AS n FROM autonomous_plan_items')['n']==1
        assert db.fetch_one("SELECT COUNT(*) AS n FROM seo_tasks WHERE task_type='AI_PLANNED_CONTENT' AND kanban_status='Review'")['n']==1
        from services.human_wp_delivery import HumanDraftDelivery
        with pytest.raises(PermissionError):HumanDraftDelivery(db).approve_and_send(d)
        return
    approve_draft(db,d,actor='human-test',user_confirmed=True,mock_mode=True)
    deployed=orch.deploy_approved_draft(d,user_confirmed=True,mock_mode=True)
    assert deployed['deploy_result']['mode']=='LOCAL_MOCK'
    assert deployed['post_deployment_qa']['status']=='NOT_APPLICABLE'
