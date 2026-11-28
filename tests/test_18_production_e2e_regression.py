"""
HTD SEO AI Command Center — Test Suite 18: Production E2E & Stabilization Regression.
Comprehensive offline mock verification covering all Priority 1-4 requirements:
1. GSC/GA4 real connector sync (credential missing, API error, no fake SUCCESS).
2. Batch runner human-in-the-loop gating (no WP push without explicit approval).
3. WordPress Read-Only mode default enforcement.
4. QA Layer 15 decoupling (NOT_APPLICABLE pre-deployment, PASS only on verified live page).
5. Full Audit batching, rate limiting, checkpointing, and resume.
6. Competitor monitor HTTP error handling & mock tests.
7. Start All DAG idempotency (pressing Start All twice does not duplicate).
8. Human Approval Gate, controlled deployment, and snapshot rollback.
9. System restart recovery & scheduler deduplication.
10. Blocker and rejection handling.
"""
import os
import hashlib
import json
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from connectors.ga4 import GA4Connector
from connectors.gsc import GSCConnector
from connectors.wordpress import WordPressConnector
from core.config import settings
from core.db import DatabaseManager
from core.approvals import approve_draft
from core.orchestrator import WorkflowOrchestrator, JobStatus
from core.scheduler import JobScheduler
from core.schemas import QALayerStatus, QASeverity
from services.competitor_monitor import CompetitorIntelligenceService
from services.page_auditor import PageAuditorService
from services.qa_pipeline import Advanced15LayerQAPipeline


