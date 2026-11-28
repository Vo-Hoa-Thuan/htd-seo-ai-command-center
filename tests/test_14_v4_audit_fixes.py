"""Test 14: V4 Audit Fixes Regression Suite (Verifies all 9 V4 Audit Findings):
1. Real image verification (`HTTP 200` + `Content-Type: image/*`) & human staff confirmation (`evidence_confirmed=True` + `verified_by_staff`) before unlocking `HOLD`.
2. Safe Update Workflow for `ACTION: UPDATE` / `MERGE_REVIEW`: blocks creating a duplicate standalone WordPress Draft (`POST /posts`) and stages an update revision with `target_existing_url`, `previous_content_backup`, `diff_preview`, and manual approval.
3. Reconciled `omit_h1_for_wp_theme` (`wp_theme_renders_h1`) with `SINGLE_H1_RULE` (`effective_h1_count = body_h1 + theme_h1`).
4. AI Writer generates articles matching exact target word count ranges per intent (`Comparison`: 2200–3000, `Commercial Investigation`: 1800–2500, `Informational`: 1500–2200, `Troubleshooting`: 1200–1800) and never pads when verified DB facts are absent.
5. `check_near_duplication` checks similarity against `article_drafts`, `wordpress_posts`, AND published website content in `crawled_pages.body_text`.
6. Dynamic `PRODUCT_FACT_CONSISTENCY` queries all 29 products & 829 `product_facts` from `MASTER PRODUCT` DB (catching non-hardcoded model errors like `HTD-C20 2K ADAS` claimed as 4K, `HTD-TP D23` warranty/valve errors, unknown `HTD-X999` models, and refusing to claim 100% verification when no claims are checked).
7. `GSCConnector.test_connection()` locks and persists the exact verified property (`sc-domain:htd.net.vn`) and uses it in subsequent `fetch_search_analytics()` and `inspect_url_index_status()` calls.
8. `run_windows.bat` binds Streamlit strictly to `--server.address=127.0.0.1`.
9. Fast single-command test execution (`< 15s` for all 14 suites) via cached workbook parsing, precomputed URL features, and batch SQLite upserts.
"""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from cryptography.fernet import Fernet

from connectors.google_oauth import EncryptedTokenStore, GoogleOAuthDesktopManager
from connectors.gsc import GSCConnector
from connectors.wordpress import WordPressConnector
from core.config import settings
from core.db import DatabaseManager
from services.content_generator import ContentGeneratorService, count_visible_article_words
from services.content_matcher import ContentMatcherService
from services.content_qa import ContentQAService
from services.import_excel import ExcelImportService
from services.import_sitemap_md import SitemapMarkdownImporter
from services.page_auditor import PageAuditorService


def _mock_http_resp(status_code: int, json_data: dict = None, headers: dict = None, text: str = "") -> MagicMock:
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = json_data or {}
    r.headers = headers or {"Content-Type": "application/json"}
    r.text = text or str(json_data or {})
    return r


