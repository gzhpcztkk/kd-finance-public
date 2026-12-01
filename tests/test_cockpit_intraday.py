"""Deterministic tests for derived intraday evidence; no network access."""
from copy import deepcopy
from datetime import datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from a_share_cockpit.market import MarketService, parse_pool
from a_share_cockpit.market_time import apply_time_evidence

SH = ZoneInfo('Asia/Shanghai')
NOW = datetime(2026, 10, 27, 10, 0, tzinfo=SH)


def fixture(now=NOW, directions=(1, 1, -1)):
    cal = {'status':'ok', 'date':'20261027', 'isOpen':True,
           'session':'20261027', 'lastCompletedSession':'20261026'}
    members = []
    for code, price, volume in [('sh600001',11,10), ('sz000001',11,10),
                                ('bj920001',9,10), ('sz300001',10,10), ('sh600002',10,0)]:
        members.append({'code':code, 'price':price, 'previousClose':10, 'volumeLots':volume,
                        'classification':'noTrade' if not volume else 'up' if price>10 else 'down' if price<10 else 'flat',
                        'reason':None, 'asOf':now.isoformat(), 'dataMode':'live', 'stale':False})
    breadth = {'id':'breadth', 'status':'ok', 'dataMode':'live', 'stale':False,
               'asOf':now.isoformat(), 'coverage':{'expected':5,'received':5,'complete':True},
               'rows':[{'up':2,'down':1,'flat':1,'noTrade':1,'missing':0,'total':5,'covered':5,'scope':'all_A_listed'}],
               'constituents':members,
               'universeEvidence':{'exchanges':['SH','SZ','BJ'],'members':5,'listingCutoff':'20261027'}}
    indexes = []
    for code, direction in zip(('sh000001','sz399001','sz399006'), directions):
        indexes.append({'code':code,'kind':'index','price':100+direction,'previousClose':100,
                        'changePct':direction,'asOf':now.isoformat(),'dataMode':'live','stale':False})
    quotes = {'id':'quotes','status':'partial','dataMode':'live','stale':False,
              'rows':indexes,'coverage':{'expected':6,'received':3,'complete':False}}
    data = {'calendar':cal,'components':[breadth,quotes]}
    for key in ('limit_up','limit_down','failed_board'):
        part = parse_pool({'rc':0,'data':{'qdate':'20261027','tc':1,'pool':[{'c':'600001','n':'fixture'}]}},key,'20261027',now)
        apply_time_evidence(part, now, cal)
        data['components'].append(part)
    return data


def apply(data, now=NOW):
    from a_share_cockpit.intraday import apply_intraday_layers
    apply_intraday_layers(data, now)
    return data['intraday']


class IntegrationTests(unittest.TestCase):
    def test_serve_adds_and_revalidates_derived_layers_without_mutating_cache(self):
        clock = [NOW]
        service = MarketService(lambda _:fixture(), now=lambda:clock[0], ttl=300)
        first = service.get()
        self.assertIn('intraday',first)
        self.assertEqual(first['intraday']['label'],'偏强')
        self.assertEqual(first['components'][2]['quoteVerification']['state'],'verified')
        self.assertNotIn('intraday',service._cache)
        clock[0] += timedelta(seconds=121)
        second = service.get(refresh=False)
        self.assertEqual(second['intraday']['state'],'unavailable')
        self.assertEqual(second['components'][2]['rows'][0]['quoteStatus'],'unavailable')

    def test_failed_refresh_retained_rows_cannot_retain_quote_verification(self):
        clock, calls = [NOW], []
        def collector(_):
            data = fixture()
            if calls:
                for part in data['components']:
                    part.update(status='unavailable',dataMode='unavailable',rows=[])
            calls.append(1)
            return data
        service = MarketService(collector,now=lambda:clock[0])
        self.assertEqual(service.get()['intraday']['state'],'ok')
        clock[0] += timedelta(seconds=31)
        value = service.get()
        self.assertEqual(value['intraday']['state'],'unavailable')
        self.assertEqual(value['components'][2]['quoteVerification']['verified'],0)
        self.assertEqual(value['components'][2]['rows'][0]['quoteStatus'],'unavailable')


