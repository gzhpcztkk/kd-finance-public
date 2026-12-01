"""Coverage and denominator regressions for ten monthly historical runs."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
import tempfile
from datetime import date,timedelta

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_course_ten as m


class TenRunsTests(unittest.TestCase):
    def test_ten_unique_months_exclude_previous_samples(self):
        self.assertEqual(len(set(m.MONTHS)),10)
        self.assertNotIn('202608',m.MONTHS)
        self.assertNotIn('202609',m.MONTHS)

    def test_corrupt_cache_is_preserved_and_refetched(self):
        with tempfile.TemporaryDirectory() as td,patch.object(m,'OUT',Path(td)),patch.object(m.time,'sleep'):
            p=m.OUT/'source/daily/day.json.gz';p.parent.mkdir(parents=True);p.write_bytes(b'broken')
            payload=dict(data=dict(fields=['ts_code'],items=[['X.SZ']]))
            with patch.object(m.base,'query_via_curl',return_value=payload) as query:
                self.assertEqual(m.fetch('daily',{},'day'),[dict(ts_code='X.SZ')])
                self.assertEqual(m.fetch('daily',{},'day'),[dict(ts_code='X.SZ')])
                self.assertEqual(query.call_count,1)
            self.assertEqual(len(list(p.parent.glob('*.invalid.*'))),1)

    def test_unknown_stays_in_denominator(self):
        rows=[dict(trade=dict(status='closed',net_return=.05,kd2r=True,legs=[dict(reason='target_5pct')])),dict(trade=dict(status='unverified'))]
        r=m.stats(rows)
        self.assertEqual((r['candidates'],r['completed'],r['unresolved']),(2,1,1))
        self.assertIsNone(r['mean_per_candidate'])
        self.assertAlmostEqual(r['mean_net'],.05)
        self.assertIsNone(m.stats(rows,True)['mean_per_candidate'])

    def test_no_trades_not_a_win(self):
        r=m.stats([])
        self.assertIsNone(r['win_rate'])
        self.assertIsNone(r['mean_net'])

    def test_profit_factor_and_kd_filter(self):
        rows=[dict(trade=dict(status='closed',net_return=v,kd2r=k,legs=[dict(reason='time_exit')])) for v,k in ((.04,True),(-.02,False),(.02,False))]
        self.assertAlmostEqual(m.stats(rows)['profit_factor'],3)
        self.assertAlmostEqual(m.stats(rows,True)['mean_per_candidate'],.04/3)

    def test_pagination_uses_returned_offset(self):
        first=[dict(ts_code=str(i),trade_date='20250801') for i in range(5800)]
        with patch.object(m,'fetch',side_effect=[first,[dict(ts_code='extra',trade_date='20250801')]]) as fetch:
            self.assertEqual(len(m.full_day('stk_limit','20250801')),5801)
            self.assertEqual(fetch.call_args.args[1]['offset'],5800)

    def test_ignored_offset_fails_closed(self):
        rows=[dict(ts_code=str(i),trade_date='20250801') for i in range(5800)]
        with patch.object(m,'fetch',side_effect=[rows,rows]):
            with self.assertRaisesRegex(ValueError,'duplicate_or_ignored_offset'):
                m.full_day('stk_limit','20250801')

    def test_wrong_date_fails_closed(self):
        with patch.object(m,'fetch',return_value=[dict(ts_code='x',trade_date='20250901')]):
            with self.assertRaisesRegex(ValueError,'wrong_date'):m.full_day('daily','20250801')

    def test_missing_pool_blocks_full_population_contribution(self):
        with tempfile.TemporaryDirectory() as td, patch.object(m,'OUT',Path(td)), patch.object(m.base,'OUT',Path(td)):
            dates=[(date(2025,9,9)+timedelta(days=i)).strftime('%Y%m%d') for i in range(43)]
            e=dict(id='x',code='X.SZ',name='x',date='20251009',segment='202510',reason='candidate',entry_date='20251010',exit_deadline='20251017')
            m.base.save(m.OUT/'calendar.json',[dict(cal_date=d,is_open=1) for d in dates])
            m.base.save(m.OUT/'collection.json',dict(event_dates=['20251009'],coverage=[dict(api=a,date=d) for a in ('daily','stk_limit') for d in dates]))
            m.base.save(m.OUT/'events.json',[e]);m.base.save(m.OUT/'pool_events.json',[])
            m.base.save(m.OUT/'stk_limit/X.SZ.json',dict(rows=[dict(trade_date='20251010')]))
            trade=dict(status='closed',net_return=.05,kd2r=True,legs=[dict(reason='target_5pct')])
            with patch.object(m.base,'check_minutes',return_value=([],None)),patch.object(m.base,'simulate',return_value=trade),patch('builtins.print'):
                m.analyze()
            r=m.base.load(m.OUT/'summary.json')['202510']
            self.assertFalse(r['coverage']['complete'])
            self.assertEqual(r['coverage']['missing_pool_days'],['20251009'])
            self.assertIsNone(r['all']['mean_per_candidate'])
            self.assertAlmostEqual(r['all']['known_candidate_contribution'],.05)


if __name__=='__main__':unittest.main()
