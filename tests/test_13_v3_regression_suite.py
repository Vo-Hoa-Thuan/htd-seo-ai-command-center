"""Test 13: V3 Operational Regression Suite (Compatible with V4 Hardening):
1. No publish overwrite in Draft-only workflow & stop immediately if GET remote status fails.
2. Separate `mock_post_id` (LOCAL_MOCK) and `wp_post_id` (LIVE): saving LOCAL_MOCK first then clicking LIVE
   executes `POST /wp-json/wp/v2/posts` (creating new live draft for `ACTION: NEW`, NEVER updating fake mock ID 9000x).
3. Mandatory QA (`PASS` or `WARNING`) before WordPress push; blocks `PENDING` and `BLOCK`.
4. Dynamic rolling 7/28/90-day date ranges for GSC & GA4 instead of hardcoded dates.
5. Exact GSC property matching (`https://htd.net.vn/` or `sc-domain:htd.net.vn`) and valid `permissionLevel` check.
6. AI Writer preserves full `<h1>` without 65-char truncation and generates deep topic-specific content.
7. Installation Case (`NHẬT KÝ LẮP ĐẶT`) & Event (`SỰ KIỆN`) reject boolean checkbox bypass and only unlock `HOLD`
   when complete, verified structured evidence with verified HTTP image resources and staff confirmation is supplied.
"""
from datetime import date
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from bs4 import BeautifulSoup
from cryptography.fernet import Fernet

from connectors.ga4 import GA4Connector
from connectors.google_oauth import EncryptedTokenStore, GoogleOAuthDesktopManager
from connectors.gsc import GSCConnector
from connectors.wordpress import WordPressConnector
from core.config import settings
from core.db import DatabaseManager
from core.approvals import approve_draft
from core.normalization import get_rolling_date_range
from services.content_generator import ContentGeneratorService
from services.content_matcher import ContentMatcherService
from services.content_qa import ContentQAService, compute_shingle_jaccard
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter


def _mock_resp(status_code: int, json_data: dict, text: str = "", headers: dict = None) -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = json_data
    r.text = text or str(json_data)
    r.headers = headers or {"Content-Type": "application/json"}
    return r


