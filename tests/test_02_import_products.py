"""Test 2: Import MASTER PRODUCT 32 sheets, map facts with cell provenance, and verify model limitations."""
import tempfile
import unittest
from pathlib import Path

from core.config import settings
from core.db import DatabaseManager
from services.import_excel import ExcelImportService


class Test02ImportProducts(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_02_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.svc = ExcelImportService(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_import_32_sheets_and_ap168_provenance(self):
        excel_path = settings.sample_data_dir / "MASTER_PRODUCT.xlsx"
        res = self.svc.import_product_master_workbook(excel_path)

        self.assertEqual(res["status"], "SUCCESS")
        self.assertEqual(res["sheet_count"], 32)
        self.assertEqual(res["products_imported"], 29)
        self.assertGreater(res["facts_extracted"], 700)

        # Verify HTD-AP 168 does NOT have CH Play/SIM 4G or Independent GPS
        ap168 = self.db.fetch_one("SELECT * FROM products WHERE product_code = 'HTD-AP 168'")
        self.assertIsNotNone(ap168)
        self.assertEqual(ap168["ch_play_sim_4g"], "Không")
        self.assertEqual(ap168["independent_gps"], "Không")
        self.assertIn("Allwinner H618", ap168["cpu"])

        # VerifyHTD-D14 ULTRA NEW has Snapdragon 680, SIM 4G, GPS, HDMI Out
        d14 = self.db.fetch_one("SELECT * FROM products WHERE product_code = 'HTD-D14 ULTRA NEW'")
        self.assertIsNotNone(d14)
        self.assertEqual(d14["ch_play_sim_4g"], "Có")
        self.assertEqual(d14["independent_gps"], "Có")
        self.assertIn("1080P", d14["hdmi_out"])

        # Verify provenance columns on product_facts
        fact = self.db.fetch_one(
            "SELECT * FROM product_facts WHERE product_code = 'HTD-AP 168' AND sheet_name = 'DANH MỤC' AND attribute_name = 'ch_play_sim_4g'"
        )
        self.assertIsNotNone(fact)
        self.assertEqual(fact["cell_or_range"], "G4")
        self.assertEqual(fact["attribute_value"], "Không")
        self.assertEqual(fact["verification_status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
