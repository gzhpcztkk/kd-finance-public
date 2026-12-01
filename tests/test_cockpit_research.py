"""Read-only cockpit channel contract; network is mocked except manual probes."""
import builtins
import io
import json
import math
import subprocess
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from data_sources import cockpit_research as cr

TZ = ZoneInfo('Asia/Shanghai')
NOW = datetime(2026, 10, 26, 15, 1, tzinfo=TZ)
CODE = '600519.SH'


def payload(rows):
    fields = list(rows[0]) if rows else ['ts_code', 'trade_date']
    return {'code': 0, 'data': {'fields': fields, 'items': [[r[k] for k in fields] for r in rows]}}


def calendar(now=NOW):
    first = now.date() - timedelta(days=400)
    return [{'exchange': 'SSE', 'cal_date': (first + timedelta(days=i)).strftime('%Y%m%d'),
             'is_open': int((first + timedelta(days=i)).weekday() < 5)}
            for i in range(401)]


def daily(day='20261026', **changes):
    return dict(ts_code=CODE, trade_date=day, open=10, high=12, low=9, close=11,
                vol=100, amount=1000, **changes)


def tencent(rows):
    return {'code': 0, 'data': {'sh600519': {'qfqday': rows}}}


class StrictPureTests(unittest.TestCase):
    def test_strict_payload_cap_and_pagination_metadata(self):
        for p in ({'code': 0, 'data': {'fields': ['x'], 'items': [[1], [2]]}},
                  {'code': 0, 'data': {'fields': ['x'], 'items': [[1]], 'has_more': True}}):
            with self.assertRaises(cr.DataError):
                cr.strict_rows(p, cap=2)

    def test_qfq_rejects_dates_outside_requested_sessions(self):
        cal = cr.verified_calendar(calendar(), NOW)
        rows = [daily(cal['completedSessions'][-181].replace('-', '')), daily()]
        factors = [dict(ts_code=CODE, trade_date=r['trade_date'], adj_factor=1) for r in rows]
        with self.assertRaises(cr.DataError):
            cr.qfq_bars(rows, factors, CODE, cal, NOW)

    def test_dc_units_and_crosschecks(self):
        row = dict(ts_code=CODE, trade_date='20261026', close=11, net_amount=10,
                   net_amount_rate=10, buy_lg_amount=4, buy_elg_amount=6)
        result = cr.dc_day(row, daily())
        self.assertEqual(result['mainNetYuan'], 100000)
        self.assertIsNone(result['buyYuan'])
        for change in (dict(close=12), dict(net_amount_rate=11), dict(buy_lg_amount=5),
                       dict(buy_lg_amount=1000, buy_elg_amount=-990)):
            with self.subTest(change=change), self.assertRaises(cr.DataError):
                cr.dc_day(dict(row, **change), daily())

    def test_missing_is_not_zero_in_moneyflow_buckets(self):
        row = dict(ts_code=CODE, trade_date='20261026', net_mf_amount=0, buy_sm_amount=0)
        result = cr.moneyflow_day(row)
        self.assertEqual(result['netYuan'], 0)
        self.assertEqual(result['supplierBucketsYuan']['buy_sm'], 0)
        self.assertIsNone(result['supplierBucketsYuan']['sell_sm'])
        self.assertIsNone(result['buyYuan'])

    def test_calendar_future_and_non_session_prices_rejected(self):
        rows = calendar() + [dict(exchange='SSE', cal_date='20261027', is_open=1)]
        with self.assertRaises(cr.DataError):
            cr.verified_calendar(rows, NOW)
        cal = cr.verified_calendar(calendar(), NOW)
        with self.assertRaises(cr.DataError):
            cr.tencent_bars(tencent([['2026-10-25', 10, 11, 12, 9, 1]]), 'sh600519', cal, NOW)

    def test_deadline_expired_never_starts_transport(self):
        with patch.object(cr.time, 'monotonic', return_value=10), self.assertRaises(cr.DataError):
            cr._remaining(9)

    def test_yuan_units_and_missing(self):
        self.assertEqual(cr.yuan(2, 'ten_thousand_cny'), 20000)
        self.assertEqual(cr.yuan(-2, 'hundred_million_cny'), -200000000)
        self.assertEqual(cr.yuan(2, 'thousand_cny'), 2000)
        self.assertEqual(cr.yuan(0, 'cny'), 0)
        self.assertIsNone(cr.yuan(None, 'cny'))

    def test_yuan_rejects_non_numbers_and_unknown_units(self):
        for value in (True, False, '2', '-2.5', '', ' ', float('nan'), float('inf'), [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cr.yuan(value, 'cny')
        with self.assertRaises(ValueError):
            cr.yuan(2, 'yuan')

    def test_strict_payload_rejects_ambiguous_or_truncated_envelopes(self):
        for p in ({'data': {'fields': ['x'], 'items': [[1]]}},
                  {'code': 0, 'data': {'fields': ['x', 'x'], 'items': [[1, 2]]}},
                  {'code': 0, 'data': {'fields': ['x'], 'items': [[1, 2]]}},
                  {'code': 0, 'data': {'fields': ['x'], 'items': [[]]}},
                  {'code': 0, 'data': {'fields': ['x'], 'items': []}}):
            with self.subTest(p=p), self.assertRaises(cr.DataError):
                cr.strict_rows(p)

    def test_permission_error_contains_only_controlled_reason(self):
        with self.assertRaises(cr.DataError) as caught:
            cr.strict_rows({'code': -2002, 'msg': 'SENTINEL_TOKEN 权限不足 private-url'})
        self.assertEqual(str(caught.exception), 'PERMISSION_DENIED')

    def test_calendar_duplicate_is_not_silently_overwritten(self):
        rows = calendar()
        with self.assertRaises(cr.DataError):
            cr.verified_calendar(rows + [rows[-1]], NOW)

    def test_calendar_boundaries_weekend_holiday_and_preopen(self):
        for now, expected in ((NOW.replace(hour=14, minute=59), '20261023'),
                              (NOW.replace(hour=15, minute=0), '20261026'),
                              (NOW.replace(hour=9, minute=0), '20261023'),
                              (datetime(2026, 10, 25, 16, tzinfo=TZ), '20261023')):
            self.assertEqual(cr.verified_calendar(calendar(now), now)['lastCompletedSession'], expected)
        rows = calendar()
        rows[-1]['is_open'] = 0
        self.assertEqual(cr.verified_calendar(rows, NOW)['lastCompletedSession'], '20261023')

    def test_missing_calendar_day_and_invalid_exchange_rejected(self):
        for rows in (calendar()[:-1], [dict(r, exchange='SZSE') for r in calendar()]):
            with self.assertRaises(cr.DataError):
                cr.verified_calendar(rows, NOW)

    def test_tencent_completed_today_and_no_unadjusted_fallback(self):
        cal = cr.verified_calendar(calendar(), NOW)
        bars = cr.tencent_bars(tencent([['2026-10-26', '10', '11', '12', '9', '0']]),
                               'sh600519', cal, NOW)
        self.assertEqual(bars[0]['date'], '2026-10-26')
        self.assertEqual(bars[0]['volumeHands'], 0)
        self.assertIsNone(bars[0]['amountYuan'])
        with self.assertRaises(cr.DataError):
            cr.tencent_bars({'code': 0, 'data': {'sh600519': {'day': [[1]]}}}, 'sh600519', cal, NOW)

    def test_tencent_excludes_uncompleted_current_daily_bar(self):
        now = NOW.replace(hour=14)
        rows = [['2026-10-23', 10, 11, 12, 9, 100], ['2026-10-26', 10, 11, 12, 9, 1]]
        bars = cr.tencent_bars(tencent(rows), 'sh600519', cr.verified_calendar(calendar(), now), now)
        self.assertEqual([r['date'] for r in bars], ['2026-10-23'])

    def test_tencent_rejects_shape_duplicates_future_invalid_ohlc(self):
        cal = cr.verified_calendar(calendar(), NOW)
        valid = ['2026-10-26', 10, 11, 12, 9, 100]
        for rows in ([valid, valid], [['2026-10-27', 10, 11, 12, 9, 100]],
                     [['2026-10-26', 10, 11]], [['2026-10-26', 10, 11, 9, 12, 100]],
                     [['2026-10-26', 10, 11, 12, 9, -1]],
                     [['2026-10-26', math.inf, 11, 12, 9, 1]]):
            with self.subTest(rows=rows), self.assertRaises(cr.DataError):
                cr.tencent_bars(tencent(rows), 'sh600519', cal, NOW)

    def test_qfq_aligns_factors_latest_base_and_amount(self):
        cal = cr.verified_calendar(calendar(), NOW)
        rows = [daily('20261023'), daily()]
        factors = [dict(ts_code=CODE, trade_date='20261023', adj_factor=2),
                   dict(ts_code=CODE, trade_date='20261026', adj_factor=4)]
        bars = cr.qfq_bars(rows, factors, CODE, cal, NOW)
        self.assertEqual(bars[0]['close'], 5.5)
        self.assertEqual(bars[-1]['close'], 11)
        self.assertEqual(bars[-1]['amountYuan'], 1000000)
        with self.assertRaises(cr.DataError):
            cr.qfq_bars(rows, factors[:-1], CODE, cal, NOW)

    def test_qfq_rejects_wrong_code_duplicate_factors_future(self):
        cal = cr.verified_calendar(calendar(), NOW)
        factor = dict(ts_code=CODE, trade_date='20261026', adj_factor=1)
        for rows, factors in (([dict(daily(), ts_code='000001.SZ')], [factor]),
                              ([daily()], [factor, factor]),
                              ([daily('20261027')], [factor])):
            with self.assertRaises(cr.DataError):
                cr.qfq_bars(rows, factors, CODE, cal, NOW)

    def test_daily_mode_is_not_retrieval_timestamp(self):
        now = NOW.replace(hour=10)
        cal = cr.verified_calendar(calendar(), now)
        p = cr.provenance('prices', 'tencent-qfq', ['2026-10-23'], 180, cal, now)
        self.assertEqual(p['dataMode'], 'historical')
        self.assertTrue(p['stale'])
        self.assertEqual(p['asOf'], '2026-10-23')
        self.assertNotEqual(p['asOf'], p['fetchedAt'])
        self.assertFalse(p['complete'])
        self.assertEqual(p['received'], 1)
        now = NOW.replace(hour=9, minute=0)
        p = cr.provenance('prices', 'tencent-qfq', ['2026-10-23'], 180,
                          cr.verified_calendar(calendar(), now), now)
        self.assertEqual(p['dataMode'], 'latest_close')

    def test_moneyflow_does_not_mislabel_supplier_net_as_main(self):
        row = dict(ts_code=CODE, trade_date='20261026', net_mf_amount=7)
        for bucket in ('sm', 'md', 'lg', 'elg'):
            row[f'buy_{bucket}_amount'] = 2
            row[f'sell_{bucket}_amount'] = 1
        result = cr.moneyflow_day(row)
        self.assertIsNone(result['mainNetYuan'])
        self.assertEqual(result['netYuan'], 70000)
        self.assertEqual(result['buyYuan'], 80000)
        self.assertEqual(result['sellYuan'], 40000)
        self.assertIn('active', result['netDefinition'])
        self.assertNotEqual(result['netYuan'], result['buyYuan'] - result['sellYuan'])

    def test_ths_net_is_not_main_and_units_are_ten_thousand(self):
        result = cr.ths_day(dict(ts_code=CODE, trade_date='20261026', net_amount=-2,
                                  buy_lg_amount=1, buy_md_amount=2, buy_sm_amount=-5))
        self.assertIsNone(result['mainNetYuan'])
        self.assertEqual(result['netYuan'], -20000)
        self.assertIsNone(result['largeNetYuan'])
        self.assertIsNone(result['buyYuan'])

    def test_eastmoney_timestamp_exact_and_distinct_from_fetch(self):
        stamp = NOW.replace(hour=15, minute=0)
        row = dict(f12='600519', f13=1, f124=int(stamp.timestamp()), f6=1000000,
                   f62=100000, f184=10, f72=40000, f66=60000, f2=11)
        day, p = cr.eastmoney_day(row, 'sh600519', cr.verified_calendar(calendar(), NOW), NOW)
        self.assertEqual(day['mainNetYuan'], 100000)
        self.assertEqual(p['asOf'], stamp.isoformat())
        self.assertEqual(p['dataMode'], 'latest_close')
        with self.assertRaises(cr.DataError):
            cr.eastmoney_day(dict(row, f124=int((NOW + timedelta(seconds=1)).timestamp())),
                             'sh600519', cr.verified_calendar(calendar(), NOW), NOW)


class ChannelContractTests(unittest.TestCase):
    def test_tencent_integer_display_rounding_has_fixed_raw_unit_boundary(self):
        for scale in (1, 100):
            for residual, expected_status in ((.49, 'partial'), (.51, 'error')):
                raw = [['2026-10-23', 10, 11, 12, 9, 100],
                       ['2026-10-26', 10, 11, 12, 9, 200]]
                refs = [(100 + residual) / scale, (200 - residual) / scale]
                volumes = [dict(ts_code=CODE, trade_date=d, vol=v)
                           for d, v in zip(('20261023', '20261026'), refs)]
                with self.subTest(scale=scale, residual=residual), \
                     patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]), \
                     patch.object(cr, '_get_json', return_value=tencent(raw)):
                    result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
                    self.assertEqual(result['status'], expected_status)
                    if expected_status == 'error':
                        self.assertEqual(result['reason'], 'VOLUME_UNIT_UNVERIFIED')
                    else:
                        self.assertEqual(result['attempts'][-1]['rawUnitsPerHand'], scale)

    def test_tencent_integer_rounding_real_evidence_fixture(self):
        evidence = [('2026-06-25', 48446, 48446.49),
                    ('2026-08-19', 37548, 37547.51),
                    ('2026-10-09', 35111, 35110.51)]
        raw = [[d, 10, 11, 12, 9, value] for d, value, _ in evidence]
        volumes = [dict(ts_code=CODE, trade_date=d.replace('-', ''), vol=ref) for d, _, ref in evidence]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]), \
             patch.object(cr, '_get_json', return_value=tencent(raw)):
            result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['attempts'][-1]['rawUnitsPerHand'], 1)
        self.assertEqual(result['attempts'][-1]['verifiedPositiveSessions'], 3)

    def test_tencent_volume_normalizes_only_consistent_multiday_verified_units(self):
        for multiplier in (1, 100):
            raw = [['2026-10-23', 10, 11, 12, 9, 10 * multiplier],
                   ['2026-10-26', 10, 11, 12, 9, 20 * multiplier]]
            volumes = [dict(ts_code=CODE, trade_date='20261023', vol=10),
                       dict(ts_code=CODE, trade_date='20261026', vol=20)]
            with self.subTest(multiplier=multiplier), \
                 patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]) as query, \
                 patch.object(cr, '_get_json', return_value=tencent(raw)):
                result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
                self.assertEqual(result['status'], 'partial')
                self.assertEqual([r['volumeHands'] for r in result['data']['bars']], [10, 20])
                self.assertEqual([c.args[0] for c in query.call_args_list], ['trade_cal', 'daily', 'stock_basic'])
                self.assertTrue(any('Tushare' in w and 'volume' in w for w in result['warnings']))

    def test_tencent_unknown_mixed_missing_or_insufficient_volume_evidence_fails_channel(self):
        for raw_volumes, reference in (([70, 140], [10, 20]), ([10, 2000], [10, 20]),
                                       ([10, 20], [10]), ([0, 20], [0, 20]),
                                       ([0, 0], [0, 0]), ([10, 0], [0, 0]),
                                       ([10.02, 20], [10, 20])):
            raw = [[d, 10, 11, 12, 9, v] for d, v in zip(('2026-10-23', '2026-10-26'), raw_volumes)]
            volumes = [dict(ts_code=CODE, trade_date=d, vol=v)
                       for d, v in zip(('20261023', '20261026'), reference)]
            with self.subTest(raw=raw_volumes, reference=reference), \
                 patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]), \
                 patch.object(cr, '_get_json', return_value=tencent(raw)):
                result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
                self.assertEqual(result['status'], 'error')
                self.assertEqual(result['reason'], 'VOLUME_UNIT_UNVERIFIED')

    def test_tencent_zero_preserved_but_only_positive_days_establish_units(self):
        raw = [['2026-10-22', 10, 11, 12, 9, 0],
               ['2026-10-23', 10, 11, 12, 9, 10.005],
               ['2026-10-26', 10, 11, 12, 9, 19.995]]
        volumes = [dict(ts_code=CODE, trade_date=d, vol=v)
                   for d, v in zip(('20261022', '20261023', '20261026'), (0, 10, 20))]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]), \
             patch.object(cr, '_get_json', return_value=tencent(raw)):
            result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['data']['bars'][0]['volumeHands'], 0)
        self.assertEqual(result['attempts'][-1]['verifiedPositiveSessions'], 2)

    def test_tencent_missing_volume_provider_is_unverified_without_raw_error(self):
        raw = [['2026-10-23', 10, 11, 12, 9, 10], ['2026-10-26', 10, 11, 12, 9, 20]]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), RuntimeError('SENTINEL private://endpoint')]), \
             patch.object(cr, '_get_json', return_value=tencent(raw)):
            result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
        self.assertEqual(result['reason'], 'VOLUME_UNIT_UNVERIFIED')
        self.assertNotIn('SENTINEL', json.dumps(result))

    def test_overflowing_bucket_total_fails_safely_through_run_channel(self):
        row = dict(ts_code=CODE, trade_date='20261026', net_mf_amount=0)
        for size in ('sm', 'md', 'lg', 'elg'):
            row['buy_' + size + '_amount'] = 1e304
            row['sell_' + size + '_amount'] = None
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload([row])]):
            result = cr.run_channel('sh600519', 'flow', 'tushare-moneyflow', now=NOW)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['reason'], 'INVALID_FLOW_SUM')
        self.assertIsNone(result['data'])
        json.dumps(result, allow_nan=False)

    def test_overflowing_bucket_total_main_always_emits_json(self):
        row = dict(ts_code=CODE, trade_date='20261026', net_mf_amount=0)
        for size in ('sm', 'md', 'lg', 'elg'):
            row['buy_' + size + '_amount'] = 1e304
            row['sell_' + size + '_amount'] = None
        output = io.StringIO()
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload([row])]), \
             patch.object(cr, 'datetime') as clock, patch('sys.stdout', output):
            clock.now.return_value = NOW
            clock.strptime.side_effect = datetime.strptime
            clock.fromisoformat.side_effect = datetime.fromisoformat
            exit_code = cr.main(['sh600519', 'flow', '--channel', 'tushare-moneyflow'])
        self.assertEqual(exit_code, 1)
        result = json.loads(output.getvalue())
        self.assertEqual(result['reason'], 'INVALID_FLOW_SUM')
        self.assertNotIn('Infinity', output.getvalue())

    def test_missing_latest_completed_session_retains_history_never_latest_close(self):
        days = cr.verified_calendar(calendar(), NOW)['completedSessions'][-20:-1]
        rows = [dict(ts_code=CODE, trade_date=d.replace('-', ''), net_amount=2,
                     buy_lg_amount=1, buy_md_amount=2, buy_sm_amount=-1) for d in days]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload(rows)]):
            result = cr.run_channel('sh600519', 'flow', 'tushare-ths', now=NOW)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['provenance']['dataMode'], 'historical')
        self.assertTrue(result['provenance']['stale'])
        self.assertFalse(result['provenance']['complete'])
        self.assertEqual(result['provenance']['received'], 19)
        self.assertEqual(result['provenance']['asOf'], '2026-10-23')
        self.assertEqual(len(result['data']['series'][0]['rows']), 19)

    def test_complete_ths_channel_rejects_pagination_hints_at_either_level(self):
        days = cr.verified_calendar(calendar(), NOW)['completedSessions'][-20:]
        rows = [dict(ts_code=CODE, trade_date=d.replace('-', ''), net_amount=2,
                     buy_lg_amount=1, buy_md_amount=2, buy_sm_amount=-1) for d in days]
        for level in ('top', 'data'):
            for metadata in ({'total': 21}, {'total': True}, {'total': '20'}, {'total': None},
                             {'has_more': True}, {'has_more': 1}, {'has_more': 'true'},
                             {'has_more': 'false'}, {'has_more': None}, {'has_more': -1}):
                raw = payload(rows)
                (raw if level == 'top' else raw['data']).update(metadata)
                with self.subTest(level=level, metadata=metadata), \
                     patch.object(cr, '_query', side_effect=[payload(calendar()), raw]) as query:
                    result = cr.run_channel('sh600519', 'flow', 'tushare-ths', now=NOW)
                self.assertEqual(result['status'], 'error')
                self.assertEqual(result['reason'], 'PAGINATION_UNVERIFIED')
                self.assertIsNone(result['provenance'])
                self.assertEqual(query.call_count, 2)

    def test_complete_dc_channel_accepts_exact_metadata_and_explicit_source_string_parsing(self):
        days = cr.verified_calendar(calendar(), NOW)['completedSessions'][-20:]
        flows = [dict(ts_code=CODE, trade_date=d.replace('-', ''), close='11', net_amount='10',
                      net_amount_rate='10', buy_lg_amount='4', buy_elg_amount='6') for d in days]
        closes = [daily(d.replace('-', '')) for d in days]
        raw = payload(flows)
        raw.update(total=20, has_more=False)
        raw['data'].update(total=20, has_more=0)
        with patch.object(cr, '_query', side_effect=[payload(calendar()), raw, payload(closes)]):
            result = cr.run_channel('sh600519', 'flow', 'tushare-dc', now=NOW)
        self.assertEqual(result['status'], 'ok')
        self.assertTrue(result['provenance']['complete'])
        self.assertEqual(result['data']['series'][0]['rows'][-1]['mainNetYuan'], 100000)

    def test_http_disables_redirects_and_does_not_retry(self):
        from unittest.mock import MagicMock
        session = MagicMock()
        session.__enter__.return_value = session
        session.get.return_value.status_code = 200
        session.get.return_value.iter_content.return_value = iter([b'{', b'}'])
        with patch('requests.Session', return_value=session):
            self.assertEqual(cr._get_json('https://example.invalid', {}, cr.time.monotonic() + 2), {})
        session.get.assert_called_once()
        self.assertFalse(session.get.call_args.kwargs.get('allow_redirects', True))
        self.assertTrue(session.get.call_args.kwargs.get('stream'))
        session.get.return_value.close.assert_called_once()

    def test_oversized_http_stream_stops_reading_and_closes_response_and_session(self):
        from unittest.mock import MagicMock
        session = MagicMock()
        session.__enter__.return_value = session
        session.__exit__.side_effect = lambda *args: (session.close(), False)[1]
        response = session.get.return_value
        response.status_code = 200
        consumed = []

        def chunks():
            for index in range(4):
                consumed.append(index)
                if index == 3:
                    self.fail('Read continued after response limit')
                yield b'x' * 1000000

        response.iter_content.side_effect = lambda **kwargs: chunks()
        with patch.object(cr, '_query', return_value=payload(calendar())), \
             patch('requests.Session', return_value=session):
            result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['reason'], 'RESPONSE_TOO_LARGE')
        self.assertEqual(consumed, [0, 1, 2])
        response.close.assert_called_once()
        session.close.assert_called_once()
        self.assertTrue(session.get.call_args.kwargs.get('stream'))

    def test_permission_numeric_code_in_legacy_exception_is_safe(self):
        with patch.object(cr, '_query', side_effect=RuntimeError('code=-2002, msg=SENTINEL_TOKEN')):
            result = cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)
        self.assertEqual(result['reason'], 'PERMISSION_DENIED')
        self.assertNotIn('SENTINEL', json.dumps(result))

    def test_query_forces_single_attempt_and_small_timeout(self):
        with patch('data_sources.tushare_client.query_via_curl', return_value={}) as query:
            cr._query('daily', {}, '', cr.time.monotonic() + 20)
        self.assertEqual(query.call_args.kwargs['attempts'], 1)
        self.assertLessEqual(query.call_args.kwargs['timeout'], 3)
        self.assertEqual(query.call_args.kwargs['max_response_bytes'], 2000000)

    def test_flow_daily_series_is_not_snapshot_and_incomplete_not_filled(self):
        row = dict(ts_code=CODE, trade_date='20261023', net_amount=2,
                   buy_lg_amount=1, buy_md_amount=2, buy_sm_amount=-1)
        now = NOW.replace(hour=10)
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload([row])]) as query:
            result = cr.run_channel('sh600519', 'flow', 'tushare-ths', now=now)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(query.call_count, 2)
        self.assertIsNone(result['data']['snapshot'])
        series = result['data']['series'][0]
        self.assertEqual(len(series['rows']), 1)
        self.assertEqual(series['provenance']['dataMode'], 'historical')
        self.assertTrue(series['provenance']['stale'])

    def test_permission_exception_is_classified_without_response_body(self):
        with patch.object(cr, '_query', side_effect=RuntimeError('SENTINEL_TOKEN 权限不足 private://url')):
            result = cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)
        self.assertEqual(result['reason'], 'PERMISSION_DENIED')
        self.assertNotIn('SENTINEL', json.dumps(result))

    def test_price_channel_queries_daily_factor_then_optional_exact_master_after_calendar(self):
        factors = [dict(ts_code=CODE, trade_date='20261026', adj_factor=2)]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload([daily()]), payload(factors)]) as query:
            result = cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)
        self.assertEqual([call.args[0] for call in query.call_args_list], ['trade_cal', 'daily', 'adj_factor', 'stock_basic'])
        self.assertEqual(result['status'], 'partial')

    def test_bad_input_does_not_call_network(self):
        with patch.object(cr, '_query') as query:
            for symbol, part, channel in (('600519', 'prices', 'tencent-qfq'),
                                          ('sh600519', 'prices', 'tushare-dc'),
                                          ('sh600519', 'flow', 'unknown')):
                result = cr.run_channel(symbol, part, channel, now=NOW)
                self.assertEqual(result['status'], 'error')
            query.assert_not_called()

    def test_single_channel_sequential_no_fallback_partial_coverage(self):
        volumes = [dict(ts_code=CODE, trade_date=d, vol=100) for d in ('20261023', '20261026')]
        raw = [[d, 10, 11, 12, 9, 100] for d in ('2026-10-23', '2026-10-26')]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]) as query, \
             patch.object(cr, '_get_json', return_value=tencent(raw)) as get:
            result = cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(query.call_count, 3)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(result['provenance']['received'], 2)
        self.assertEqual(result['provenance']['expected'], 180)
        self.assertFalse(result['data']['stockIdentityVerified'])

    def test_credential_exception_is_suppressed_and_never_retried(self):
        with patch.object(cr, '_query', side_effect=RuntimeError('SENTINEL_TOKEN private://secret')) as query:
            result = cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)
        self.assertEqual(query.call_count, 1)
        self.assertNotIn('SENTINEL', json.dumps(result))
        self.assertNotIn('private://', json.dumps(result))
        self.assertEqual(result['reason'], 'SOURCE_UNAVAILABLE')

    def test_success_path_never_opens_for_writing(self):
        actual_open = builtins.open

        def read_only_open(file, mode='r', *args, **kwargs):
            self.assertFalse(any(flag in mode for flag in 'wax+'))
            return actual_open(file, mode, *args, **kwargs)

        volumes = [dict(ts_code=CODE, trade_date=d, vol=100) for d in ('20261023', '20261026')]
        raw = [[d, 10, 11, 12, 9, 100] for d in ('2026-10-23', '2026-10-26')]
        with patch.object(cr, '_query', side_effect=[payload(calendar()), payload(volumes)]), \
             patch.object(cr, '_get_json', return_value=tencent(raw)), \
             patch('builtins.open', side_effect=read_only_open):
            self.assertIn(cr.run_channel('sh600519', 'prices', 'tencent-qfq', now=NOW)['status'], ('ok', 'partial'))

    def test_fresh_entry_import_and_success_cannot_write_or_spawn_hidden_workers(self):
        # A fresh interpreter catches bytecode/temp-file writes that import-time
        # mocks in this test process could miss. The sole permitted process is
        # the parent-launched interpreter; channel transports are mocked.
        code = '''
import os, sys
sys.dont_write_bytecode = True
def audit(event, args):
    if event == "open":
        mode, flags = args[1], args[2]
        if (isinstance(mode, str) and any(c in mode for c in "wax+")) or (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
            raise RuntimeError("WRITE_ATTEMPT")
    if event in ("subprocess.Popen", "os.system", "os.fork"):
        raise RuntimeError("HIDDEN_PROCESS")
sys.addaudithook(audit)
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from data_sources import cockpit_research as cr
now = datetime(2026, 10, 26, 15, 1, tzinfo=ZoneInfo("Asia/Shanghai"))
days = [(now - timedelta(days=i)) for i in range(401)]
items = [["SSE", d.strftime("%Y%m%d"), int(d.weekday() < 5)] for d in days]
cr._query = lambda api, *a: {"code":0, "data":{"fields":["exchange","cal_date","is_open"],"items":items}} if api == "trade_cal" else {"code":0,"data":{"fields":["ts_code","trade_date","vol"],"items":[["600519.SH","20261023",1],["600519.SH","20261026",1]]}}
cr._get_json = lambda *a: {"code":0, "data":{"sh600519":{"qfqday":[["2026-10-23",10,11,12,9,1],["2026-10-26",10,11,12,9,1]]}}}
print(cr.run_channel("sh600519","prices","tencent-qfq", now=now)["status"])
'''
        proc = subprocess.run(['python3', '-B', '-c', code], capture_output=True, text=True, timeout=3)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), 'partial')
        self.assertEqual(proc.stderr, '')

    def test_cli_invalid_channel_json_only(self):
        proc = subprocess.run(['python3', '-B', '-m', 'data_sources.cockpit_research',
                               'sh600519', 'prices', '--channel', 'bad'], capture_output=True, text=True)
        self.assertEqual(proc.stderr, '')
        result = json.loads(proc.stdout)
        self.assertEqual(result['reason'], 'INVALID_REQUEST')