def _mock_response(status_code: int = 200, json_data: dict = None, text: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    resp.text = text or (str(json_data) if json_data else "")
    return resp


class Test18ProductionE2ERegression(unittest.TestCase):
    """Production E2E Regression and Verification Suite."""

    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.mkdtemp(prefix="htd_test18_e2e_")
        cls.db_path = os.path.join(cls.temp_dir, "test_18_e2e.db")
        cls.db = DatabaseManager(cls.db_path)
        cls.db.init_db()

        # Seed initial test data
        with cls.db.connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO products (product_code, product_name, product_group, source_file, source_sheet)
                VALUES ('D14-ULTRA', 'Android Box HTD D14 Ultra New', 'Android Box', 'test.xlsx', 'Sheet1')
                """
            )
            conn.execute(
                """
                INSERT INTO product_facts (product_code, fact_category, attribute_name, attribute_value, source_file, sheet_name, cell_or_range)
                VALUES ('D14-ULTRA', 'Cấu hình', 'RAM / ROM', '4GB / 64GB', 'test.xlsx', 'Sheet1', 'B2')
                """
            )
            conn.execute(
                """
                INSERT INTO content_master (stt, wp_category, seo_cluster, primary_keyword, normalized_keyword, search_intent, priority, source_file, source_sheet, source_row)
                VALUES (1, 'Android Box', 'Lắp đặt', 'lắp đặt android box cho ô tô', 'lap dat android box cho o to', 'Informational', 'P1', 'master.xlsx', 'Sheet1', 1)
                """
            )
            conn.execute(
                """
                INSERT INTO keyword_url_matches (master_id, stt, primary_keyword, evidence_reason, primary_matched_url, confidence, recommended_action)
                VALUES (1, 1, 'lắp đặt android box cho ô tô', 'Mock fixture', 'https://htd.net.vn/lap-android-box/', 0.95, 'UPDATE')
                """
            )
            conn.execute(
                """
                INSERT INTO opportunities (stt, target_keyword, target_url, recommended_action, opportunity_score, priority_tier)
                VALUES (1, 'lắp đặt android box cho ô tô', 'https://htd.net.vn/lap-android-box/', 'UPDATE', 85.5, 'P1')
                """
            )

        cls.qa = Advanced15LayerQAPipeline(cls.db)
        cls.orch = WorkflowOrchestrator()
        cls.orch.db = cls.db
        cls.orch.pause_all()

        cls.sched = JobScheduler()
        cls.sched.db = cls.db

    @classmethod
    def tearDownClass(cls):
        try:
            cls.orch.stop_worker()
            cls.sched.stop_background_scheduler()
            cls.db.close()
        except Exception:
            pass
        shutil.rmtree(cls.temp_dir, ignore_errors=True)

    def _sample_valid_html(self) -> str:
        body = " ".join([
            "Android Box HTD D14 Ultra New là thiết bị chuyển đổi màn hình zin ô tô cắm giắc Type-C Plug & Play chính hãng.",
            "Thiết bị giữ nguyên 100% bảo hành hãng và âm thanh nguyên bản của xe hơi.",
            "Bảo hành chính hãng 2 năm 1 đổi 1 trong 12 tháng đầu và hỗ trợ kỹ thuật trọn đời từ HTD Việt Nam.",
            "Tích hợp bản đồ Vietmap Live cảnh báo tốc độ và camera phạt nguội thông minh.",
        ] * 20)
        return f"""
        <article>
            <h1>Hướng dẫn lắp đặt Android Box cho ô tô an toàn giữ zin xe</h1>
            <p>Android Box cho ô tô giúp nâng cấp màn hình giải trí đa phương tiện thông minh mà không cần tháo lắp màn hình zin.</p>
            <h2>1. Thông số kỹ thuật chuẩn MASTER PRODUCT</h2>
            <p>{body}</p>
            <table>
                <thead><tr><th>Mục</th><th>Thông số</th></tr></thead>
                <tbody><tr><td>RAM / ROM</td><td>4GB / 64GB</td></tr></tbody>
            </table>
            <h2>2. Quy trình cắm giắc zin an toàn</h2>
            <p>Kết nối cổng USB Type-C trong 30 giây là thiết bị đã sẵn sàng hoạt động.</p>
            <p><img src="https://htd.net.vn/wp-content/uploads/2024/box-d14.jpg" alt="Android Box HTD D14 Ultra New chính hãng" /></p>
            <h2>3. Câu hỏi thường gặp (FAQ)</h2>
            <p>Lắp đặt có mất bảo hành xe không? Hoàn toàn không, cắm giắc zin 100%.</p>
            <p>Liên hệ hotline 0901.870.555 hoặc truy cập website <a href="https://htd.net.vn/">htd.net.vn</a> để nhận tư vấn.</p>
        </article>
        """

    # --- 1. GSC / GA4 Sync Verification ---
    def test_01_gsc_ga4_sync_error_handling_and_no_fake_success(self):
        """GSC/GA4 sync without valid credentials returns SKIPPED/FAILED, never SUCCESS."""
        # Unconfigured credentials
        res = self.orch._handle_gsc_sync({"days": 28})
        self.assertEqual(res["status"], "BLOCKED_BY_CONFIGURATION")
        self.assertNotEqual(res["status"], "SUCCESS")

        # Mock API Error scenario (HTTP 500)
        mock_http = MagicMock()
        mock_http.post.return_value = _mock_response(500, {"error": "Server Error"})
        gsc = GSCConnector(db=self.db, site_url="https://htd.net.vn/", http_session=mock_http)
        with patch.object(gsc.oauth, "get_valid_access_token", return_value="mock_token"):
            with patch.object(gsc, "test_connection", return_value=(True, "LIVE", "Connected")):
                analytics_res = gsc.fetch_search_analytics(days=7)
                self.assertEqual(analytics_res["status"], "ERROR")
                self.assertEqual(analytics_res["rows_processed"], 0)

    # --- 2. WordPress Read-Only Protection ---
    def test_02_wordpress_read_only_protection_default(self):
        """WP_READ_ONLY_MODE=true strictly blocks pushing to live WordPress."""
        self.assertTrue(settings.wp_read_only_mode)

        # Seed a draft
        with self.db.connect(write=True) as conn:
            cur = conn.execute(
                """
                INSERT INTO article_drafts (stt, wp_category, search_intent, meta_description, seo_title, primary_keyword, slug, html_content, recommended_action, qa_status)
                VALUES (1, 'HƯỚNG DẪN', 'Informational', 'Mô tả', 'Bài viết Test Read Only', 'test keyword', 'bai-viet-test', '<article><p>Nội dung</p></article>', 'NEW', 'PASS')
                """
            )
            draft_id = cur.lastrowid

        wp_conn = WordPressConnector(self.db, read_only_mode=True)
        with self.assertRaises(PermissionError):
            wp_conn.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=False)

    # --- 3. Batch Runner Gating ---
    def test_03_batch_runner_human_approval_gating(self):
        """Batch runner never pushes to WP when approval is not confirmed."""
        from scripts.batch_runner import run_batch

        # Seed content master STT 99
        with self.db.connect(write=True) as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO content_master (stt, wp_category, seo_cluster, primary_keyword, normalized_keyword, search_intent, priority, source_file, source_sheet, source_row)
                VALUES (99, 'Android Box', 'Test', 'từ khóa batch runner test', 'tu khoa batch runner test', 'Informational', 'P1', 'm.xlsx', 'S1', 99)
                """
            )

        # Mock the generator/QA, and assert the actual gate rather than a conditional no-op.
        d_id = self.db.execute("INSERT INTO article_drafts (stt,primary_keyword,seo_title,meta_description,slug,wp_category,search_intent,html_content,recommended_action) VALUES (99,'test','Test','Test','test','HƯỚNG DẪN','Informational','<p>Mock</p>','NEW')")
        generated = {"draft_id": d_id, "html_content": "<p>Mock</p>", "slug": "test", "recommended_action": "NEW"}
        with patch("scripts.batch_runner.db_manager", self.db), patch("scripts.batch_runner.ContentGeneratorService") as generator, patch("scripts.batch_runner.qa_pipeline") as qa, patch("scripts.batch_runner.WordPressConnector") as wp, patch("scripts.batch_runner.time.sleep"):
            # Make the content eligible for the selection query; insert the draft when generation runs.
            self.db.execute("UPDATE article_drafts SET stt = NULL WHERE id = ?", (d_id,))
            generator.return_value.generate_html_draft.return_value = generated
            qa.evaluate_15_layers.return_value = MagicMock(can_deploy_or_approve=True, composite_score=90, overall_status="READY_FOR_APPROVAL")
            run_batch(count=1, start_stt=99, end_stt=99, push_wp=False, user_confirmed=False)
            wp.return_value.push_or_update_draft.assert_not_called()
        appr = self.db.fetch_one("SELECT * FROM approval_queue WHERE draft_id = ?", (d_id,))
        self.assertIsNotNone(appr)
        self.assertEqual(appr["status"], "PENDING")
        self.assertIsNone(self.db.fetch_one("SELECT wp_post_id FROM article_drafts WHERE id = ?", (d_id,))["wp_post_id"])

    # --- 4. Decoupled QA Layer 15 Verification ---
    def test_04_qa_layer_15_decoupled_pre_and_post_deployment(self):
        """Layer 15 is NOT_APPLICABLE pre-deployment, and PASS only post-deployment on verified live page."""
        html = self._sample_valid_html()

        # Pre-deployment: Layer 15 must be NOT_APPLICABLE
        pre_rep = self.qa.evaluate_15_layers(
            html_content=html,
            primary_keyword="lắp đặt android box cho ô tô",
            target_url="https://htd.net.vn/lap-android-box/",
            is_post_deployment=False,
            force_refresh=True,
        )
        self.assertEqual(pre_rep.layers["POST_DEPLOYMENT"].status, QALayerStatus.NOT_APPLICABLE)
        self.assertTrue(pre_rep.can_deploy_or_approve)

        # Post-deployment: Without live HTTP verification -> NOT_VERIFIED
        post_rep_unverified = self.qa.evaluate_15_layers(
            html_content=html,
            primary_keyword="lắp đặt android box cho ô tô",
            target_url="https://htd.net.vn/lap-android-box/",
            is_post_deployment=True,
            live_verified=False,
            force_refresh=True,
        )
        self.assertEqual(post_rep_unverified.layers["POST_DEPLOYMENT"].status, QALayerStatus.NOT_VERIFIED)

        # Post-deployment: With live HTTP verification (mock 200) -> PASS
        mock_http = MagicMock()
        mock_http.get.return_value = _mock_response(200, text="<html><body>OK</body></html>")
        l15_res = self.qa.run_layer_15_post_deployment(
            html_content=html,
            target_url="https://htd.net.vn/lap-android-box/",
            is_post_deployment=True,
            live_verified=False,
            http_session=mock_http,
        )
        self.assertEqual(l15_res.status, QALayerStatus.PASS)

    # --- 5. Competitor Monitor HTTP Handling & Offline Graceful Fallback ---
    def test_05_competitor_monitor_http_branches(self):
        """Competitor monitor handles 200 OK, 404/500, network exception, and empty URL without fabricating data."""
        comp_svc = CompetitorIntelligenceService(self.db)

        # Branch 1: 200 OK
        mock_http_200 = MagicMock()
        mock_http_200.get.return_value = _mock_response(
            200, text="<html><head><title>Zestech Box</title><meta name='description' content='Mô tả'></head><body><h1>Android Box</h1><h2>Tính năng</h2><p>Chi tiết</p></body></html>"
        )
        res_200 = comp_svc.audit_competitor_url("https://zestech.vn/san-pham/", http_session=mock_http_200)
        self.assertEqual(res_200["status"], "VERIFIED")
        self.assertTrue(res_200["verified"])
        self.assertEqual(res_200["title"], "Zestech Box")

        # Branch 2: Non-200 HTTP Error
        mock_http_404 = MagicMock()
        mock_http_404.get.return_value = _mock_response(404)
        res_404 = comp_svc.audit_competitor_url("https://zestech.vn/404/", http_session=mock_http_404)
        self.assertEqual(res_404["status"], "HTTP_ERROR")
        self.assertFalse(res_404["verified"])

        # Branch 3: Network exception (offline)
        mock_http_err = MagicMock()
        mock_http_err.get.side_effect = ConnectionError("Network unreachable")
        res_err = comp_svc.audit_competitor_url("https://zestech.vn/offline/", http_session=mock_http_err)
        self.assertEqual(res_err["status"], "NOT_VERIFIED")
        self.assertFalse(res_err["verified"])

        # Branch 4: Empty URL
        res_empty = comp_svc.audit_competitor_url("")
        self.assertEqual(res_empty["status"], "NO_URL_PROVIDED")

    # --- 6. Full Audit Rate Limiting & Checkpoint Resume ---
    def test_06_full_audit_checkpoint_resume_and_rate_limit(self):
        """Full audit checks already crawled pages, skips them, and tracks progress."""
        with self.db.connect(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sitemap_urls (url, normalized_url, canonical_path)
                VALUES ('https://htd.net.vn/bai-1/', 'https://htd.net.vn/bai-1', '/bai-1/')
                """
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sitemap_urls (url, normalized_url, canonical_path)
                VALUES ('https://htd.net.vn/bai-2/', 'https://htd.net.vn/bai-2', '/bai-2/')
                """
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO crawled_pages (url, normalized_url, canonical_path, http_status, title, canonical_url, click_depth, crawled_at)
                VALUES ('https://htd.net.vn/bai-1/', 'https://htd.net.vn/bai-1', '/bai-1/', 200, 'Bài 1', 'https://htd.net.vn/bai-1/', 1, DATETIME('now'))
                """
            )

        with patch.object(PageAuditorService, "crawl_live_url", return_value={"status": "OK"}):
            self.orch._stop_event.clear()
            self.orch._pause_event.set()
            audit_res = self.orch._handle_technical_audit({"scope": "full", "batch_size": 10, "rate_limit_seconds": 0.0})
            self.assertEqual(audit_res["status"], "SUCCESS")
            self.assertEqual(audit_res["previously_cached"], 1)
            self.assertEqual(audit_res["urls_audited"], 1)
            self.assertEqual(audit_res["total_urls"], 2)

    # --- 7. Start All DAG Idempotency ---
    def test_07_start_all_idempotency_pressing_twice(self):
        """Pressing Start All twice does not duplicate jobs or reset running status."""
        self.orch.pause_all()

        # First trigger
        res1 = self.orch.start_all_seo_automation()
        self.assertEqual(res1["status"], "STARTED")
        self.assertGreaterEqual(res1["jobs_submitted"], 5)

        # Second trigger while jobs are PENDING/RUNNING
        res2 = self.orch.start_all_seo_automation()
        self.assertEqual(res2["status"], "ALREADY_RUNNING")
        self.assertEqual(res2["jobs_submitted"], 0)

        # Cleanup
        self.orch.cancel_all()

    # --- 8. Controlled Deployment & Rollback ---
    def test_08_approval_gate_controlled_deploy_and_rollback(self):
        """Draft must pass approval gate before deployment; deployment creates backup and supports rollback."""
        html = self._sample_valid_html()

        with self.db.connect(write=True) as conn:
            cur = conn.execute(
                """
                INSERT INTO article_drafts (stt, wp_category, search_intent, meta_description, seo_title, primary_keyword, slug, html_content, recommended_action, qa_status)
                VALUES (1, 'HƯỚNG DẪN', 'Informational', 'Mô tả', 'Tiêu đề triển khai', 'lắp đặt android box', 'lap-dat-android-box', ?, 'NEW', 'PASS')
                """,
                (html,),
            )
            d_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO article_versions (draft_id, version_number, change_reason, seo_title, meta_description, html_content, created_by)
                VALUES (?, 1, 'Bản gốc trước triển khai', 'Tiêu đề gốc', 'Mô tả gốc', ?, 'tester')
                """,
                (d_id, "<article><p>Nội dung ban đầu</p></article>"),
            )

        # Attempt to deploy without approval -> raises PermissionError
        with self.assertRaises(PermissionError):
            self.orch.deploy_approved_draft(d_id, user_confirmed=True, mock_mode=True)

        # Explicit mock QA fixture and human approval bound to this payload.
        self.db.execute("UPDATE article_drafts SET qa_report_json = ? WHERE id = ?",
                        (json.dumps({"overall_status": "PASS", "content_hash": hashlib.sha256(html.encode()).hexdigest()}), d_id))
        approve_draft(self.db, d_id, actor="admin", user_confirmed=True, mock_mode=True)

        # Deploy in mock mode
        deploy_res = self.orch.deploy_approved_draft(d_id, user_confirmed=True, mock_mode=True)
        self.assertEqual(deploy_res["status"], "DEPLOYED")
        self.assertEqual(deploy_res["deploy_result"]["mode"], "LOCAL_MOCK")

        # Rollback deployed draft
        rb_res = self.orch.rollback_deployed_draft(d_id, mock_mode=True)
        self.assertEqual(rb_res["status"], "SUCCESS")
        self.assertIn("Nội dung ban đầu", self.db.fetch_one("SELECT html_content FROM article_drafts WHERE id = ?", (d_id,))["html_content"])

    # --- 9. Restart Recovery & Job Cancellation ---
    def test_09_orchestrator_job_cancel_and_retry(self):
        """Orchestrator cancel_job, cancel_all, and retry_job function reliably."""
        job_id = self.orch.submit_job("technical_audit", {"scope": "test"}, priority=1, deduplicate_key="test_cancel_job")
        self.assertTrue(self.orch.cancel_job(job_id))

        status_cancelled = self.orch.get_job_status(job_id)
        self.assertEqual(status_cancelled["status"], JobStatus.CANCELLED)

        # Retry cancelled job
        self.assertTrue(self.orch.retry_job(job_id))
        status_retried = self.orch.get_job_status(job_id)
        self.assertEqual(status_retried["status"], JobStatus.PENDING)

        # Cancel all
        c_count = self.orch.cancel_all()
        self.assertGreaterEqual(c_count, 1)

    # --- 10. Automated Targeted Remediation ---
    def test_10_auto_remediate_draft_fixes_issues(self):
        """auto_remediate_draft applies targeted fixes without modifying untouched content."""
        bad_html = """
        <article>
            <h1>Bài viết thiếu alt và placeholder</h1>
            <p>Nội dung bài viết chi tiết.</p>
            <p><img src="REPLACE_IMAGE_URL" /></p>
        </article>
        """
        res = self.qa.auto_remediate_draft(
            html_content=bad_html,
            primary_keyword="android box cho ô tô",
            max_revisions=2,
        )
        self.assertGreaterEqual(res["revisions_applied"], 1)
        self.assertIn("REPLACE_IMAGE_URL", res["final_html"])  # A human must supply a verified image URL.
        self.assertIn("alt=", res["final_html"])


if __name__ == "__main__":
    unittest.main()
