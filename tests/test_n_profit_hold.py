import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_profit_hold as m
E=dict(entry_date='20260901',exit_deadline='20260903',stop=9)
LM={d:dict(down_limit=8,up_limit=12) for d in ('20260901','20260902','20260903')}
def b(d,t,o,h,l,c):return dict(trade_time=f'2026-09-{d} {t}:00',open=o,high=h,low=l,close=c)
def start():return b('01','10:00',10,10.2,9.9,10.1)
class ProfitHoldTests(unittest.TestCase):
    def test_entry_day_target_no_activation(self):
        x=b('01','10:00',10,11,9.9,10.5)
        self.assertIsNone(m.simulate(E,[x],LM)['activated'])
    def test_hold_winner_to_deadline(self):
        r=[start(),b('02','10:00',10.4,10.6,10.2,10.5),b('03','15:00',11,11.2,10.9,11.1)]
        x=m.simulate(E,r,LM);self.assertGreater(x['net_return'],.10);self.assertEqual(x['legs'][0]['reason'],'time_exit')
    def test_new_stop_only_next_bar(self):
        r=[start(),b('02','10:00',10.1,10.6,9.5,10.5)]
        self.assertEqual(m.simulate(E,r,LM)['status'],'censored')
        r.append(b('02','10:05',10.1,10.2,9.8,10))
        x=m.simulate(E,r,LM);self.assertEqual(x['legs'][0]['reason'],'breakeven_stop');self.assertGreaterEqual(x['net_return'],0)
    def test_original_stop_precedes_target(self):
        r=[start(),b('02','10:00',10.1,10.6,8.9,10.5)]
        x=m.simulate(E,r,LM);self.assertIsNone(x['activated']);self.assertLess(x['net_return'],0)
    def test_gap_below_breakeven_can_lose(self):
        r=[start(),b('02','10:00',10.4,10.6,10.2,10.5),b('03','09:35',9.5,9.6,9.4,9.5)]
        self.assertLess(m.simulate(E,r,LM)['net_return'],-.05)
    def test_downlimit_not_executable(self):
        r=[start(),b('02','10:00',10.4,10.6,10.2,10.5),b('03','09:35',8,8,8,8)]
        self.assertEqual(m.simulate(E,r,LM)['status'],'censored')
if __name__=='__main__':unittest.main()
