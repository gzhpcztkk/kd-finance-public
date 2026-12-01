"""Execution boundary checks for the isolated course research script."""
import unittest

from scripts.research_n_course_validation import rounded_limit, simulate


def bar(day, o=100, h=102, l=99, c=100):
    return dict(date=str(day), open=o, high=h, low=l, close=c, volume=1)


class CourseExecutionTests(unittest.TestCase):
    def test_limit_price_decimal_rounding(self):
        self.assertEqual(rounded_limit(9.07, 0.1), 9.98)

    def test_entry_day_stop_deferred_to_next_open(self):
        bars = [bar(i) for i in range(7)]
        bars[0] = bar(0, h=106, l=94)
        bars[1] = bar(1, o=93, h=106, l=92)
        t = simulate(bars, 0, 95, .1)
        self.assertEqual(t['exit_date'], '1')
        self.assertLess(t['exit'], 93)

    def test_dual_touch_conservatively_stops_first(self):
        bars = [bar(i) for i in range(7)]
        bars[1] = bar(1, h=107, l=94)
        self.assertEqual(simulate(bars, 0, 95, .1)['reason'], 'stop_first_if_dual_touch')

    def test_cannot_sell_entry_day_target(self):
        bars = [bar(i) for i in range(7)]
        bars[0] = bar(0, h=110)
        t = simulate(bars, 0, 95, .1)
        self.assertEqual(t['exit_date'], '5')
        self.assertEqual(t['reason'], 'time_exit')

    def test_locked_down_limit_defers_exit(self):
        bars = [bar(i) for i in range(7)]
        bars[1] = bar(1, o=90, h=90, l=90, c=90)
        bars[2] = bar(2, o=88, h=92, l=86, c=90)
        t = simulate(bars, 0, 95, .1)
        self.assertEqual(t['exit_date'], '2')
        self.assertLess(t['exit'], 88)

    def test_incomplete_window_can_have_completed_trade(self):
        bars = [bar(0), bar(1, h=107)]
        t = simulate(bars, 0, 95, .1)
        self.assertEqual(t['status'], 'closed')
        self.assertFalse(t['touch_window_complete'])
        self.assertTrue(t['touches']['0.05'])
        self.assertIsNone(t['touches']['0.1'])

    def test_unresolved_short_window_is_censored(self):
        self.assertEqual(simulate([bar(0),bar(1)], 0,95,.1)['status'], 'censored')


if __name__ == '__main__':
    unittest.main()
