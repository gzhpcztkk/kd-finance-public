"""Complete listed-universe and timestamp-preserving breadth tests."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

NOW=datetime(2026,10,25,16,tzinfo=ZoneInfo('Asia/Shanghai'))
CAL={'status':'ok','date':'20261025','isOpen':False,'session':'20261023','lastCompletedSession':'20261023'}

def quote(code,price=11,previous=10,volume=100,stamp='20261023150000'):
    fields=['']*50
    fields[2],fields[3],fields[4],fields[6],fields[30]=code[2:],str(price),str(previous),str(volume),stamp
    return 'v_'+code+'="'+'~'.join(fields)+'";'

class BreadthTests(unittest.TestCase):
    def test_partial_cache_rechecks_each_quote_without_upgrading_coverage(self):
        from datetime import timedelta
        from a_share_cockpit.market import MarketService
        from a_share_cockpit.breadth import summarize
        clock=[NOW.replace(day=23,hour=10,minute=0,second=0)]
        cal={**CAL,'date':'20261023','isOpen':True,'lastCompletedSession':'20261022'}
        service=MarketService(lambda now:{'calendar':cal,'components':[summarize(['sh600000','sz000001'],[quote('sh600000',stamp='20261023095810')],now,cal)]},now=lambda:clock[0])
        first=service.get()['components'][0]
        self.assertEqual(first['constituents'][0]['dataMode'],'live')
        clock[0]+=timedelta(seconds=20)
        later=service.get(refresh=False)['components'][0]
        self.assertNotEqual(later['constituents'][0]['dataMode'],'live')
        self.assertTrue(later['constituents'][0]['stale'])
        self.assertEqual(later['status'],'partial')
        self.assertFalse(later['coverage']['complete'])

    def test_listing_envelope_rejects_truncation_before_rows_are_counted(self):
        from a_share_cockpit import breadth
        good={'code':0,'data':{'fields':['ts_code','list_date'],'items':[['600000.SH','20000101']]}}
        self.assertEqual(len(breadth.validated_listing(good,'SSE')),1)
        for bad in ({**good,'has_more':True},{**good,'data':{**good['data'],'total':999}},{**good,'code':-1},{**good,'data':{'fields':['ts_code','ts_code'],'items':[['600000.SH','600000.SH']]}}):
            with self.assertRaises(ValueError):breadth.validated_listing(bad,'SSE')

    def test_failure_cache_invalidates_each_constituent_and_retains_evidence(self):
        from datetime import timedelta
        from a_share_cockpit.market import MarketService,component
        from a_share_cockpit.breadth import summarize
        clock=[NOW];calls=[]
        def collect(now):
            first=not calls;calls.append(now)
            return {'calendar':CAL,'components':[summarize(['sh600000'],[quote('sh600000')],now,CAL) if first else component('breadth',now,error='SOURCE_FAILED')]}
        service=MarketService(collect,now=lambda:clock[0]);first=service.get()
        clock[0]+=timedelta(seconds=31)
        for part in (service.get(refresh=False)['components'][0],service.get()['components'][0]):
            self.assertEqual(part['dataMode'],'cached_stale')
            self.assertEqual(part['constituents'][0]['dataMode'],'cached_stale')
            self.assertTrue(part['constituents'][0]['stale'])
            self.assertEqual(part['timeEvidence'],first['components'][0]['timeEvidence'])

    def test_collector_uses_full_listing_and_preserves_time_evidence(self):
        from unittest.mock import patch
        from a_share_cockpit import market
        days=[{'exchange':'SSE','cal_date':d,'is_open':int(d=='20261023')} for d in ('20261023','20261024','20261025')]
        calls=[]
        def source(kind,now,day='',**kwargs):
            calls.append((kind,day))
            if kind=='calendar':return {'rows':days,'completedAt':NOW.isoformat(),'fetchedAt':NOW.isoformat()}
            if kind=='breadth_full':return {'codes':['sh600000'],'batches':[quote('sh600000')],'fetchedAt':NOW.isoformat()}
            if kind=='industry_dated':return {'id':'industry','status':'partial','rows':[],'asOf':'20261023','dataMode':'daily_close','timeEvidence':{'precision':'trading_day','value':'20261023','field':'trade_date','basis':'published_daily_dataset'}}
            return {'error':'SOURCE_FAILED'}
        with patch.object(market,'worker',side_effect=source): result=market.collect_market(NOW)
        self.assertIn(('breadth_full','20261023'),calls)
        self.assertIn(('industry_dated','20261023'),calls)
        b=next(c for c in result['components'] if c['id']=='breadth')
        self.assertEqual(b['dataMode'],'latest_close')
        self.assertEqual(b['coverage']['received'],1)

    def test_eastmoney_listing_requires_date_for_traded_rows(self):
        from unittest.mock import patch
        from a_share_cockpit.breadth import eastmoney_listed_codes
        dated = {'f12':'920085', 'f13':0, 'f26':20261106, 'f2':39.25, 'f5':100}
        empty = {'f12':'688827', 'f13':1, 'f26':'-', 'f2':'-', 'f5':'-'}
        with patch('data_sources.eastmoney_breadth_client._fetch_page') as fetch:
            fetch.return_value = {'data':{'total':2, 'diff':[dated, empty]}}
            self.assertEqual(eastmoney_listed_codes('20261106'), ['bj920085'])
            empty['f5'] = 1
            with self.assertRaises(ValueError):
                eastmoney_listed_codes('20261106')

    def test_full_universe_includes_three_exchanges_not_auction(self):
        from a_share_cockpit import breadth
        rows=[{'ts_code':'600000.SH','list_date':'20000101'}, {'ts_code':'000001.SZ','list_date':'20000101'}, {'ts_code':'920001.BJ','list_date':'20200101'}]
        self.assertEqual(breadth.listed_codes(rows,'20261023'),['sh600000','sz000001','bj920001'])
        with self.assertRaises(ValueError): breadth.listed_codes(rows+[rows[0]],'20261023')

    def test_all_rows_reconcile_and_no_trade_is_not_flat(self):
        from a_share_cockpit import breadth
        codes=['sh600000','sz000001','bj920001','sz000002']
        raw=quote(codes[0])+quote(codes[1],9)+quote(codes[2],10)+quote(codes[3],10,volume=0)
        part=breadth.summarize(codes,[raw],NOW,CAL)
        self.assertEqual(part['coverage'],{'expected':4,'received':4,'complete':True})
        self.assertEqual(part['dataMode'],'latest_close')
        row=part['rows'][0]
        self.assertEqual([row[k] for k in ('up','down','flat','noTrade','missing')],[1,1,1,1,0])
        self.assertEqual(len(part['constituents']),4)
        self.assertEqual(part['timeEvidence']['field'],'Tencent[30]')

    def test_missing_future_wrong_identity_and_duplicate_never_complete(self):
        from a_share_cockpit import breadth
        codes=['sh600000','sz000001']
        for raw in (quote(codes[0]),quote(codes[0])+quote(codes[1],stamp='20261026100000'),quote(codes[0])+quote(codes[1]).replace('~000001~','~999999~'),quote(codes[0])+quote(codes[0])):
            with self.subTest(raw=raw):
                part=breadth.summarize(codes,[raw],NOW,CAL)
                self.assertFalse(part['coverage']['complete'])
                self.assertIn(part['status'],('partial','unavailable'))

    def test_mixed_dates_excluded_not_silently_current(self):
        from a_share_cockpit import breadth
        part=breadth.summarize(['sh600000','sz000001'],[quote('sh600000')+quote('sz000001',stamp='20261022150000')],NOW,CAL)
        self.assertEqual(part['rows'][0]['missing'],1)
        self.assertNotEqual(part['dataMode'],'latest_close')

    def test_broken_calendar_cannot_certify_full_breadth(self):
        from a_share_cockpit import breadth
        part=breadth.summarize(['sh600000'],[quote('sh600000')],NOW,{})
        self.assertNotEqual(part['dataMode'],'latest_close')
        self.assertFalse(part['coverage']['complete'])
