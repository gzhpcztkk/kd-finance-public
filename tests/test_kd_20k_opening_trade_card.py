import unittest

from scripts.kd_20k_opening_trade_card import build_opening_trade_cards


class Kd20kOpeningTradeCardTest(unittest.TestCase):
    def test_weak_market_outputs_conditional_cards_not_direct_buy(self):
        payload = build_opening_trade_cards(
            _playbook(
                market={"data_health": "ok", "market_regime": "weak", "limit_up_count": 47, "limit_down_count": 8, "failed_board_rate": 43.37},
                rows=[_row()],
            )
        )

        self.assertEqual(payload["summary"]["can_buy_count"], 0)
        self.assertEqual(payload["summary"]["conditional_count"], 1)
        card = payload["cards"][0]
        self.assertEqual(card["status"], "条件买入")
        self.assertEqual(card["buy_zone"], [6.5, 6.67])
        self.assertEqual(card["stop_price"], 6.27)
        self.assertEqual(card["target_2r"], 7.26)
        self.assertEqual(card["shares"], 300)

    def test_strong_market_outputs_direct_buy_card_with_2r_target(self):
        payload = build_opening_trade_cards(
            _playbook(
                market={"data_health": "ok", "market_regime": "strong", "limit_up_count": 88, "limit_down_count": 2, "failed_board_rate": 18.5},
                rows=[_row()],
            )
        )

        card = payload["cards"][0]
        self.assertEqual(card["status"], "可以买入")
        self.assertEqual(card["status_reason"], "市场和个股硬条件通过，等待触发价")
        self.assertEqual(card["shares"], 300)
        self.assertAlmostEqual(card["planned_risk"], 99.0)
        self.assertEqual(card["target_1r"], 6.93)
        self.assertEqual(card["target_2r"], 7.26)

    def test_high_price_one_lot_risk_rejects_even_in_strong_market(self):
        payload = build_opening_trade_cards(
            _playbook(
                market={"data_health": "ok", "market_regime": "strong", "limit_up_count": 88, "limit_down_count": 2, "failed_board_rate": 18.5},
                rows=[_row(code="300502.SZ", name="新易盛", entry=508.8, score=92)],
            )
        )

        card = payload["cards"][0]
        self.assertEqual(card["status"], "不能买")
        self.assertIn("一手潜在亏损超过账户1%", card["status_reason"])
        self.assertEqual(card["shares"], 0)

    def test_card_selection_prefers_affordable_rows_for_20k_account(self):
        payload = build_opening_trade_cards(
            _playbook(
                market={"data_health": "ok", "market_regime": "weak", "limit_up_count": 47, "limit_down_count": 8, "failed_board_rate": 43.37},
                rows=[
                    _row(code="300502.SZ", name="高价票", entry=508.8, score=99),
                    _row(code="601991.SH", name="低价票", entry=6.6, score=92),
                ],
            ),
            max_cards=1,
        )

        self.assertEqual(payload["cards"][0]["name"], "低价票")
        self.assertGreater(payload["cards"][0]["shares"], 0)


def _playbook(*, market, rows):
    return {
        "trade_date": "20260722",
        "weekly_progress": {
            "weekly_goal": {"target_equity": 22000.0},
            "progress": {"current_equity": 20000.0},
            "risk_budget": {
                "next_trade": {
                    "planned_loss_budget": 100.0,
                    "max_position_value": 2000.0,
                }
            },
        },
        "market_plan": {
            "market_context": market,
            "main_attack": rows,
            "backup": [],
            "observe_only": [],
            "reject": [],
        },
    }


def _row(*, code="601991.SH", name="大唐发电", entry=6.6, score=92):
    return {
        "code": code,
        "name": name,
        "sector": "电力",
        "score": score,
        "entry_price": entry,
        "reasons": ["成交量放大超过 200%", "电力板块前三确认"],
        "risks": [],
    }


if __name__ == "__main__":
    unittest.main()
