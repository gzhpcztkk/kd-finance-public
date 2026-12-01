import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT = ROOT_DIR / "scripts" / "kd_20k_daily_check.py"


class Kd20kDailyCheckTest(unittest.TestCase):
    def test_reports_buy_with_stop_and_2r_target(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidates_path = Path(tempdir) / "candidates.json"
            candidates_path.write_text(
                json.dumps([_candidate()], ensure_ascii=False),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--candidates",
                    str(candidates_path),
                    "--root",
                    str(Path(tempdir) / "sim"),
                    "--strategy-validated",
                    "--market-regime",
                    "strong",
                    "--limit-up-count",
                    "47",
                    "--limit-down-count",
                    "8",
                    "--failed-board-rate",
                    "20",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            payload = json.loads(result.stdout)
            decision = payload["decisions"][0]
            self.assertEqual(decision["status"], "BUY")
            self.assertEqual(decision["shares"], 400)
            self.assertEqual(decision["stop_price"], 4.08)
            self.assertEqual(decision["target_price"], 4.74)
            self.assertFalse(payload["executed"])

    def test_rejects_weak_market(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidates_path = Path(tempdir) / "candidates.json"
            candidates_path.write_text(
                json.dumps([_candidate()], ensure_ascii=False),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--candidates",
                    str(candidates_path),
                    "--root",
                    str(Path(tempdir) / "sim"),
                    "--strategy-validated",
                    "--market-regime",
                    "weak",
                    "--limit-up-count",
                    "47",
                    "--limit-down-count",
                    "8",
                    "--failed-board-rate",
                    "20",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            decision = json.loads(result.stdout)["decisions"][0]
            self.assertEqual(decision["status"], "REJECT")
            self.assertIn("弱势", decision["reason"])


def _candidate():
    return {
        "code": "002132.SZ",
        "name": "恒星科技",
        "sector": "钢加工",
        "price": 4.3,
        "pct_change": 4.1162,
        "volume_ratio": 3.2,
        "turnover_rate": 4.1,
        "amount": 602612800,
        "status": "high_certainty_candidate",
        "score": {"technical": 30, "funds": 30, "sentiment": 20, "news": 8, "total": 88},
        "reasons": ["成交量放大超过 200%", "板块排名第一，符合龙头优先"],
        "risks": [],
        "data_mode": "live",
        "source": "test",
    }


if __name__ == "__main__":
    unittest.main()