class BoundedTransportTests(unittest.TestCase):
    def test_bounded_reader_success_discards_stderr_and_preserves_response(self):
        import sys
        from data_sources.cockpit_research_transport import bounded_curl
        command = [sys.executable, '-B', '-c', 'import sys;sys.stdin.read();sys.stderr.write("SENTINEL");print("{\\"code\\":0}")']
        self.assertEqual(json.loads(bounded_curl(command, '{}', timeout=1, max_response_bytes=128)), {'code': 0})

    def test_bounded_reader_stops_oversized_child_and_reaps(self):
        import sys
        from data_sources.cockpit_research_transport import bounded_curl
        from data_sources import cockpit_research_transport as transport
        real_popen = subprocess.Popen
        children = []

        def spawn(*args, **kwargs):
            self.assertEqual(kwargs['stderr'], subprocess.DEVNULL)
            process = real_popen(*args, **kwargs)
            children.append(process)
            return process

        command = [sys.executable, '-B', '-c', 'import sys,time;sys.stdin.read();sys.stderr.write("SENTINEL");sys.stdout.write("x"*100000);sys.stdout.flush();time.sleep(5)']
        with patch.object(transport.subprocess, 'Popen', side_effect=spawn):
            with self.assertRaisesRegex(RuntimeError, '^RESPONSE_TOO_LARGE$'):
                bounded_curl(command, '{}', timeout=1, max_response_bytes=128)
        self.assertIsNotNone(children[0].poll())
        self.assertTrue(children[0].stdout.closed)
        self.assertTrue(children[0].stdin.closed)

    def test_bounded_reader_timeout_is_safe_and_reaps(self):
        import sys
        from data_sources.cockpit_research_transport import bounded_curl
        from data_sources import cockpit_research_transport as transport
        real_popen = subprocess.Popen
        children = []

        def spawn(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            children.append(process)
            return process

        command = [sys.executable, '-B', '-c', 'import sys,time;sys.stderr.write("SENTINEL");time.sleep(5)']
        with patch.object(transport.subprocess, 'Popen', side_effect=spawn):
            with self.assertRaisesRegex(RuntimeError, '^TIMEOUT$'):
                bounded_curl(command, '{}', timeout=.05, max_response_bytes=128)
        self.assertIsNotNone(children[0].poll())
        self.assertTrue(children[0].stdout.closed)
        self.assertTrue(children[0].stdin.closed)

    def test_new_transport_bound_is_explicit_and_curlrc_disabled(self):
        from data_sources.tushare_client import query_via_curl
        with patch('data_sources.tushare_client._load_local_token', return_value='SENTINEL_TOKEN'), \
             patch('data_sources.tushare_client.get_http_url', return_value='http://private.invalid'), \
             patch('data_sources.tushare_client._bounded_curl', return_value='{"code":0,"data":{}}') as bounded, \
             patch('data_sources.tushare_client.subprocess.run') as legacy:
            result = query_via_curl('daily', attempts=1, timeout=.5, max_response_bytes=128)
        self.assertEqual(result['code'], 0)
        self.assertEqual(bounded.call_args.args[0][:2], ['curl', '-q'])
        self.assertEqual(bounded.call_args.kwargs['max_response_bytes'], 128)
        legacy.assert_not_called()

    def test_transport_invalid_options_are_rejected_before_credentials(self):
        from data_sources.tushare_client import query_via_curl
        for options in ({'attempts': 0}, {'attempts': True}, {'attempts': 1.5},
                        {'timeout': 0}, {'timeout': float('inf')}, {'timeout': True},
                        {'max_response_bytes': 0}, {'max_response_bytes': True},
                        {'max_response_bytes': 1.5}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                query_via_curl('daily', **options)

    @patch('data_sources.tushare_client.time.sleep')
    @patch('data_sources.tushare_client.subprocess.run')
    @patch('data_sources.tushare_client._load_local_token', return_value='SENTINEL_TOKEN')
    @patch('data_sources.tushare_client.get_http_url', return_value='http://private.invalid')
    def test_transport_one_attempt_and_connect_budget(self, url, token, run, sleep):
        from data_sources.tushare_client import query_via_curl
        run.side_effect = subprocess.TimeoutExpired('curl', 0.5)
        with self.assertRaises(RuntimeError):
            query_via_curl('daily', attempts=1, timeout=0.5)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.kwargs['timeout'], 0.5)
        args = run.call_args.args[0]
        self.assertLessEqual(float(args[args.index('--connect-timeout') + 1]), 0.5)
        sleep.assert_not_called()

    @patch('data_sources.tushare_client.time.sleep')
    @patch('data_sources.tushare_client.subprocess.run')
    @patch('data_sources.tushare_client._load_local_token', return_value='SENTINEL_TOKEN')
    @patch('data_sources.tushare_client.get_http_url', return_value='http://private.invalid')
    def test_transport_default_still_three_attempts(self, url, token, run, sleep):
        from data_sources.tushare_client import query_via_curl
        run.side_effect = subprocess.TimeoutExpired('curl', 15)
        with self.assertRaises(RuntimeError):
            query_via_curl('daily')
        self.assertEqual(run.call_count, 3)
        self.assertEqual(sleep.call_count, 2)


if __name__ == '__main__':
    unittest.main()
