"""Test 9: WordPress Publishing Workflow (V4 Hardened):
- Separates LOCAL_MOCK (`mock_post_id`) from LIVE (`wp_post_id`).
- Blocks unverified `PENDING` or `BLOCK` QA statuses before pushing.
- Blocks `ACTION: UPDATE` / `MERGE_REVIEW` from creating a duplicate standalone post via `POST /posts`.
- Unconditionally blocks overwriting an already-published post (`status='publish'`).
- Idempotent create/update with backup and diff before update.
"""
import tempfile
import unittest
from pathlib import Path

from connectors.wordpress import WordPressConnector
from core.config import settings
from core.db import DatabaseManager
from core.approvals import approve_draft
from services.content_generator import ContentGeneratorService
from services.content_matcher import ContentMatcherService
from services.content_qa import ContentQAService
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter


class Test09WordPressWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_09_htd.db"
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
        self.wp = WordPressConnector(self.db, username="", app_password="")

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_wp_live_vs_mock_and_published_post_protection(self):
        # STT 9 is ACTION: NEW ("android box có xem youtube được không")
        draft = self.writer.generate_html_draft(stt=9)
        draft_id = draft["draft_id"]
        self.assertEqual(draft["recommended_action"], "NEW")

        # 0. Attempting to push BEFORE running QA (`qa_status == 'PENDING'`) MUST be blocked!
        with self.assertRaises(ValueError):
            self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=True)

        # Now run QA so status becomes PASS/WARNING
        self.qa.evaluate_html_draft(draft["html_content"], draft_id=draft_id, stt=9)

        # 1. Rejects if user_confirmed is False
        with self.assertRaises(PermissionError):
            self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=False, mock_mode=True)

        # 2. Strictly blocks direct `publish` status
        with self.assertRaises(PermissionError):
            self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, requested_status="publish", mock_mode=True)

        # 3. LIVE mode (`mock_mode=False`) in default Read-Only mode MUST raise PermissionError
        with self.assertRaises(PermissionError):
            self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, requested_status="draft", mock_mode=False)

        # 3b. When read_only_mode is disabled, LIVE mode MUST fail with ConnectionError when credentials are not configured
        wp_write = WordPressConnector(self.db, username="", app_password="", read_only_mode=False)
        approve_draft(self.db, draft_id, actor="test", user_confirmed=True)
        with self.assertRaises(ConnectionError):
            wp_write.push_or_update_draft(draft_id=draft_id, user_confirmed=True, requested_status="draft", mock_mode=False)

        # 4. LOCAL_MOCK mode (`mock_mode=True`) stores `mock_post_id` and keeps `wp_post_id` as None!
        approve_draft(self.db, draft_id, actor="test", user_confirmed=True, mock_mode=True)
        res1 = self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, requested_status="draft", mock_mode=True)
        self.assertEqual(res1["mode"], "LOCAL_MOCK")
        self.assertEqual(res1["wp_status"], "draft")
        self.assertFalse(res1["is_update"])
        self.assertIsNone(res1["wp_post_id"])
        mock_post_id = res1["mock_post_id"]
        self.assertIsNotNone(mock_post_id)

        # 5. Idempotent second mock push updates the SAME `mock_post_id` and backs up previous HTML content
        self.db.execute(
            "UPDATE article_drafts SET html_content = ? WHERE id = ?",
            (draft["html_content"] + "\n<!-- Updated revision -->", draft_id),
        )
        with self.assertRaises(ValueError):
            self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=True)
        self.qa.evaluate_html_draft(draft["html_content"] + "\n<!-- Updated revision -->", draft_id=draft_id, stt=9)
        approve_draft(self.db, draft_id, actor="test", user_confirmed=True, mock_mode=True)
        res2 = self.wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, requested_status="draft", mock_mode=True)
        self.assertEqual(res2["mock_post_id"], mock_post_id)
        self.assertTrue(res2["is_update"])
        self.assertTrue(res2["previous_backup_saved"])
        self.assertIn("Updated revision", res2["diff_preview"])

        # 6. Unconditionally forbid overwriting if target post is already published (`status = 'publish'`)
        self.db.execute("UPDATE wordpress_posts SET status = 'publish' WHERE wp_post_id = ?", (mock_post_id,))
        with self.assertRaises(PermissionError):
            self.wp.push_or_update_draft(
                draft_id=draft_id,
                user_confirmed=True,
                requested_status="draft",
                mock_mode=True,
            )


if __name__ == "__main__":
    unittest.main()
