import unittest

from scripts.kd_20k_market_plan import (
    candidate_from_limit_row,
    daily_momentum_candidates,
    derive_market_context,
    strong_industries_from_data,
)


class Kd20kMarketPlanTest(unittest.TestCase):
    def test_derive_weak_market_from_bad_breadth_and_failed_board_rate(self):
        context = derive_market_context(
            {"valid_rows": 5526, "up": 1530, "down": 3876},
            {"limit_up_count": 47, "limit_down_count": 8, "failed_board_rate": 43.37},
        )

        self.assertEqual(context.data_health, "ok")
        self.assertEqual(context.market_regime, "retreat")
        self.assertEqual(context.rejection_reason(), "市场处于退潮/弱势，按纪律不新开仓")

    def test_derive_strong_market_from_breadth_and_sentiment(self):
        context = derive_market_context(
            {"valid_rows": 5200, "up": 3600, "down": 1300},
            {"limit_up_count": 86, "limit_down_count": 4, "failed_board_rate": 18.5},
        )

        self.assertEqual(context.market_regime, "strong")
        self.assertIsNone(context.rejection_reason())

    def test_strong_industries_use_fund_flow_and_limit_concentration(self):
        strong = strong_industries_from_data(
            industry_flow=[{"行业": "电力"}, {"行业": "贵金属"}],
            limit_up_rows=[
                {"hybk": "通信设备"},
                {"hybk": "通信设备"},
                {"hybk": "半导体"},
            ],
        )

        self.assertIn("电力", strong)
        self.assertIn("贵金属", strong)
        self.assertIn("通信设备", strong)
        self.assertNotIn("半导体", strong)

    def test_candidate_from_strong_limit_row_can_be_high_certainty(self):
        candidate = candidate_from_limit_row(
            {
                "c": "601991",
                "n": "大唐发电",
                "hybk": "电力",
                "p": 6950,
                "zdp": 9.97,
                "amount": 1_200_000_000,
                "hs": 6.2,
                "lbc": 1,
                "zbc": 0,
            },
            strong_industries={"电力"},
            sector_limit_count=4,
            trade_date="20260722",
        )

        self.assertEqual(candidate.code, "601991.SH")
        self.assertEqual(candidate.price, 6.95)
        self.assertEqual(candidate.status, "high_certainty_candidate")
        self.assertGreaterEqual(candidate.score.total, 85)
        self.assertEqual(candidate.risks, [])

    def test_high_board_candidate_is_watch_due_chasing_risk(self):
        candidate = candidate_from_limit_row(
            {
                "c": "001258",
                "n": "立新能源",
                "hybk": "电力",
                "p": 11010,
                "zdp": 10.0,
                "amount": 663_000_000,
                "hs": 8.5,
                "lbc": 5,
                "zbc": 0,
            },
            strong_industries={"电力"},
            sector_limit_count=4,
            trade_date="20260722",
        )

        self.assertEqual(candidate.status, "watch_candidate")
        self.assertTrue(any("追高" in risk for risk in candidate.risks))

    def test_daily_momentum_candidates_expand_full_market_without_duplication(self):
        candidates = daily_momentum_candidates(
            daily_rows=[
                {
                    "ts_code": "000001.SZ",
                    "close": 10.5,
                    "pct_chg": 4.2,
                    "amount": 450_000,
                },
                {
                    "ts_code": "600000.SH",
                    "close": 8.2,
                    "pct_chg": 8.1,
                    "amount": 900_000,
                },
                {
                    "ts_code": "601991.SH",
                    "close": 6.95,
                    "pct_chg": 9.97,
                    "amount": 1_000_000,
                },
            ],
            existing_codes={"601991.SH"},
            stock_basic_map={
                "000001.SZ": {"name": "平安银行", "industry": "银行"},
                "600000.SH": {"name": "浦发银行", "industry": "银行"},
            },
            trade_date="20260722",
            max_candidates=10,
        )

        self.assertEqual([item.code for item in candidates], ["600000.SH", "000001.SZ"])
        self.assertEqual(candidates[0].name, "浦发银行")
        self.assertEqual(candidates[0].sector, "银行")
        self.assertEqual(candidates[0].status, "watch_candidate")
        self.assertEqual(candidates[0].source, "Tushare daily full-market momentum scan")
        self.assertIn("行业：银行", candidates[0].reasons)
        self.assertTrue(any("追高" in risk for risk in candidates[0].risks))
        self.assertNotIn("601991.SH", [item.code for item in candidates])


if __name__ == "__main__":
    unittest.main()
