import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
SCRIPT = ROOT_DIR / "scripts" / "kd_20k_execution_plan.py"
RULES = ROOT_DIR / "config" / "trading_rules.json"


class Kd20kExecutionPlanTest(unittest.TestCase):
    def test_places_buyable_candidate_in_main_attack(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidate_path = _write_candidates(tempdir, [_candidate()])
            result = _run_plan(tempdir, candidate_path)
            payload = json.loads(result.stdout)

            self.assertEqual(payload["account_progress"]["remaining_profit_to_target"], 2000)
            self.assertEqual(len(payload["main_attack"]), 1)
            row = payload["main_attack"][0]
            self.assertEqual(row["code"], "002132.SZ")
            self.assertEqual(row["shares"], 400)
            self.assertEqual(row["stop_price"], 4.08)
            self.assertEqual(row["target_price"], 4.74)
            self.assertEqual(payload["backup"], [])

    def test_caps_main_attack_by_daily_new_position_limit(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidate_path = _write_candidates(
                tempdir,
                [
                    _candidate(code="002132.SZ", name="恒星科技", score=90),
                    _candidate(code="002575.SZ", name="群兴玩具", score=89),
                    _candidate(code="000506.SZ", name="招金黄金", score=88),
                ],
            )
            result = _run_plan(tempdir, candidate_path)
            payload = json.loads(result.stdout)

            self.assertEqual(len(payload["main_attack"]), 2)
            self.assertEqual(len(payload["backup"]), 1)
            self.assertIn("超过每日新开仓上限", payload["backup"][0]["category_reason"])

    def test_rejects_high_price_candidate_by_20k_one_lot_risk(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidate_path = _write_candidates(
                tempdir,
                [_candidate(code="000021.SZ", name="深科技", price=40.0, score=90)],
            )
            result = _run_plan(tempdir, candidate_path)
            payload = json.loads(result.stdout)

            self.assertEqual(payload["main_attack"], [])
            self.assertEqual(payload["backup"], [])
            self.assertEqual(len(payload["reject"]), 1)
            self.assertIn("风险和一手限制", payload["reject"][0]["reason"])

    def test_weak_market_blocks_buying_even_for_high_score_candidate(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidate_path = _write_candidates(tempdir, [_candidate(score=92)])
            result = _run_plan(
                tempdir,
                candidate_path,
                "--market-regime",
                "weak",
            )
            payload = json.loads(result.stdout)

            self.assertEqual(payload["main_attack"], [])
            self.assertEqual(payload["observe_only"], [])
            self.assertEqual(len(payload["reject"]), 1)
            self.assertIn("弱势", payload["reject"][0]["reason"])

    def test_keeps_full_market_momentum_as_secondary_setup(self):
        with tempfile.TemporaryDirectory() as tempdir:
            candidate_path = _write_candidates(
                tempdir,
                [
                    _candidate(
                        code="000938.SZ",
                        name="紫光股份",
                        price=44.9,
                        score=70,
                        source="Tushare daily full-market momentum scan",
                        status="watch_candidate",
                    )
                ],
            )
            result = _run_plan(
                tempdir,
                candidate_path,
                "--market-regime",
                "retreat",
                "--failed-board-rate",
                "43",
            )
            payload = json.loads(result.stdout)

            self.assertEqual(payload["main_attack"], [])
            self.assertEqual(payload["backup"], [])
            self.assertEqual(payload["reject"], [])
            self.assertEqual(len(payload["observe_only"]), 1)
            row = payload["observe_only"][0]
            self.assertEqual(row["market_status"], "observe")
            self.assertIn("全A动量二级候选", row["category_reason"])


def _run_plan(tempdir, candidate_path, *extra_args):
    root = Path(tempdir) / "sim"
    root.mkdir(exist_ok=True)
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--candidates",
            str(candidate_path),
            "--root",
            str(root),
            "--rules",
            str(RULES),
            "--strategy-validated",
            "--market-regime",
            "strong",
            "--limit-up-count",
            "80",
            "--limit-down-count",
            "5",
            "--failed-board-rate",
            "20",
            *extra_args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def _write_candidates(tempdir, candidates):
    candidate_path = Path(tempdir) / "candidates.json"
    candidate_path.write_text(json.dumps(candidates, ensure_ascii=False), encoding="utf-8")
    return candidate_path


def _candidate(
    *,
    code="002132.SZ",
    name="恒星科技",
    price=4.3,
    score=88,
    source="test",
    status="high_certainty_candidate",
):
    return {
        "code": code,
        "name": name,
        "sector": "强势板块",
        "price": price,
        "pct_change": 4.1,
        "volume_ratio": 3.2,
        "turnover_rate": 4.1,
        "amount": 602612800,
        "status": status,
        "score": {"technical": 30, "funds": 30, "sentiment": 20, "news": score - 80, "total": score},
        "reasons": ["成交量放大超过 200%", "板块排名第一，符合龙头优先"],
        "risks": [],
        "next_validation": "回踩分时均线不破。",
        "data_mode": "live",
        "source": source,
    }


if __name__ == "__main__":
    unittest.main()
