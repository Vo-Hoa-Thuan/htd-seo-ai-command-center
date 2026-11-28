"""Test 10: Full End-to-End Flow (V4 Updated):
Upload Excel (Content Master + MASTER PRODUCT) + Sitemap Snapshot -> Match Keywords ->
Score Opportunities -> Generate 60-Day Plan -> Generate SEO Brief -> Generate Clean HTML Draft ->
Run QA -> Export HTML -> Stage Update Review for ACTION: UPDATE & Create Mock WordPress Draft for ACTION: NEW.
"""
import tempfile
import unittest
from pathlib import Path

from connectors.ga4 import GA4Connector
from connectors.gsc import GSCConnector
from connectors.wordpress import WordPressConnector
from core.config import settings
from core.db import DatabaseManager
from core.approvals import approve_draft
from services.content_generator import ContentGeneratorService
from services.content_matcher import ContentMatcherService
from services.content_qa import ContentQAService
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter
from services.internal_links import InternalLinkService
from services.opportunity_scorer import OpportunityScorerService
from services.task_planner import TaskPlannerService


class Test10FullE2EFlow(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_10_e2e_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_complete_htd_seo_pipeline(self):
        # 1. Init required tables (21 core + workflow tables)
        tables = self.db.init_db()
        self.assertGreaterEqual(len(tables), 21)

        # 2. Import Excel files & Sitemap Markdown
        excel_svc = ExcelImportService(self.db)
        m_res = excel_svc.import_content_master_workbook(
            settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
        )
        p_res = excel_svc.import_product_master_workbook(settings.sample_data_dir / "MASTER_PRODUCT.xlsx")
        s_res = SitemapMarkdownImporter(self.db).import_markdown_snapshot(
            settings.sample_data_dir / "sitemap_snapshot.md"
        )
        self.assertEqual(m_res["total_master_rows"], 117)
        self.assertEqual(p_res["sheet_count"], 32)
        self.assertEqual(s_res["unique_urls_imported"], 182)

        # 3. Import DEMO GSC/GA4 CSVs
        GSCConnector(self.db).import_from_csv(settings.sample_data_dir / "demo_gsc_queries.csv")
        GA4Connector(self.db).import_from_csv(settings.sample_data_dir / "demo_ga4_landing.csv")

        # 4. Match keywords & score opportunities & build 60-day plan + internal links
        match_res = ContentMatcherService(self.db).match_all_master_keywords()
        opp_res = OpportunityScorerService(self.db).build_all_opportunities()
        link_res = InternalLinkService(self.db).generate_cluster_link_suggestions()
        plan_res = TaskPlannerService(self.db).generate_60_day_plan()

        self.assertEqual(match_res["total_matched"], 117)
        self.assertEqual(opp_res["opportunities_scored"], 117)
        self.assertGreater(link_res["suggestions_created"], 20)
        self.assertGreater(plan_res["tasks_created"], 25)

        # 5. Generate SEO Brief & Clean WordPress HTML for STT #49 ("so sánh ap-168 và d12se new" -> ACTION: UPDATE)
        writer = ContentGeneratorService(self.db)
        brief = writer.generate_seo_brief(stt=49)
        self.assertEqual(brief["recommended_action"], "UPDATE")
        self.assertEqual(brief["target_url"], "https://htd.net.vn/so-sanh-ap-168-va-d12se-new/")

        draft = writer.generate_html_draft(stt=49, brief_id=brief["brief_id"])
        qa_rep = ContentQAService(self.db).evaluate_html_draft(
            draft["html_content"], wp_category="HƯỚNG DẪN", draft_id=draft["draft_id"]
        )
        self.assertTrue(qa_rep.can_export_wp_draft)

        # 6. Export local HTML file
        export_file = Path(tempfile.gettempdir()) / "e2e_stt_049.html"
        export_file.write_text(draft["html_content"], encoding="utf-8")
        self.assertTrue(export_file.exists())
        self.assertIn("<article>", export_file.read_text(encoding="utf-8"))
        export_file.unlink()

        # 7. For ACTION: UPDATE (STT #49), stage update revision safely with backup & diff (do not create duplicate post)
        wp_conn = WordPressConnector(self.db)
        stage_res = wp_conn.stage_existing_post_update_review(
            draft_id=draft["draft_id"],
            actor="E2E_Tester",
            user_confirmed=True,
        )
        self.assertEqual(stage_res["status"], "SUCCESS")
        self.assertFalse(stage_res["created_new_wp_post"])
        self.assertTrue(stage_res["previous_backup_saved"])
        self.assertIn("--- existing:https://htd.net.vn/so-sanh-ap-168-va-d12se-new/", stage_res["diff_preview"])

        # 8. For ACTION: NEW (STT #45 "so sánh d14 ultra new và d14 ultra adas"), push new Mock WordPress Draft
        draft_new = writer.generate_html_draft(stt=45)
        ContentQAService(self.db).evaluate_html_draft(
            draft_new["html_content"], wp_category="HƯỚNG DẪN", draft_id=draft_new["draft_id"]
        )
        approve_draft(self.db, draft_new["draft_id"], actor="E2E_Tester", user_confirmed=True, mock_mode=True)
        wp_res = wp_conn.push_or_update_draft(
            draft_id=draft_new["draft_id"],
            actor="E2E_Tester",
            user_confirmed=True,
            requested_status="draft",
            mock_mode=True,
        )
        self.assertEqual(wp_res["status"], "SUCCESS")
        self.assertEqual(wp_res["wp_status"], "draft")


if __name__ == "__main__":
    unittest.main()
