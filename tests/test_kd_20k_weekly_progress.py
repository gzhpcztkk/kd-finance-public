import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT = ROOT_DIR / "scripts" / "kd_20k_weekly_progress.py"
RULES = ROOT_DIR / "config" / "trading_rules.json"


class Kd20kWeeklyProgressTest(unittest.TestCase):
    def test_reports_empty_account_distance_to_weekly_target(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir) / "sim"
            root.mkdir()
            (root / "account.json").write_text(
                json.dumps(
                    {
                        "cash": 20000,
                        "positions": [],
                        "last_mark_time": None,
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--root",
                    str(root),
                    "--rules",
                    str(RULES),
                    "--as-of",
                    "2026-07-22T15:00:00",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            payload = json.loads(result.stdout)
            self.assertEqual(payload["progress"]["current_equity"], 20000)
            self.assertEqual(payload["progress"]["remaining_profit_to_target"], 2000)
            self.assertEqual(payload["progress"]["remaining_percent_of_current_equity"], 10)
            self.assertEqual(payload["risk_budget"]["next_trade"]["planned_loss_budget"], 100)
            self.assertEqual(payload["risk_budget"]["next_trade"]["max_position_value"], 2000)

    def test_calculates_next_trade_shares_and_2r_target(self):
        with tempfile.TemporaryDirectory() as tempdir:
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--root",
                    str(Path(tempdir) / "sim"),
                    "--rules",
                    str(RULES),
                    "--entry-price",
                    "4.30",
                    "--stop-price",
                    "4.08",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            next_trade = json.loads(result.stdout)["risk_budget"]["next_trade"]
            self.assertEqual(next_trade["risk_per_share"], 0.22)
            self.assertEqual(next_trade["max_shares"], 400)
            self.assertEqual(next_trade["position_value"], 1720)
            self.assertEqual(next_trade["two_r_target_price"], 4.74)


if __name__ == "__main__":
    unittest.main()
