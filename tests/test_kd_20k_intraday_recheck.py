import tempfile
import unittest

from scripts.kd_20k_intraday_recheck import (
    build_intraday_recheck,
    derive_intraday_market_context,
    extract_recheck_rows,
)


class Kd20kIntradayRecheckTest(unittest.TestCase):
    def test_intraday_context_blocks_high_failed_board_rate(self):
        context = derive_intraday_market_context(
            {"limit_up_count": 47, "limit_down_count": 8, "failed_board_rate": 43.37}
        )

        self.assertEqual(context.market_regime, "weak")
        self.assertEqual(context.rejection_reason(), "市场处于退潮/弱势，按纪律不新开仓")

    def test_extract_recheck_rows_falls_back_to_reject_bucket(self):
        rows = extract_recheck_rows(
            {
                "market_plan": {
                    "main_attack": [],
                    "backup": [],
                    "observe_only": [],
                    "reject": [
                        {"code": "601991.SH", "name": "大唐发电"},
                        {"code": "601991.SH", "name": "大唐发电"},
                        {"code": "603005.SH", "name": "晶方科技"},
                    ],
                }
            },
            max_rows=5,
        )

        self.assertEqual([row["code"] for row in rows], ["601991.SH", "603005.SH"])

    def test_repaired_market_can_promote_high_score_candidate_to_actionable(self):
        with tempfile.TemporaryDirectory() as tempdir:
            payload = build_intraday_recheck(
                playbook=_playbook([_row()]),
                trade_date="20260723",
                root=tempdir,
                strategy_validated=True,
                pool_summary={"limit_up_count": 80, "limit_down_count": 3, "failed_board_rate": 20},
                quotes={
                    "601991.SH": {
                        "ts_code": "601991.SH",
                        "name": "大唐发电",
                        "close": 6.6,
                        "pre_close": 6.0,
                        "amount": 900_000_000,
                        "source": "test realtime",
                        "fetched_at": "2026-07-23 10:00:00",
                    }
                },
            )

        self.assertEqual(payload["market_context"]["market_regime"], "strong")
        self.assertEqual(len(payload["actionable"]), 1)
        row = payload["actionable"][0]
        self.assertEqual(row["code"], "601991.SH")
        self.assertEqual(row["shares"], 300)
        self.assertEqual(row["stop_price"], 6.27)
        self.assertEqual(row["target_price"], 7.26)

    def test_realtime_price_far_above_plan_is_blocked_as_chasing(self):
        with tempfile.TemporaryDirectory() as tempdir:
            payload = build_intraday_recheck(
                playbook=_playbook([_row()]),
                trade_date="20260723",
                root=tempdir,
                strategy_validated=True,
                pool_summary={"limit_up_count": 80, "limit_down_count": 3, "failed_board_rate": 20},
                quotes={
                    "601991.SH": {
                        "ts_code": "601991.SH",
                        "name": "大唐发电",
                        "close": 7.0,
                        "pre_close": 6.0,
                        "amount": 900_000_000,
                        "source": "test realtime",
                        "fetched_at": "2026-07-23 10:00:00",
                    }
                },
            )

        self.assertEqual(payload["actionable"], [])
        self.assertEqual(len(payload["blocked"]), 1)
        self.assertIn("追高", payload["blocked"][0]["decision"])


def _playbook(rows):
    return {
        "trade_date": "20260722",
        "market_plan": {
            "main_attack": [],
            "backup": [],
            "observe_only": rows,
            "reject": [],
        },
    }


def _row():
    return {
        "code": "601991.SH",
        "name": "大唐发电",
        "sector": "电力",
        "score": 92,
        "entry_price": 6.6,
        "pct_change": 4.8,
        "volume_ratio": 3.2,
        "turnover_rate": 6.1,
        "amount": 900_000_000,
        "reasons": ["成交量放大超过 200%", "电力板块前三确认"],
        "risks": [],
        "next_validation": "回踩分时均线不破。",
    }


if __name__ == "__main__":
    unittest.main()
