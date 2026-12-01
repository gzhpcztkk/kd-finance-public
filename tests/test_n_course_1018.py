"""Consequential accounting and event-isolation tests for the course comparison."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import research_n_course_1018 as m


def result(identity, net=None, code="X.SZ", entry="20260702", exit_day="20260703"):
    trade = (
        dict(status="closed", net_return=net,
             legs=[dict(reason="time_exit", time=exit_day[:4] + "-" + exit_day[4:6] + "-" + exit_day[6:] + " 15:00:00")])
        if net is not None else dict(status="censored", cutoff_status="open_at_asof")
    )
    return dict(id=identity, code=code, date="20260701", entry_date=entry, trade=trade,
                touch=dict(status="unknown"), net_rr_before_entry=1.89)


class CourseTests(unittest.TestCase):
    def test_planned_rr_is_not_realized_payoff(self):
        s = m.metrics([result("a", .05), result("b", -.10)])
        self.assertEqual(s["median_planned_rr"], 1.89)
        self.assertAlmostEqual(s["realized_payoff"], .5)
        self.assertAlmostEqual(s["profit_factor"], .5)
        self.assertAlmostEqual(s["mean_net"], -.025)
        self.assertAlmostEqual(s["break_even_win_rate"], 2 / 3)

    def test_unsettled_not_counted_as_loss_or_zero_return(self):
        s = m.metrics([result("a", .05), result("b")])
        self.assertEqual(s["candidates"], 2)
        self.assertEqual(s["closed"], 1)
        self.assertEqual(s["open_at_asof"], 1)
        self.assertEqual(s["win_rate"], 1)
        self.assertIsNone(s["mean_per_candidate"])
        self.assertIsNone(s["realized_payoff"])

    def test_empty_group_not_zero_win_rate(self):
        s = m.metrics([])
        self.assertIsNone(s["win_rate"])
        self.assertIsNone(s["win_rate_wilson95"])
        self.assertIsNone(s["realized_payoff"])

    def test_same_day_reentry_is_excluded_only_in_overlap_diagnostic(self):
        rows = [result("a", .01), result("b", .02, entry="20260703"),
                result("c", -.01, entry="20260706", exit_day="20260707")]
        kept, rejected = m.no_overlap(rows)
        self.assertEqual([r["id"] for r in kept], ["a", "c"])
        self.assertEqual(rejected, ["b"])
        self.assertEqual(len(rows), 3)

    def test_unknown_path_reserves_stock_until_cutoff(self):
        kept, rejected = m.no_overlap([
            result("a"), result("b", .02, entry="20260706", exit_day="20260707"),
            result("c", .02, code="Y.SZ", entry="20260706", exit_day="20260707")])
        self.assertEqual([r["id"] for r in kept], ["a", "c"])
        self.assertEqual(rejected, ["b"])

    def test_unknown_branch_fails_before_io(self):
        with self.assertRaises(ValueError):
            m.select_branch("BEST")


if __name__ == "__main__":
    unittest.main()
