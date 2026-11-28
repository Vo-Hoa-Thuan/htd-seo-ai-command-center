"""Test 7: Opportunity Scorer Rule Engine (Explainable 0-100 breakdown, warns when GSC data is missing)."""
import tempfile
import unittest
from pathlib import Path

from core.db import DatabaseManager
from services.opportunity_scorer import OpportunityScorerService


class Test07OpportunityScorer(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.gettempdir()) / "test_07_htd.db"
        if self.tmp_db.exists():
            self.tmp_db.unlink()
        self.db = DatabaseManager(self.tmp_db)
        self.db.init_db()
        self.scorer = OpportunityScorerService(self.db)

    def tearDown(self):
        if self.tmp_db.exists():
            self.tmp_db.unlink()

    def test_explainable_score_with_and_without_gsc(self):
        # 1. With GSC position 4-10 and high impressions -> High score with full explanation
        b_with_gsc = self.scorer.compute_score_for_item(
            priority="P0",
            search_intent="Commercial Investigation",
            recommended_action="UPDATE",
            gsc_avg_position=5.4,
            gsc_impressions=3200,
            gsc_ctr=0.04,
            has_tech_issue=False,
            data_label="DEMO",
        )
        self.assertGreaterEqual(b_with_gsc.total_score, 85.0)
        self.assertEqual(b_with_gsc.position_opportunity, 25.0)
        self.assertIn("Nhóm 4-10", b_with_gsc.explanation)
        self.assertIn("KHÔNG phải xác suất lên Top Google", b_with_gsc.explanation)

        # 2. Without GSC data -> Position & Impression points are 0.0 and explicit warning is included
        b_no_gsc = self.scorer.compute_score_for_item(
            priority="P0",
            search_intent="Commercial Investigation",
            recommended_action="NEW",
            gsc_avg_position=None,
            gsc_impressions=None,
            data_label="SNAPSHOT_NO_GSC",
        )
        self.assertEqual(b_no_gsc.position_opportunity, 0.0)
        self.assertEqual(b_no_gsc.impression_opportunity, 0.0)
        self.assertIn("Chưa có dữ liệu vị trí GSC", b_no_gsc.explanation)

        # 3. HOLD item is capped at <= 25 points
        b_hold = self.scorer.compute_score_for_item(
            priority="P0",
            search_intent="Case Study",
            recommended_action="HOLD",
        )
        self.assertLessEqual(b_hold.total_score, 25.0)


if __name__ == "__main__":
    unittest.main()
