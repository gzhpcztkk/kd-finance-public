import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_confirm_hold as m

def bars():
    return [dict(trade_time='2026-09-01 '+t,open=o,high=h,low=l,close=c,amount=10000,vol=1000) for t,o,h,l,c in [
        ('09:35:00',10,10.1,9.8,9.9),('09:40:00',9.9,10,9.85,9.95),
        ('09:45:00',9.95,10.2,9.9,10.15),('09:50:00',10.15,10.25,10,10.16),
        ('09:55:00',10.17,10.3,9.7,10.2)]]
E=dict(entry_date='20260901',stop=9.5,zone=[9.6,10.5],exit_deadline='20260908')
LM={'20260901':dict(down_limit=9,up_limit=11)}
class ConfirmHoldTests(unittest.TestCase):
    def test_next_open_after_completed_confirmation(self):
        self.assertEqual(m.find_entry(E,bars(),LM),(4,'2026-09-01 09:50:00'))
    def test_future_fill_low_does_not_cancel_entry(self):
        b=bars();b[4]['low']=9
        self.assertEqual(m.find_entry(E,b,LM)[0],4)
        t=m.base.simulate(E,b[4:],LM,'A')
        self.assertEqual(t['status'],'censored')
    def test_prior_break_rejects_recovery(self):
        b=bars();b[0]['low']=9.4
        self.assertIsNone(m.find_entry(E,b,LM)[0])
    def test_failed_hold_rejected(self):
        b=bars();b[3]['close']=10
        self.assertIsNone(m.find_entry(E,b,LM)[0])
    def test_gap_outside_zone_rejected(self):
        b=bars();b[4]['open']=10.6
        self.assertIsNone(m.find_entry(E,b,LM)[0])
    def test_no_lunch_confirmation(self):
        a=dict(trade_time='2026-09-01 11:30:00');b=dict(trade_time='2026-09-01 13:05:00')
        self.assertFalse(m.adjacent(a,b))
    def test_no_trade_zero_but_censored_unknown(self):
        r=[{'H1':dict(status='no_trade')},{'H1':dict(status='closed',net_return=.02)}]
        self.assertAlmostEqual(m.summarize(r,'H1')['mean_per_candidate'],.01)
        r.append({'H1':dict(status='censored')})
        self.assertIsNone(m.summarize(r,'H1')['mean_per_candidate'])
if __name__=='__main__':unittest.main()
