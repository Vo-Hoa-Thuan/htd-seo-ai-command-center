"""Test 5: Multi-layer Keyword-to-URL Matcher (Android Box != Android Auto, Car trim variants, Cannibalization)."""
import tempfile
import unittest
from pathlib import Path

from core.config import settings
from core.db import DatabaseManager
from services.content_matcher import ContentMatcherService
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter


class Test05ContentMatcher(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_05_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        ExcelImportService(self.db).import_content_master_workbook(
            settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
        )
        SitemapMarkdownImporter(self.db).import_markdown_snapshot(
            settings.sample_data_dir / "sitemap_snapshot.md"
        )
        self.matcher = ContentMatcherService(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_distinguish_android_box_vs_android_auto_and_car_variants(self):
        # 1. Critical Rule: YouTube on Android Auto must NOT match "android box có xem youtube được không"
        score, layer, _ = self.matcher.score_keyword_against_url(
            keyword="android box có xem youtube được không",
            wp_category="HƯỚNG DẪN",
            search_intent="Informational",
            url="https://htd.net.vn/huong-dan-xem-youtube-tren-android-auto-cap-nhat-2026/",
        )
        self.assertEqual(score, 0.0)
        self.assertEqual(layer, "ENTITY_CONFLICT_BOX_VS_AUTO")

        # 2. Car model variant matching: "android box cho mitsubishi xforce" matches "...-xforce-glx/"
        score_xf, layer_xf, _ = self.matcher.score_keyword_against_url(
            keyword="android box cho mitsubishi xforce",
            wp_category="HƯỚNG DẪN",
            search_intent="Commercial Investigation",
            url="https://htd.net.vn/android-box-cho-mitsubishi-xforce-glx/",
        )
        self.assertGreaterEqual(score_xf, 0.85)

        # 3. Full matching across all 117 rows
        res = self.matcher.match_all_master_keywords()
        self.assertEqual(res["total_matched"], 117)

        # STT 9 ("android box có xem youtube được không") must be NEW (not matched to Android Auto YouTube)
        stt_9 = self.db.fetch_one("SELECT * FROM keyword_url_matches WHERE stt = 9")
        self.assertEqual(stt_9["recommended_action"], "NEW")

        # STT 57 ("xem youtube trên android auto") has 2 URLs (2024 and 2026) -> MERGE_REVIEW
        stt_57 = self.db.fetch_one("SELECT * FROM keyword_url_matches WHERE stt = 57")
        self.assertEqual(stt_57["recommended_action"], "MERGE_REVIEW")
        self.assertEqual(stt_57["cannibalization_risk"], 1)

        # STT 84 ("lắp android box cho vinfast vf3" - NHẬT KÝ LẮP ĐẶT without case URL) -> HOLD
        stt_84 = self.db.fetch_one("SELECT * FROM keyword_url_matches WHERE stt = 84")
        self.assertEqual(stt_84["recommended_action"], "HOLD")


if __name__ == "__main__":
    unittest.main()
