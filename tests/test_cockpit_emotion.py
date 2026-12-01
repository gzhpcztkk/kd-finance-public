"""Synthetic fixtures: no production data or strategy-performance claims."""
import copy
import importlib
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

try:
    emotion = importlib.import_module('data_sources.cockpit_emotion')
except ModuleNotFoundError:
    emotion = None

DAY = '20261026'
CODES = ['000001.SZ', '300001.SZ', '688001.SH', '920001.BJ', '600001.SH', '600002.SH']


def fixture():
    master = [dict(ts_code=c, list_date='20200101', delist_date=None, list_status='L') for c in CODES]
    daily = [dict(ts_code=c, trade_date=DAY, close=11, pre_close=10, high=11, low=10, vol=100, pct_chg=10) for c in CODES]
    limits = [dict(ts_code=c, trade_date=DAY, up_limit=11, down_limit=9) for c in CODES]
    ladder = [dict(ts_code=c, trade_date=DAY, limit='U', limit_times=i + 1) for i, c in enumerate(CODES)]
    return dict(day=DAY, master=master, daily=daily, limits=limits, st=[], suspensions=[], pools=ladder)


def synthetic_query(calls, *, malformed=None, conflict=False):
    def query(api, params, fields, deadline):
        calls.append((api, dict(params), deadline))
        f = fixture()
        dates = ['20261021', '20261022', '20261023', '20261026', '20261027']
        if api == 'trade_cal':
            end = int(params['end_date'][-2:])
            rows = [dict(exchange='SSE', cal_date=f'202610{i}', is_open=int(f'202610{i}' in dates)) for i in range(21, end + 1)]
        elif api == 'stock_basic':
            if params['list_status'] == 'P': return dict(code=0, data=dict(fields=[], items=[]))
            rows = f['master'] if params['list_status'] == 'L' else []
        elif api in ('daily', 'stk_limit'):
            rows = [dict(r, trade_date=params['trade_date']) for r in f['daily' if api == 'daily' else 'limits']]
        elif api == 'stock_st':
            rows = [dict(ts_code=CODES[0], trade_date=d) for d in dates if params['start_date'] <= d <= params['end_date']]
        elif api == 'limit_list_d':
            rows = [dict(r, trade_date=d) for d in dates if params['start_date'] <= d <= params['end_date'] for r in f['pools'][2 if conflict else 1:]]
        elif api == 'suspend_d': rows = []
        if malformed and api == malformed:
            rows = [dict(r, trade_date='20261020') for r in rows]
        names = fields.split(',')
        return dict(code=0, data=dict(fields=names, items=[[r.get(k) for k in names] for r in rows]))
    return query


