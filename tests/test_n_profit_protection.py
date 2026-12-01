import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_profit_protection as m
from test_n_profit_hold import b,start,LM,E
class ProtectionTests(unittest.TestCase):
    def test_no_entry_day_activation(self):
        row=b('01','10:00',10,11,9.9,10.8)
        for k in ('P1','P2'):self.assertIsNone(m.simulate(E,[row],LM,k)['activated'])
    def test_close_only_and_next_bar_floor(self):
        rows=[start(),b('02','10:00',10.1,12,9.5,10.1)]
        t=m.simulate(E,rows,LM,'P1')
        self.assertEqual(t['status'],'censored');self.assertEqual(t['protection_updates'][0]['net_floor'],.02)
        rows.append(b('02','10:05',10.1,10.2,10,10.1))
        t=m.simulate(E,rows,LM,'P1');self.assertLess(t['net_return'],.02)
    def test_floor_never_decreases(self):
        rows=[start(),b('02','10:00',10.4,11,10.3,10.9),b('02','10:05',10.8,10.9,10.7,10.8)]
        t=m.simulate(E,rows,LM,'P1');p=[x['stop'] for x in t['protection_updates']]
        self.assertEqual(p,sorted(p))
    def test_partial_correct_weighted_costs(self):
        rows=[start(),b('02','10:00',10.4,10.6,10.3,10.5),b('03','15:00',11,11.2,10.9,11.1)]
        t=m.simulate(E,rows,LM,'P2');self.assertEqual([x['weight'] for x in t['legs']],[.5,.5])
        self.assertAlmostEqual(t['net_return'],sum(x['weight']*x['price']*.9992 for x in t['legs'])/(10*1.0005*1.0003)-1)
    def test_gap_partial_before_later_stop(self):
        rows=[start(),b('02','10:00',10.7,10.8,8.9,9)]
        t=m.simulate(E,rows,LM,'P2');self.assertEqual(len(t['legs']),2);self.assertEqual(t['legs'][0]['reason'],'gap_half_target')
    def test_unknown_intrabar_stop_first(self):
        rows=[start(),b('02','10:00',10.1,10.8,8.9,9)]
        t=m.simulate(E,rows,LM,'P2');self.assertEqual(len(t['legs']),1);self.assertIsNone(t['activated'])
    def test_lock_not_sell(self):
        rows=[start(),b('02','10:00',10.4,10.6,10.3,10.5),b('03','15:00',8,8,8,8)]
        self.assertEqual(m.simulate(E,rows,LM,'P1')['status'],'censored')
    def test_giveback_ignores_prices_after_exit(self):
        t=dict(status='closed',entry=10,net_return=.01,legs=[dict(time='2026-09-02 10:00:00',weight=1,price=10.12)])
        rows=[start(),b('02','10:00',10,30,1,25),b('03','15:00',30,40,20,35)]
        x=m.giveback_observation(rows,t)
        self.assertAlmostEqual(x['giveback_net'],0)
    def test_giveback_accounts_for_realized_half(self):
        t=dict(status='closed',entry=10,net_return=.02,legs=[dict(time='2026-09-02 10:00:00',weight=.5,price=10.5),dict(time='2026-09-03 15:00:00',weight=.5,price=10)])
        rows=[start(),b('02','10:00',10,11,10,11)]
        x=m.giveback_observation(rows,t)
        expected=(.5*10.5*.9992+.5*11*.9995*.9992)/(10*1.0003)-1
        self.assertAlmostEqual(x['peak_completed_close_net'],expected)
if __name__=='__main__':unittest.main()
