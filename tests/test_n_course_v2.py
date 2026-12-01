"""Execution chronology regressions for the frozen N-course experiment."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('n_v2', Path(__file__).resolve().parents[1] / 'scripts/research_n_course_v2.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def bar(day, time, o=100, h=101, l=99, c=100):
    return dict(ts_code='X.SZ', trade_time=f'2026-08-{day:02} {time}:00', open=o, high=h, low=l, close=c, vol=100, amount=c*100)


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.e = dict(stop=95, zone=[98,104], entry_date='20260803', exit_deadline='20260804')
        self.lm = {d:dict(down_limit=90,up_limit=110) for d in ('20260803','20260804','20260805')}

    def test_t1_break_not_erased_by_rebound(self):
        rows=[bar(3,'09:35',l=94),bar(3,'15:00',o=105,h=107,l=104,c=106),bar(4,'09:35',o=103,h=108,l=102,c=107)]
        r=m.simulate(self.e,rows,self.lm,'A')
        self.assertTrue(r['entry_day_structure_break'])
        self.assertEqual(r['legs'][0]['reason'],'deferred_or_gap_stop')
        self.assertAlmostEqual(r['legs'][0]['price'],103*.9995)

    def test_same_bar_unknown_order_stop_first(self):
        r=m.simulate(self.e,[bar(3,'09:35'),bar(4,'09:35',h=107,l=94)],self.lm,'C')
        self.assertEqual(len(r['legs']),1)
        self.assertEqual(r['legs'][0]['reason'],'structural_stop')

    def test_open_partial_precedes_intrabar_stop(self):
        r=m.simulate(self.e,[bar(3,'09:35'),bar(4,'09:35',o=104,h=104,l=94,c=96)],self.lm,'C')
        self.assertEqual([x['reason'] for x in r['legs']],['gap_partial_3pct','structural_stop'])
        self.assertEqual([x['weight'] for x in r['legs']],[.5,.5])

    def test_open_exit_excludes_later_low_from_mae(self):
        r=m.simulate(self.e,[bar(3,'09:35'),bar(4,'09:35',o=106,h=107,l=91,c=92)],self.lm,'A')
        self.assertEqual(r['legs'][0]['reason'],'gap_target')
        self.assertAlmostEqual(r['mae_5min_proxy'],99/100.05-1)

    def test_locked_down_cannot_sell(self):
        rows=[bar(3,'09:35',l=94),bar(4,'09:35',o=90,h=90,l=90,c=90)]
        r=m.simulate(self.e,rows,self.lm,'A')
        self.assertEqual(r['status'],'censored')
        self.assertEqual(r['legs'],[])

    def test_confirmed_entry_uses_next_bar_open(self):
        rows=[bar(3,'09:55',o=99,h=100,l=99,c=99),bar(3,'10:00',o=100,h=101.1,l=99.5,c=101),bar(3,'10:05',o=102,h=103,l=101,c=102),bar(4,'15:00',o=102,h=103,l=101,c=102)]
        r=m.simulate(self.e,rows,self.lm,'B')
        self.assertEqual(r['signal_time'],'2026-08-03 10:00:00')
        self.assertAlmostEqual(r['entry'],102*1.0005)
        self.assertEqual(r['legs'][0]['reason'],'time_exit')

    def test_confirmation_cannot_revive_broken_structure(self):
        rows=[bar(3,'09:55',l=94),bar(3,'10:00',o=100,h=103,l=99,c=102),bar(3,'10:05')]
        self.assertEqual(m.simulate(self.e,rows,self.lm,'B')['status'],'no_trade')

    def test_valid_prefix_preserved_after_missing_future_day(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'OUT',Path(td)):
            e=dict(self.e,id='test',code='X.SZ')
            clocks=[f'{h:02}:{minute:02}' for h,mins in ((9,range(35,60,5)),(10,range(0,60,5)),(11,range(0,31,5)),(13,range(5,60,5)),(14,range(0,60,5)),(15,[0])) for minute in mins]
            rows=[bar(3,t) for t in clocks]
            m.save(m.OUT/'calendar.json',[dict(cal_date=d,is_open=1) for d in ('20260803','20260804')])
            m.save(m.OUT/'stk_mins/test.json',dict(rows=rows))
            m.save(m.OUT/'daily/X.SZ.json',dict(rows=[dict(trade_date='20260803',open=100,high=101,low=99,close=100,pre_close=100,vol=48,amount=480)]))
            verified,issue=m.check_minutes(e)
            self.assertEqual(len(verified),48)
            self.assertEqual(issue,'minute_grid_missing:20260804')

    def test_unresolved_candidate_not_scored_as_zero(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'OUT',Path(td)):
            e=dict(self.e,id='test',code='X.SZ',name='X',segment='first',date='20260801',reason='candidate')
            m.save(m.OUT/'events.json',[e])
            m.save(m.OUT/'stk_limit/X.SZ.json',dict(rows=[dict(trade_date=k,**v) for k,v in self.lm.items()]))
            with patch.object(m,'check_minutes',return_value=([bar(3,'09:35')],'missing')), patch('builtins.print'):
                m.analyze()
            r=m.load(m.OUT/'summary.json')['all']
            self.assertIsNone(r['A']['mean_per_candidate'])
            self.assertEqual(r['A']['unresolved'],1)
            self.assertEqual(r['B']['mean_per_candidate'],0)

    def test_missing_candidate_not_removed_from_denominator(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'OUT',Path(td)):
            e=dict(self.e,id='test',code='X.SZ',name='X',segment='first',date='20260801',reason='candidate')
            m.save(m.OUT/'events.json',[e])
            with patch.object(m,'check_minutes',side_effect=ValueError('missing')), patch('builtins.print'):
                m.analyze()
            r=m.load(m.OUT/'summary.json')['all']
            self.assertEqual(r['candidate_count'],1)
            self.assertEqual(r['unverified_count'],1)
            self.assertIsNone(r['A']['mean_per_candidate'])


if __name__=='__main__':
    unittest.main()
