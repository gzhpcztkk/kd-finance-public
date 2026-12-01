import csv
import importlib.util
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / ".agents/skills/kd-trading-assistant/scripts/scorecard.py"
spec = importlib.util.spec_from_file_location("kd_assistant_scorecard", SCRIPT)
scorecard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scorecard)


class ForwardScorecardTest(unittest.TestCase):
    now = datetime(2026, 12, 2, 15, 30)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for name in ("plan", "result"):
            (self.base / name).write_text(name)
        root = patch.object(scorecard, "ROOT", self.base)
        root.start()
        self.addCleanup(root.stop)
        self.closed = dict(
            version="v1", trade_date="2026-11-30", code="600001.SH", mode="回踩",
            plan_at="2026-11-28 10:00", plan_ref="plan", status="closed",
            fill_at="2026-11-30 10:15", exit_at="2026-12-01 10:04",
            initial_risk="100", net_pnl="200", result_ref="result",
        )

    def read(self, rows):
        path = self.base / "ledger.csv"
        with path.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, scorecard.FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        return scorecard.read_groups(path, self.now)

    def test_win_loss_flat_and_unresolved_have_different_denominators(self):
        pending = dict(self.closed, status="unknown", exit_at="", net_pnl="")
        rows = [
            self.closed, dict(self.closed, code="600002.SH", net_pnl="-50"),
            dict(self.closed, code="600003.SH", net_pnl="0"),
            dict(pending, code="600004.SH"),
            dict(pending, code="600005.SH", fill_at="", initial_risk=""),
            dict(self.closed, version="shadow", net_pnl="-100"),
        ]
        groups = self.read(rows)
        summary = scorecard.describe(groups["v1"])
        for expected in ("已成交中未结 1/4", "净胜率 1/3", "持平 1", "平均净R +0.500"):
            self.assertIn(expected, summary)
        self.assertIn("净胜率 0/1", scorecard.describe(groups["shadow"]))

    def test_does_not_pool_duplicate_opportunities(self):
        for change, message in (({}, "机会重复"), ({"trade_date": "20261130"}, "YYYY-MM-DD"),
                                ({"version": "v1 "}, "版本"), ({"mode": "另一个模式"}, "机会重复")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                self.read([self.closed, dict(self.closed, **change)])

    def test_rejects_unusable_settlements(self):
        for change in (
            {"plan_at": "2026-11-23 14:36"}, {"plan_at": self.closed["fill_at"]},
            {"exit_at": "2026-11-30 14:00"}, {"exit_at": "2026-12-03 10:00"},
            {"exit_at": "2026-12-02 15:31"}, {"net_pnl": "NaN"},
            {"initial_risk": "0"}, {"result_ref": "missing"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.read([dict(self.closed, **change)])

    def test_future_plan_has_no_win_rate_or_fill(self):
        planned = dict(self.closed, trade_date="2026-12-03", status="planned",
                       fill_at="", initial_risk="", exit_at="", net_pnl="", result_ref="")
        summary = scorecard.describe(self.read([planned])["v1"])
        self.assertIn("已结算 0", summary)
        self.assertIn("不可估计", summary)
        with self.assertRaises(ValueError):
            self.read([dict(planned, status="open", fill_at="2026-12-03 10:00",
                            initial_risk="100", result_ref="result")])


if __name__ == "__main__":
    unittest.main()
