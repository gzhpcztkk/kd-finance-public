"""Deterministic tests for the read-only cockpit market boundary."""
import importlib
import threading
import time
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

SH = ZoneInfo('Asia/Shanghai')


def dt(value):
    return datetime.fromisoformat(value).replace(tzinfo=SH)


def calendar(day='20261023', opened=True, completed='20261022'):
    return {'status': 'ok', 'date': day, 'isOpen': opened,
            'lastCompletedSession': completed, 'session': day if opened else completed}


class TimeTests(unittest.TestCase):
    def test_previous_completed_session_requires_gap_free_calendar_evidence(self):
        from a_share_cockpit.market_time import calendar_from_rows
        rows=[{'exchange':'SSE','cal_date':f'202610{d}','is_open':int(d in (23,26,27))} for d in range(23,28)]
        now=dt('2026-10-27T15:58:00')
        self.assertEqual(calendar_from_rows(rows,now).get('previousCompletedSession'),'20261026')
        self.assertEqual(calendar_from_rows(rows,dt('2026-10-27T10:00:00')).get('previousCompletedSession'),'20261023')
        # The latest close can remain verified while the previous session is not.
        gap=[r for r in rows if r['cal_date']!='20261025']
        self.assertIsNone(calendar_from_rows(gap,dt('2026-10-27T10:00:00')).get('previousCompletedSession'))
        self.assertIsNone(calendar_from_rows(rows[-1:],now).get('previousCompletedSession'))
        conflict=rows+[dict(exchange='SSE',cal_date='20261026',is_open=0)]
        self.assertIsNone(calendar_from_rows(conflict,now).get('previousCompletedSession'))

    def test_time_modes_and_calendar(self):
        m = importlib.import_module('a_share_cockpit.market_time')
        now = dt('2026-10-23T10:00:00')
        self.assertEqual(m.classify_time('20261023095930', now, calendar())[0], 'live')
        self.assertEqual(m.classify_time('20261023100100', now, calendar())[0], 'snapshot_unverified')
        self.assertEqual(m.classify_time(None, now, calendar())[0], 'snapshot_unverified')
        self.assertNotEqual(m.classify_time('20261023095930', now, {})[0], 'live')
        self.assertEqual(m.classify_time('20261023095930', now, {})[:2], ('snapshot_unverified', None))
        self.assertEqual(m.classify_time('20261023095000', now, calendar())[0], 'intraday_snapshot')
        self.assertEqual(m.classify_time('20261023112900', dt('2026-10-23T12:30:00'), calendar())[0], 'intraday_snapshot')
        self.assertEqual(m.classify_time('20261023092400', dt('2026-10-23T09:24:10'), calendar())[0], 'auction_snapshot')
        sun = calendar('20261025', False, '20261023')
        self.assertEqual(m.classify_time('20261023161400', dt('2026-10-25T10:00:00'), sun)[0], 'latest_close')
        self.assertEqual(m.classify_time('20261023145900', dt('2026-10-25T10:00:00'), sun)[0], 'historical')
        holiday = calendar('20261001', False, '20260930')
        self.assertEqual(m.classify_time('20260930150100', dt('2026-10-01T10:00:00'), holiday)[0], 'latest_close')

    def test_calendar_requires_today_and_previous_open_session(self):
        m = importlib.import_module('a_share_cockpit.market_time')
        rows = [{'exchange':'SSE','cal_date':'20261023','is_open':1},
                {'exchange':'SSE','cal_date':'20261024','is_open':0},
                {'exchange':'SSE','cal_date':'20261025','is_open':0}]
        self.assertEqual(m.calendar_from_rows(rows, dt('2026-10-25T10:00:00'))['lastCompletedSession'], '20261023')
        self.assertEqual(m.calendar_from_rows(rows[:1], dt('2026-10-25T10:00:00'))['status'], 'unavailable')
        self.assertEqual(m.calendar_from_rows(rows, dt('2026-10-25T10:00:00'))['asOf'], '20261025')

    def test_missing_calendar_day_cannot_verify_last_close(self):
        m = importlib.import_module('a_share_cockpit.market_time')
        rows = [{'exchange':'SSE','cal_date':'20261022','is_open':1},
                {'exchange':'SSE','cal_date':'20261025','is_open':0}]
        self.assertEqual(m.calendar_from_rows(rows,dt('2026-10-25T10:00:00'))['status'],'unavailable')

    def test_yesterday_close_is_stale_after_today_opens(self):
        m = importlib.import_module('a_share_cockpit.market_time')
        self.assertEqual(m.classify_time('20261022160000',dt('2026-10-23T10:00:00'),calendar())[:2],('historical',True))
        self.assertEqual(m.classify_time('20261022160000',dt('2026-10-23T08:00:00'),calendar())[0],'latest_close')


