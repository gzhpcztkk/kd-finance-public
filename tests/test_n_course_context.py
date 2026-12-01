"""Causal factor and confirmation regression checks."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import research_n_course_context as m

class ContextTests(unittest.TestCase):
    def test_three_value_logic(self):
        self.assertFalse(m.tri_and(False,None))
        self.assertIsNone(m.tri_and(True,None))
        self.assertTrue(m.tri_or(True,None))
        self.assertIsNone(m.tri_or(False,None))

    def test_tags_exact_and_generic_exclusion(self):
        self.assertEqual(m.tags({'lu_desc':' 公告 +储 能+储能+其他+ST板块+新型储能'}),{'储能','新型储能'})
        self.assertFalse(m.peer({'ts_code':'600001.SH','name':'*ST甲'},'600002.SH'))

    def test_context_only_pre_entry_peers_and_d1_tags(self):
        e=dict(id='x',date='20250901',entry_date='20250905',code='600001.SH')
        def pool(api,d):
            return [dict(ts_code='600001.SH',name='甲',industry='电力',lu_desc='储能')] if d==e['date'] else [dict(ts_code=c,name='乙',industry='电力',lu_desc='储能') for c in ('600002.SH','600003.SH')]
        mf=dict(breadth=.6,limit_down=1,failed_ratio=.2,missing_limits=[])
        with patch.object(m,'pool',side_effect=pool) as pp,patch.object(m,'market_features',return_value=mf):
            f=m.features(e,['20250901','20250902','20250903','20250904','20250905'])
        self.assertTrue(f['C'])
        self.assertTrue(all(call.args[1] < e['entry_date'] for call in pp.call_args_list))

    def test_missing_limits_unknown_emotion(self):
        e=dict(id='x',date='1',entry_date='5',code='600001.SH')
        mf=dict(breadth=.6,limit_down=0,failed_ratio=0,missing_limits=['x'])
        with patch.object(m,'market_features',return_value=mf),patch.object(m,'pool',return_value=[]):
            f=m.features(e,['1','2','3','4','5'])
        self.assertIsNone(f['E']);self.assertIsNone(f['C'])

    def test_null_limit_fields_are_unknown(self):
        rows=[dict(ts_code='600001.SH',vol=100,close=11,pre_close=10,high=11),dict(ts_code='600002.SH',vol=100,close=9,pre_close=10,high=10)]
        limits=[dict(ts_code='600001.SH',up_limit=11,down_limit=9),dict(ts_code='600002.SH',up_limit=None,down_limit=None)]
        m.market_features.cache_clear()
        with patch.object(m,'market',side_effect=[rows,limits]):
            f=m.market_features('synthetic')
        self.assertEqual(f['missing_limits'],['600002.SH'])
        m.market_features.cache_clear()

    def test_verified_unrestricted_not_counted_as_limit_or_missing(self):
        rows=[dict(ts_code='600001.SH',vol=100,close=11,pre_close=10,high=11)]
        limits=[dict(ts_code='600001.SH',up_limit=11,down_limit=9)]
        m.market_features.cache_clear()
        with patch.object(m,'market',side_effect=[rows,limits]),patch.object(m,'unrestricted',return_value={('600001.SH','synthetic')}):
            f=m.market_features('synthetic')
        self.assertEqual(f['limit_up'],0)
        self.assertEqual(f['missing_limits'],[])
        self.assertIsNone(f['failed_ratio'])
        m.market_features.cache_clear()

    def bars(self):
        return [dict(trade_time='2025-09-05 '+tm+':00',open=op,high=hi,low=lo,close=cl,vol=vol) for tm,op,hi,lo,cl,vol in [('09:35',10,10.1,9.9,10,100),('09:40',10,10.1,9.9,10,100),('09:45',10,10.2,9.9,10.2,101),('09:50',10.1,10.2,9.9,10,100)]]

    def test_signal_uses_next_open_no_future_low_rejection(self):
        rows=self.bars();rows[-1]['low']=8
        e=dict(entry_date='20250905',stop=9,zone=[9.5,10.5])
        with patch.object(m.base,'simulate',return_value=dict(status='closed')) as sim:
            result=m.confirmed(e,rows,{'20250905':dict(down_limit=8,up_limit=12)})
        self.assertEqual(sim.call_args.args[1][0]['trade_time'],'2025-09-05 09:50:00')
        self.assertEqual(result['signal_time'],'2025-09-05 09:45:00')

    def test_prior_break_cancels_and_no_chase(self):
        e=dict(entry_date='20250905',stop=9,zone=[9.5,10.5]);lm={'20250905':dict(down_limit=8,up_limit=12)}
        rows=self.bars();rows[0]['low']=9
        self.assertEqual(m.confirmed(e,rows,lm)['reason'],'structure_broken_before_confirmation')
        rows=self.bars();rows[-1]['open']=11
        self.assertEqual(m.confirmed(e,rows,lm)['status'],'no_trade')

    def test_no_trade_zero_unknown_not_zero(self):
        closed=dict(status='closed',net_return=.05,kd2r=True,entry_day_structure_break=False)
        rr=[dict(strategies=dict(A=closed,C=closed)),dict(strategies=dict(A=closed,C=dict(status='no_trade')))]
        self.assertAlmostEqual(m.stats(rr,'C')['mean_per_candidate'],.025)
        self.assertEqual(m.stats(rr,'C')['blocked_winners'],1)
        rr[1]['strategies']['C']['status']='unverified'
        self.assertIsNone(m.stats(rr,'C')['mean_per_candidate'])

if __name__=='__main__':unittest.main()
