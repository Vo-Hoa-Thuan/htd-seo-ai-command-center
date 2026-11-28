"""Test 3: Import Sitemap Markdown Snapshot (182 URLs), strip divider rows, and deduplicate URLs."""
import tempfile
import unittest
from pathlib import Path

from core.config import settings
from core.db import DatabaseManager
from services.import_sitemap_md import SitemapMarkdownImporter


class Test03ImportSitemap(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_03_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.svc = SitemapMarkdownImporter(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_import_182_urls_and_deduplication(self):
        md_path = settings.sample_data_dir / "sitemap_snapshot.md"
        res = self.svc.import_markdown_snapshot(md_path)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["unique_urls_imported"], 182)
        self.assertGreaterEqual(res["skipped_headers_or_dividers"], 1)

        # Test deduplication when importing a Markdown file containing duplicate URLs
        dup_md = Path(tempfile.gettempdir()) / "dup_sitemap.md"
        dup_md.write_text(
            "| [https://htd.net.vn/tpms-bao-sai-ap-suat/](https://htd.net.vn/tpms-bao-sai-ap-suat/) | 8 | 2026-10-28 |\n"
            "| --- | --- | --- |\n"
            "| [https://htd.net.vn/tpms-bao-sai-ap-suat/](https://htd.net.vn/tpms-bao-sai-ap-suat/) | 8 | 2026-10-28 |\n",
            encoding="utf-8",
        )
        res_dup = self.svc.import_markdown_snapshot(dup_md)
        self.assertEqual(res_dup["unique_urls_imported"], 1)
        self.assertEqual(res_dup["duplicates_removed"], 1)
        dup_md.unlink()


if __name__ == "__main__":
    unittest.main()
