import unittest

from stock_selector.backtest import DailyBar, backtest_n_wave, is_n_wave_pullback_signal, summarize_backtest, walk_forward_validation


def bar(day, close, pct, *, open_=None, high=None, low=None):
    return DailyBar(day, open_ if open_ is not None else close, high if high is not None else close, low if low is not None else close, close, pct, 1_000_000)


class NWaveBacktestTest(unittest.TestCase):
    def test_detects_defined_n_wave_pullback(self):
        bars = [
            bar("20260101", 10, 0), bar("20260102", 10.1, 1), bar("20260103", 10.2, 1),
            bar("20260104", 10.3, 1), bar("20260105", 10.4, 1), bar("20260106", 11.5, 10.6),
            bar("20260107", 11.4, -0.9), bar("20260108", 11.3, -0.9), bar("20260109", 11.1, -1.8),
            bar("20260110", 11.0, -0.9), bar("20260111", 11.1, 0.9),
        ]
        self.assertTrue(is_n_wave_pullback_signal(bars, 9))

    def test_t_plus_one_target_exit_uses_second_day_after_entry(self):
        bars = [
            bar("20260101", 10, 0), bar("20260102", 10.1, 1), bar("20260103", 10.2, 1),
            bar("20260104", 10.3, 1), bar("20260105", 10.4, 1), bar("20260106", 11.5, 10.6),
            bar("20260107", 11.4, -0.9), bar("20260108", 11.3, -0.9), bar("20260109", 11.1, -1.8),
            bar("20260110", 11.0, -0.9), bar("20260111", 11.1, 0.9),
            bar("20260112", 11.2, 0.9, open_=11.2, high=12.8, low=11.0),
            bar("20260113", 12.7, 11.4, open_=11.3, high=12.9, low=11.2),
        ]
        trades = backtest_n_wave("000001.SZ", bars)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0].entry_date, "20260111")
        self.assertEqual(trades[0].exit_date, "20260112")
        self.assertEqual(trades[0].exit_reason, "target")

    def test_small_sample_cannot_qualify(self):
        summary = summarize_backtest([])
        self.assertFalse(summary["qualified_for_simulation"])
        self.assertIn("样本", summary["qualification_reason"])

    def test_walk_forward_rejects_insufficient_samples(self):
        validation = walk_forward_validation([])
        self.assertFalse(validation["qualified_for_simulation"])
        self.assertIn("样本", validation["qualification_reason"])


if __name__ == "__main__":
    unittest.main()