class CacheIntegrationTest(unittest.TestCase):
    def test_latest_suspension_proof_is_not_protected_as_old_evidence(self):
        from data_sources.cockpit_emotion_cache import ComponentCache
        original=synthetic_query([]);code=CODES[1];protected=[]
        protect=ComponentCache.protect
        def capture(cache,key):
            protected.append(key)
            return protect(cache,key)
        def query(api,params,fields,deadline):
            if api=='daily' and params.get('trade_date')=='20261023':raise emotion.DataError('TIMEOUT')
            if api=='suspend_d' and params.get('ts_code'):
                return dict(code=0,data=dict(fields=[],items=[]))
            if api=='tencent_unadjusted':
                return dict(code=0,data=dict(fields=fields.split(','),items=[[code,'20261023',11,11,10],[code,DAY,9.9,11,9.9]]))
            p=original(api,params,fields,deadline);names=p['data']['fields']
            rows=[dict(zip(names,r)) for r in p['data']['items']]
            for r in rows:
                if r.get('ts_code')==code and r.get('trade_date')==DAY:
                    if api=='daily':r.update(close=9.9,pre_close=11,high=11,low=9.9,pct_chg=-10)
                    if api=='stk_limit':r.update(up_limit=12.1,down_limit=9.9)
            if api=='limit_list_d':rows=[r for r in rows if not(r['ts_code']==code and r['trade_date']==DAY)]
            p['data']['items']=[[r.get(k) for k in names] for r in rows];return p
        with patch.object(ComponentCache,'protect',capture):r=self.run_cached(query=query)
        self.assertEqual(r['data']['days'][-1]['downVerifiedCodes'],['sz300001'])
        self.assertFalse(any(k['api']=='suspend_d' and k['params'].get('ts_code')==code for k in protected))

    def test_latest_73_omissions_do_not_evict_base_or_starve_old_down_proofs(self):
        original=synthetic_query([]); latest_codes=[f'{100+i:06d}.SZ' for i in range(73)]
        down_code='600100.SH'; calls=[]; latest_day='20261027'
        self.now=self.now.replace(day=27)
        def query(api,params,fields,deadline):
            calls.append((api,dict(params)))
            if api=='tencent_unadjusted':
                code=params['ts_code']; current=11 if code in latest_codes else 9
                rows=[dict(ts_code=code,trade_date=params['previous_date'],close=10,high=10,low=9),
                      dict(ts_code=code,trade_date=params['trade_date'],close=current,high=current,low=9)]
            elif api=='suspend_d' and 'ts_code' in params:rows=[]
            else:
                p=original(api,params,fields,deadline);names=p['data']['fields']
                if api=='stock_basic' and params['list_status']=='P':return p
                rows=[dict(zip(names,r)) for r in p['data']['items']]
                if api=='stock_basic' and params['list_status']=='L':
                    rows += [dict(ts_code=c,list_date='20200101',delist_date=None,list_status='L') for c in latest_codes+[down_code]]
                if api=='daily':
                    for code in latest_codes+[down_code]:
                        close=9 if code==down_code else 11 if params['trade_date']==latest_day else 10
                        rows.append(dict(ts_code=code,trade_date=params['trade_date'],open=10,close=close,pre_close=10,high=close,low=9,vol=100,pct_chg=-10 if close==9 else 10 if close==11 else 0))
                if api=='stk_limit':
                    rows += [dict(ts_code=c,trade_date=params['trade_date'],up_limit=11,down_limit=9) for c in latest_codes+[down_code]]
            names=fields.split(',')
            return dict(code=0,data=dict(fields=names,items=[[r.get(k) for k in names] for r in rows]))
        first=None
        for iteration in range(6):
            calls.clear();r=self.run_cached(query=query,now=self.now+timedelta(seconds=iteration))
            self.assertEqual(len(r['data']['days']),3)
            self.assertTrue(all(d['complete'] for d in r['data']['days'][:-1]))
            self.assertLessEqual(sum(api=='tencent_unadjusted' for api,_ in calls),12)
            if iteration:
                self.assertFalse(any(api in ('daily','stk_limit','stock_basic','stock_st','trade_cal') for api,_ in calls))
                self.assertFalse(any(api=='tencent_unadjusted' and p['trade_date']!=latest_day for api,p in calls))
            else:first=len(r['data']['days'][-1]['upVerified'])
            self.assertLessEqual(len(list(self.root.glob('*.json'))),64)
        self.assertGreater(len(r['data']['days'][-1]['upVerified']),first)

    def test_open_evidence_survives_conflicting_reported_close_return(self):
        f=fixture();previous=emotion.summarize_day(**f)
        for row in f['daily']:row['open']=row['pre_close']
        f['daily'][-1]['pct_chg']=90
        d=emotion.attach_basket(emotion.summarize_day(**f),previous)
        self.assertIn('RETURN_PRICE_CONFLICT',d['gaps'])
        self.assertFalse(d['complete'])
        self.assertEqual(d['t1Premium']['openMean'],0)
        self.assertIsNone(d['t1Premium']['closeMean'])
        self.assertEqual(d['t1Premium']['sampleCount'],5)
        self.assertEqual(d['t1Premium']['missingCount'],1)

    def test_missing_day_and_latest_empty_preserve_expected_calendar_without_completion(self):
        for missing_day in ('20261023', DAY):
            calls=[]; original=synthetic_query(calls)
            def query(api,params,fields,deadline):
                p=original(api,params,fields,deadline)
                if api=='daily' and params.get('trade_date')==missing_day:p['data']['items']=[]
                return p
            r=emotion.run(now=datetime(2026,10,26,17,tzinfo=ZoneInfo('Asia/Shanghai')),query=query)
            self.assertEqual(r['status'],'partial')
            self.assertEqual(r['data']['expectedDates'],['2026-10-22','2026-10-23','2026-10-26'])
            self.assertFalse(r['provenance']['complete'])
            self.assertEqual(len(r['data']['days']),2)

    def test_dated_empty_pool_preserves_conflicts_and_timeout_is_unavailable_not_zero(self):
        for timeout in (True,False):
            original=synthetic_query([])
            def query(api,params,fields,deadline):
                if api=='limit_list_d' and 'trade_date' in params:
                    if timeout:raise emotion.DataError('TIMEOUT')
                    return dict(code=0,data=dict(fields=[],items=[]))
                p=original(api,params,fields,deadline)
                if api=='limit_list_d':p['data']['items']=[]
                return p
            r=emotion.run(now=datetime(2026,10,26,17,tzinfo=ZoneInfo('Asia/Shanghai')),query=query)
            d=r['data']['days'][-1]
            self.assertEqual(r['status'],'partial')
            self.assertEqual(d['supplierU'],None if timeout else 0)
            self.assertIn('LADDER_UNAVAILABLE' if timeout else 'UP_POOL_CONFLICT',d['gaps'])

    def test_range_omission_requires_dated_pool_query(self):
        calls=[]; original=synthetic_query(calls)
        def query(api, params, fields, deadline):
            if api == 'limit_list_d' and 'trade_date' in params:
                p=original(api, dict(start_date=params['trade_date'],end_date=params['trade_date']), fields, deadline)
                return p
            p=original(api,params,fields,deadline)
            if api == 'limit_list_d':
                idx=p['data']['fields'].index('trade_date')
                p['data']['items']=[r for r in p['data']['items'] if r[idx] != DAY]
            return p
        result=emotion.run(now=datetime(2026,10,26,17,tzinfo=ZoneInfo('Asia/Shanghai')),query=query)
        self.assertEqual(result['status'],'ok')

    def test_optional_t1_uses_preselected_basket_and_preserves_base_on_missing_open(self):
        f=fixture(); previous=emotion.summarize_day(**f)
        for row in f['daily']: row['open']=row['pre_close']
        current=emotion.summarize_day(**f)
        d=emotion.attach_basket(current,previous)
        premium=d.get('t1Premium')
        self.assertIsNotNone(premium)
        self.assertEqual([r['code'] for r in premium['samples']],[r['code'] for r in d['basket']])
        self.assertEqual(premium['openMean'],0)
        self.assertAlmostEqual(premium['closeMean'],d['coreReturn'])
        self.assertEqual(premium['missingCount'],0)
        f['daily'][-1]['open']=None
        d=emotion.attach_basket(emotion.summarize_day(**f),previous)
        self.assertTrue(d['complete'])
        self.assertIsNone(d['t1Premium']['openMean'])
        self.assertEqual(d['t1Premium']['missingCount'],1)
        d=emotion.attach_basket(current,None)
        self.assertEqual(d['t1Premium']['sampleCount'],0)
        self.assertIsNone(d['t1Premium']['openMean'])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'cache'
        self.now = datetime(2026, 10, 26, 17, tzinfo=ZoneInfo('Asia/Shanghai'))
        self.calls = []
        self.query = synthetic_query(self.calls)

    def run_cached(self, **kwargs):
        return emotion.run(now=kwargs.pop('now', self.now), query=kwargs.pop('query', self.query), cache_dir=self.root, **kwargs)

    def test_missing_pool_member_only_reconciles_after_independent_exact_prices(self):
        original=synthetic_query(self.calls)
        def query(api,params,fields,deadline):
            if api=='tencent_unadjusted':
                rows=[[CODES[1],'20261023',11,11,10],[CODES[1],DAY,9.9,11,9.9]]
                return dict(code=0,data=dict(fields=fields.split(','),items=rows))
            p=original(api,params,fields,deadline); names=p['data']['fields']
            rows=[dict(zip(names,r)) for r in p['data']['items']]
            for r in rows:
                if r.get('ts_code')==CODES[1] and r.get('trade_date')==DAY:
                    if api=='daily':r.update(close=9.9,pre_close=11,high=11,low=9.9,pct_chg=-10)
                    if api=='stk_limit':r.update(up_limit=12.1,down_limit=9.9)
            if api=='limit_list_d':rows=[r for r in rows if not(r['ts_code']==CODES[1] and r['trade_date']==DAY)]
            p['data']['items']=[[r.get(k) for k in names] for r in rows];return p
        result=self.run_cached(query=query)
        self.assertEqual(result['status'],'ok')
        d=result['data']['days'][-1]
        self.assertEqual((d['supplierD'],d['limitDown']),(0,1))
        self.assertEqual(d['downVerifiedCodes'],['sz300001'])

    def test_affirmative_prior_halt_cannot_fall_back_to_a_bar_on_that_day(self):
        original = synthetic_query(self.calls); code = CODES[1]
        cases = [([], False), ([dict(ts_code=code,trade_date='20261023',suspend_type='R',suspend_timing=None)], False), ([], True)]
        for history_halts, previous_missing in cases:
            with self.subTest(history_halts=history_halts, previous_missing=previous_missing):
                def query(api,params,fields,deadline):
                    if previous_missing and api == 'daily' and params.get('trade_date') == '20261023':
                        raise emotion.DataError('SOURCE_UNAVAILABLE')
                    if api == 'tencent_unadjusted':
                        return dict(code=0,data=dict(fields=fields.split(','),items=[
                            [code,'20261023',11,11,10],[code,DAY,9.9,11,9.9]]))
                    payload=original(api,params,fields,deadline); names=payload['data']['fields']
                    rows=[dict(zip(names,r)) for r in payload['data']['items']]
                    if api == 'suspend_d':
                        if params.get('ts_code') == code:
                            if not history_halts:return dict(code=0,data=dict(fields=[],items=[]))
                            rows=history_halts
                        else:rows=[dict(ts_code=code,trade_date='20261023',suspend_type='S',suspend_timing=None)]
                    for r in rows:
                        if r.get('ts_code') != code:continue
                        if api=='daily' and r.get('trade_date')=='20261023':r.update(close=11,pre_close=11,high=0,low=0,vol=0,pct_chg=0)
                        if r.get('trade_date')==DAY:
                            if api=='daily':r.update(close=9.9,pre_close=11,high=11,low=9.9,pct_chg=-10)
                            if api=='stk_limit':r.update(up_limit=12.1,down_limit=9.9)
                    if api=='limit_list_d':rows=[r for r in rows if not(r['ts_code']==code and r['trade_date'] in ('20261023',DAY))]
                    payload['data']['items']=[[r.get(k) for k in names] for r in rows];return payload
                result=emotion.run(now=self.now,query=query)
                latest=result['data']['days'][-1]
                if not previous_missing:self.assertEqual(result['data']['days'][-2]['suspended'],1)
                self.assertIn('DOWN_POOL_CONFLICT',latest['gaps'])
                self.assertEqual(latest['downVerifiedCodes'],[])

    def test_old_halt_proof_is_rejected_when_refreshed_range_says_resume(self):
        original = synthetic_query(self.calls); code=CODES[1]; phase=[0]
        self.now=self.now.replace(day=27)
        def query(api,params,fields,deadline):
            if api=='daily' and params.get('trade_date')=='20261023':
                raise emotion.DataError('SOURCE_UNAVAILABLE')
            if api=='tencent_unadjusted':
                return dict(code=0,data=dict(fields=fields.split(','),items=[
                    [code,'20261022',11,11,10],[code,'20261026',9.9,11,9.9]]))
            payload=original(api,params,fields,deadline);names=payload['data']['fields']
            rows=[dict(zip(names,r)) for r in payload['data']['items']]
            if api=='suspend_d':
                rows=[dict(ts_code=code,trade_date='20261023',suspend_type='S' if phase[0]==0 else 'R',suspend_timing=None)]
            for r in rows:
                if r.get('ts_code')==code and r.get('trade_date')=='20261026':
                    if api=='daily':r.update(close=9.9,pre_close=11,high=11,low=9.9,pct_chg=-10)
                    if api=='stk_limit':r.update(up_limit=12.1,down_limit=9.9)
            if api=='limit_list_d':rows=[r for r in rows if not(r['ts_code']==code and r['trade_date']=='20261026')]
            payload['data']['items']=[[r.get(k) for k in names] for r in rows];return payload
        initial=self.run_cached(query=query)
        day=next(d for d in initial['data']['days'] if d['date']=='2026-10-26')
        self.assertEqual(day['downVerifiedCodes'],['sz300001'])
        self.assertNotIn('DOWN_POOL_CONFLICT',day['gaps'])
        phase[0]=1
        refreshed=self.run_cached(query=query,now=self.now+timedelta(seconds=301))
        day=next(d for d in refreshed['data']['days'] if d['date']=='2026-10-26')
        self.assertIn('DOWN_POOL_CONFLICT',day['gaps'])
        self.assertEqual(day['downVerifiedCodes'],[])

    def test_cached_exception_checks_do_not_starve_older_dates(self):
        original = synthetic_query(self.calls)
        omitted = ['000100.SZ', '000101.SZ', '000102.SZ', '000103.SZ']
        external = []
        def query(api, params, fields, deadline):
            if api == 'suspend_d' and params.get('ts_code'):
                return dict(code=0, data=dict(fields=[], items=[]))
            if api == 'tencent_unadjusted':
                external.append((params['trade_date'], params['ts_code']))
                rows = [dict(ts_code=params['ts_code'], trade_date=params['previous_date'], close=10, high=10, low=9),
                        dict(ts_code=params['ts_code'], trade_date=params['trade_date'], close=9, high=10, low=9)]
            else:
                payload = original(api, params, fields, deadline)
                names = payload['data']['fields']
                rows = [dict(zip(names, row)) for row in payload['data']['items']]
                if api == 'stock_basic' and params['list_status'] == 'P': return payload
                if api == 'stock_basic' and params['list_status'] == 'L':
                    rows += [dict(ts_code=c, list_date='20200101', delist_date=None, list_status='L') for c in omitted]
                if api == 'daily':
                    rows += [dict(ts_code=c, trade_date=params['trade_date'], close=9, pre_close=10, high=10, low=9, vol=100, pct_chg=-10) for c in omitted]
                if api == 'stk_limit':
                    rows += [dict(ts_code=c, trade_date=params['trade_date'], up_limit=11, down_limit=9) for c in omitted]
            names = fields.split(',')
            return dict(code=0, data=dict(fields=names, items=[[r.get(k) for k in names] for r in rows]))
        self.now = self.now.replace(day=27)
        first = self.run_cached(query=query)
        self.assertEqual(first['status'], 'partial')
        # Oldest date also needs four dated suspension lookups; all twelve
        # external calls remain bounded, with eight price proofs this round.
        self.assertEqual(len(external), 8)
        external.clear()
        second = self.run_cached(query=query)
        self.assertEqual(second['status'], 'ok')
        self.assertEqual(len(external), 8)
        self.assertEqual({date for date, _ in external}, {'20261026','20261027'})
        external.clear()
        self.assertEqual(self.run_cached(query=query)['status'], 'ok')
        self.assertEqual(external, [])
        # Older completed-day proof has the same bounded lifetime as its daily
        # facts; only the newest day refreshes after the five-minute boundary.
        result = self.run_cached(query=query, now=self.now+timedelta(seconds=301))
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(external), 4)
        self.assertEqual({date for date, _ in external}, {'20261027'})
        import json
        for path in self.root.glob('*.json'):
            cached = json.loads(path.read_text())
            if cached['key']['api'] == 'daily' and cached['key']['params'].get('trade_date') == '20261023':
                table = cached['value']['payload']['data']; names = table['fields']
                for row in table['items']:
                    if row[names.index('ts_code')] == omitted[0]: row[names.index('high')] = 9.99
                path.write_text(json.dumps(cached))
        external.clear()
        changed = self.run_cached(query=query, now=self.now+timedelta(seconds=302))
        day = next(d for d in changed['data']['days'] if d['date']=='2026-10-23')
        self.assertIn('DOWN_POOL_CONFLICT', day['gaps'])
        self.assertNotIn('sz000100', day['downVerifiedCodes'])
        self.assertEqual(external, [('20261023','000100.SZ')])

    def test_missing_up_pool_member_keeps_raw_count_and_verified_height(self):
        original = synthetic_query(self.calls)
        code = CODES[1]
        def query(api, params, fields, deadline):
            if api == 'tencent_unadjusted':
                rows = [dict(ts_code=code, trade_date=d, close=c, high=c, low=p)
                        for d, c, p in [('20261022',10,10), ('20261023',11,10), ('20261026',12.1,11)]]
                return dict(code=0, data=dict(fields=fields.split(','),items=[[r[k] for k in fields.split(',')] for r in rows]))
            payload = original(api, params, fields, deadline)
            names = payload['data']['fields']; rows = [dict(zip(names,r)) for r in payload['data']['items']]
            for r in rows:
                if r.get('ts_code') != code: continue
                day = r.get('trade_date')
                if api == 'daily' and day in ('20261022', '20261023', '20261026'):
                    c,p = {'20261022':(10,10),'20261023':(11,10),'20261026':(12.1,11)}[day]
                    r.update(close=c, pre_close=p, high=c, low=p, pct_chg=(c/p-1)*100)
                if api == 'stk_limit' and day == '20261026': r.update(up_limit=12.1,down_limit=9.9)
            if api == 'limit_list_d': rows = [r for r in rows if not(r['ts_code']==code and r['trade_date'] in ('20261022','20261026'))]
            payload['data']['items'] = [[r.get(k) for k in names] for r in rows]
            return payload
        result = self.run_cached(query=query)
        self.assertEqual(result['status'], 'ok')
        day = result['data']['days'][-1]
        self.assertEqual(day['supplierU']+1, day['limitUp'])
        self.assertEqual(day['upVerified'], [dict(code='sz300001',height=2)])
        self.assertIn(dict(code='sz300001',height=2), day['ladder'])

    def test_missing_up_three_board_chain_accepts_four_exact_bars(self):
        original = synthetic_query(self.calls); code = CODES[1]
        history = [('20261021',10,10),('20261022',11,10),('20261023',12.1,11),('20261026',13.31,12.1)]
        def query(api, params, fields, deadline):
            if api == 'tencent_unadjusted':
                rows = [dict(ts_code=code,trade_date=d,close=c,high=c,low=p) for d,c,p in history]
                return dict(code=0,data=dict(fields=fields.split(','),items=[[r[k] for k in fields.split(',')] for r in rows]))
            payload = original(api,params,fields,deadline); names = payload['data']['fields']
            rows = [dict(zip(names,r)) for r in payload['data']['items']]
            for r in rows:
                if r.get('ts_code') != code: continue
                for d,c,p in history:
                    if r.get('trade_date') != d: continue
                    if api == 'daily': r.update(close=c,pre_close=p,high=c,low=p,pct_chg=(c/p-1)*100)
                    if api == 'stk_limit': r.update(up_limit=11 if d=='20261021' else c,down_limit=p*.9)
            if api == 'limit_list_d': rows = [r for r in rows if not(r['ts_code']==code and r['trade_date'] in ('20261021','20261026'))]
            payload['data']['items']=[[r.get(k) for k in names] for r in rows];return payload
        result = self.run_cached(query=query)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['data']['days'][-1]['upVerified'],[dict(code='sz300001',height=3)])

    def test_one_day_more_than_twelve_omissions_can_progress_across_refreshes(self):
        self.now = self.now.replace(day=27); original = synthetic_query(self.calls)
        omitted = [f'{100+i:06d}.SZ' for i in range(13)]; external=[]
        def query(api,params,fields,deadline):
            if api == 'tencent_unadjusted':
                external.append(params['ts_code'])
                rows=[dict(ts_code=params['ts_code'],trade_date='20261026',close=10,high=10,low=9),
                      dict(ts_code=params['ts_code'],trade_date='20261027',close=9,high=10,low=9)]
            else:
                payload=original(api,params,fields,deadline);names=payload['data']['fields']
                if api=='stock_basic' and params['list_status']=='P':return payload
                rows=[dict(zip(names,r)) for r in payload['data']['items']]
                if api=='stock_basic' and params['list_status']=='L':
                    rows += [dict(ts_code=c,list_date='20200101',delist_date=None,list_status='L') for c in omitted]
                if api=='daily':
                    latest=params['trade_date']=='20261027'
                    rows += [dict(ts_code=c,trade_date=params['trade_date'],close=9 if latest else 10,pre_close=10,high=10,low=9,vol=100,pct_chg=-10 if latest else 0) for c in omitted]
                if api=='stk_limit':rows += [dict(ts_code=c,trade_date=params['trade_date'],up_limit=11,down_limit=9) for c in omitted]
            names=fields.split(',');return dict(code=0,data=dict(fields=names,items=[[r.get(k) for k in names] for r in rows]))
        self.assertEqual(self.run_cached(query=query)['status'],'partial')
        self.assertEqual(len(external),12);external.clear()
        result=self.run_cached(query=query)
        self.assertEqual(result['status'],'ok');self.assertEqual(len(external),1)
        self.assertEqual(len(result['data']['days'][-1]['downVerifiedCodes']),13)

    def test_oldest_day_resumption_checks_halts_outside_prepared_window(self):
        self.now = self.now.replace(day=27)
        original = synthetic_query(self.calls)
        code = CODES[1]
        def query(api, params, fields, deadline):
            if api == 'tencent_unadjusted':
                rows = [[code,'20261020',11,11,10],[code,'20261022',9.9,11,9.9]]
                return dict(code=0,data=dict(fields=fields.split(','),items=rows))
            payload = original(api,params,fields,deadline); names = payload['data']['fields']
            rows = [dict(zip(names,r)) for r in payload['data']['items']]
            if api == 'trade_cal': rows.insert(0,dict(exchange='SSE',cal_date='20261020',is_open=1))
            if api == 'suspend_d' and params.get('ts_code') == code:
                rows = [dict(ts_code=code,trade_date='20261021',suspend_type='S',suspend_timing=None)]
            for r in rows:
                if r.get('ts_code') == code and r.get('trade_date') == '20261022':
                    if api == 'daily': r.update(close=9.9,pre_close=11,high=11,low=9.9,pct_chg=-10)
                    if api == 'stk_limit': r.update(up_limit=12.1,down_limit=9.9)
            if api == 'limit_list_d': rows = [r for r in rows if not(r['ts_code']==code and r['trade_date']=='20261022')]
            payload['data']['items'] = [[r.get(k) for k in names] for r in rows]
            return payload
        result = self.run_cached(query=query)
        self.assertEqual(result['status'], 'ok')
        self.assertNotIn('PRIOR_BASKET_UNAVAILABLE', result['data']['days'][0]['gaps'])

    def test_expiry_refreshes_recent_facts_but_preserves_original_acquisition(self):
        self.assertEqual(self.run_cached()['status'], 'ok')
        self.calls.clear()
        result = self.run_cached(now=self.now + timedelta(minutes=6))
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(self.calls), 6)  # calendar, 3 ranges, latest daily/limit
        self.assertEqual(result['provenance']['fetchedAt'], self.now.isoformat(timespec='seconds'))
        self.calls.clear()
        self.assertEqual(self.run_cached(now=self.now + timedelta(hours=7))['status'], 'ok')
        self.assertEqual(len(self.calls), 15)

    def test_day_rollover_preserves_exact_dates_and_only_reuses_dated_history(self):
        self.run_cached(); self.calls.clear()
        result = self.run_cached(now=self.now.replace(day=27))
        self.assertEqual(result['data']['expectedDates'], ['2026-10-23', '2026-10-26', '2026-10-27'])
        self.assertEqual(result['data']['priorDate'], '2026-10-22')
        self.assertEqual(result['provenance']['asOf'], '2026-10-27')
        self.assertEqual(len(self.calls), 15)  # >6 h: no previous-day cache accepted

    def test_method_identity_invalidates_every_component(self):
        self.run_cached(); self.calls.clear()
        with patch.object(emotion, 'METHOD', 'new-method'):
            self.assertEqual(self.run_cached()['status'], 'ok')
        self.assertEqual(len(self.calls), 15)

    def test_same_day_close_rollover_reuses_only_unexpired_original_history(self):
        before = self.now.replace(day=27, hour=10, minute=30)
        first = self.run_cached(now=before)
        self.assertEqual(first['provenance']['tradeDate'], '2026-10-26')
        self.calls.clear()
        result = self.run_cached(now=before.replace(hour=16, minute=1))
        self.assertEqual(result['provenance']['tradeDate'], '2026-10-27')
        self.assertLessEqual(result['provenance']['tradeDate'], result['provenance']['fetchedAt'][:10])
        self.assertEqual(result['provenance']['fetchedAt'], before.isoformat(timespec='seconds'))
        fetched_dates = [c[1].get('trade_date') for c in self.calls if c[0] == 'daily']
        self.assertEqual(fetched_dates, ['20261027', '20261026'])

    def test_invalid_dates_not_cached_and_semantic_conflict_never_becomes_complete(self):
        self.assertEqual(self.run_cached(query=synthetic_query(self.calls, malformed='daily'))['status'], 'error')
        self.calls.clear()
        self.assertEqual(self.run_cached()['status'], 'ok')
        self.assertEqual([c[0] for c in self.calls], ['daily'] * 4)
        with tempfile.TemporaryDirectory() as directory:
            query = synthetic_query([], conflict=True)
            for _ in range(2):
                result = emotion.run(now=self.now, query=query, cache_dir=Path(directory).resolve() / 'cache')
                self.assertEqual(result['status'], 'partial')
                self.assertTrue(all('UP_POOL_CONFLICT' in d['gaps'] for d in result['data']['days']))

    def test_cached_schema_is_revalidated_not_trusted(self):
        self.run_cached()
        import json
        for path in self.root.glob('*.json'):
            record = json.loads(path.read_text())
            if record['key']['api'] == 'daily':
                record['value']['payload']['data']['items'][0][1] = '20261020'
                path.write_text(json.dumps(record))
        self.calls.clear()
        self.assertEqual(self.run_cached()['status'], 'ok')
        self.assertEqual([c[0] for c in self.calls], ['daily'] * 4)

    def test_overflowing_cache_metadata_falls_back_to_healthy_upstream(self):
        self.run_cached()
        import json
        for index, path in enumerate(self.root.glob('*.json')):
            record = json.loads(path.read_text())
            record['saved' if index % 2 else 'ttl'] = 10 ** 400
            path.write_text(json.dumps(record))
        self.calls.clear()
        self.assertEqual(self.run_cached()['status'], 'ok')
        self.assertEqual(len(self.calls), 15)

    def test_provider_credential_epoch_changes_do_not_reuse_cache_or_write_secrets(self):
        with patch('data_sources.cockpit_research._query', self.query), \
                patch('data_sources.tushare_client.get_http_url', return_value='https://example.invalid'), \
                patch.dict('os.environ', {'TUSHARE_TOKEN': 'SECRET-ONE'}):
            self.assertEqual(emotion.run(now=self.now, cache_dir=self.root)['status'], 'ok')
        self.calls.clear()
        with patch('data_sources.cockpit_research._query', self.query), \
                patch('data_sources.tushare_client.get_http_url', return_value='https://example.invalid'), \
                patch.dict('os.environ', {'TUSHARE_TOKEN': 'SECRET-TWO'}):
            self.assertEqual(emotion.run(now=self.now, cache_dir=self.root)['status'], 'ok')
        self.assertEqual(len(self.calls), 15)
        self.assertNotIn('SECRET', ''.join(p.read_text() for p in self.root.glob('*.json')))

    def test_expired_permission_denial_does_not_fallback_to_stale_cache(self):
        self.run_cached()
        def denied(*args): raise emotion.DataError('PERMISSION_DENIED')
        result = self.run_cached(now=self.now + timedelta(minutes=6), query=denied)
        self.assertEqual(result['status'], 'error')
        self.assertIsNone(result['data'])

    def test_budget_exhaustion_skips_later_network_calls_and_keeps_progress(self):
        clock = [0.0]
        def query(*args):
            result = self.query(*args)
            clock[0] += 1.0
            return result
        with patch.object(emotion.time, 'monotonic', side_effect=lambda: clock[0]):
            first = self.run_cached(query=query)
        self.assertEqual(first['status'], 'partial')
        self.assertEqual(len(self.calls), 12)
        self.assertTrue(all(c[2] == 11.2 for c in self.calls))
        self.calls.clear()
        self.assertEqual(self.run_cached()['status'], 'ok')
        self.assertEqual(len(self.calls), 3)


