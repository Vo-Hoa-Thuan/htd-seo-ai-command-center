"""Test 1: Import Content Master Excel (7 sheets, 117 rows split 83/18/10/6) & protect user_verified rows."""
import tempfile
import unittest
from pathlib import Path

from core.config import settings
from core.db import DatabaseManager
from services.import_excel import ExcelImportService


class Test01ImportMaster(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_01_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.svc = ExcelImportService(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_import_117_rows_and_category_split(self):
        excel_path = settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx"
        res = self.svc.import_content_master_workbook(excel_path)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["sheet_count"], 7)
        self.assertEqual(res["total_master_rows"], 117)
        self.assertEqual(res["category_breakdown"]["HƯỚNG DẪN"], 83)
        self.assertEqual(res["category_breakdown"]["NHẬT KÝ LẮP ĐẶT"], 18)
        self.assertEqual(res["category_breakdown"]["Ô TÔ MỚI"], 10)
        self.assertEqual(res["category_breakdown"]["SỰ KIỆN"], 6)
        self.assertTrue(res["prompt_master_b2_extracted"])

        # Verify user_verified protection on re-import
        self.db.execute("UPDATE content_master SET user_verified = 1, notes = 'Đã duyệt tay' WHERE stt = 1")
        res_reimport = self.svc.import_content_master_workbook(excel_path, overwrite_user_verified=False)
        self.assertEqual(res_reimport["skipped_user_verified"], 1)
        row_1 = self.db.fetch_one("SELECT notes, user_verified FROM content_master WHERE stt = 1")
        self.assertEqual(row_1["notes"], "Đã duyệt tay")
        self.assertEqual(row_1["user_verified"], 1)


if __name__ == "__main__":
    unittest.main()
