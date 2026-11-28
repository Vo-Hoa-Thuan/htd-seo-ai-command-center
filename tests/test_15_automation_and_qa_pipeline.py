"""
Test 15: Automation Orchestrator, Scheduler, Token Budget & 3-Layer QA Pipeline.
Covers Section 1, 3, 6, 8, 11 and 14 of Master Prompt.
"""
import tempfile
import unittest
from pathlib import Path

from core.db import DatabaseManager
from core.orchestrator import WorkflowOrchestrator, JobStatus
from core.scheduler import JobScheduler
from core.token_budget import TokenBudgetManager
from services.qa_pipeline import ThreeLayerQAPipeline, QALayerStatus
from services.competitor_monitor import CompetitorIntelligenceService


class Test15AutomationAndQAPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.gettempdir())
        self.tmp_db_path = self.tmp_dir / f"test_15_{self.id().split('.')[-1]}.db"
        if self.tmp_db_path.exists():
            try:
                self.tmp_db_path.unlink()
            except Exception:
                pass

        self.db = DatabaseManager(self.tmp_db_path)
        self.db.init_db()

        # Seed sample product for QA fact verification
        self.db.execute(
            """
            INSERT OR IGNORE INTO products (product_code, product_name, product_group, source_file, source_sheet)
            VALUES ('HTD-D14', 'Android Box HTD D14 Ultra New', 'Android Box', 'test.xlsx', 'D14')
            """
        )

        self.orch = WorkflowOrchestrator()
        self.orch.db = self.db
        # Pause background worker during unit tests to avoid race conditions with assertions
        self.orch.pause_all()

        self.sched = JobScheduler()
        self.sched.db = self.db

        self.budget = TokenBudgetManager()
        self.budget.db = self.db

        self.qa = ThreeLayerQAPipeline(self.db)
        self.comp = CompetitorIntelligenceService(self.db)

    def tearDown(self):
        try:
            self.orch.stop_worker()
            self.sched.stop_background_scheduler()
            self.db.close()
        except Exception:
            pass
        if self.tmp_db_path.exists():
            try:
                self.tmp_db_path.unlink()
            except Exception:
                pass

    def test_01_orchestrator_idempotency_and_start_all(self):
        """Test Start All submits jobs and prevents duplicates."""
        res1 = self.orch.start_all_seo_automation()
        self.assertEqual(res1["status"], "STARTED")
        self.assertEqual(res1["jobs_submitted"], 6)  # Current DAG includes competitor audit.

        # Second click: idempotent, does not add duplicate jobs
        res2 = self.orch.start_all_seo_automation()
        self.assertEqual(res2["jobs_submitted"], 0)
        self.assertEqual(res2["status"], "ALREADY_RUNNING")

        stats = self.orch.get_automation_stats()
        self.assertGreaterEqual(stats["total_jobs"], 5)

    def test_02_job_status_lifecycle_and_cancellation(self):
        """Test job creation, status updates, and cancellation."""
        job_id = self.orch.submit_job(
            job_type="custom_test_job",
            input_data={"param": 123},
            priority=2,
        )
        self.assertTrue(job_id)

        job = self.orch.get_job_status(job_id)
        self.assertEqual(job["status"], JobStatus.PENDING)

        # Update status to RUNNING then COMPLETED
        self.orch.update_job_status(job_id, JobStatus.RUNNING)
        self.assertEqual(self.orch.get_job_status(job_id)["status"], JobStatus.RUNNING)

        self.orch.update_job_status(job_id, JobStatus.COMPLETED, result={"success": True})
        self.assertEqual(self.orch.get_job_status(job_id)["status"], JobStatus.COMPLETED)

    def test_03_token_budget_tracking_and_limits(self):
        """Test token usage logging and daily budget limits."""
        usage_initial = self.budget.get_today_usage()
        self.assertTrue(self.budget.can_proceed(estimated_tokens=500))

        # Log some usage
        self.budget.log_usage(
            module="ai_writer",
            model_name="gemini-2.5-flash",
            prompt_tokens=2000,
            completion_tokens=1000,
            cost_usd=0.005,
        )

        usage_after = self.budget.get_today_usage()
        self.assertEqual(usage_after["tokens_used"], usage_initial["tokens_used"] + 3000)
        self.assertAlmostEqual(usage_after["cost_usd"], usage_initial["cost_usd"] + 0.005, places=4)

    def test_04_qa_pipeline_three_layers(self):
        """Test QA-1 (Technical), QA-2 (Editorial), and QA-3 (Fact/SEO)."""
        body_para = " ".join([
            "Android Box HTD D14 Ultra New là dòng sản phẩm cao cấp dành cho ô tô tại thị trường Việt Nam.",
            "Thiết bị cho phép chuyển đổi màn hình zin nguyên bản thành màn hình Android đa nhiệm thông minh.",
            "Sản phẩm được tích hợp chip Qualcomm Snapdragon 6125 8 nhân tốc độ cao, RAM 4GB và bộ nhớ trong ROM 64GB.",
            "Quy trình lắp đặt cắm giắc Type-C zin 100% không cắt trích dây điện, giữ trọn bảo hành của hãng xe.",
            "Hệ thống định vị GPS chính xác cao kết hợp phần mềm bản đồ Vietmap Live cảnh báo tốc độ phạt nguội.",
            "Khách hàng mua hàng được bảo hành chính hãng HTD Việt Nam 2 năm 1 đổi 1 và hỗ trợ kỹ thuật trọn đời.",
        ] * 18)

        good_html = f"""
        <article>
            <h1>Hướng dẫn lắp đặt Android Box HTD D14 Ultra New trên xe Mazda</h1>
            <p>Android Box HTD D14 Ultra New là thiết bị chuyển đổi màn hình zin xe Mazda thành màn hình Android thông minh mà không cần tháo màn hình gốc.</p>
            <h2>1. Thông số kỹ thuật chi tiết</h2>
            <p>{body_para}</p>
            <table><tr><th>Thông số</th><th>Chi tiết</th></tr><tr><td>Chip</td><td>Snapdragon</td></tr></table>
            <h2>2. Quy trình cắm giắc zin</h2>
            <p>Kết nối qua cổng USB Type-C chỉ mất 30 giây.</p>
            <p><a href="https://htd.net.vn/san-pham/android-box-d14-ultra/">Xem chi tiết sản phẩm HTD D14 Ultra</a></p>
            <h2>3. Câu hỏi thường gặp (FAQ)</h2>
            <p>Thiết bị có ảnh hưởng đến bảo hành xe không? Hoàn toàn không vì cắm giắc zin 100%.</p>
            <p>Liên hệ hotline 0901.870.555 để được kỹ thuật viên HTD hỗ trợ lắp đặt tận nơi.</p>
        </article>
        """

        res = self.qa.evaluate_draft(
            html_content=good_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url="https://htd.net.vn/lap-android-box-cho-mazda/",
            search_intent="Commercial Investigation",
        )

        self.assertIn("qa1", res)
        self.assertIn("qa2", res)
        self.assertIn("qa3", res)
        self.assertGreaterEqual(res["composite_score"], 50)
        self.assertIn(res["overall_status"], (QALayerStatus.READY_FOR_APPROVAL, QALayerStatus.PASS, QALayerStatus.WARNING, QALayerStatus.REVISION_REQUIRED))

        # Thin content should be BLOCKED
        thin_res = self.qa.evaluate_draft(
            html_content="<p>Bài quá ngắn chỉ có vài chữ.</p>",
            primary_keyword="android box",
            target_url="https://htd.net.vn/test/",
        )
        self.assertEqual(thin_res["overall_status"], QALayerStatus.BLOCKED)

    def test_05_competitor_clusters_and_offline_verification(self):
        """Test competitor monitoring handles offline without crashing and returns NOT_VERIFIED."""
        clusters = self.comp.get_competitor_clusters()
        self.assertGreaterEqual(len(clusters), 4)

        # Audit offline/fake URL -> MUST return NOT_VERIFIED cleanly without throwing uncaught exception
        report = self.comp.audit_competitor_url("https://competitor-unreachable-test.vn/fake-page")
        self.assertFalse(report["verified"])
        self.assertEqual(report["status"], "NOT_VERIFIED")


if __name__ == "__main__":
    unittest.main()
