import unittest

from stock_selector.models import MarketRow
from stock_selector.scoring import score_row


class ScoringTest(unittest.TestCase):
    def test_leader_with_volume_gets_high_score(self):
        row = MarketRow("600111.SH", "北方稀土", "稀土", 29.8, 4.2, 3.2, 6.0, 1_000_000_000, 5, 12.0, True, True, True, 1, True, "test", "live", "now")
        candidate = score_row(row)
        self.assertGreaterEqual(candidate.score.total, 85)
        self.assertEqual(candidate.status, "high_certainty_candidate")
        self.assertIn("板块排名第一，符合龙头优先", candidate.reasons)

    def test_chasing_and_follower_are_penalized(self):
        row = MarketRow("002594.SZ", "比亚迪", "汽车", 238.6, 5.7, 1.2, 3.0, 2_000_000_000, 30, 48.0, False, False, False, 5, True, "test", "live", "now")
        candidate = score_row(row)
        self.assertLess(candidate.score.total, 70)
        self.assertIn("低位以来涨幅过大，不符合不追高规则", candidate.risks)
        self.assertIn("板块排名靠后，可能是跟风", candidate.risks)

    def test_sample_data_is_marked_as_risk(self):
        row = MarketRow("000001.SZ", "平安银行", "银行", 11.4, 0.3, 2.1, 1.1, 300_000_000, 8, 8.0, True, True, True, 1, True, "sample", "sample", "now")
        candidate = score_row(row)
        self.assertIn("非实时数据，只能作为功能验证或盘后参考", candidate.risks)


if __name__ == "__main__":
    unittest.main()
