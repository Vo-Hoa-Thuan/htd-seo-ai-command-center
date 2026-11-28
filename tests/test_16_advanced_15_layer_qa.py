"""
HTD SEO AI Command Center — Test Suite 16: Advanced 15-Layer QA Pipeline.
Covers:
- All 15 distinct QA layers (Deterministic, AI Editorial, Independent Review, Post-Deployment)
- Blocker Gating & Dependency Graph
- No-Averaging Blocker Rule (A single blocker halts approval regardless of high scores)
- Smart Caching by content_hash + target_url
- Targeted Remediation Engine
- Complete SQLite persistence in qa_evaluations, qa_layer_results, qa_issues
"""
import os
import shutil
import tempfile
import unittest

from core.db import DatabaseManager
from core.models import REQUIRED_TABLES
from core.schemas import QALayerStatus, QASeverity
from services.qa_pipeline import Advanced15LayerQAPipeline


class Test16Advanced15LayerQA(unittest.TestCase):
    """Test suite covering the 15-layer QA pipeline comprehensively."""

    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.mkdtemp(prefix="htd_test16_qa_")
        cls.db_path = os.path.join(cls.temp_dir, "test_16_qa.db")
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

        cls.qa = Advanced15LayerQAPipeline(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.temp_dir, ignore_errors=True)

    def _sample_valid_body(self) -> str:
        body = " ".join([
            "Android Box HTD D14 Ultra New là giải pháp chuyển đổi màn hình zin ô tô thành màn hình thông minh.",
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

    def test_01_layer_data_integrity(self):
        """Test Layer 1: Data Integrity."""
        # Empty content -> BLOCKER
        res_empty = self.qa.run_layer_01_data_integrity("", "android box")
        self.assertEqual(res_empty.status, QALayerStatus.BLOCKED)

        # Invalid URL -> BLOCKER
        res_invalid_url = self.qa.run_layer_01_data_integrity(
            "<p>Valid HTML content with enough words to pass minimal length check.</p>" * 5,
            "android box",
            target_url="http://spam-site.com/bad-url",
        )
        self.assertEqual(res_invalid_url.status, QALayerStatus.BLOCKED)

        # Valid HTML and valid URL
        res_valid = self.qa.run_layer_01_data_integrity(
            "<p>Valid content with enough characters.</p>" * 10,
            "lắp đặt android box htd d14 ultra",
            target_url="https://htd.net.vn/lap-android-box-cho-mazda/",
            stt=1,
            product_code="D14-ULTRA",
        )
        self.assertIn(res_valid.status, (QALayerStatus.PASS, QALayerStatus.WARNING))

    def test_02_layer_technical_seo(self):
        """Test Layer 2: Technical SEO."""
        # Multiple H1 when theme already has H1
        bad_h1 = "<h1>H1 Title 1</h1><h1>H1 Title 2</h1><p>Test</p>"
        res_h1 = self.qa.run_layer_02_technical_seo(bad_h1, "android box", wp_theme_renders_h1=True)
        self.assertEqual(res_h1.status, QALayerStatus.FAIL)

        # Valid headings
        valid_html = "<h2>Muc 1</h2><p>Noi dung</p><h2>Muc 2</h2><p>Noi dung</p><h2>Muc 3</h2><p>Noi dung</p>"
        res_ok = self.qa.run_layer_02_technical_seo(valid_html, "android box", wp_theme_renders_h1=True)
        self.assertIn(res_ok.status, (QALayerStatus.PASS, QALayerStatus.WARNING))

    def test_03_layer_indexability_arch(self):
        """Test Layer 3: Indexability & Site Architecture."""
        noindex_html = "<html><head><meta name='robots' content='noindex, nofollow'></head><body><p>Content</p></body></html>"
        res = self.qa.run_layer_03_indexability_arch(noindex_html)
        self.assertEqual(res.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "INDEX_001_NOINDEX_FOUND" for i in res.issues))

    def test_04_layer_product_facts(self):
        """Test Layer 6: Product Facts & Consistency."""
        # Fabricated RAM/ROM for D14-ULTRA (D14-ULTRA is 4GB/64GB, claiming 16GB is a BLOCKER)
        bad_ram_html = "<p>HTD D14-ULTRA sở hữu RAM 16GB cực khủng bảo hành chính hãng 2 năm cắm giắc zin.</p>"
        res = self.qa.run_layer_06_product_facts(bad_ram_html, "android box", product_code="D14-ULTRA")
        self.assertEqual(res.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "FACT_001_INVALID_RAM_ROM" for i in res.issues))

        # Exaggerated warranty (10 years) -> BLOCKER
        bad_warranty = "<p>HTD D14-ULTRA được bảo hành 10 năm cắm giắc zin.</p>"
        res_w = self.qa.run_layer_06_product_facts(bad_warranty, "android box", product_code="D14-ULTRA")
        self.assertEqual(res_w.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "FACT_002_EXAGGERATED_WARRANTY" for i in res_w.issues))

    def test_05_layer_content_helpfulness(self):
        """Test Layer 7: Content Helpfulness (thin content detection)."""
        thin_html = "<p>Nội dung quá ngắn chỉ có vài dòng chữ đơn giản.</p>"
        res = self.qa.run_layer_07_content_helpfulness(thin_html, "android box")
        self.assertEqual(res.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "HELP_001_THIN_CONTENT" for i in res.issues))

    def test_06_layer_security_and_wp_safety(self):
        """Test Layer 13: Security & WordPress Safety."""
        # Forbidden <script> tag -> BLOCKER
        script_html = "<p>Test</p><script>alert('xss');</script>"
        res = self.qa.run_layer_13_security_wp_safety(script_html)
        self.assertEqual(res.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "SEC_001_FORBIDDEN_HTML_TAGS" for i in res.issues))

        # Dangerous event handler -> BLOCKER
        handler_html = "<p><img src='pic.jpg' onerror='doEvil()' /></p>"
        res_h = self.qa.run_layer_13_security_wp_safety(handler_html)
        self.assertEqual(res_h.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "SEC_002_DANGEROUS_ATTRIBUTES" for i in res_h.issues))

        # UPDATE action without live_post_id -> BLOCKER
        res_update = self.qa.run_layer_13_security_wp_safety("<p>Valid HTML</p>", rec_action="UPDATE", live_post_id=None)
        self.assertEqual(res_update.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "SEC_003_MISSING_LIVE_POST_ID" for i in res_update.issues))

    def test_07_layer_media_and_structured_data(self):
        """Test Layer 10: Media & Schema."""
        # Image placeholder REPLACE_IMAGE_URL -> BLOCKER
        placeholder_html = "<p>Test</p><img src='REPLACE_IMAGE_URL' alt='Test' />"
        res = self.qa.run_layer_10_media_structured_data(placeholder_html, "android box")
        self.assertEqual(res.status, QALayerStatus.BLOCKED)
        self.assertTrue(any(i.error_code == "MEDIA_002_IMAGE_PLACEHOLDER" for i in res.issues))

    def test_08_full_15_layer_evaluation_and_gating(self):
        """Test full 15-layer evaluation with gating on blocker."""
        # Gating test: malicious script in HTML stops AI layers immediately
        hacked_html = "<p>Bai viet</p><script>badCode();</script>"
        report = self.qa.evaluate_15_layers(
            html_content=hacked_html,
            primary_keyword="android box",
            target_url="https://htd.net.vn/test-hacked/",
        )
        self.assertEqual(report.overall_status, QALayerStatus.BLOCKED)
        self.assertFalse(report.can_deploy_or_approve)
        self.assertGreater(report.blocker_count, 0)
        # Verify AI layer was skipped due to gating
        self.assertEqual(report.layers["SEARCH_INTENT"].status, QALayerStatus.BLOCKED)

    def test_09_no_averaging_blocker_rule(self):
        """A single BLOCKER must never be diluted by high average composite score."""
        valid_html = self._sample_valid_body()
        # Inject one blocker (e.g. forbidden script) into otherwise 100-score HTML
        tainted_html = valid_html + "<script>malicious();</script>"
        report = self.qa.evaluate_15_layers(
            html_content=tainted_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url="https://htd.net.vn/lap-android-box-cho-mazda/",
        )
        self.assertEqual(report.overall_status, QALayerStatus.BLOCKED)
        self.assertFalse(report.can_deploy_or_approve)

    def test_10_smart_caching_and_persistence(self):
        """Evaluating with identical content hash returns from cache."""
        valid_html = self._sample_valid_body()
        url = "https://htd.net.vn/lap-android-box-cho-mazda/"

        # First run (persisted)
        rep1 = self.qa.evaluate_15_layers(
            html_content=valid_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url=url,
            draft_id=999,
            force_refresh=True,
        )
        self.assertFalse(rep1.from_cache)

        # Second run (from cache)
        rep2 = self.qa.evaluate_15_layers(
            html_content=valid_html,
            primary_keyword="lắp đặt android box htd d14 ultra",
            target_url=url,
            draft_id=999,
            force_refresh=False,
        )
        self.assertTrue(rep2.from_cache)
        self.assertEqual(rep1.composite_score, rep2.composite_score)

    def test_11_targeted_remediation(self):
        """Test targeted remediation of specific issues without full rewrite."""
        # 1. Missing ALT fix
        bad_alt = "<p>Bài viết</p><img src='https://htd.net.vn/pic.jpg' />"
        fixed_alt, ok1 = self.qa.apply_targeted_remediation(bad_alt, "MEDIA_001_MISSING_ALT", "Android Box HTD")
        self.assertTrue(ok1)
        self.assertIn("alt=\"Android Box HTD chính hãng HTD Việt Nam - Hình ảnh 1\"", fixed_alt)

        # 2. Strip script tags
        bad_script = "<p>Bài viết an toàn</p><script>stealCookies();</script>"
        fixed_script, ok2 = self.qa.apply_targeted_remediation(bad_script, "SEC_001_FORBIDDEN_HTML_TAGS")
        self.assertTrue(ok2)
        self.assertNotIn("<script>", fixed_script)
        self.assertIn("Bài viết an toàn", fixed_script)

        # 3. Missing FAQ requires editorial input; never fabricate warranty facts.
        no_faq = "<p>Nội dung chính</p>"
        fixed_faq, ok3 = self.qa.apply_targeted_remediation(no_faq, "HELP_003_FAQ_SECTION", "Android Box")
        self.assertFalse(ok3)
        self.assertEqual(no_faq, fixed_faq)


if __name__ == "__main__":
    unittest.main()