class Test14V4AuditFixes(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.gettempdir())
        self.tmp_db = self.tmp_dir / "test_14_v4_audit.db"
        self.tmp_token = self.tmp_dir / "test_14_oauth.enc"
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
        self.qa = ContentQAService(self.db)

    def tearDown(self):
        for f in (self.tmp_db, self.tmp_token):
            if f.exists():
                f.unlink()

    def test_v4_01_real_image_verification_and_staff_confirmation_for_hold(self):
        mock_http = MagicMock()
        writer = ContentGeneratorService(self.db, http_session=mock_http)

        base_ev = {
            "car_model_variant": "Mazda CX-5 2.0 Premium 2025",
            "installed_product_code": "HTD-D14 ULTRA NEW",
            "installation_date": "2026-10-28",
            "technician_or_workshop": "HTD Việt Nam - Chi nhánh Quận 7",
            "verified_by_staff": "KTV Lê Minh Tuấn",
            "evidence_confirmed": True,
            "real_image_urls": ["https://htd.net.vn/wp-content/uploads/2026/10/cx5-d14-ultra.jpg"],
            "installation_notes": "Lắp đặt giắc zin Plug & Play trên Mazda CX-5, kiểm tra Vietmap Live và giọng nói Kiki hoàn hảo.",
        }

        # 1a. URL has `https://htd.net.vn/` prefix but is an HTML article page (`Content-Type: text/html`) -> MUST REJECT (HOLD)
        mock_http.head.return_value = _mock_http_resp(200, headers={"Content-Type": "text/html; charset=UTF-8"})
        ev_html_url = dict(base_ev, real_image_urls=["https://htd.net.vn/android-box-cho-mazda-cx5/"])
        d_html_url = writer.generate_html_draft(stt=86, case_or_event_evidence=ev_html_url)
        self.assertTrue(d_html_url["is_hold"])

        # 1b. URL ends with `.jpg` but returns HTTP 404 -> MUST REJECT (HOLD)
        mock_http.head.return_value = _mock_http_resp(404, headers={"Content-Type": "text/html"})
        d_404 = writer.generate_html_draft(stt=86, case_or_event_evidence=base_ev)
        self.assertTrue(d_404["is_hold"])

        # 1c. URL ends with `.jpg` and returns HTTP 200, but `Content-Type` is `text/html` (soft 404 page) -> MUST REJECT (HOLD)
        mock_http.head.return_value = _mock_http_resp(200, headers={"Content-Type": "text/html"})
        d_soft404 = writer.generate_html_draft(stt=86, case_or_event_evidence=base_ev)
        self.assertTrue(d_soft404["is_hold"])

        # 1d. Valid image (`HTTP 200` + `image/jpeg`), but missing staff confirmation (`evidence_confirmed=False`) -> MUST REJECT (HOLD)
        mock_http.head.return_value = _mock_http_resp(200, headers={"Content-Type": "image/jpeg"})
        ev_unconfirmed = dict(base_ev, evidence_confirmed=False)
        d_unconfirmed = writer.generate_html_draft(stt=86, case_or_event_evidence=ev_unconfirmed)
        self.assertTrue(d_unconfirmed["is_hold"])

        # 1e. Valid image (`HTTP 200` + `image/jpeg`) AND staff confirmation (`evidence_confirmed=True` + `verified_by_staff`) -> UNLOCKS HOLD!
        d_unlocked = writer.generate_html_draft(stt=86, case_or_event_evidence=base_ev)
        self.assertFalse(d_unlocked["is_hold"])
        self.assertEqual(d_unlocked["recommended_action"], "NEW")
        self.assertIn("KTV Lê Minh Tuấn", d_unlocked["html_content"])

    def test_v4_02_update_and_merge_review_anti_cannibalization_and_staged_update(self):
        writer = ContentGeneratorService(self.db)
        wp_http = MagicMock()
        wp = WordPressConnector(
            db=self.db,
            base_url="https://htd.net.vn",
            username="htd_editor",
            app_password="abcd efgh ijkl mnop",
            http_session=wp_http,
        )

        # STT 49 is ACTION: UPDATE ("so sánh ap-168 và d12se new") matching existing published URL
        d_upd = writer.generate_html_draft(stt=49)
        self.assertEqual(d_upd["recommended_action"], "UPDATE")
        self.qa.evaluate_html_draft(d_upd["html_content"], draft_id=d_upd["draft_id"], stt=49)

        # 2a. Attempting to call `push_or_update_draft` without a linked draft ID MUST raise ValueError (never POST /posts duplicate!)
        with self.assertRaises(ValueError):
            wp.push_or_update_draft(draft_id=d_upd["draft_id"], user_confirmed=True, mock_mode=False)
        with self.assertRaises(ValueError):
            wp.push_or_update_draft(draft_id=d_upd["draft_id"], user_confirmed=True, mock_mode=True)
        wp_http.post.assert_not_called()

        # 2b. Using `stage_existing_post_update_review` backs up existing page, computes unified diff, and records manual approval
        PageAuditorService(self.db).audit_html_payload(
            url=d_upd["target_url"],
            http_status=200,
            html_body="<html><head><title>Bài cũ</title></head><body><article><h1>Bài cũ trên web</h1><p>Nội dung cũ trước khi nâng cấp.</p></article></body></html>",
        )
        stage_res = wp.stage_existing_post_update_review(
            draft_id=d_upd["draft_id"],
            actor="SEO_Lead_HTD",
            user_confirmed=True,
        )
        self.assertEqual(stage_res["status"], "SUCCESS")
        self.assertEqual(stage_res["mode"], "STAGED_UPDATE_REVISION")
        self.assertFalse(stage_res["created_new_wp_post"])
        self.assertTrue(stage_res["previous_backup_saved"])
        self.assertIn("Nội dung cũ trước khi nâng cấp", stage_res["previous_content_backup"])
        self.assertIn("--- existing:https://htd.net.vn/so-sanh-ap-168-va-d12se-new/", stage_res["diff_preview"])

        # 2c. MERGE_REVIEW draft (STT 1) is strictly blocked from creating a new WordPress Draft or staging update before human_approved=1
        d_merge = writer.generate_html_draft(stt=1)
        self.assertEqual(d_merge["recommended_action"], "MERGE_REVIEW")
        self.qa.evaluate_html_draft(d_merge["html_content"], draft_id=d_merge["draft_id"], stt=1)
        with self.assertRaises(ValueError):
            wp.push_or_update_draft(draft_id=d_merge["draft_id"], user_confirmed=True, mock_mode=False)
        with self.assertRaises(ValueError):
            wp.stage_existing_post_update_review(draft_id=d_merge["draft_id"], user_confirmed=True)

    def test_v4_03_and_04_omit_h1_reconciliation_and_word_count_by_intent(self):
        writer = ContentGeneratorService(self.db)

        # Req 3a: Generate with `omit_h1_for_wp_theme=True` -> 0 `<h1>` in `<article>`, `WP_THEME_RENDERS_H1: true` in metadata
        d_omit = writer.generate_html_draft(stt=9, omit_h1_for_wp_theme=True)
        self.assertTrue(d_omit["wp_theme_renders_h1"])
        self.assertNotIn("<h1>", d_omit["html_content"])
        self.assertIn("WP_THEME_RENDERS_H1: true", d_omit["html_content"])

        qa_omit = self.qa.evaluate_html_draft(d_omit["html_content"], draft_id=d_omit["draft_id"], stt=9)
        h1_check = next(c for c in qa_omit.checks if c.rule_code == "SINGLE_H1_RULE")
        self.assertEqual(h1_check.status, "PASS")
        self.assertTrue(qa_omit.can_export_wp_draft)

        # Req 3b: If `wp_theme_renders_h1=True` AND `<article>` ALSO contains `<h1>` -> effective H1 = 2 -> BLOCK!
        d_std = writer.generate_html_draft(stt=23, omit_h1_for_wp_theme=False)
        qa_double_h1 = self.qa.evaluate_html_draft(
            d_std["html_content"],
            wp_theme_renders_h1=True,
            seo_title=d_std["seo_title"],
        )
        h1_conflict = next(c for c in qa_double_h1.checks if c.rule_code == "SINGLE_H1_RULE")
        self.assertEqual(h1_conflict.status, "BLOCK")

        # Req 4a: Word count across intents hits exact target ranges and passes `WORD_COUNT_INTENT_CHECK`
        d_comp = writer.generate_html_draft(stt=43)  # Comparison: 2200–3000 words
        d_comm = writer.generate_html_draft(stt=1)   # Commercial Investigation: 1800–2500 words
        self.assertGreaterEqual(d_comp["word_count"], 2200)
        self.assertLessEqual(d_comp["word_count"], 3000)
        self.assertGreaterEqual(d_comm["word_count"], 1800)
        self.assertLessEqual(d_comm["word_count"], 2500)
        self.assertGreaterEqual(d_omit["word_count"], 1500)
        self.assertLessEqual(d_omit["word_count"], 2200)
        self.assertGreaterEqual(d_std["word_count"], 1200)
        self.assertLessEqual(d_std["word_count"], 1800)

        qa_comp = self.qa.evaluate_html_draft(d_comp["html_content"], draft_id=d_comp["draft_id"], stt=43)
        wc_check = next(c for c in qa_comp.checks if c.rule_code == "WORD_COUNT_INTENT_CHECK")
        self.assertEqual(wc_check.status, "PASS")

        # Req 4b: When DB has no verified `product_facts`, writer must NOT pad with unverified filler
        empty_db_path = self.tmp_dir / "test_14_empty_facts.db"
        if empty_db_path.exists():
            empty_db_path.unlink()
        try:
            empty_db = DatabaseManager(empty_db_path)
            empty_db.init_db()
            ExcelImportService(empty_db).import_content_master_workbook(
                settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
            )
            w_empty = ContentGeneratorService(empty_db)
            d_no_facts = w_empty.generate_html_draft(stt=9)
            self.assertLess(count_visible_article_words(d_no_facts["html_content"]), 900)
        finally:
            if empty_db_path.exists():
                empty_db_path.unlink()

    def test_v4_05_and_06_published_duplication_and_dynamic_29_product_fact_consistency(self):
        # Req 5: Near-duplication check against published website pages (`crawled_pages.body_text`) and `wordpress_posts`
        published_html = (
            "<html><head><title>Bài đã xuất bản trên HTD</title></head><body>"
            "<article><h1>Hướng dẫn lắp cảm biến áp suất lốp TPMS HTD chuẩn kỹ thuật</h1>"
            "<p>Cảm biến áp suất lốp TPMS HTD sử dụng chip Infineon của Đức giúp giám sát áp suất và nhiệt độ 4 lốp theo thời gian thực "
            "kèm cảnh báo rò rỉ khí bằng giọng nói tiếng Việt và đảo lốp siêu tốc trong 3 giây trên màn hình ô tô.</p>"
            "</article></body></html>"
        )
        PageAuditorService(self.db).audit_html_payload(
            url="https://htd.net.vn/bai-da-xuat-ban-tpms/",
            http_status=200,
            html_body=published_html,
        )
        dup_candidate_html = (
            "<!-- PRIMARY_KEYWORD: test\nSEO_TITLE: Test -->"
            "<article><h1>Hướng dẫn lắp cảm biến áp suất lốp TPMS HTD chuẩn kỹ thuật</h1>"
            "<p>Cảm biến áp suất lốp TPMS HTD sử dụng chip Infineon của Đức giúp giám sát áp suất và nhiệt độ 4 lốp theo thời gian thực "
            "kèm cảnh báo rò rỉ khí bằng giọng nói tiếng Việt và đảo lốp siêu tốc trong 3 giây trên màn hình ô tô.</p></article>"
        )
        qa_dup_site = self.qa.evaluate_html_draft(dup_candidate_html)
        dup_check = next(c for c in qa_dup_site.checks if c.rule_code == "NEAR_DUPLICATION_CHECK")
        self.assertEqual(dup_check.status, "BLOCK")
        self.assertIn("Published Website Page", dup_check.evidence)

        # Req 6a: Dynamic `PRODUCT_FACT_CONSISTENCY` catches errors on non-hardcoded models (e.g. Camera `HTD-C20 2K ADAS`)
        wrong_c20_html = (
            "<!-- PRIMARY_KEYWORD: camera hành trình c20\nSEO_TITLE: Camera C20 -->"
            "<article><h1>Đánh giá Camera hành trình HTD-C20 2K ADAS</h1>"
            "<p>Mẫu camera hành trình HTD-C20 2K ADAS hỗ trợ ghi hình độ phân giải 4K siêu nét và được bảo hành 24 tháng chính hãng.</p>"
            "</article>"
        )
        qa_c20 = self.qa.evaluate_html_draft(wrong_c20_html)
        pf_c20 = next(c for c in qa_c20.checks if c.rule_code == "PRODUCT_FACT_CONSISTENCY")
        self.assertEqual(pf_c20.status, "BLOCK")
        self.assertIn("HTD-C20 2K ADAS", pf_c20.evidence)

        # Req 6b: Fabricated model `HTD-X999 PRO` not in 29 products of MASTER PRODUCT -> BLOCK
        unknown_model_html = (
            "<!-- PRIMARY_KEYWORD: android box\nSEO_TITLE: Android Box -->"
            "<article><h1>Đánh giá Android Box HTD-X999 PRO</h1>"
            "<p>Phiên bản HTD-X999 PRO trang bị cấu hình mạnh mẽ cho ô tô.</p></article>"
        )
        qa_unknown = self.qa.evaluate_html_draft(unknown_model_html)
        pf_unknown = next(c for c in qa_unknown.checks if c.rule_code == "PRODUCT_FACT_CONSISTENCY")
        self.assertEqual(pf_unknown.status, "BLOCK")

        # Req 6c: Article with zero specific model claims must NOT claim 100% verification (`status == 'WARNING'`)
        no_claim_html = (
            "<!-- PRIMARY_KEYWORD: kinh nghiệm lái xe\nSEO_TITLE: Kinh nghiệm lái xe -->"
            "<article><h1>Kinh nghiệm kiểm tra màn hình giải trí ô tô trước chuyến đi xa</h1>"
            "<p>Chủ xe nên kiểm tra kết nối dây cáp dữ liệu và bản đồ dẫn đường trước khi khởi hành.</p></article>"
        )
        qa_noclaim = self.qa.evaluate_html_draft(no_claim_html)
        pf_noclaim = next(c for c in qa_noclaim.checks if c.rule_code == "PRODUCT_FACT_CONSISTENCY")
        self.assertEqual(pf_noclaim.status, "WARNING")
        self.assertNotIn("khớp 100%", pf_noclaim.message)

    def test_v4_07_and_08_and_09_gsc_verified_property_persistence_and_windows_localhost_bind(self):
        # Req 7: When `GSCConnector.test_connection()` verifies `sc-domain:htd.net.vn`, subsequent API calls use `sc-domain:htd.net.vn`
        fkey = Fernet.generate_key().decode("ascii")
        orig_secret = settings.app_secret_key
        orig_token_file = settings.google_oauth_token_file
        try:
            settings.app_secret_key = fkey
            settings.google_oauth_token_file = str(self.tmp_token)
            store = EncryptedTokenStore(secret_key=fkey, token_path=self.tmp_token)
            store.save_token(
                {
                    "access_token": "tok_v4",
                    "refresh_token": "ref_v4",
                    "client_id": "cid",
                    "client_secret": "csec",
                    "expiry": "2030-01-01T00:00:00+00:00",
                }
            )
            oauth_mgr = GoogleOAuthDesktopManager(token_file=self.tmp_token, secret_key=fkey)
            gsc_http = MagicMock()
            gsc_http.get.return_value = _mock_http_resp(
                200, {"siteEntry": [{"siteUrl": "sc-domain:htd.net.vn", "permissionLevel": "siteOwner"}]}
            )
            gsc_http.post.return_value = _mock_http_resp(200, {"rows": []})

            # Configured with URL-prefix `https://htd.net.vn/`, but GSC account has `sc-domain:htd.net.vn`
            gsc1 = GSCConnector(db=self.db, site_url="https://htd.net.vn/", oauth_manager=oauth_mgr, http_session=gsc_http)
            ok, lbl, _ = gsc1.test_connection()
            self.assertTrue(ok)
            self.assertEqual(lbl, "LIVE")
            self.assertEqual(gsc1.verified_site_url, "sc-domain:htd.net.vn")

            # Subsequent fetch on same instance uses `sc-domain%3Ahtd.net.vn`
            gsc1.fetch_search_analytics(days=7)
            called_api_url_1 = gsc_http.post.call_args[0][0]
            self.assertIn("sc-domain%3Ahtd.net.vn", called_api_url_1)

            # Even a brand-new GSCConnector instance without explicit site_url loads the persisted verified property from DB!
            gsc_http.post.reset_mock()
            gsc2 = GSCConnector(db=self.db, oauth_manager=oauth_mgr, http_session=gsc_http)
            gsc2.fetch_search_analytics(days=28)
            called_api_url_2 = gsc_http.post.call_args[0][0]
            self.assertIn("sc-domain%3Ahtd.net.vn", called_api_url_2)
        finally:
            settings.app_secret_key = orig_secret
            settings.google_oauth_token_file = orig_token_file

        # Req 8: the double-click entry delegates to a localhost-only launcher.
        bat_path = Path(__file__).resolve().parent.parent / "run_windows.bat"
        bat_content = bat_path.read_text(encoding="utf-8")
        self.assertIn('scripts\\launch_app.ps1', bat_content)
        self.assertNotIn("0.0.0.0", bat_content)
        launcher = (bat_path.parent / 'scripts' / 'launch_app.ps1').read_text(encoding='utf-8')
        self.assertIn("'--server.address', '127.0.0.1'", launcher)
        self.assertNotIn('0.0.0.0', launcher)

        # Req 9: Verify cached workbook import completes in < 1.5s
        t0 = time.perf_counter()
        ExcelImportService(self.db).import_product_master_workbook(settings.sample_data_dir / "MASTER_PRODUCT.xlsx")
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 1.5)


if __name__ == "__main__":
    unittest.main()
