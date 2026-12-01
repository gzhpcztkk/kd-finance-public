"""Run with python3 -m unittest discover -s apps/kd-mobile-alerts."""
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import engine
import monitor
from engine import clock, evaluate, holding_signal
from patterns import signal


def quote(at,price=10.12):
    return dict(stamp=at.isoformat(),price=price,bid=price-.01,bid_lots=8,ask=price,ask_lots=8,open=9.92)


class SignalTests(unittest.TestCase):
    def setUp(self):
        self.start=clock('2026-11-27 09:30')
        self.t=self.start+timedelta(minutes=105,seconds=8)
        self.card=dict(day='2026-11-27',code='605288.SH',low=10,high=10.20,stop=9.80,target=11.40,
                       invalidate=9.8,grade='A',score=90,approved_18d=True,approval_ref='proof.json',
                       confirmed_before_retest=True,verified_context=True,verified_at=self.t.isoformat(),limit_down=9,limit_up=12,
                       **{'from':self.start.isoformat()})
        self.rows=[]
        for i in range(1,22):
            o,h,l,c,v=(9.90,9.97,9.86,9.92,100) if i<20 else (10.05,10.10,10.0,10.06,100) if i==20 else (10.07,10.20,10.02,10.17,200)
            self.rows.append(dict(ts_code='605288.SH',time=(self.start+timedelta(minutes=5*i)).isoformat(),
                                  open=o,low=l,high=h,close=c,vol=v,amount=v*c))
    def result(self):
        return evaluate(self.card,quote(self.t),self.rows,self.t,True)

    def test_verified_card_has_buy_and_unknown_evidence_stays_research(self):
        self.assertEqual(self.result()[0],'buy')
        self.card['verified_context']=False
        self.assertEqual(self.result()[0],'research')

    def test_expired_approval_or_missing_prefreeze_bar_cannot_pass(self):
        self.card['verified_at']=(self.t-timedelta(minutes=5)).isoformat()
        self.assertEqual(self.result()[0],'research')
        self.card['verified_at']=self.t.isoformat()
        self.card['from']=(self.start+timedelta(minutes=10)).isoformat()
        self.rows.pop(0)
        self.assertEqual(self.result()[0],'research')

    def test_unknown_amount_cannot_pass_vwap(self):
        del self.rows[0]['amount']
        self.assertEqual(self.result()[0],'research')

    def test_stale_and_overnight_quotes_ignored(self):
        for lag in (timedelta(seconds=31),timedelta(days=1),timedelta(seconds=-2)):
            self.assertIsNone(evaluate(self.card,quote(self.t-lag),self.rows,self.t,True))

    def test_gaps_and_conflicting_duplicates_cannot_confirm(self):
        removed=self.rows.pop(5)
        self.assertNotIn(self.result()[0],('buy','research'))
        self.rows.extend([removed,dict(removed,close=8)])
        self.assertNotIn(self.result()[0],('buy','research'))

    def test_already_broken_confirmed_card_is_invalid(self):
        self.t+=timedelta(minutes=5)
        self.rows.append(dict(self.rows[-1],time=self.t.replace(second=0).isoformat(),low=9.70))
        self.assertEqual(self.result()[0],'invalid')

    def test_locked_or_crossed_book_cannot_trigger_buy(self):
        for changes in ({'ask_lots':0},{'bid':12},{'ask':10.9}):
            self.assertIsNone(evaluate(self.card,dict(quote(self.t),**changes),self.rows,self.t,True))

    def test_recovered_watch_without_target_stays_invalid(self):
        self.card.pop('target')
        self.rows[8]['low']=9.5
        self.assertEqual(self.result()[0],'invalid')

    def test_volume_invalidation_needs_completed_bars(self):
        card=dict(self.card,volume_break=True,invalidate=10.20)
        card.pop('stop');card.pop('target')
        self.assertEqual(evaluate(card,quote(self.t),[],self.t,True)[0],'risk')
        self.assertEqual(evaluate(card,quote(self.t),self.rows,self.t,True)[0],'invalid')

    def test_holding_t1_and_no_bid(self):
        h=dict(tracking='manual_lot',available=100,entry_day='2026-11-27',stop=10.3,target=12)
        self.assertEqual(holding_signal(h,quote(self.t),self.t)[0],'risk')
        h['entry_day']='2026-11-26'
        self.assertEqual(holding_signal(h,quote(self.t),self.t)[0],'sell')
        self.assertEqual(holding_signal(h,dict(quote(self.t),bid_lots=0),self.t)[0],'risk')
        close=clock('2026-11-27 14:57')
        self.assertEqual(holding_signal(h,quote(close),close)[0],'risk')

    def test_platform_research_requires_double_volume_and_net_room(self):
        card=dict(self.card,mode='breakout',level=10.11,supply=[11.40],source='平台突破观察')
        self.assertEqual(signal(card,quote(self.t),self.rows,self.t,True)[0],'research')
        self.assertIsNone(signal(card,quote(self.t,10.0),self.rows,self.t,True))
        card['supply']=[10.15,11.40]
        self.assertIsNone(signal(card,quote(self.t),self.rows,self.t,True))
        card['supply']=[10.3]
        self.assertIsNone(signal(card,quote(self.t),self.rows,self.t,True))

    def test_repair_requires_reclaim_and_no_gap(self):
        card=dict(self.card,mode='repair',level=10.12,supply=[11.40],source='B级修复观察')
        last=self.rows[-1];prev=self.rows[-2]
        prev.update(open=9.92,high=9.95,low=9.85,close=9.86,amount=992)
        prev['amount']=9.92*prev['vol']
        self.assertEqual(signal(card,quote(self.t),self.rows,self.t,True)[0],'research')
        self.assertIsNone(signal(card,quote(self.t),self.rows[1:],self.t,True))


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home=Path(self.tmp.name)
        self.enterContext(patch.object(monitor,'HOME',home))
        self.t=clock('2026-11-27 10:30')
        self.enterContext(patch.object(monitor,'now',return_value=self.t))
        (home/'device.key').write_text('unit-test-placeholder')
        self.db=monitor.connect()
        self.addCleanup(self.db.close)

    def add(self,kind):
        monitor.event(self.db,'20261127','card1',kind,'test',self.t+timedelta(minutes=4))

    def test_delivery_retry_and_dedup(self):
        self.add('watch')
        with patch.object(monitor,'send',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):monitor.dispatch(self.db)
        self.assertIsNone(self.db.execute('select delivered from events').fetchone()[0])
        with patch.object(monitor,'send') as send:
            monitor.dispatch(self.db)
            self.add('watch');monitor.dispatch(self.db)
            self.assertEqual(send.call_count,1)

    def test_invalid_expires_older_buy(self):
        self.add('research');self.add('invalid')
        with patch.object(monitor,'send') as send:
            monitor.dispatch(self.db)
            self.assertEqual(send.call_args.args[1],monitor.TITLES['invalid'])
            self.assertEqual(send.call_count,1)

    def test_closed_day_skips_sources(self):
        with patch.object(monitor,'sessions',side_effect=AssertionError):
            self.assertEqual(monitor.cycle(self.db,clock('2026-11-28 10:01')),'非监测时段')

    def test_positions_dispatch_survives_screening_failure(self):
        lot=dict(code='605288.SH',tracking='manual_lot',entry_day='2026-11-25',available=100,stop=10.3,target=12)
        (monitor.HOME/'holdings.json').write_text(json.dumps([lot]))
        with patch.object(monitor,'sessions',return_value=['20261127']),patch.object(monitor,'plan_for',side_effect=ValueError),patch.object(monitor,'breadth',side_effect=RuntimeError),patch.object(monitor,'book',return_value=quote(self.t)),patch.object(monitor,'send') as send:
            monitor.cycle(self.db,self.t)
            self.assertEqual(send.call_args_list[0].args[1],monitor.TITLES['sell'])
            self.assertTrue(self.db.execute("select delivered from events where kind='sell'").fetchone()[0])