class ParsingTests(unittest.TestCase):
    def test_same_day_future_or_reversed_seal_events_are_not_observed_events(self):
        from a_share_cockpit.market import parse_pool
        now=dt('2026-10-27T10:00:00')
        def parse(first,last,day='20261027',clock=now):
            return parse_pool({'rc':0,'data':{'qdate':day,'tc':1,'pool':[dict(c='600000',n='示例',lbc=2,hybk='银行',fbt=first,lbt=last,zbc=1)]}},'limit_up',day,clock)['rows'][0]
        row=parse(93000,145959)
        self.assertEqual(row['firstSeal'],'09:30:00');self.assertIsNone(row['lastSeal'])
        self.assertEqual((row['code'],row['height'],row['industry'],row['brokenCount']),('600000',2,'银行',1))
        for first,last in ((100000,93000),(145959,93000)):
            row=parse(first,last);self.assertIsNone(row['firstSeal']);self.assertIsNone(row['lastSeal'])
        self.assertEqual(parse(93000,145959,'20261026')['lastSeal'],'14:59:59')
        self.assertEqual(parse(93000,100000)['lastSeal'],'10:00:00')
        self.assertIsNone(parse(93000,145959,clock=now.astimezone(ZoneInfo('UTC')))['lastSeal'])

    def test_limit_up_event_fields_are_validated_without_snapshot_time_inference(self):
        from a_share_cockpit.market import parse_pool
        def parse(row, key='limit_up'):
            return parse_pool({'rc':0,'data':{'qdate':'20261023','tc':1,'pool':[dict(c='600000', n='示例', **row)]}}, key, '20261023', dt('2026-10-25T10:00:00'))['rows'][0]
        row = parse(dict(lbc=3,hybk='银行',fbt=92500,lbt='145959',zbc=2))
        self.assertEqual({k:row.get(k) for k in ('height','industry','firstSeal','lastSeal','brokenCount')},
                         dict(height=3,industry='银行',firstSeal='09:25:00',lastSeal='14:59:59',brokenCount=2))
        for raw in (dict(lbc=True,hybk='<script>',fbt=0,lbt=246000,zbc=-1), dict(zttj={'ct':8},hybk='x'*41,fbt='bad',lbt=None,zbc=True)):
            row = parse(raw)
            self.assertTrue(all(row.get(k) is None for k in ('height','industry','firstSeal','lastSeal','brokenCount')))
        self.assertNotIn('height', parse(dict(lbc=3), 'limit_down'))

    def test_duplicate_pool_codes_cannot_make_complete_coverage(self):
        from a_share_cockpit.market import parse_pool
        result = parse_pool({'rc':0,'data':{'qdate':'20261023','tc':2,'pool':[{'c':'600000'},{'c':'600000'}]}}, 'limit_up','20261023',dt('2026-10-25T10:00:00'))
        self.assertFalse(result['coverage']['complete'])

    def test_quotes_validate_identity_prices_and_partial_coverage(self):
        m = importlib.import_module('a_share_cockpit.market')
        fields = [''] * 50
        fields[1:5] = ['上证指数', '000001', '4000', '3990']
        fields[30] = '20261023095930'
        fields[32] = '0.25'
        raw = 'v_sh000001="' + '~'.join(fields) + '";'
        result = m.parse_quotes(raw, dt('2026-10-23T10:00:00'), calendar())
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['coverage']['received'], 1)
        self.assertEqual(result['rows'][0]['dataMode'], 'live')
        self.assertEqual(m.parse_quotes(raw.replace('~4000~', '~nan~'), dt('2026-10-23T10:00:00'), calendar())['rows'], [])
        self.assertEqual(m.parse_quotes(raw.replace('~000001~', '~999999~'), dt('2026-10-23T10:00:00'), calendar())['rows'], [])
        self.assertEqual(m.parse_quotes(raw.replace('~4000~3990~', '~1e308~1e-308~'), dt('2026-10-23T10:00:00'), calendar())['rows'], [])

    def test_null_or_wrong_date_pool_is_not_zero(self):
        m = importlib.import_module('a_share_cockpit.market')
        now = dt('2026-10-25T10:00:00')
        for payload in ({'rc':0,'data':None}, {'rc':0,'data':{'qdate':'20261022','tc':0,'pool':[]}}):
            self.assertEqual(m.parse_pool(payload, 'limit_up', '20261023', now)['status'], 'unavailable')
        good = m.parse_pool({'rc':0,'data':{'qdate':'20261023','tc':0,'pool':[]}}, 'limit_up', '20261023', now)
        self.assertEqual(good['status'], 'ok')
        self.assertEqual(good['dataMode'], 'snapshot_unverified')
        self.assertEqual(good['total'], 0)
        row = m.parse_pool({'rc':0,'data':{'qdate':'20261023','tc':1,'pool':[{'c':'600000','n':'示例','p':10000}]}},'limit_up','20261023',now)['rows'][0]
        self.assertNotIn('price',row)


