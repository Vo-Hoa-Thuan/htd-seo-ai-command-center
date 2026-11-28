"""Test 8: AI Writer & QA Engine:
- Enforces HOLD on missing case/event evidence.
- Blocks false product claims across models (HTD-AP 168, HTD-D12SE NEW, etc.).
- Blocks fabricated retail prices / license plates.
- Differentiates content by intent archetype (low shingle similarity) and blocks near-duplicate articles.
"""
import tempfile
import unittest
from pathlib import Path

from core.config import settings
from core.db import DatabaseManager
from services.content_generator import ContentGeneratorService
from services.content_matcher import ContentMatcherService
from services.content_qa import ContentQAService, compute_shingle_jaccard
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter


class Test08WriterAndQA(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_08_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        ExcelImportService(self.db).import_content_master_workbook(
            settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
        )
        ExcelImportService(self.db).import_product_master_workbook(
            settings.sample_data_dir / "MASTER_PRODUCT.xlsx"
        )
        SitemapMarkdownImporter(self.db).import_markdown_snapshot(
            settings.sample_data_dir / "sitemap_snapshot.md"
        )
        ContentMatcherService(self.db).match_all_master_keywords()
        self.writer = ContentGeneratorService(self.db)
        self.qa = ContentQAService(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_hold_guardrails_archetype_diversity_and_qa_blocks(self):
        # 1. Installation Case (STT 84) without evidence -> HOLD
        d_case = self.writer.generate_html_draft(stt=84)
        self.assertTrue(d_case["is_hold"])
        self.assertEqual(d_case["html_content"].strip(), "<!-- HOLD: CẦN DỮ LIỆU CASE THỰC TẾ -->")
        qa_case = self.qa.evaluate_html_draft(d_case["html_content"], wp_category="NHẬT KÝ LẮP ĐẶT")
        self.assertEqual(qa_case.overall_status, "BLOCK")

        # 2. Event (STT 113) without evidence -> HOLD
        d_event = self.writer.generate_html_draft(stt=113)
        self.assertTrue(d_event["is_hold"])
        self.assertEqual(d_event["html_content"].strip(), "<!-- HOLD: CHƯA CÓ DỮ LIỆU SỰ KIỆN -->")

        # 3. Different intents produce distinct archetypes with low shingle similarity (< 0.35)
        d_comp = self.writer.generate_html_draft(stt=43)   # Comparison: so sánh d12se new và d12s pro
        d_trbl = self.writer.generate_html_draft(stt=16)   # Troubleshooting: android box không kết nối carplay
        d_car = self.writer.generate_html_draft(stt=25)    # Car Compatibility: android box cho vinfast vf3
        self.assertEqual(d_comp["archetype"], "comparison")
        self.assertEqual(d_trbl["archetype"], "troubleshooting")
        self.assertEqual(d_car["archetype"], "car_compatibility")

        sim_comp_trbl = compute_shingle_jaccard(d_comp["html_content"], d_trbl["html_content"], k=3)
        self.assertLess(sim_comp_trbl, 0.35)

        qa_comp = self.qa.evaluate_html_draft(d_comp["html_content"], draft_id=d_comp["draft_id"], stt=43)
        self.assertTrue(qa_comp.can_export_wp_draft)

        # 4. Submitting a near-duplicate draft for a DIFFERENT keyword triggers NEAR_DUPLICATION_CHECK BLOCK
        qa_dup = self.qa.evaluate_html_draft(d_comp["html_content"], draft_id=None, stt=999)
        self.assertEqual(qa_dup.overall_status, "BLOCK")
        dup_item = next(c for c in qa_dup.checks if c.rule_code == "NEAR_DUPLICATION_CHECK")
        self.assertEqual(dup_item.status, "BLOCK")

        # 5. Falsely claiming HTD-AP 168 has SIM 4G or HTD-D12SE NEW has HDMI Out triggers PRODUCT_FACT_CONSISTENCY BLOCK
        bad_html = """<!-- PRIMARY_KEYWORD: test\nSEO_TITLE: Test -->
        <article><h1>Đánh giá HTD-AP 168 và D12SE NEW</h1>
        <p>Mẫu HTD-AP 168 có khe cắm SIM 4G tốc độ cao và tích hợp GPS độc lập cực nhạy.</p>
        <p>Mẫu HTD-D12SE NEW trang bị cổng HDMI Out xuất màn hình gối đầu.</p>
        </article>"""
        qa_bad = self.qa.evaluate_html_draft(bad_html)
        self.assertEqual(qa_bad.overall_status, "BLOCK")
        fact_check_item = next(c for c in qa_bad.checks if c.rule_code == "PRODUCT_FACT_CONSISTENCY")
        self.assertEqual(fact_check_item.status, "BLOCK")

        # 6. Fabricated retail price triggers UNVERIFIED_CLAIMS_CHECK BLOCK
        fake_price_html = """<!-- PRIMARY_KEYWORD: test\nSEO_TITLE: Test -->
        <article><h1>Bảng giá HTD-D14 ULTRA NEW</h1>
        <p>Hiện tại HTD-D14 ULTRA NEW đang có giá bán lẻ là 6.500.000đ tại cửa hàng.</p>
        </article>"""
        qa_price = self.qa.evaluate_html_draft(fake_price_html)
        self.assertEqual(qa_price.overall_status, "BLOCK")
        unv_item = next(c for c in qa_price.checks if c.rule_code == "UNVERIFIED_CLAIMS_CHECK")
        self.assertEqual(unv_item.status, "BLOCK")


if __name__ == "__main__":
    unittest.main()