class Test13V3RegressionSuite(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.gettempdir())
        self.tmp_db = self.tmp_dir / "test_13_v3_regression.db"
        self.tmp_token = self.tmp_dir / "test_13_oauth.enc"
        for f in (self.tmp_db, self.tmp_token):
            if f.exists():
                f.unlink()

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
        self.img_http = MagicMock()
        self.img_http.head.return_value = _mock_resp(200, {}, headers={"Content-Type": "image/jpeg"})
        self.writer = ContentGeneratorService(self.db, http_session=self.img_http)
        self.qa = ContentQAService(self.db)

    def tearDown(self):
        for f in (self.tmp_db, self.tmp_token):
            if f.exists():
                f.unlink()

    def test_v3_01_and_02_and_03_mock_to_live_transition_and_remote_status_guards(self):
        # STT 9 is ACTION: NEW ("android box có xem youtube được không")
        draft = self.writer.generate_html_draft(stt=9)
        draft_id = draft["draft_id"]

        wp_http = MagicMock()
        wp = WordPressConnector(
            db=self.db,
            base_url="https://htd.net.vn",
            username="htd_bot",
            app_password="xxxx yyyy zzzz wwww",
            http_session=wp_http,
            read_only_mode=False,
        )

        # Req 3: Pushing while QA is still PENDING must raise ValueError
        with self.assertRaises(ValueError):
            wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=False)

        # Run QA -> WARNING (due to REPLACE_IMAGE_URL placeholder, allowed for Draft)
        qa_rep = self.qa.evaluate_html_draft(draft["html_content"], draft_id=draft_id, stt=9)
        self.assertIn(qa_rep.overall_status, ("PASS", "WARNING"))

        # Req 2 Step A: Save LOCAL_MOCK first
        approve_draft(self.db, draft_id, actor="test", user_confirmed=True, mock_mode=True)
        mock_res = wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=True)
        self.assertEqual(mock_res["mode"], "LOCAL_MOCK")
        self.assertEqual(mock_res["mock_post_id"], 90000 + draft_id)
        self.assertIsNone(mock_res["wp_post_id"])

        row_after_mock = self.db.fetch_one("SELECT wp_post_id, mock_post_id FROM article_drafts WHERE id = ?", (draft_id,))
        self.assertIsNone(row_after_mock["wp_post_id"])
        self.assertEqual(row_after_mock["mock_post_id"], 90000 + draft_id)

        # Req 2 Step B: First LIVE push after LOCAL_MOCK MUST call `POST /wp-json/wp/v2/posts` (is_update=False), NOT `/posts/90001`!
        wp_http.post.return_value = _mock_resp(
            201, {"id": 88001, "status": "draft", "link": "https://htd.net.vn/?p=88001"}
        )
        approve_draft(self.db, draft_id, actor="test", user_confirmed=True)
        live_res1 = wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=False)
        self.assertEqual(live_res1["mode"], "LIVE")
        self.assertFalse(live_res1["is_update"])
        self.assertEqual(live_res1["wp_post_id"], 88001)
        called_post_url = wp_http.post.call_args[0][0]
        self.assertEqual(called_post_url, "https://htd.net.vn/wp-json/wp/v2/posts")

        # Req 1 Step A: On second LIVE push (update to 88001), if GET status check fails (HTTP 500), STOP immediately!
        approve_draft(self.db, draft_id, actor="test", user_confirmed=True)
        wp_http.post.reset_mock()
        wp_http.get.return_value = _mock_resp(500, {"message": "Internal Server Error"})
        with self.assertRaises(RuntimeError):
            wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=False)
        wp_http.post.assert_not_called()

        # Req 1 Step B: If GET status check returns `status='publish'`, unconditionally raise PermissionError and do NOT call POST!
        wp_http.get.return_value = _mock_resp(200, {"id": 88001, "status": "publish", "content": {"raw": "<p>Live</p>"}})
        with self.assertRaises(PermissionError):
            wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=False)
        wp_http.post.assert_not_called()

        # Req 1 Step C: If GET status check returns `status='draft'`, allow update to `/wp-json/wp/v2/posts/88001` and save backup
        wp_http.get.return_value = _mock_resp(200, {"id": 88001, "status": "draft", "content": {"raw": "<article><h1>Old</h1></article>"}})
        wp_http.post.return_value = _mock_resp(200, {"id": 88001, "status": "draft", "link": "https://htd.net.vn/?p=88001"})
        live_res2 = wp.push_or_update_draft(draft_id=draft_id, user_confirmed=True, mock_mode=False)
        self.assertTrue(live_res2["is_update"])
        self.assertTrue(live_res2["previous_backup_saved"])
        self.assertEqual(wp_http.post.call_args[0][0], "https://htd.net.vn/wp-json/wp/v2/posts/88001")

    def test_v3_04_and_05_rolling_dates_and_strict_gsc_property_permission(self):
        # Req 4: Rolling 7, 28, 90 days
        ref = date(2026, 10, 30)
        s7, e7 = get_rolling_date_range(days=7, end_lag_days=2, reference_date=ref)
        self.assertEqual(e7, "2026-10-28")
        self.assertEqual(s7, "2026-10-22")

        s28, e28 = get_rolling_date_range(days=28, end_lag_days=2, reference_date=ref)
        self.assertEqual(e28, "2026-10-28")
        self.assertEqual(s28, "2026-10-01")

        s90, e90 = get_rolling_date_range(days=90, end_lag_days=2, reference_date=ref)
        self.assertEqual(e90, "2026-10-28")
        self.assertEqual(s90, "2026-07-31")

        # Req 5: Strict GSC property & permissionLevel verification
        fkey = Fernet.generate_key().decode("ascii")
        orig_secret = settings.app_secret_key
        orig_token_file = settings.google_oauth_token_file
        try:
            settings.app_secret_key = fkey
            settings.google_oauth_token_file = str(self.tmp_token)
            store = EncryptedTokenStore(secret_key=fkey, token_path=self.tmp_token)
            store.save_token(
                {
                    "access_token": "tok_123",
                    "refresh_token": "ref_123",
                    "client_id": "cid",
                    "client_secret": "csec",
                    "expiry": "2030-01-01T00:00:00+00:00",
                }
            )
            oauth_mgr = GoogleOAuthDesktopManager(token_file=self.tmp_token, secret_key=fkey)
            gsc_http = MagicMock()
            gsc = GSCConnector(db=self.db, site_url="https://htd.net.vn/", oauth_manager=oauth_mgr, http_session=gsc_http)

            # 5a. Empty siteEntry list -> False ("PERMISSION_DENIED")
            gsc_http.get.return_value = _mock_resp(200, {"siteEntry": []})
            ok1, lbl1, _ = gsc.test_connection()
            self.assertFalse(ok1)
            self.assertEqual(lbl1, "PERMISSION_DENIED")

            # 5b. False substring domain `https://fake-htd.net.vn/` -> False ("PROPERTY_NOT_FOUND")
            gsc_http.get.return_value = _mock_resp(
                200, {"siteEntry": [{"siteUrl": "https://fake-htd.net.vn/", "permissionLevel": "siteOwner"}]}
            )
            ok2, lbl2, _ = gsc.test_connection()
            self.assertFalse(ok2)
            self.assertEqual(lbl2, "PROPERTY_NOT_FOUND")

            # 5c. Exact property but `siteUnverifiedUser` -> False ("INSUFFICIENT_PERMISSION")
            gsc_http.get.return_value = _mock_resp(
                200, {"siteEntry": [{"siteUrl": "https://htd.net.vn/", "permissionLevel": "siteUnverifiedUser"}]}
            )
            ok3, lbl3, _ = gsc.test_connection()
            self.assertFalse(ok3)
            self.assertEqual(lbl3, "INSUFFICIENT_PERMISSION")

            # 5d. Exact Domain property `sc-domain:htd.net.vn` with `siteFullUser` -> True ("LIVE")
            gsc_http.get.return_value = _mock_resp(
                200, {"siteEntry": [{"siteUrl": "sc-domain:htd.net.vn", "permissionLevel": "siteFullUser"}]}
            )
            ok4, lbl4, _ = gsc.test_connection()
            self.assertTrue(ok4)
            self.assertEqual(lbl4, "LIVE")
        finally:
            settings.app_secret_key = orig_secret
            settings.google_oauth_token_file = orig_token_file

    def test_v3_06_and_07_untruncated_h1_and_structured_hold_evidence(self):
        # Req 6: H1 must NEVER be truncated at 65 characters
        d9 = self.writer.generate_html_draft(stt=9)    # android box có xem youtube được không
        d10 = self.writer.generate_html_draft(stt=10)  # android box có xem netflix được không
        soup9 = BeautifulSoup(d9["html_content"], "lxml")
        h1_text = soup9.find("h1").get_text(strip=True)
        self.assertEqual(h1_text, d9["h1_title"])
        self.assertGreater(len(h1_text), 55)
        self.assertTrue(h1_text.endswith(")"), f"H1 was truncated: {h1_text}")

        # Same-archetype articles (STT 9 YouTube vs STT 10 Netflix) have distinct topic guidance & low similarity
        sim_9_10 = compute_shingle_jaccard(d9["html_content"], d10["html_content"], k=3)
        self.assertLess(sim_9_10, 0.42)

        # Req 7: Boolean-only `{'verified_evidence': True}` MUST NOT unlock HOLD for NHẬT KÝ LẮP ĐẶT (STT 84)
        d84_fake = self.writer.generate_html_draft(stt=84, case_or_event_evidence={"verified_evidence": True})
        self.assertTrue(d84_fake["is_hold"])
        self.assertEqual(d84_fake["html_content"].strip(), "<!-- HOLD: CẦN DỮ LIỆU CASE THỰC TẾ -->")

        # Complete, verified structured evidence WITH valid MASTER PRODUCT code, verified HTTP image resource, and staff confirmation unlocks HOLD
        valid_case_ev = {
            "car_model_variant": "VinFast VF3 2025 Bản Plus",
            "installed_product_code": "HTD-MHU MH-V2 PRO",
            "installation_date": "2026-10-25",
            "technician_or_workshop": "Trung tâm Kỹ thuật HTD Việt Nam - Quận 7",
            "verified_by_staff": "KTV Nguyễn Văn Hùng",
            "evidence_confirmed": True,
            "real_image_urls": ["https://htd.net.vn/wp-content/uploads/2026/10/lap-mhu-vf3-thuc-te.jpg"],
            "installation_notes": "Lắp đặt giắc zin 100% cho xe VinFast VF3, kiểm tra Vietmap Live, Kiki và camera lùi hoạt động mượt mà.",
        }
        d84_real = self.writer.generate_html_draft(stt=84, case_or_event_evidence=valid_case_ev)
        self.assertFalse(d84_real["is_hold"])
        self.assertIn("HTD-MHU MH-V2 PRO", d84_real["html_content"])
        self.assertIn("https://htd.net.vn/wp-content/uploads/2026/10/lap-mhu-vf3-thuc-te.jpg", d84_real["html_content"])


if __name__ == "__main__":
    unittest.main()
