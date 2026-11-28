"""Test 4: Web Crawler & SEO Auditor (HTTP 200/301/404, canonical mismatch, noindex, throttle, host boundary)."""
import tempfile
import time
import unittest
from pathlib import Path

from core.db import DatabaseManager
from services.page_auditor import PageAuditorService


class Test04CrawlerAuditor(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_04_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.auditor = PageAuditorService(self.db, rate_limit_seconds=0.05, timeout_seconds=5)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_audit_200_301_404_canonical_noindex_and_throttle(self):
        # 1. HTTP 200 valid page
        html_ok = """
        <html><head><title>Android Box HTD</title>
        <meta name="description" content="Mô tả chuẩn SEO HTD">
        <link rel="canonical" href="https://htd.net.vn/android-box-cho-o-to-la-gi/">
        </head><body><article><h1>Android Box cho ô tô là gì?</h1>
        <p>Nội dung chi tiết...</p><img src="a.jpg" alt="Android box HTD"></article></body></html>
        """
        r200 = self.auditor.audit_html_payload(
            url="https://htd.net.vn/android-box-cho-o-to-la-gi/",
            http_status=200,
            html_body=html_ok,
        )
        self.assertEqual(r200["technical_indexability"], "INDEXABLE_TECH_CHECK")
        self.assertEqual(r200["h1_count"], 1)

        # 2. HTTP 301 Redirect + Cross-Canonical mismatch (e.g. D14 Ultra New vs D14 Ultra ADAS)
        html_canon_mismatch = """
        <html><head><title>D14 Ultra ADAS</title>
        <link rel="canonical" href="https://htd.net.vn/san-pham/htd-d14-ultra-new/">
        </head><body><h1>HTD D14 Ultra ADAS</h1></body></html>
        """
        r301 = self.auditor.audit_html_payload(
            url="https://htd.net.vn/so-sanh-d14-ultra-new-va-d14-ultra-adas/",
            http_status=200,
            html_body=html_canon_mismatch,
            redirect_chain=["https://htd.net.vn/so-sanh-d14-ultra-new-va-d14-ultra-adas/"],
            final_url="https://htd.net.vn/san-pham/htd-d14-ultra-adas/",
        )
        self.assertEqual(r301["technical_indexability"], "NON_INDEXABLE_CANONICAL_OTHER")
        codes_301 = {i["issue_code"] for i in r301["issues"]}
        self.assertIn("REDIRECT_3XX_IN_SITEMAP", codes_301)
        self.assertIn("CANONICAL_CROSS_URL", codes_301)

        # 3. HTTP 404 & Noindex check
        r404 = self.auditor.audit_html_payload(
            url="https://htd.net.vn/url-khong-ton-tai-404/",
            http_status=404,
            html_body="<html><body>Not Found</body></html>",
        )
        self.assertEqual(r404["technical_indexability"], "NON_INDEXABLE_HTTP_404")

        r_noindex = self.auditor.audit_html_payload(
            url="https://htd.net.vn/trang-thu-nghiem-noindex/",
            http_status=200,
            html_body='<html><head><meta name="robots" content="noindex, nofollow"></head><body><h1>Test</h1></body></html>',
        )
        self.assertEqual(r_noindex["technical_indexability"], "NON_INDEXABLE_NOINDEX")

        # 4. Host restriction & rate-limit throttle check
        with self.assertRaises(ValueError):
            self.auditor.crawl_live_url("https://competitor-domain.com/android-box/")

        t0 = time.monotonic()
        self.auditor._throttle()
        self.auditor._throttle()
        self.assertGreaterEqual(time.monotonic() - t0, 0.04)


if __name__ == "__main__":
    unittest.main()
