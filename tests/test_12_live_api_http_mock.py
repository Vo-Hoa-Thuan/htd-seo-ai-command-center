"""Test 12: Live API HTTP Mock Integration Tests & Security Hardening (V4 Updated).
Tests with mocked HTTP responses:
1. Strict Fernet Encryption (`EncryptedTokenStore`) & OAuth2 Token Refresh (`https://oauth2.googleapis.com/token`).
2. GSC Live `test_connection()` & Search Analytics Pagination (`startRow=0` -> `startRow=2`).
3. GA4 Live `test_connection()` & Organic Search `runReport` execution.
4. Gemini Live `generate_with_evidence()` wired into `ContentGeneratorService.generate_html_draft()`.
5. WordPress Live REST API create/update draft (`POST /wp-json/wp/v2/posts`) for `ACTION: NEW` & remote `publish` overwrite block.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from cryptography.fernet import Fernet

from connectors.ga4 import GA4Connector
from connectors.gemini_llm import GeminiLLMConnector
from connectors.google_oauth import (
    EncryptedTokenStore,
    GoogleOAuthDesktopManager,
    SecurityConfigurationError,
)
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


def _mock_response(status_code: int, json_data: dict, text: str = "") -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.text = text or str(json_data)
    return resp


class Test12LiveApiHttpMock(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.gettempdir())
        self.tmp_db = self.tmp_dir / "test_12_live_mock.db"
        self.tmp_token = self.tmp_dir / "test_12_oauth.enc"
        for f in (self.tmp_db, self.tmp_token):
            if f.exists():
                f.unlink()

        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.fernet_key = Fernet.generate_key().decode("ascii")

    def tearDown(self):
        for f in (self.tmp_db, self.tmp_token):
            if f.exists():
                f.unlink()

    def test_01_strict_fernet_and_oauth_refresh(self):
        with self.assertRaises(SecurityConfigurationError):
            EncryptedTokenStore(secret_key="", token_path=self.tmp_token)
        with self.assertRaises(SecurityConfigurationError):
            EncryptedTokenStore(
                secret_key="replace_with_32_byte_fernet_or_random_secret_key",
                token_path=self.tmp_token,
            )

        store = EncryptedTokenStore(secret_key=self.fernet_key, token_path=self.tmp_token)
        store.save_token(
            {
                "access_token": "expired_tok",
                "refresh_token": "valid_refresh_tok",
                "client_id": "cid.apps.googleusercontent.com",
                "client_secret": "csecret",
                "token_uri": "https://oauth2.googleapis.com/token",
                "expiry": "2020-01-01T00:00:00+00:00",
            }
        )

        mock_http = MagicMock()
        mock_http.post.return_value = _mock_response(
            200, {"access_token": "fresh_live_access_token_2026", "expires_in": 3600}
        )

        oauth_mgr = GoogleOAuthDesktopManager(token_file=self.tmp_token, secret_key=self.fernet_key)
        tok = oauth_mgr.get_valid_access_token(http_session=mock_http)
        self.assertEqual(tok, "fresh_live_access_token_2026")
        mock_http.post.assert_called_once()

    def test_02_gsc_live_pagination_and_ga4_run_report(self):
        store = EncryptedTokenStore(secret_key=self.fernet_key, token_path=self.tmp_token)
        store.save_token(
            {
                "access_token": "live_tok_gsc_ga4",
                "refresh_token": "ref_tok",
                "client_id": "cid",
                "client_secret": "csec",
                "expiry": "2030-01-01T00:00:00+00:00",
            }
        )
        oauth_mgr = GoogleOAuthDesktopManager(token_file=self.tmp_token, secret_key=self.fernet_key)

        gsc_http = MagicMock()
        gsc_http.post.side_effect = [
            _mock_response(
                200,
                {
                    "rows": [
                        {
                            "keys": ["android box ô tô loại nào tốt", "https://htd.net.vn/android-box-o-to-loai-nao-tot-theo-nhu-cau-va-ngan-sach/"],
                            "clicks": 150,
                            "impressions": 3600,
                            "ctr": 0.0416,
                            "position": 5.8,
                        },
                        {
                            "keys": ["android box cho vinfast vf3", "https://htd.net.vn/android-box-cho-vinfast-vf3/"],
                            "clicks": 190,
                            "impressions": 4100,
                            "ctr": 0.0463,
                            "position": 4.7,
                        },
                    ]
                },
            ),
            _mock_response(
                200,
                {
                    "rows": [
                        {
                            "keys": ["cảm biến áp suất lốp loại nào tốt", "https://htd.net.vn/cam-bien-ap-suat-lop-loai-nao-tot/"],
                            "clicks": 60,
                            "impressions": 1800,
                            "ctr": 0.0333,
                            "position": 11.2,
                        }
                    ]
                },
            ),
        ]

        gsc = GSCConnector(
            db=self.db,
            site_url="https://htd.net.vn/",
            oauth_manager=oauth_mgr,
            http_session=gsc_http,
        )
        res_gsc = gsc.fetch_search_analytics(
            days=28, dimensions=["query", "page"], row_limit=10, page_size=2
        )
        self.assertEqual(res_gsc["status"], "SUCCESS")
        self.assertEqual(res_gsc["data_label"], "LIVE")
        self.assertEqual(res_gsc["rows_processed"], 3)
        self.assertEqual(res_gsc["pages_fetched"], 2)

        ga4_http = MagicMock()
        ga4_http.post.return_value = _mock_response(
            200,
            {
                "rows": [
                    {
                        "dimensionValues": [
                            {"value": "/android-box-cho-vinfast-vf3/?srsltid=123"},
                            {"value": "Organic Search"},
                        ],
                        "metricValues": [
                            {"value": "225"},
                            {"value": "180"},
                            {"value": "0.80"},
                            {"value": "22"},
                        ],
                    }
                ]
            },
        )
        ga4 = GA4Connector(
            db=self.db,
            property_id="123456789",
            oauth_manager=oauth_mgr,
            http_session=ga4_http,
        )
        res_ga4 = ga4.fetch_organic_landing_report(days=28, page_size=100)
        self.assertEqual(res_ga4["status"], "SUCCESS")
        self.assertEqual(res_ga4["data_label"], "LIVE")
        self.assertEqual(res_ga4["rows_processed"], 1)

        joined = ga4.get_joined_gsc_ga4_by_url()
        vf3_row = next(r for r in joined if "android-box-cho-vinfast-vf3" in r["page_url"])
        self.assertEqual(vf3_row["gsc_clicks"], 190)
        self.assertEqual(vf3_row["ga4_organic_sessions"], 225)
        self.assertEqual(vf3_row["gsc_label"], "LIVE")
        self.assertEqual(vf3_row["ga4_label"], "LIVE")

    def test_03_gemini_live_wiring_and_wordpress_live_push(self):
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

        gemini_http = MagicMock()
        gemini_http.post.return_value = _mock_response(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "<article><h1>Android Box có xem YouTube được không? Nguyên lý chuẩn HTD</h1>"
                                        "<p>Android Box cho ô tô là thiết bị chuyển đổi màn hình zin có CarPlay thành hệ điều hành Android thông minh mà không cần tháo màn hình gốc.</p>"
                                        "<h2>Tóm tắt nhanh</h2><ul><li>Giữ zin 100% màn hình và âm thanh theo xe.</li>"
                                        "<li>Mẫu HTD-AP 168 không có CH Play và không có GPS độc lập; các dòng HTD-D12SE NEW, HTD-D14 ULTRA NEW có SIM 4G và GPS độc lập.</li></ul>"
                                        '<p>Tham khảo <a href="https://htd.net.vn/san-pham/htd-d12se-new/">HTD-D12SE NEW</a>.</p>'
                                        "</article>"
                                    )
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 850, "candidatesTokenCount": 320},
            },
        )
        llm = GeminiLLMConnector(db=self.db, api_key="AIzaSyMockTestKeyForUnitTestingOnly", http_session=gemini_http)
        writer = ContentGeneratorService(db=self.db, llm=llm)
        # STT 9 is ACTION: NEW ("android box có xem youtube được không")
        draft = writer.generate_html_draft(stt=9)
        self.assertEqual(draft["llm_mode"], "LIVE_GEMINI")
        self.assertEqual(draft["recommended_action"], "NEW")
        self.assertIn("Nguyên lý chuẩn HTD", draft["html_content"])

        qa_rep = ContentQAService(self.db).evaluate_html_draft(
            draft["html_content"], wp_category="HƯỚNG DẪN", draft_id=draft["draft_id"], stt=9
        )
        self.assertTrue(qa_rep.can_export_wp_draft)

        wp_http = MagicMock()
        wp_http.post.return_value = _mock_response(
            201,
            {
                "id": 55123,
                "status": "draft",
                "link": "https://htd.net.vn/?p=55123",
            },
        )
        wp = WordPressConnector(
            db=self.db,
            base_url="https://htd.net.vn",
            username="htd_editor",
            app_password="abcd efgh ijkl mnop",
            http_session=wp_http,
            read_only_mode=False,
        )
        approve_draft(self.db, draft["draft_id"], actor="Live_Tester", user_confirmed=True)
        wp_res = wp.push_or_update_draft(
            draft_id=draft["draft_id"],
            actor="Live_Tester",
            user_confirmed=True,
            requested_status="draft",
            mock_mode=False,
        )
        self.assertEqual(wp_res["mode"], "LIVE")
        self.assertEqual(wp_res["wp_post_id"], 55123)
        self.assertEqual(wp_res["wp_status"], "draft")

        # Attempting to update when remote WordPress post status is 'publish' MUST raise PermissionError
        approve_draft(self.db, draft["draft_id"], actor="Live_Tester", user_confirmed=True)
        wp_http.get.return_value = _mock_response(
            200,
            {
                "id": 55123,
                "status": "publish",
                "content": {"raw": "<article><h1>Bài đang xuất bản</h1></article>"},
            },
        )
        with self.assertRaises(PermissionError):
            wp.push_or_update_draft(
                draft_id=draft["draft_id"],
                actor="Live_Tester",
                user_confirmed=True,
                requested_status="draft",
                mock_mode=False,
            )


if __name__ == "__main__":
    unittest.main()
