import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_h1_expanded as m
class ExpandedTests(unittest.TestCase):
    def test_no_cross_year_and_no_overlap(self):
        def e(d):return dict(id=d+'_x',date=d,reason='candidate')
        result=m.event_set([e('20251231'),e('20260105'),e('20260701')],[e('20260630'),e('20260701'),e('20261008')])
        self.assertEqual([r['date'] for r in result],['20260105','20260701'])
        self.assertEqual([r['cohort'] for r in result],['expanded','development'])
    def test_duplicate_is_error(self):
        e=dict(id='x',date='20260105',reason='candidate')
        with self.assertRaises(ValueError):m.event_set([e,e],[])
    def test_skipped_winner_not_improved_trade(self):
        r=[dict(A=dict(status='closed',net_return=.05),H1=dict(status='no_trade'))]
        d=m.paired_diagnostics(r)
        self.assertEqual(d['skipped_A_wins'],1);self.assertEqual(d['paired_count'],0)
if __name__=='__main__':unittest.main()