class EmotionTest(unittest.TestCase):
    def test_omitted_up_height_requires_complete_exact_unadjusted_chain(self):
        self.assertTrue(callable(getattr(emotion, 'verify_up_height', None)), 'bounded independent height verifier required')
        code = CODES[0]
        days = ['2026-10-22', '2026-10-23', '2026-10-26']
        prepared = {}
        rows = []
        for day, close, previous, up in zip(days, [10, 11, 12.1], [10, 10, 11], [11, 11, 12.1]):
            f = fixture(); f['day'] = day
            for name in ('daily', 'limits', 'pools'):
                for row in f[name]: row['trade_date'] = day
            f['daily'][0].update(close=close, pre_close=previous, high=close, low=previous, pct_chg=(close/previous-1)*100)
            f['limits'][0].update(up_limit=up, down_limit=previous*.9)
            f['pools'] = [r for r in f['pools'] if r['ts_code'] != code]
            prepared[day] = emotion.summarize_day(**f)
            rows.append(dict(ts_code=code, trade_date=day, close=close, high=close, low=previous))
        self.assertEqual(emotion.verify_up_height(rows, code, days[-1], days, prepared), 2)
        for altered in [rows[1:], rows[:-1], list(reversed(rows)), [rows[0], rows[2]],
                        [rows[0], dict(rows[1], close=11.01), rows[2]],
                        [rows[0], rows[1], dict(rows[2], ts_code=CODES[1])]]:
            self.assertIsNone(emotion.verify_up_height(altered, code, days[-1], days, prepared))
        broken = copy.deepcopy(prepared); broken[days[1]]['_quotes'][code]['pre_close'] = 9.99
        self.assertIsNone(emotion.verify_up_height(rows, code, days[-1], days, broken))
        broken = copy.deepcopy(prepared); broken[days[1]]['_ups'].remove(code)
        self.assertIsNone(emotion.verify_up_height(rows, code, days[-1], days, broken))

    def test_public_full_ladder_preserves_internal_top_five_and_complete_gate(self):
        result = emotion.summarize_day(**fixture())
        self.assertEqual(len(result.get('ladder') or []), 6)
        self.assertEqual(result['ladder'][:5], result['_ladder'])
        blocked = fixture(); blocked['suspensions'] = None
        self.assertIsNone(emotion.summarize_day(**blocked).get('ladder'))
        self.assertIsNone(emotion.attach_basket(result, None).get('ladder'))

    def test_unknown_pool_identity_cannot_authorize_public_ladder(self):
        f = fixture(); f['pools'].append(dict(ts_code='600999.SH',trade_date=DAY,limit='U',limit_times=1))
        with self.assertRaises(ValueError): emotion.summarize_day(**f)

    def setUp(self):
        self.assertIsNotNone(emotion, 'bounded market adapter must exist')

    def test_bse_ipo_unrestricted_day_is_not_a_missing_limit(self):
        f=fixture(); f['master'][3]['list_date']=DAY
        f['limits'][3].update(up_limit=99999.99,down_limit=0)
        f['pools']=[r for r in f['pools'] if r['ts_code']!=CODES[3]]
        r=emotion.summarize_day(**f)
        self.assertTrue(r['complete']); self.assertEqual(r['limitUp'],5)
        # A sentinel on an established stock is still a missing/invalid limit.
        f['master'][3]['list_date']='20200101'
        self.assertIn('ACTUAL_LIMITS_INCOMPLETE',emotion.summarize_day(**f)['gaps'])

    def test_down_pool_omission_requires_exact_unadjusted_crosscheck(self):
        f=fixture();f['daily'][0].update(close=9,high=10,low=9,pct_chg=-10)
        f['pools']=f['pools'][1:]
        r=emotion.summarize_day(**f)
        self.assertIn('DOWN_POOL_CONFLICT',r['gaps'])
        rows=[dict(ts_code=CODES[0],trade_date='20261023',close=10,high=10,low=9),
              dict(ts_code=CODES[0],trade_date=DAY,close=9,high=10,low=9)]
        self.assertTrue(emotion.verify_down_close(rows,CODES[0],DAY,'20261023',r['_quotes'][CODES[0]]))
        rows[-1]['close']=9.01
        self.assertFalse(emotion.verify_down_close(rows,CODES[0],DAY,'20261023',r['_quotes'][CODES[0]]))

    def test_crosscheck_rejects_missing_previous_day_and_wrong_symbol(self):
        q=dict(close=9,high=10,low=9,pre_close=10)
        for rows in [[],[dict(ts_code=CODES[0],trade_date=DAY,close=9,high=10,low=9)],
                     [dict(ts_code=CODES[1],trade_date='20261023',close=10),dict(ts_code=CODES[0],trade_date=DAY,close=9,high=10,low=9)]]:
            self.assertFalse(emotion.verify_down_close(rows,CODES[0],DAY,'20261023',q))

    def test_suspension_bridge_requires_every_intervening_session(self):
        sessions=['2026-10-20','2026-10-21','2026-10-22','2026-10-23']
        rows=[dict(ts_code=CODES[0],trade_date='20261020',close=10,high=10,low=9),
              dict(ts_code=CODES[0],trade_date='20261023',close=9,high=10,low=9)]
        halts=[dict(ts_code=CODES[0],trade_date=d,suspend_type='S',suspend_timing=None) for d in sessions[1:3]]
        self.assertEqual(emotion.suspension_previous(rows,CODES[0],'20261023',sessions,halts),'2026-10-20')
        resume = dict(halts[0], suspend_type='R')
        for records in ([resume,*halts], [*halts,resume], [dict(halts[0],trade_date='20261020'),*halts]):
            with self.subTest(records=records):
                self.assertIsNone(emotion.suspension_previous(rows,CODES[0],'20261023',sessions,records))
        self.assertIsNone(emotion.suspension_previous(rows,CODES[0],'20261023',sessions,halts[:1]))
        halts[-1]['suspend_timing']='10:00-11:00'
        self.assertIsNone(emotion.suspension_previous(rows,CODES[0],'20261023',sessions,halts))

    def test_synthetic_actual_limits_and_failed_close_not_ever_broken(self):
        f = fixture()
        f['limits'][1]['up_limit'] = 12
        f['daily'][1].update(close=11, high=12)
        f['pools'] = [r for r in f['pools'] if r['ts_code'] != CODES[1]]
        f['pools'].append(dict(ts_code=CODES[0], trade_date=DAY, limit='Z', limit_times=1))
        result = emotion.summarize_day(**f)
        self.assertEqual((result['limitUp'], result['failedClose']), (5, 1))
        self.assertAlmostEqual(result['seal'], 5 / 6)
        self.assertEqual(result['supplierZ'], 1)

    def test_synthetic_same_non_st_scope_and_separate_full_a(self):
        f = fixture()
        f['st'] = [dict(ts_code=CODES[0], trade_date=DAY)]
        f['pools'] = f['pools'][1:]
        r = emotion.summarize_day(**f)
        self.assertEqual(r['total'], 5)
        self.assertEqual(r['allA']['total'], 6)
        self.assertEqual(r['up'], 5)
        self.assertEqual(r['limitUp'], 5)

    def test_synthetic_historical_delisted_membership(self):
        f = fixture()
        f['day'] = '20261022'
        f['master'][0].update(list_status='D', delist_date='20261023')
        for collection in ('daily', 'limits', 'pools'):
            for row in f[collection]: row['trade_date'] = f['day']
        self.assertEqual(emotion.summarize_day(**f)['total'], 6)

    def test_historical_special_delisted_identifier_outside_window_not_active_member(self):
        f=fixture();f['master'].append(dict(ts_code='T600018.SH',list_date='20000101',delist_date='20060101',list_status='D'))
        self.assertEqual(emotion.summarize_day(**f)['total'],6)
        f['master'][-1]['delist_date']='20270101'
        with self.assertRaises(ValueError): emotion.summarize_day(**f)

    def test_synthetic_full_day_halt_is_not_flat_or_zero_return(self):
        f = fixture()
        f['daily'] = f['daily'][1:]
        f['pools'] = f['pools'][1:]
        f['suspensions'] = [dict(ts_code=CODES[0], trade_date=DAY, suspend_type='S', suspend_timing=None)]
        r = emotion.summarize_day(**f)
        self.assertEqual((r['suspended'], r['missing'], r['flat']), (1, 0, 0))
        self.assertEqual(r['covered'], 6)

    def test_synthetic_zero_volume_placeholder_is_no_trade_not_missing_or_halt(self):
        f=fixture();f['daily'][0].update(vol=0,high=0,low=0,close=10,pct_chg=0);f['pools']=f['pools'][1:]
        r=emotion.summarize_day(**f)
        self.assertEqual((r['noTrade'],r['missing'],r['suspended'],r['flat']),(1,0,0,0))
        self.assertNotIn('sz000001',r['_returns'])

    def test_synthetic_missing_coverage_price_limit_and_conflicting_ladder_block(self):
        for key in ('daily', 'limits', 'pools'):
            f = fixture(); f[key] = f[key][1:]
            r = emotion.summarize_day(**f)
            self.assertFalse(r['complete']); self.assertTrue(r['gaps'])

    def test_synthetic_duplicates_wrong_dates_truncation_reject(self):
        for key in ('daily', 'limits', 'pools', 'st'):
            f = fixture()
            if key == 'st': f[key] = [dict(ts_code=CODES[0], trade_date=DAY)]
            f[key].append(copy.deepcopy(f[key][0]))
            with self.assertRaises(ValueError): emotion.summarize_day(**f)
        f = fixture(); f['daily'][0]['trade_date'] = '20261023'
        with self.assertRaises(ValueError): emotion.summarize_day(**f)

    def test_repeated_date_normalization_is_bounded_per_table(self):
        f = fixture()
        with patch.object(emotion, '_day', wraps=emotion._day) as parse:
            self.assertEqual(len(emotion.indexed(f['daily'], DAY)), 6)
            self.assertLessEqual(parse.call_count, 2)
        with patch.object(emotion, '_day', wraps=emotion._day) as parse:
            self.assertEqual(len(emotion.members(f['master'], DAY)), 6)
            self.assertEqual(sum(c.args == (DAY,) for c in parse.call_args_list), 1)

    def test_synthetic_prechosen_top_five_and_missing_loser_never_dropped(self):
        f = fixture(); prev = emotion.summarize_day(**f)
        f['day'] = '20261027'
        for key in ('daily', 'limits', 'pools'):
            for row in f[key]: row['trade_date'] = f['day']
        f['daily'][-1].update(pct_chg=-10, close=9, low=9)
        f['pools'][-1]['limit'] = 'D'
        current = emotion.summarize_day(**f)
        r = emotion.attach_basket(current, prev)
        self.assertEqual([b['code'] for b in r['basket']], ['sh600002', 'sh600001', 'bj920001', 'sh688001', 'sz300001'])
        self.assertAlmostEqual(r['coreReturn'], .06)
        f['daily'] = f['daily'][:-1]
        r = emotion.attach_basket(emotion.summarize_day(**f), prev)
        self.assertIsNone(r['coreReturn']); self.assertEqual(len(r['basket']), 5)
        self.assertIsNone(r['basket'][0]['return'])

    def test_synthetic_contradictory_return_blocks_core_but_preserves_price_facts(self):
        f=fixture();prev=emotion.summarize_day(**f)
        f['daily'][-1]['pct_chg']=-10
        r=emotion.attach_basket(emotion.summarize_day(**f),prev)
        self.assertFalse(r['complete'])
        self.assertIn('RETURN_PRICE_CONFLICT',r['gaps'])
        self.assertIn('SELECTED_RETURN_MISSING',r['gaps'])
        self.assertEqual(r['up'],6)
        self.assertIsNone(r['coreReturn'])
        self.assertEqual(len(r['basket']),5)

    def test_synthetic_return_rounding_tolerance_is_bounded_in_percentage_points(self):
        for delta, accepted in ((0.000049,True),(-0.000049,True),(0.000051,False),(-0.000051,False)):
            f=fixture();prev=emotion.summarize_day(**f);f['daily'][-1]['pct_chg']=10+delta
            r=emotion.attach_basket(emotion.summarize_day(**f),prev)
            self.assertEqual(r['coreReturn'] is not None,accepted)

    def test_actual_price_bounds_reject_impossible_intraday_hits_with_same_precision(self):
        for high,low,accepted in ((99,10,False),(11,1,False),(12.005,9,True),(12.006,9,False),(12,8.995,True),(12,8.994,False)):
            f=fixture();f['daily'][0].update(high=high,low=low)
            f['limits'][0]['up_limit']=12;f['pools']=f['pools'][1:]
            r=emotion.summarize_day(**f)
            self.assertEqual('ACTUAL_LIMITS_INCOMPLETE' not in r['gaps'],accepted)
            if not accepted:
                self.assertFalse(r['complete'])
                self.assertIsNone(r['failedClose'])

    def test_real_688785_oct23_four_decimal_rounding_tie_is_not_conflict(self):
        # Verified source fragment: 688785.SH / 20261023. Other fixture fields
        # below are synthetic and are not represented as an actual source bar.
        f=fixture();f['day']='20261023'
        for key in ('daily','limits','pools'):
            for row in f[key]: row['trade_date']=f['day']
        for key in ('master','daily','limits','pools'): f[key][2]['ts_code']='688785.SH'
        f['daily'][2].update(close=284.43,pre_close=281.78,pct_chg=.9405,high=285,low=280)
        f['limits'][2].update(up_limit=300,down_limit=250)
        f['pools'].pop(2)
        r=emotion.summarize_day(**f)
        self.assertNotIn('RETURN_PRICE_CONFLICT',r['gaps'])
        self.assertAlmostEqual(r['_returns']['sh688785'],.009405)

    def test_synthetic_basket_ties_canonical_and_small_size_disclosed(self):
        f = fixture()
        for row in f['pools']: row['limit_times'] = 1
        prev = emotion.summarize_day(**f)
        r = emotion.attach_basket(emotion.summarize_day(**f), prev)
        self.assertEqual([b['code'] for b in r['basket']], sorted(b['code'] for b in r['basket']))
        prev['_ladder'] = prev['_ladder'][:2]
        self.assertEqual(len(emotion.attach_basket(emotion.summarize_day(**f), prev)['basket']), 2)

    def test_synthetic_zero_denominators_and_missing_prior_day_block(self):
        f = fixture()
        for row in f['daily']: row.update(close=10, high=10, pct_chg=0)
        f['pools'] = []
        r = emotion.attach_basket(emotion.summarize_day(**f), None)
        self.assertIsNone(r['breadth']); self.assertIsNone(r['seal']); self.assertIsNone(r['coreReturn'])
        self.assertFalse(r['complete'])

    def test_only_stock_basic_p_allows_verified_empty_field_protocol(self):
        p = dict(code=0, data=dict(fields=[], items=[]))
        self.assertEqual(emotion.master_rows(p, 'P'), [])
        for status in ('L', 'D'):
            with self.assertRaises(ValueError): emotion.master_rows(p, status)
        p['data']['total'] = 1
        with self.assertRaises(ValueError): emotion.master_rows(p, 'P')

    def test_safe_cli_rejects_arguments_without_source_or_secret(self):
        result = emotion.run_request(['--url', 'token=SECRET'])
        self.assertEqual(result['reason'], 'INVALID_REQUEST')
        self.assertNotIn('SECRET', str(result))

    def test_synthetic_sequential_fixed_queries_three_dates_and_prior_basket(self):
        now = datetime(2026, 10, 26, 17, tzinfo=ZoneInfo('Asia/Shanghai'))
        dates = ['20261021', '20261022', '20261023', '20261026']
        calls = []
        def query(api, params, fields, deadline):
            calls.append((api, params))
            f = fixture()
            if api == 'trade_cal':
                rows = [dict(exchange='SSE', cal_date=f'202610{i}', is_open=int(i in (21,22,23,26))) for i in range(21,27)]
            elif api == 'stock_basic':
                if params['list_status'] == 'P': return dict(code=0,data=dict(fields=[],items=[]))
                rows = f['master'] if params['list_status'] == 'L' else []
            elif api in ('daily', 'stk_limit'):
                rows = f['daily' if api == 'daily' else 'limits']
                for row in rows: row['trade_date'] = params['trade_date']
            elif api == 'stock_st':
                rows = [dict(ts_code=CODES[0], trade_date=d) for d in dates]
            elif api == 'limit_list_d':
                rows = [dict(row, trade_date=d) for d in dates for row in f['pools'][1:]]
            elif api == 'suspend_d': rows = []
            else: self.fail(api)
            names = fields.split(',')
            return dict(code=0, data=dict(fields=names,items=[[r.get(k) for k in names] for r in rows]))
        result = emotion.run(now=now, query=query)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([d['date'] for d in result['data']['days']], ['2026-10-22','2026-10-23','2026-10-26'])
        self.assertEqual(result['data']['days'][0]['basketDate'], '2026-10-21')
        self.assertEqual(len(calls), 15)
        self.assertEqual(result['provenance']['asOf'], '2026-10-26')
        self.assertNotIn('_returns', str(result)); self.assertNotIn('_ladder', str(result))
        with patch('builtins.open', side_effect=AssertionError('no disk writes')):
            self.assertEqual(emotion.run(now=now, query=query)['status'], 'ok')

    def test_synthetic_source_failure_returns_safe_error_without_raw_detail(self):
        def query(*args): raise RuntimeError('token=SECRET https://private')
        result = emotion.run(query=query)
        self.assertEqual(result['status'], 'error')
        self.assertNotIn('SECRET', str(result))

    def test_incremental_cache_keeps_partial_progress_and_revalidates_dates(self):
        now = datetime(2026, 10, 26, 17, tzinfo=ZoneInfo('Asia/Shanghai'))
        dates = ['20261021', '20261022', '20261023', '20261026']
        calls = []
        fail_older = [True]
        def query(api, params, fields, deadline):
            calls.append((api, params))
            f = fixture()
            if api == 'trade_cal':
                rows = [dict(exchange='SSE', cal_date=f'202610{i}', is_open=int(i in (21,22,23,26))) for i in range(21,27)]
            elif api == 'stock_basic':
                if params['list_status'] == 'P': return dict(code=0,data=dict(fields=[],items=[]))
                rows = f['master'] if params['list_status'] == 'L' else []
            elif api in ('daily', 'stk_limit'):
                if fail_older[0] and params['trade_date'] in dates[:2]: raise emotion.DataError('TIMEOUT')
                rows = f['daily' if api == 'daily' else 'limits']
                for row in rows: row['trade_date'] = params['trade_date']
            elif api == 'stock_st': rows = [dict(ts_code=CODES[0], trade_date=d) for d in dates]
            elif api == 'limit_list_d': rows = [dict(row, trade_date=d) for d in dates for row in f['pools'][1:]]
            elif api == 'suspend_d': rows = []
            names = fields.split(',')
            return dict(code=0, msg='token=SECRET', data=dict(fields=names,items=[[r.get(k) for k in names] for r in rows]))
        with tempfile.TemporaryDirectory() as directory:
            cache_dir = Path(directory).resolve() / 'cache'
            first = emotion.run(now=now, query=query, cache_dir=cache_dir)
            self.assertEqual(first['status'], 'partial')
            self.assertEqual(len(first['data']['days']), 2)
            calls.clear(); fail_older[0] = False
            second = emotion.run(now=now, query=query, cache_dir=cache_dir)
            self.assertEqual(second['status'], 'ok')
            self.assertEqual(len(calls), 4)
            self.assertEqual(second['data']['expectedDates'], ['2026-10-22', '2026-10-23', '2026-10-26'])
            self.assertEqual(second['data']['days'][0]['basketDate'], '2026-10-21')
            calls.clear()
            self.assertEqual(emotion.run(now=now, query=query, cache_dir=cache_dir)['status'], 'ok')
            self.assertEqual(calls, [])
            self.assertNotIn('SECRET', ''.join(p.read_text() for p in cache_dir.glob('*.json')))


if __name__ == '__main__': unittest.main()
