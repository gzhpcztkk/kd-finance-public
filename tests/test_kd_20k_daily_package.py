import json
import tempfile
import unittest
from pathlib import Path

from scripts.kd_20k_daily_package import (
    render_package_pretty,
    write_daily_package,
)
from scripts.kd_20k_opening_trade_card import build_opening_trade_cards
from scripts.kd_20k_trade_ticket import build_trade_tickets


class Kd20kDailyPackageTest(unittest.TestCase):
    def test_write_daily_package_creates_playbook_cards_and_index(self):
        payload = _package()
        with tempfile.TemporaryDirectory() as tmp:
            written = write_daily_package(payload, Path(tmp))

            for path in written.values():
                self.assertTrue(path.exists(), path)

            card_md = written["opening_card_markdown"].read_text(encoding="utf-8")
            self.assertIn("KD 2万账户开盘执行卡", card_md)
            self.assertIn("大唐发电", card_md)
            self.assertIn("买入区间", card_md)

            package = json.loads(written["daily_package_json"].read_text(encoding="utf-8"))
            self.assertIn("intraday_recheck", package["next_commands"])
            self.assertIn("trade_tickets", package["next_commands"])
            self.assertEqual(package["opening_trade_cards"]["summary"]["can_buy_count"], 1)
            ticket_md = written["trade_ticket_markdown"].read_text(encoding="utf-8")
            self.assertIn("KD 2万账户交易票", ticket_md)
            self.assertIn("买入价", ticket_md)

    def test_render_package_pretty_includes_market_and_next_commands(self):
        text = render_package_pretty(_package())

        self.assertIn("距离周目标", text)
        self.assertIn("全市场：上涨", text)
        self.assertIn("开盘执行卡", text)
        self.assertIn("交易票", text)
        self.assertIn("盘中复查", text)


def _package():
    playbook = _playbook()
    opening_cards = build_opening_trade_cards(playbook)
    return {
        "mode": "simulation_planning_only",
        "trade_date": "20260722",
        "playbook": playbook,
        "opening_trade_cards": opening_cards,
        "trade_tickets": build_trade_tickets(opening_cards),
        "next_commands": {
            "daily_playbook": "python3 scripts/kd_20k_daily_playbook.py --trade-date 20260722 --strategy-validated --write --pretty",
            "opening_cards": "python3 scripts/kd_20k_opening_trade_card.py --playbook outputs/kd-20k/20260722-playbook.json --pretty",
            "trade_tickets": "python3 scripts/kd_20k_trade_ticket.py --cards outputs/kd-20k/20260722-opening-card.json --pretty",
            "intraday_recheck": "python3 scripts/kd_20k_intraday_recheck.py --playbook outputs/kd-20k/20260722-playbook.json --trade-date 20260722 --strategy-validated --pretty",
        },
        "discipline": ["为周10%目标服务，但不为目标硬买。"],
    }


def _playbook():
    return {
        "trade_date": "20260722",
        "weekly_progress": {
            "weekly_goal": {"target_equity": 22000.0},
            "progress": {
                "current_equity": 20000.0,
                "return_percent": 0.0,
                "remaining_profit_to_target": 2000.0,
            },
            "risk_budget": {
                "next_trade": {
                    "planned_loss_budget": 100.0,
                    "max_position_value": 2000.0,
                }
            },
            "current_account": {"cash": 20000.0, "exposure_percent": 0.0},
        },
        "market_plan": {
            "market_context": {
                "data_health": "ok",
                "market_regime": "strong",
                "limit_up_count": 88,
                "limit_down_count": 2,
                "failed_board_rate": 18.5,
            },
            "full_market": {
                "daily_summary": {
                    "up": 3600,
                    "down": 1200,
                    "flat": 90,
                    "up_5pct_or_more": 330,
                    "down_5pct_or_more": 40,
                },
                "strong_industries": ["电力"],
            },
            "main_attack": [_row()],
            "backup": [],
            "observe_only": [],
            "reject": [],
        },
        "tomorrow_script": {
            "stance": "可进攻，但只做主攻池触发",
            "stronger_than_strong": [],
            "divergence_to_consensus": [],
            "direct_weakness": [],
        },
        "post_review_checklist": [],
    }


def _row():
    return {
        "code": "601991.SH",
        "name": "大唐发电",
        "sector": "电力",
        "score": 92,
        "category_reason": "主线前排且量价确认",
        "actionable": True,
        "entry_price": 6.6,
        "stop_price": 6.27,
        "target_price": 7.26,
        "shares": 300,
        "reasons": ["成交量放大超过 200%", "电力板块前三确认"],
        "risks": [],
    }


if __name__ == "__main__":
    unittest.main()
