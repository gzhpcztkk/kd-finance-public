"""Research threshold, causality and denominator checks."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_r189 as m

class R189Tests(unittest.TestCase):
    def test_raw_threshold_not_rounding(self):
        self.assertFalse(m.gate(True,1.8899999,1.89))
        self.assertTrue(m.gate(True,1.89,1.89))
        self.assertFalse(m.gate(True,1.890038,2))

    def test_unknown_and_rejection(self):
        self.assertIsNone(m.gate(None,2.1,1.89))
        self.assertFalse(m.gate(None,1.8,1.89))
        self.assertFalse(m.gate(False,3,1.89))

    def test_r_formula_matches_original_cost_basis(self):
        r=m.planned_rr(10,9.8)
        entry=10*1.0005
        self.assertAlmostEqual(r,(1.05*.9995*.9992/1.0003-1)/(1-9.8*.9995*.9992/(entry*1.0003)))
        with self.assertRaises(ValueError):m.planned_rr(10,11)

    def test_band_excludes_2_and_rejects_unknown_correctly(self):
        self.assertTrue(m.tri_band(True,1.89))
        self.assertFalse(m.tri_band(True,2))
        self.assertIsNone(m.tri_band(None,1.95))
        self.assertFalse(m.tri_band(None,2.1))

    def rows(self):
        out=[]
        for i,v in enumerate((.05,-.02)):
            t=dict(status='closed',net_return=v,kd2r=False,entry_day_structure_break=False)
            out.append(dict(entry_date=f'2025060{i+2}',strategies=dict(A=t,R189=t)))
        return out

    def test_few_dates_dont_claim_confidence(self):
        x=m.cluster_interval(self.rows(),'R189')
        self.assertEqual(x['independent_dates'],2)
        self.assertIsNone(x['interval95'])

    def test_stress_preserves_trades_and_no_trade_denominator(self):
        rows=self.rows();rows.append(dict(entry_date='20250604',strategies=dict(A=rows[0]['strategies']['A'],R189=dict(status='no_trade'))))
        s=m.metrics(rows,'R189')
        self.assertAlmostEqual(s['mean_net'],.015)
        self.assertAlmostEqual(s['stress_mean'],.012)
        self.assertAlmostEqual(s['mean_per_candidate'],.01)
        self.assertEqual(s['n'],2)
        self.assertEqual(s['largest_profit_share'],1)
        self.assertAlmostEqual(s['mean_without_best'],-.02)

    def test_unknown_never_zero_contribution(self):
        rows=self.rows();rows[1]['strategies']['R189']=dict(status='unverified')
        self.assertIsNone(m.metrics(rows,'R189')['mean_per_candidate'])

    def test_new_months_exclude_development(self):
        self.assertEqual(m.MONTHS,('202506','202507','202508'))
        self.assertNotIn('202509',m.MONTHS)

if __name__=='__main__':unittest.main()