class IntradayTests(unittest.TestCase):
    def test_extreme_timestamp_fails_closed(self):
        for stamp in ('9999-12-31T23:59:59-23:59', '0001-01-01T00:00:00+23:59'):
            data = fixture()
            data['components'][0]['constituents'][0]['asOf'] = stamp
            self.assertEqual(apply(data)['state'], 'unavailable')

    def test_strong_weak_mixed_and_metrics(self):
        data = fixture()
        value = apply(data)
        self.assertEqual(value['version'],'intraday-breadth-index-v1')
        self.assertEqual((value['state'],value['label']),('ok','偏强'))
        self.assertEqual(value['metrics'],{'up':2,'down':1,'flat':1,'noTrade':1,'total':5,
                                         'breadthRatio':2/3,'indexUp':2,'indexDown':1,'indexFlat':0})
        self.assertEqual(value['asOf'],NOW.isoformat())
        self.assertEqual(value['tradeDate'],'2026-10-27')
        self.assertEqual(apply(fixture(directions=(1,-1,0)))['label'],'信号混合')
        data = fixture(directions=(-1,-1,1))
        for row in data['components'][0]['constituents'][:3]:
            row['price'] = 20-row['price']
            row['classification'] = 'up' if row['price']>10 else 'down'
        data['components'][0]['rows'][0].update(up=1,down=2)
        self.assertEqual(apply(data)['label'],'偏弱')

    def test_exact_freshness_boundary_future_and_cross_component_skew(self):
        for seconds, state in [(120,'ok'),(120.001,'unavailable'),(-0.001,'unavailable')]:
            data = fixture()
            stamp = (NOW-timedelta(seconds=seconds)).isoformat()
            data['components'][0]['constituents'][0]['asOf'] = stamp
            with self.subTest(seconds=seconds):
                value = apply(data)
                self.assertEqual(value['state'],state)
                if state=='ok':
                    self.assertEqual(value['asOf'],stamp)
                    self.assertEqual(value['latestAsOf'],NOW.isoformat())

    def test_session_boundaries_and_holiday(self):
        for clock, state, label in [('09:29:59','closed','非连续交易时段'),
                                    ('09:30:00','ok','偏强'),('11:30:00','ok','偏强'),
                                    ('11:30:01','paused','午间暂停'),('12:59:59','paused','午间暂停'),
                                    ('13:00:00','ok','偏强'),('14:56:59','ok','偏强'),
                                    ('14:57:00','closed','非连续交易时段'),
                                    ('15:00:00','closed','非盘中时段')]:
            now = datetime.fromisoformat('2026-10-27T'+clock).replace(tzinfo=SH)
            with self.subTest(clock=clock):
                value = apply(fixture(now),now)
                self.assertEqual((value['state'],value['label']),(state,label))
                if state!='ok':
                    self.assertIsNone(value['metrics'])
        data = fixture()
        data['calendar'].update(isOpen=False,session='20261026')
        self.assertEqual(apply(data)['state'],'closed')

    def test_calendar_and_next_day_fail_closed(self):
        for key, value in [('status','unavailable'),('date','20261026'),('isOpen',1),('session','20261026')]:
            data = fixture()
            data['calendar'][key] = value
            with self.subTest(key=key):
                self.assertEqual(apply(data)['state'],'unavailable')
        self.assertEqual(apply(fixture(),NOW+timedelta(days=1))['state'],'unavailable')

    def test_breadth_failures(self):
        changes = [lambda b:b.update(dataMode='cached_stale'),
                   lambda b:b.update(status='partial'),
                   lambda b:b['coverage'].update(complete=False),
                   lambda b:b['coverage'].update(expected=True),
                   lambda b:b['rows'][0].update(missing=1),
                   lambda b:b['rows'][0].update(up=3),
                   lambda b:b['rows'][0].update(scope='auction'),
                   lambda b:b['constituents'][0].update(code='sh000001'),
                   lambda b:b['constituents'][0].update(code=b['constituents'][1]['code']),
                   lambda b:b['constituents'][0].update(classification='missing'),
                   lambda b:b['constituents'][0].update(classification='down'),
                   lambda b:b['constituents'][0].update(price=0),
                   lambda b:b['constituents'][0].update(price=float('inf')),
                   lambda b:b['constituents'][0].update(stale=True),
                   lambda b:b['constituents'][0].update(dataMode='cached_stale'),
                   lambda b:b['constituents'][0].update(volumeLots=-1),
                   lambda b:b['universeEvidence'].update(listingCutoff='20261026')]
        for i, change in enumerate(changes):
            data = fixture()
            change(data['components'][0])
            with self.subTest(case=i):
                self.assertEqual(apply(data)['state'],'unavailable')

    def test_zero_denominator(self):
        data = fixture()
        for row in data['components'][0]['constituents']:
            row.update(price=10,classification='noTrade' if row['volumeLots']==0 else 'flat')
        data['components'][0]['rows'][0].update(up=0,down=0,flat=4)
        self.assertEqual(apply(data)['state'],'unavailable')

    def test_exact_half_breadth_is_mixed_and_rounding_tolerance_is_bounded(self):
        data = fixture()
        data['components'][0]['constituents'][0].update(price=10,classification='flat')
        data['components'][0]['rows'][0].update(up=1,flat=2)
        self.assertEqual(apply(data)['label'],'信号混合')
        data = fixture()
        data['components'][1]['rows'][0]['changePct'] += 0.00005
        self.assertEqual(apply(data)['state'],'ok')
        data['components'][1]['rows'][0]['changePct'] += 0.000002
        self.assertEqual(apply(data)['state'],'unavailable')

    def test_duplicate_components_and_malformed_containers_fail_closed(self):
        for key in ('breadth','quotes'):
            data = fixture()
            data['components'].append(deepcopy(next(p for p in data['components'] if p['id']==key)))
            self.assertEqual(apply(data)['state'],'unavailable')
        for value in (None,[],{},'invalid'):
            data = fixture()
            data['components'][0]['coverage'] = value
            self.assertEqual(apply(data)['state'],'unavailable')

    def test_index_identity_price_time_and_component_gates(self):
        changes = [lambda q:q.update(status='unavailable'),lambda q:q.update(status='conflict'),
                   lambda q:q.update(dataMode='cached_stale'),
                   lambda q:q['rows'].pop(),
                   lambda q:q['rows'].append(deepcopy(q['rows'][0])),
                   lambda q:q['rows'][0].update(kind='stock'),
                   lambda q:q['rows'][0].update(price=0),
                   lambda q:q['rows'][0].update(changePct=5),
                   lambda q:q['rows'][0].update(asOf='2026-10-26T10:00:00+08:00'),
                   lambda q:q['rows'][0].update(asOf='2026-10-27T10:00:01+08:00')]
        for i, change in enumerate(changes):
            data = fixture()
            change(data['components'][1])
            with self.subTest(case=i):
                self.assertEqual(apply(data)['state'],'unavailable')
        data = fixture()
        data['components'][1]['rows'].append({'code':'sh603919','kind':'stock','dataMode':'historical','stale':True})
        data['components'][1].update(dataMode='snapshot_unverified',stale=True)
        self.assertEqual(apply(data)['state'],'ok')

    def test_pool_preserves_originals_and_rebuilds_evidence(self):
        data = fixture()
        before = deepcopy(data['components'][2])
        apply(data)
        pool = data['components'][2]
        self.assertEqual(pool['quoteVerification'],{'state':'verified','expected':1,'verified':1,
                                                   'minTime':NOW.isoformat(),'maxTime':NOW.isoformat()})
        self.assertEqual(pool['rows'][0]['quoteAsOf'],NOW.isoformat())
        for key in ('asOf','total','dataMode','timeEvidence','coverage'):
            self.assertEqual(pool[key],before[key])
        apply(data,NOW+timedelta(seconds=121))
        self.assertEqual(pool['quoteVerification']['state'],'unavailable')
        self.assertIsNone(pool['rows'][0]['quoteAsOf'])

    def test_partial_stale_duplicate_empty_and_no_trade_pools(self):
        data = fixture()
        data['components'][2]['coverage'].update(expected=2,complete=False)
        data['components'][2].update(total=2,status='partial')
        apply(data)
        self.assertEqual(data['components'][2]['quoteVerification']['state'],'partial')
        for mode in ('cached_stale','unavailable','historical_daily'):
            data = fixture()
            data['components'][2]['dataMode'] = mode
            apply(data)
            self.assertEqual(data['components'][2]['quoteVerification']['verified'],0)
        data = fixture()
        data['components'][2]['rows'] *= 2
        apply(data)
        self.assertEqual(data['components'][2]['quoteVerification']['state'],'unavailable')
        data = fixture()
        data['components'][2].update(rows=[],total=0,coverage={'expected':0,'received':0,'complete':True})
        apply(data)
        self.assertEqual(data['components'][2]['quoteVerification'],{'state':'unavailable','expected':0,'verified':0,'minTime':None,'maxTime':None})
        data = fixture()
        data['components'][2]['rows'][0]['code']='600002'
        apply(data)
        self.assertEqual(data['components'][2]['rows'][0]['quoteStatus'],'unavailable')

    def test_pool_verification_not_dependent_on_overall_breadth_completeness(self):
        data = fixture()
        data['components'][0].update(status='partial',dataMode='snapshot_unverified')
        data['components'][0]['coverage'].update(complete=False,received=4)
        data['components'][0]['constituents'][-1].update(classification='missing',asOf=None)
        self.assertEqual(apply(data)['state'],'unavailable')
        self.assertEqual(data['components'][2]['quoteVerification']['state'],'verified')

    def test_partial_member_pool_and_wrong_date_have_no_full_verification(self):
        data = fixture()
        pool = data['components'][2]
        pool['rows'].append({'code':'600002','name':'noTrade'})
        pool.update(total=2,coverage={'expected':2,'received':2,'complete':True})
        apply(data)
        self.assertEqual(pool['quoteVerification']['state'],'partial')
        self.assertEqual(pool['quoteVerification']['verified'],1)
        self.assertEqual(pool['rows'][1]['quoteStatus'],'unavailable')
        pool['asOf']='20261026'
        apply(data)
        self.assertEqual(pool['quoteVerification']['verified'],0)

    def test_pool_symbol_uses_constituent_identity_not_speculative_exchange(self):
        data = fixture()
        data['components'][2]['rows'][0]['code']='920001'
        apply(data)
        self.assertEqual(data['components'][2]['rows'][0]['quoteStatus'],'verified')
        data['components'][0]['constituents'].append(deepcopy(data['components'][0]['constituents'][2]))
        apply(data)
        self.assertEqual(data['components'][2]['rows'][0]['quoteStatus'],'unavailable')

    def test_pool_malformed_counts_cannot_claim_full_verification(self):
        for key, value in [('expected',True),('received',True),('expected',None),('received',2),('complete',False)]:
            data = fixture()
            data['components'][2]['coverage'][key] = value
            apply(data)
            self.assertEqual(data['components'][2]['quoteVerification']['state'],'partial')


if __name__ == '__main__':
    unittest.main()
