import unittest

from scripts.kd_20k_trade_ticket import build_trade_tickets, render_markdown


class Kd20kTradeTicketTest(unittest.TestCase):
    def test_build_trade_tickets_keeps_price_first_execution_fields(self):
        payload = build_trade_tickets(_cards())

        self.assertEqual(payload["summary"], {"direct_buy": 1, "wait_buy": 1, "reject": 0})
        buy = payload["tickets"][0]
        self.assertEqual(buy["decision"], "买")
        self.assertEqual(buy["buy_low"], 6.5)
        self.assertEqual(buy["buy_high"], 6.67)
        self.assertEqual(buy["stop"], 6.27)
        self.assertEqual(buy["target_2r"], 7.26)
        self.assertEqual(buy["shares"], 300)
        self.assertEqual(buy["potential_profit_1r"], 78.0)
        self.assertEqual(buy["potential_profit_2r"], 177.0)
        self.assertEqual(payload["weekly_target_check"]["ticket_counted_2r_profit"], 318.0)
        self.assertEqual(payload["weekly_target_check"]["remaining_after_all_tickets_2r"], 1682.0)
        self.assertEqual(payload["weekly_bridge_plan"]["best_ticket_2r_profit"], 177.0)
        self.assertEqual(payload["weekly_bridge_plan"]["remaining_gap_after_listed_tickets"], 1682.0)
        self.assertEqual(payload["weekly_bridge_plan"]["extra_trades_needed_at_best_2r"], 10)
        self.assertTrue(payload["weekly_bridge_plan"]["risk_gate_allows_pressing"])
        self.assertEqual(payload["weekly_bridge_plan"]["action"], "寻找新主攻票")

    def test_render_markdown_is_clear_for_execution(self):
        text = render_markdown(build_trade_tickets(_cards()))

        self.assertIn("# KD 2万账户交易票", text)
        self.assertIn("买入价：6.5-6.67", text)
        self.assertIn("止损：6.27", text)
        self.assertIn("目标：1R 6.93；2R 7.26", text)
        self.assertIn("票面全部到2R可贡献318.00", text)
        self.assertIn("还需同级别机会10笔", text)
        self.assertIn("周目标贡献：到1R约78.00元；到2R约177.00元", text)
        self.assertIn("不追超过买入区间上沿", text)

    def test_bridge_plan_blocks_pressing_in_retreat_market(self):
        cards = _cards()
        cards["market_gate"]["market_regime"] = "retreat"
        cards["market_gate"]["failed_board_rate"] = 43.37

        payload = build_trade_tickets(cards)

        self.assertFalse(payload["weekly_bridge_plan"]["risk_gate_allows_pressing"])
        self.assertEqual(
            payload["weekly_bridge_plan"]["action"],
            "不放大风险，等待市场修复后再找主攻票",
        )


def _cards():
    return {
        "trade_date": "20260722",
        "weekly_target": {"target_equity": 22000.0},
        "account_progress": {
            "current_equity": 20000.0,
            "remaining_profit_to_target": 2000.0,
        },
        "market_gate": {
            "market_regime": "strong",
            "limit_up_count": 88,
            "limit_down_count": 2,
            "failed_board_rate": 18.5,
        },
        "cards": [
            _card(status="可以买入", reason="硬条件通过"),
            _card(
                code="000566.SZ",
                name="海南海药",
                status="条件买入",
                reason="等待情绪修复",
                buy_zone=[5.13, 5.26],
                stop=4.95,
                target_1r=5.47,
                target_2r=5.73,
                shares=300,
                position_value=1563.0,
                risk=78.0,
            ),
            _card(code="603893.SH", name="瑞芯微", status="不能买", reason="一手风险过大"),
        ],
    }


def _card(
    *,
    code="601991.SH",
    name="大唐发电",
    status,
    reason,
    buy_zone=None,
    stop=6.27,
    target_1r=6.93,
    target_2r=7.26,
    shares=300,
    position_value=1980.0,
    risk=99.0,
):
    return {
        "code": code,
        "name": name,
        "status": status,
        "status_reason": reason,
        "buy_zone": buy_zone or [6.5, 6.67],
        "trigger": "回踩买入区间不破，重新放量站回分时均价线",
        "stop_price": stop,
        "target_1r": target_1r,
        "target_2r": target_2r,
        "shares": shares,
        "position_value": position_value,
        "planned_risk": risk,
        "reject_if": ["跌破止损", "直线拉升不追"],
    }


if __name__ == "__main__":
    unittest.main()
