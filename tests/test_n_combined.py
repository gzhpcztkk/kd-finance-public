import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_combined as m

class CombinedTests(unittest.TestCase):
    def test_threshold_uses_raw_precision(self):
        self.assertEqual(m.decision(True,1.889999,True),'rr_rejected')
        self.assertEqual(m.decision(True,1.89,True),'accepted')
    def test_missing_context_never_passes(self):
        self.assertEqual(m.decision(None,3,True),'context_unknown')
    def test_rejected_context_blocks_even_high_rr(self):
        self.assertEqual(m.decision(False,3,True),'context_rejected')
    def test_no_confirmation_never_enters(self):
        self.assertEqual(m.decision(True,None,False),'no_h1_confirmation')
    def test_actual_open_changes_rr(self):
        self.assertLess(m.recent.planned_rr(10.2,10),m.recent.planned_rr(10.1,10))
    def test_wrong_entry_date_rejected(self):
        e=dict(id='a',entry_date='20260901')
        f=dict(id='a',entry_date='20260902')
        with self.assertRaises(ValueError):m.validate_feature(e,f)
    def test_same_day_context_rejected(self):
        e=dict(id='a',entry_date='20260901')
        f=dict(id='a',entry_date='20260901',context_dates=['20260828','20260831','20260901'])
        with self.assertRaises(ValueError):m.validate_feature(e,f)
    def test_zero_trades_not_zero_winrate(self):
        stats=m.summarize([dict(B=dict(status='no_trade'))],'B')
        self.assertIsNone(stats['win_rate']);self.assertIsNone(stats['mean_net'])
        self.assertIsNone(stats['mean_per_candidate'])
    def test_p2_cutoff_independent_of_closed_h1(self):
        e=dict(exit_deadline='20261009')
        rows=[dict(trade_time='2026-09-30 15:00:00')]
        self.assertTrue(m.valid_cutoff(e,rows,'minute_grid_missing:20261008'))
    def test_overdue_or_incomplete_not_normal_cutoff(self):
        rows=[dict(trade_time='2026-09-30 15:00:00')]
        self.assertFalse(m.valid_cutoff(dict(exit_deadline='20260929'),rows,None))
        self.assertFalse(m.valid_cutoff(dict(exit_deadline='20261009'),rows,'minute_grid_missing:20260930'))

if __name__=='__main__':unittest.main()
