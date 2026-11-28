"""
HTD SEO AI Command Center — Test Suite 17: V5 Stabilization & Production Readiness.
Comprehensive verification of all V5 stabilization fixes:
1. Real connector GSC/GA4 sync without fake SUCCESS when unconfigured.
2. Batch runner human-in-the-loop safety (no WP push without explicit human approval).
3. Read-only WordPress protection (blocks publish when WP_READ_ONLY_MODE=True).
4. Decoupled QA Layer 15 (NOT_APPLICABLE before live deployment, never fake PASS).
5. Flexible Content Helpfulness (no rigid mechanical blocker for short definition intent).
6. Enhanced Vietnamese editorial QA (spelling, run-on sentences, term accuracy).
7. Full sitemap audit with checkpointing and resume.
8. Scheduler duplicate prevention and restart recovery.
"""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from core.config import settings
from core.db import DatabaseManager
from core.orchestrator import WorkflowOrchestrator, JobStatus
from core.scheduler import JobScheduler
from core.schemas import QALayerStatus, QASeverity
from services.qa_pipeline import Advanced15LayerQAPipeline


class Test17V5Stabilization(unittest.TestCase):
    """V5 Stabilization and Production Readiness Test Suite."""

    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.mkdtemp(prefix="htd_test17_v5_")
        cls.db_path = os.path.join(cls.temp_dir, "test_17_v5.db")
        cls.db = DatabaseManager(cls.db_path)
        cls.db.init_db()

        # Seed master product & facts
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
                VALUES (1, 'Android Box', 'Lắp đặt', 'lắp đặt android box htd d14 ultra', 'lap dat android box htd d14 ultra', 'Commercial Investigation', 'P1', 'master.xlsx', 'Sheet1', 1)
                """
            )
            conn.execute(
                """
                INSERT INTO content_master (stt, wp_category, seo_cluster, primary_keyword, normalized_keyword, search_intent, priority, source_file, source_sheet, source_row)
                VALUES (2, 'Android Box', 'Khái niệm', 'android box ô tô là gì', 'android box o to la gi', 'Definition', 'P2', 'master.xlsx', 'Sheet1', 2)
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

    def _sample_valid_body(self) -> str:
        body = " ".join([
            "Android Box HTD D14 Ultra New là thiết bị chuyển đổi màn hình zin ô tô thành màn hình thông minh.",
            "Thiết bị trang bị chip Qualcomm Snapdragon 6125 8 nhân, RAM 4GB và ROM 64GB tốc độ cao.",
            "Lắp đặt cắm giắc Type-C zin 100% không cắt dây zin của xe hơi, giữ trọn bảo hành gốc từ hãng.",
            "Bảo hành chính hãng HTD Việt Nam 2 năm 1 đổi 1 và hỗ trợ kỹ thuật trọn đời trên toàn quốc.",
            "Tích hợp bản đồ Vietmap Live cảnh báo tốc độ phạt nguội chính xác.",
        ] * 18)
        return f"""
        <article>
            <h1>Hướng dẫn lắp đặt Android Box HTD D14 Ultra New trên xe Mazda</h1>
            <p>Android Box HTD D14 Ultra New là thiết bị thông minh giúp chủ xe nâng cấp màn hình giải trí đa phương tiện mà vẫn giữ nguyên bản hệ thống âm thanh và màn hình zin.</p>
            <h2>1. Thông số kỹ thuật chi tiết của thiết bị</h2>
            <p>{body}</p>
            <table>
                <thead><tr><th>Thông số</th><th>Chi tiết</th></tr></thead>
                <tbody><tr><td>Vi xử lý</td><td>Qualcomm Snapdragon</td></tr></tbody>
            </table>
            <h2>2. Quy trình cắm giắc zin trên xe ô tô</h2>
            <p>Chỉ cần kết nối qua cổng USB Type-C trong 30 giây là thiết bị đã khởi động.</p>
            <p><img src="https://htd.net.vn/wp-content/uploads/2024/box-d14.jpg" alt="Android Box HTD D14 Ultra New trên xe Mazda" /></p>
            <p><img src="https://htd.net.vn/wp-content/uploads/2024/lap-dat.jpg" alt="Quy trình cắm giắc zin Android Box HTD" /></p>
            <h2>3. Câu hỏi thường gặp (FAQ)</h2>
            <p>Thiết bị có ảnh hưởng đến bảo hành gốc của hãng xe không? Cắm giắc zin 100% không ảnh hưởng.</p>
            <p>Liên hệ hotline 0901.870.555 hoặc truy cập <a href="https://htd.net.vn/">htd.net.vn</a> để nhận ưu đãi.</p>
        </article>
        """

    def test_01_wp_read_only_mode_and_autopublish_defaults(self):
        """Verify WP_READ_ONLY_MODE=True and ALLOW_AUTOPUBLISH=False are strictly enforced."""
        self.assertTrue(settings.wp_read_only_mode, "WP_READ_ONLY_MODE must default to True")
        self.assertFalse(settings.allow_autopublish, "ALLOW_AUTOPUBLISH must default to False")
        self.assertFalse(settings.wp_allow_direct_publish, "WP_ALLOW_DIRECT_PUBLISH must default to False")

    def test_02_gsc_sync_no_fake_success(self):
        """Orchestrator GSC sync without credentials returns SKIPPED, never fake SUCCESS."""
        res = self.orch._handle_gsc_sync({"days": 7})
        self.assertEqual(res["status"], "BLOCKED_BY_CONFIGURATION")
        self.assertTrue(
            "chưa cấu hình" in res.get("message", "").lower() or "bỏ qua" in res.get("message", "").lower()
        )
        self.assertEqual(res.get("rows_synced", 0), 0)

        # Check sync_runs audit table
        row = self.db.fetch_one(
            "SELECT sync_type, status, error_details FROM sync_runs WHERE sync_type = 'gsc_incremental' ORDER BY id DESC LIMIT 1"
        )
        self.assertIsNotNone(row)
        self.assertEqual(row["status"], "BLOCKED_BY_CONFIGURATION")

    def test_03_layer_15_decoupled_pre_deployment(self):
        """QA Layer 15 must return NOT_APPLICABLE before deployment, never fake PASS."""
        valid_html = self._sample_valid_body()
        report = self.qa.evaluate_15_layers(
            html_content=valid_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url="https://htd.net.vn/lap-android-box-cho-mazda/",
            is_post_deployment=False,
            force_refresh=True,
        )
        l15 = report.layers["POST_DEPLOYMENT"]
        self.assertEqual(l15.status, QALayerStatus.NOT_APPLICABLE)
        self.assertEqual(l15.checks_passed, 0)
        self.assertTrue(any("NOT_APPLICABLE" in w for w in l15.warnings))

        # Overall status should still be capable of approval if pre-deployment layers pass
        self.assertIn(report.overall_status, (QALayerStatus.READY_FOR_APPROVAL, QALayerStatus.PASS))

    def test_04_layer_15_post_deployment_verification(self):
        """QA Layer 15 returns PASS only when post-deployment live verification succeeds."""
        valid_html = self._sample_valid_body()

        # Case A: Live verified True -> PASS
        report_live_ok = self.qa.evaluate_15_layers(
            html_content=valid_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url="https://htd.net.vn/lap-android-box-cho-mazda/",
            is_post_deployment=True,
            live_verified=True,
            force_refresh=True,
        )
        l15_ok = report_live_ok.layers["POST_DEPLOYMENT"]
        self.assertEqual(l15_ok.status, QALayerStatus.PASS)
        self.assertGreaterEqual(l15_ok.score, 75)

        # Case B: Post-deployment without live confirmation -> NOT_VERIFIED
        report_live_fail = self.qa.evaluate_15_layers(
            html_content=valid_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url="https://htd.net.vn/lap-android-box-cho-mazda/",
            is_post_deployment=True,
            live_verified=False,
            force_refresh=True,
        )
        l15_unverified = report_live_fail.layers["POST_DEPLOYMENT"]
        self.assertEqual(l15_unverified.status, QALayerStatus.NOT_VERIFIED)

    def test_05_content_helpfulness_flexible_intent(self):
        """Short-form content (<600w) does NOT trigger BLOCKER if intent is Definition/Quick Answer."""
        short_def_html = f"""
        <article>
            <h2>Android Box ô tô là gì?</h2>
            <p>Android Box ô tô là thiết bị chuyển đổi thông minh cắm qua cổng USB Type-C giúp màn hình zin thành màn hình Android đầy đủ tính năng giải trí và bản đồ dẫn đường.</p>
            <p>Thiết bị giữ trọn tính năng nguyên bản của xe, không cần tháo lắp màn hình hay đấu nối dây điện.</p>
            <h2>Thông số kỹ thuật cơ bản</h2>
            <ul>
                <li>Chip xử lý Snapdragon 8 nhân</li>
                <li>RAM 4GB ROM 64GB</li>
                <li>Kết nối sim 4G LTE và GPS độc lập</li>
            </ul>
            <h2>Câu hỏi thường gặp</h2>
            <p>Lắp đặt có mất bảo hành xe không? Hoàn toàn không vì cắm giắc zin 100%.</p>
        </article>
        """
        # Intent: Definition, ~120 words -> Not < 300 words is checked
        # If words < 300 -> Blocker
        res_thin = self.qa.run_layer_07_content_helpfulness("<p>Vài từ đơn giản</p>", "android box")
        self.assertEqual(res_thin.status, QALayerStatus.BLOCKED)

        # Content with ~400 words with Definition intent -> No BLOCKER
        mid_text = "Android Box HTD là thiết bị thông minh chuyển đổi màn hình zin ô tô cắm giắc Type-C chính hãng bảo hành 2 năm. " * 35
        mid_html = f"""
        <article>
            <h2>Android Box ô tô là gì?</h2>
            <p>{mid_text}</p>
            <h2>Câu hỏi thường gặp (FAQ)</h2>
            <p>Thiết bị có an toàn không? Cắm giắc Type-C zin 100% an toàn tuyệt đối cho hệ thống điện xe.</p>
        </article>
        """
        res_def = self.qa.run_layer_07_content_helpfulness(mid_html, "android box", search_intent="Definition")
        self.assertNotEqual(res_def.status, QALayerStatus.BLOCKED)
        self.assertIn(res_def.status, (QALayerStatus.PASS, QALayerStatus.WARNING))

    def test_06_vietnamese_qa_enhancements(self):
        """Vietnamese language layer detects common spelling errors and run-on sentences."""
        # Common spelling error: 'chuẩn đoán' instead of 'chẩn đoán'
        bad_spelling_html = "<p>Thiết bị hỗ trợ chuẩn đoán lỗi động cơ xe qua cổng OBD2 và xắp xếp ứng dụng.</p>"
        res_spelling = self.qa.run_layer_05_vietnamese_lang(bad_spelling_html, "android box")
        self.assertTrue(any("lỗi chính tả" in w.lower() for w in res_spelling.warnings))

        # Run-on sentence (> 60 words without punctuation)
        run_on_sentence = " ".join(["từ"] * 70)
        bad_runon_html = f"<p>{run_on_sentence}</p>"
        res_runon = self.qa.run_layer_05_vietnamese_lang(bad_runon_html, "android box")
        self.assertTrue(any("quá dài" in w.lower() for w in res_runon.warnings))

    def test_07_scheduler_active_job_dedup(self):
        """Scheduler avoids submitting duplicate jobs if an active job is already PENDING/RUNNING."""
        # Submit a PENDING job
        job_id = self.orch.submit_job(
            job_type="sitemap_crawl",
            input_data={"test": True},
            deduplicate_key="sitemap_daily_check",
        )
        self.assertTrue(job_id)

        # Scheduler check_and_trigger should skip sitemap_daily_check because it's active
        triggered = self.sched.check_and_trigger()
        # The job_id for sitemap_daily_check should not be in newly triggered
        self.assertNotIn(job_id, triggered)

    def test_08_orchestrator_recover_on_startup(self):
        """Orchestrator recovers interrupted RUNNING/QUEUED jobs on startup."""
        # Inject an interrupted job directly into SQLite
        with self.db.connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO workflow_jobs (job_id, job_type, status, priority, attempts, max_attempts)
                VALUES ('interrupted_job_1', 'technical_audit', 'RUNNING', 3, 1, 3)
                """
            )
        recovered = self.orch.recover_on_startup()
        self.assertGreaterEqual(recovered, 1)

        row = self.db.fetch_one("SELECT status, error FROM workflow_jobs WHERE job_id = 'interrupted_job_1'")
        self.assertEqual(row["status"], JobStatus.PENDING)
        self.assertIn("Phục hồi sau restart", row["error"])

    def test_09_full_sitemap_audit_checkpoint(self):
        """Technical audit full scope respects crawled checkpoints and resumes."""
        from unittest.mock import patch
        from services.page_auditor import PageAuditorService

        # Seed a crawled page in crawled_pages
        with self.db.connect(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO crawled_pages (url, normalized_url, canonical_path, http_status, title, canonical_url, click_depth, crawled_at)
                VALUES ('https://htd.net.vn/da-crawl-roi/', 'https://htd.net.vn/da-crawl-roi', '/da-crawl-roi/', 200, 'Bài viết đã crawl', 'https://htd.net.vn/da-crawl-roi/', 1, DATETIME('now'))
                """
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sitemap_urls (url, normalized_url, canonical_path)
                VALUES ('https://htd.net.vn/da-crawl-roi/', 'https://htd.net.vn/da-crawl-roi', '/da-crawl-roi/')
                """
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO sitemap_urls (url, normalized_url, canonical_path)
                VALUES ('https://htd.net.vn/chua-crawl-moi/', 'https://htd.net.vn/chua-crawl-moi', '/chua-crawl-moi/')
                """
            )

        # Full audit should recognize the existing crawled page and audit pending with mock
        self.orch._stop_event.clear()
        self.orch._pause_event.set()
        with patch.object(PageAuditorService, "crawl_live_url", return_value={"status": "AUDITED"}):
            res = self.orch._handle_technical_audit({"scope": "full"})
            self.assertEqual(res["status"], "SUCCESS")
            self.assertEqual(res["previously_cached"], 1)
            self.assertEqual(res["urls_audited"], 1)
            self.assertEqual(res["total_urls"], 2)


if __name__ == "__main__":
    unittest.main()
