"""Recent same-year window and right-censoring regressions."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_r189_recent as m

class RecentTests(unittest.TestCase):
    def test_window_same_year(self):
        self.assertEqual(m.MONTHS,('202607','202608','202609'))
        self.assertEqual(m.ASOF,'20260930')
        self.assertEqual(m.MIN_R,1.89)
        self.assertTrue(m.WARMUP.startswith('2026'))

    def test_future_formation_not_history_failure(self):
        cal=[f'202609{x:02}' for x in range(1,31)]+['20261008','20261009']
        e=dict(date='20260929',reason='history_missing')
        # i<30 does not matter to helper; the real selector separately checks history.
        by={d:{} for d in cal if d<=m.ASOF}
        self.assertEqual(m.pending_reason(e,cal,by,by),'formation_pending_at_asof')

    def test_actual_missing_not_hidden_by_future(self):
        cal=[f'202608{x:02}' for x in range(1,32)]+['20260929','20260930','20261008']
        e=dict(date='20260929',reason='history_missing')
        by={d:{} for d in cal if d<=m.ASOF and d!='20260820'}
        self.assertEqual(m.pending_reason(e,cal,by,by),'history_missing')

    def test_waiting_is_not_new_trade(self):
        cal=['20260928','20260929','20260930','20261008','20261009','20261012','20261013','20261014']
        e=dict(date='20260928',reason='waiting_data_missing')
        by={d:{} for d in cal if d<=m.ASOF}
        self.assertEqual(m.pending_reason(e,cal,by,by),'entry_pending_at_asof')

    def test_minute_query_never_future_and_keeps_deadline(self):
        e=dict(id='x',entry_date='20260930',exit_deadline='20261014',code='600001.SH')
        rows=[dict(trade_time='2026-09-30 09:35:00')]
        with tempfile.TemporaryDirectory() as td,patch.object(m,'OUT',Path(td)),patch.object(m,'candidates',return_value=[e]),patch.object(m,'fetch',return_value=rows) as fetch:
            m.minutes()
        self.assertEqual(fetch.call_args.args[1]['end_date'],'2026-09-30 15:00:00')
        self.assertEqual(e['exit_deadline'],'20261014')
        self.assertIn('cutoff',fetch.call_args.args[2])

    def test_censored_not_zero_or_win(self):
        row=dict(entry_date='20260930',strategies=dict(A=dict(status='censored'),R189=dict(status='censored',cutoff_status='open_at_asof')))
        s=m.metrics([row],'R189')
        self.assertEqual(s['n'],0);self.assertEqual(s['unresolved'],1)
        self.assertIsNone(s['mean_per_candidate']);self.assertIsNone(s['win_rate'])

    def test_overdue_unlock_above_stop_still_exits(self):
        e=dict(entry_date='20260701',exit_deadline='20260708',entry_open=10,stop=9)
        rows=[dict(trade_time='2026-07-01 09:35:00',open=10,high=10,low=9.9,close=10),dict(trade_time='2026-07-08 15:00:00',open=9.5,high=9.5,low=9.5,close=9.5),dict(trade_time='2026-07-09 09:35:00',open=9.6,high=9.7,low=9.55,close=9.65)]
        trade=dict(status='censored',entry=10.005,remaining=1,legs=[])
        got=m.finish_overdue(e,rows,{'20260709':dict(down_limit=8.55)},trade)
        self.assertEqual(got['status'],'closed')
        self.assertEqual(got['legs'][0]['reason'],'overdue_first_sellable_open')
        self.assertAlmostEqual(got['legs'][0]['price'],9.6*.9995)
        self.assertFalse(got['entry_day_structure_break'])

    def test_deadline_on_asof_locked_is_open_not_missing(self):
        e=dict(entry_date='20260923',exit_deadline=m.ASOF,entry_open=10,stop=9,code='600001.SH')
        rows=[dict(trade_time='2026-09-30 15:00:00',open=8,high=8,low=8,close=8)]
        trade=dict(status='censored',entry=10.005,remaining=1,legs=[])
        with patch.object(m.base,'check_minutes',return_value=(rows,None)),patch.object(m.base,'load',return_value={'rows':[]}),patch.object(m.base,'simulate',return_value=trade):
            got,issue=m.execute_path(e)
        self.assertIsNone(issue)
        self.assertEqual(got['cutoff_status'],'open_at_asof')
        self.assertLess(got['mark_to_market_net'],0)

    def test_old_proxy_identity_normalized(self):
        self.assertEqual(m.normalize_identity('20260907_002881'),'20260907_002881.SZ')
        self.assertEqual(m.normalize_identity('20260907_600503.SH'),'20260907_600503.SH')

if __name__=='__main__':unittest.main()
