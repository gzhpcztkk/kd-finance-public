import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.kd_20k_daily_playbook import (
    build_daily_playbook,
    tomorrow_script,
    write_playbook,
)


class Kd20kDailyPlaybookTest(unittest.TestCase):
    def test_retreat_market_script_defaults_to_no_new_position(self):
        script = tomorrow_script(
            {
                "market_context": {
                    "market_regime": "retreat",
                    "data_health": "ok",
                    "limit_up_count": 47,
                    "limit_down_count": 8,
                    "failed_board_rate": 43.37,
                },
                "main_attack": [],
                "backup": [],
                "observe_only": [],
                "reject": [
                    {
                        "name": "华银电力",
                        "code": "600744.SH",
                        "reason": "市场处于退潮/弱势，按纪律不新开仓",
                    }
                ],
            }
        )

        self.assertEqual(script["stance"], "退潮/弱势，默认不新开仓")
        self.assertIn("禁止为周10%目标硬买", script["direct_weakness"][0])

    def test_write_playbook_outputs_json_and_markdown(self):
        payload = _payload()
        with tempfile.TemporaryDirectory() as tempdir:
            written = write_playbook(payload, Path(tempdir))

            self.assertTrue(written["json"].exists())
            self.assertTrue(written["markdown"].exists())
            self.assertEqual(json.loads(written["json"].read_text())["trade_date"], "20260722")
            markdown = written["markdown"].read_text(encoding="utf-8")
            self.assertIn("KD 2万账户每日作战看板", markdown)
            self.assertIn("退潮/弱势，默认不新开仓", markdown)

    @patch("scripts.kd_20k_daily_playbook.build_progress_report")
    @patch("scripts.kd_20k_daily_playbook.build_full_market_plan")
    def test_build_daily_playbook_combines_progress_and_plan(self, mock_plan, mock_progress):
        mock_progress.return_value = _payload()["weekly_progress"]
        mock_plan.return_value = _payload()["market_plan"]

        payload = build_daily_playbook(
            trade_date="20260722",
            root=Path("/tmp/sim"),
            rules_path=Path("/tmp/rules.json"),
            strategy_validated=True,
        )

        self.assertEqual(payload["trade_date"], "20260722")
        self.assertEqual(payload["tomorrow_script"]["stance"], "退潮/弱势，默认不新开仓")
        self.assertEqual(payload["weekly_progress"]["progress"]["current_equity"], 20000.0)


def _payload():
    return {
        "mode": "simulation_planning_only",
        "trade_date": "20260722",
        "weekly_progress": {
            "weekly_goal": {"target_equity": 22000.0},
            "current_account": {"cash": 20000.0, "exposure_percent": 0.0},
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
        },
        "market_plan": {
            "market_context": {
                "market_regime": "retreat",
                "data_health": "ok",
                "limit_up_count": 47,
                "limit_down_count": 8,
                "failed_board_rate": 43.37,
            },
            "full_market": {
                "daily_summary": {
                    "up": 1530,
                    "down": 3876,
                    "flat": 120,
                    "up_5pct_or_more": 224,
                    "down_5pct_or_more": 248,
                },
                "strong_industries": ["电力", "贵金属"],
            },
            "main_attack": [],
            "backup": [],
            "observe_only": [],
            "reject": [
                {
                    "name": "华银电力",
                    "code": "600744.SH",
                    "reason": "市场处于退潮/弱势，按纪律不新开仓",
                    "score": 86,
                }
            ],
        },
        "tomorrow_script": {
            "stance": "退潮/弱势，默认不新开仓",
            "stronger_than_strong": ["华银电力 600744.SH 只在板块修复时重新评估"],
            "divergence_to_consensus": ["炸板率下降到35%以下再重算"],
            "direct_weakness": ["继续空仓/轻仓，禁止为周10%目标硬买。"],
        },
        "post_review_checklist": ["是否按计划交易？"],
    }


if __name__ == "__main__":
    unittest.main()
