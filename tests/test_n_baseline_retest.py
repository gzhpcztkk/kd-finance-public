"""Original A retest: realizable outcomes vs diagnostic touches."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_baseline_retest as m

class BaselineRetestTests(unittest.TestCase):
    def test_first_day_touch_is_not_target_exit(self):
        e=dict(entry_date='20260929',exit_deadline='20261013')
        trade=dict(status='censored',entry=10,legs=[])
        bars=[dict(trade_time='2026-09-29 10:25:00',high=10.6)]
        x=m.touch_diagnostic(e,trade,bars,'minute_grid_missing:20260930')
        self.assertEqual(x['status'],'touched');self.assertTrue(x['entry_day_touch'])
        self.assertEqual(trade['status'],'censored')

    def test_no_touch_in_incomplete_window_is_unknown(self):
        e=dict(entry_date='20260929',exit_deadline='20261013')
        x=m.touch_diagnostic(e,dict(entry=10,legs=[]),[dict(trade_time='2026-09-30 15:00:00',high=10.2)],'minute_grid_missing:20261008')
        self.assertEqual(x['status'],'unknown')

    def test_after_exit_touch_not_retroactive_profit(self):
        e=dict(entry_date='20260901',exit_deadline='20260908')
        t=dict(entry=10,legs=[dict(time='2026-09-02 09:35:00')])
        x=m.touch_diagnostic(e,t,[dict(trade_time='2026-09-03 10:00:00',high=10.6)],None)
        self.assertTrue(x['first_touch_after_exit'])

    def test_r_and_context_do_not_remove_low_r_loss(self):
        t=dict(status='closed',net_return=-.03,net_rr=1,kd2r=False,legs=[dict(reason='structural_stop')],entry_day_structure_break=False)
        r=dict(trade=t,touch=dict(status='not_touched',observed_touch=False),context_tags=dict(M=False))
        s=m.summary([r]);self.assertEqual(s['candidates'],1);self.assertEqual(s['closed'],1)
        self.assertAlmostEqual(s['mean_net'],-.03)

    def test_censored_stays_in_population_not_win(self):
        r=dict(trade=dict(status='censored',cutoff_status='open_at_asof'),touch=dict(status='unknown'))
        s=m.summary([r]);self.assertEqual(s['open_at_asof'],1);self.assertEqual(s['unverified'],0)
        self.assertIsNone(s['mean_per_candidate']);self.assertIsNone(s['win_rate'])

if __name__=='__main__':unittest.main()
