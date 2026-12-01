import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_hold_duration as m
from test_n_profit_hold import b,start,LM
CAL=['20260901','20260902','20260903','20260904','20260907','20260908','20260909','20260910','20260911','20260914','20260915','20260916']
E=dict(entry_date='20260901',exit_deadline='20260903',stop=9)
class DurationTests(unittest.TestCase):
    def test_trading_days_exclude_weekend_trigger_day_zero(self):
        self.assertEqual(m.deadline_after(CAL,'20260904',1),'20260907')
        self.assertEqual(m.deadline_after(CAL,'20260902',3),'20260907')
    def test_original_deadline_if_no_profit_trigger(self):
        r=[start(),b('03','15:00',10.1,10.2,10,10.1)]
        x=m.simulate(E,r,LM,CAL,10)
        self.assertEqual(x['legs'][0]['reason'],'time_exit')
    def test_extend_past_original_deadline(self):
        r=[start(),b('02','10:00',10.4,10.6,10.2,10.5),b('03','15:00',10.6,10.7,10.5,10.6)]
        x=m.simulate(E,r,LM,CAL,3)
        self.assertEqual(x['status'],'censored');self.assertEqual(x['deadline'],'20260907')
    def test_one_day_closes_at_next_day_close(self):
        r=[start(),b('02','10:00',10.4,10.6,10.2,10.5),b('03','15:00',10.6,10.7,10.5,10.6)]
        x=m.simulate(E,r,LM,CAL,1)
        self.assertEqual(x['legs'][0]['reason'],'duration_exit')
    def test_future_prices_rejected(self):
        row=dict(trade_time='2026-10-08 09:35:00',open=10,high=11,low=10,close=11)
        with self.assertRaises(ValueError):m.simulate(E,[start(),row],LM,CAL,1)
    def test_locked_deadline_waits_first_sellable_open(self):
        lm=dict(LM);lm['20260904']=dict(down_limit=8,up_limit=12)
        r=[start(),b('02','10:00',10.4,10.6,10.2,10.5),b('03','15:00',8,8,8,8),b('04','09:35',8.1,8.5,8.1,8.4)]
        x=m.simulate(E,r,lm,CAL,1)
        self.assertEqual(x['legs'][0]['reason'],'overdue_first_sellable_open')
        self.assertLess(x['net_return'],0)
if __name__=='__main__':unittest.main()