class ServiceTests(unittest.TestCase):
    def test_industry_uses_only_previous_verified_close_once_with_eight_second_dated_budget(self):
        from unittest.mock import patch
        from a_share_cockpit import market
        from a_share_cockpit.dated_sources import FIELDS,parse_dated_industry
        now=dt('2026-10-27T15:58:00')
        days=[dict(exchange='SSE',cal_date=f'202610{d}',is_open=int(d in (23,26,27))) for d in range(23,28)]
        for successful in ('20261027','20261026',None):
            calls=[]
            def source(kind,clock,day='',**kwargs):
                calls.append((kind,day,kwargs.get('timeout')))
                if kind=='calendar':return dict(rows=days,completedAt=now.isoformat())
                if kind=='industry_dated' and day==successful:
                    p=dict(code=0,data=dict(fields=FIELDS.split(','),items=[[day,'881101.TI','银行',1,2]]))
                    r=parse_dated_industry(p,now,day);r['attempts']=[dict(source='dated',status='ok')];return r
                if kind=='industry':
                    r=market.component('industry',now);r.update(status='partial',rows=[{'name':'银行','netYi':2}],dataMode='snapshot_unverified');return r
                return dict(error='SOURCE_FAILED',attempts=[dict(source='dated',status='failed')])
            with patch.object(market,'worker',side_effect=source): result=market.collect_market(now)
            dated=[r for r in calls if r[0]=='industry_dated']
            self.assertEqual([r[1] for r in dated],['20261027'] if successful=='20261027' else ['20261027','20261026'])
            self.assertLessEqual(sum(r[2] for r in dated),8)
            industry=next(r for r in result['components'] if r['id']=='industry')
            if successful:
                self.assertFalse(any(r[0]=='industry' for r in calls))
                self.assertEqual(industry['asOf'],successful)
                self.assertEqual(industry['dataMode'],'daily_close' if successful=='20261027' else 'historical_daily')
                self.assertEqual(industry['stale'],successful!='20261027')
                self.assertEqual(industry['rows'][0]['code'],'881101.TI')
                self.assertEqual(len(industry['attempts']),len(dated))
            else:
                self.assertEqual(sum(r[0]=='industry' for r in calls),1)
                self.assertIsNone(industry['asOf']);self.assertNotIn('code',industry['rows'][0])

    def test_calendar_timeout_preserves_safe_evidence(self):
        from unittest.mock import patch
        m = importlib.import_module('a_share_cockpit.market')
        def unavailable(kind, now, *args, **kwargs):
            return {'error':'SOURCE_TIMEOUT','checkedAt':now.isoformat()}
        with patch.object(m,'worker',side_effect=unavailable):
            result = m.collect_market(dt('2026-10-25T10:00:00'))
        self.assertEqual(result['calendar']['status'],'timeout')
        self.assertEqual(result['calendar']['error'],'SOURCE_TIMEOUT')
        self.assertEqual(result['calendar']['attempts'],[{'source':'Tushare trade_cal / SSE','status':'timeout'}])

    def fixture(self):
        m = importlib.import_module('a_share_cockpit.market')
        clock = [dt('2026-10-23T10:00:00')]
        calls = []
        def collector(now):
            calls.append(now)
            c = m.component('quotes', now, 'Tencent', expected=6)
            c.update(status='partial', rows=[{'code':'sh000001','price':4000,'asOf':'2026-10-23T09:59:30+08:00','fetchedAt':now.isoformat(),'dataMode':'live','stale':False}])
            return {'calendar':calendar(), 'components':[c]}
        return m, clock, calls, collector

    def test_cache_only_ttl_copy_and_reclassify(self):
        m, clock, calls, collector = self.fixture()
        service = m.MarketService(collector=collector, now=lambda:clock[0], ttl=1)
        self.assertEqual(service.get(refresh=False)['status'], 'loading')
        self.assertEqual(calls, [])
        first = service.get()
        first['components'][0]['rows'].clear()
        clock[0] += timedelta(seconds=20)
        cached = service.get()
        self.assertTrue(cached['cached'])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(cached['components'][0]['rows']), 1)
        clock[0] += timedelta(seconds=200)
        self.assertEqual(service.get(refresh=False)['components'][0]['rows'][0]['dataMode'], 'intraday_snapshot')
        self.assertEqual(len(calls), 1)

    def test_failed_refresh_keeps_last_good_as_stale(self):
        m, clock, calls, collector = self.fixture()
        def changing(now):
            if calls:
                return {'calendar':calendar(), 'components':[m.component('quotes', now, 'Failed route', error='SOURCE_FAILED')]}
            return collector(now)
        service = m.MarketService(changing, now=lambda:clock[0])
        first = service.get()
        clock[0] += timedelta(seconds=31)
        second = service.get()
        quote = second['components'][0]
        self.assertEqual(quote['status'], 'unavailable')
        self.assertEqual(quote['dataMode'], 'cached_stale')
        self.assertEqual(quote['source'],'Tencent')
        self.assertEqual(quote['rows'][0]['fetchedAt'], first['components'][0]['rows'][0]['fetchedAt'])

    def test_singleflight(self):
        m, clock, calls, collector = self.fixture()
        entered, release = threading.Event(), threading.Event()
        def slow(now):
            entered.set()
            release.wait(1)
            return collector(now)
        service = m.MarketService(slow, now=lambda:clock[0])
        thread = threading.Thread(target=service.get)
        thread.start()
        self.assertTrue(entered.wait(1))
        self.assertEqual(service.get()['status'], 'loading')
        release.set()
        thread.join(2)
        self.assertEqual(len(calls), 1)

    def test_worker_timeout(self):
        m = importlib.import_module('a_share_cockpit.market')
        import sys
        start = time.monotonic()
        result = m.run_bounded([sys.executable,'-B','-c','import time; time.sleep(10)'], 0.1)
        self.assertEqual(result['error'], 'SOURCE_TIMEOUT')
        self.assertLess(time.monotonic()-start, 2)

    def test_worker_output_bound_and_safe_errors(self):
        m = importlib.import_module('a_share_cockpit.market')
        import sys
        result = m.run_bounded([sys.executable,'-B','-c','print("x"*10000)'],1,max_bytes=100)
        self.assertEqual(result, {'error':'RESPONSE_TOO_LARGE'})
        result = m.run_bounded([sys.executable,'-B','-c','raise RuntimeError("SECRET_TOKEN")'],1)
        self.assertEqual(result, {'error':'SOURCE_FAILED'})

    def test_collector_failure_does_not_leak_exception(self):
        m = importlib.import_module('a_share_cockpit.market')
        def fail(now):
            raise RuntimeError('SECRET_TOKEN')
        response = m.MarketService(fail).get()
        self.assertNotIn('SECRET_TOKEN', str(response))
        self.assertEqual(response['status'], 'unavailable')
        self.assertIsNone(response['components'][0]['coverage']['received'])

    def test_unverified_freshness_degrades_overall_status(self):
        m, clock, calls, collector = self.fixture()
        def unverified(now):
            part = m.component('industry',now)
            part.update(status='ok',dataMode='snapshot_unverified')
            return {'calendar':calendar(),'components':[part]}
        self.assertEqual(m.MarketService(unverified,now=lambda:clock[0]).get()['status'],'degraded')


class WorkerTests(unittest.TestCase):
    def test_quote_route_validation_is_semantic(self):
        m = importlib.import_module('a_share_cockpit.market_worker')
        self.assertFalse(m.valid_quotes(b'v_sh000001="a~broken";'))
        fields = ['']*50
        fields[1:5] = ['index','000001','nan','3000']
        self.assertFalse(m.valid_quotes(('v_sh000001="'+'~'.join(fields)+'";').encode()))
        fields[3] = '4000'
        self.assertTrue(m.valid_quotes(('v_sh000001="'+'~'.join(fields)+'";').encode()))

    def test_industry_unknown_unit_does_not_guess_billions(self):
        from unittest.mock import patch
        import pandas as pd
        from data_sources import fund_flow_client
        m = importlib.import_module('a_share_cockpit.market_worker')
        frame = pd.DataFrame([{'行业':'电池','涨跌幅':'1.5%','净额':'2.5'}])
        with patch.object(fund_flow_client,'_fund_flow_table',return_value=(frame,'fixed-source')), patch.object(fund_flow_client,'_write_snapshot') as disk:
            result = m.execute('industry',dt('2026-10-23T10:00:00'),'')
        self.assertIsNone(result['rows'][0]['netYi'])
        self.assertEqual(result['rows'][0]['changePct'],1.5)
        self.assertEqual(result['dataMode'],'snapshot_unverified')
        disk.assert_not_called()

    def test_successful_http_invalid_payload_tries_second_route(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        m = importlib.import_module('a_share_cockpit.market_worker')
        responses = [SimpleNamespace(stdout=b'invalid'),SimpleNamespace(stdout=b'valid')]
        with patch.object(m.subprocess, 'run', side_effect=responses) as fetch:
            raw, attempts = m.curl('https://qt.gtimg.cn/', validate=lambda raw:raw==b'valid')
        self.assertEqual(raw,b'valid')
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(attempts[0]['status'],'invalid')

    def test_source_timestamp_is_separate_from_fetch_time(self):
        from unittest.mock import patch
        m = importlib.import_module('a_share_cockpit.market_worker')
        stamp = dt('2026-10-23T10:00:30')
        with patch.object(m,'local_now',return_value=stamp), patch.object(m,'curl',return_value=(b'quotes',[])):
            result = m.execute('quotes',dt('2026-10-23T10:00:00'),'')
        self.assertEqual(result['fetchedAt'],stamp.isoformat())

class SourceTests(unittest.TestCase):
    def test_source_selection_is_readonly(self):
        from pathlib import Path
        source = (Path(__file__).parents[1] / 'a_share_cockpit' / 'market_worker.py').read_text()
        self.assertIn('_fund_flow_table', source)
        self.assertNotIn('industry_fund_flow_with_status', source)
        self.assertNotIn('stock_selector', source)


if __name__ == '__main__':
    unittest.main()
