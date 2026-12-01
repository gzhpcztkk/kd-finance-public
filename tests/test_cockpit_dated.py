"""Daily industry data must prove its trading date, not echo the request."""
from copy import deepcopy
from datetime import datetime
import importlib
import json
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo


NOW = datetime(2026, 10, 25, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
DAY = '20261023'
FIELDS = ['trade_date', 'ts_code', 'industry', 'pct_change', 'net_amount']


def payload(rows=None):
    return {'code': 0, 'msg': '', 'data': {'fields': list(FIELDS), 'items': rows if rows is not None else [
        [DAY, '881101.TI', '种植业与林业', -0.08, 0],
        [DAY, '881108.TI', '化学原料', 1.2, 1.25],
    ]}}


class DatedIndustryTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.import_module('a_share_cockpit.dated_sources')

    def parse(self, data):
        return self.module.parse_dated_industry(data, NOW, DAY)

    def test_returned_dates_prove_daily_close_not_retrieval_time(self):
        result = self.parse(payload())
        self.assertEqual(result['id'], 'industry')
        self.assertEqual(result['asOf'], DAY)
        self.assertEqual(result['dataMode'], 'daily_close')
        self.assertFalse(result['stale'])
        self.assertEqual(result['timeEvidence'], {
            'precision': 'trading_day', 'field': 'trade_date', 'value': DAY,
            'basis': 'published_daily_dataset'})
        self.assertEqual(result['rows'][1]['netYi'], 1.25)
        self.assertEqual(result['rows'][0]['netYi'], 0)
        self.assertEqual(result['rows'][0]['code'], '881101.TI')
        self.assertEqual(result['coverage']['received'], 2)
        self.assertIsNone(result['coverage']['expected'])
        self.assertFalse(result['coverage']['complete'])
        self.assertIn('覆盖', result['note'])

    def test_missing_or_wrong_or_mixed_returned_date_rejected(self):
        for date in (None, '', '20261022', '2026-10-23', 20261023):
            with self.subTest(date=date):
                data = payload()
                data['data']['items'][0][0] = date
                result = self.parse(data)
                self.assertEqual(result['status'], 'unavailable')
                self.assertIsNone(result['asOf'])
                self.assertEqual(result['rows'], [])

    def test_duplicate_or_invalid_industry_identity_rejected(self):
        for code in ('881101.TI', '', None, '600000.SH'):
            with self.subTest(code=code):
                data = payload()
                data['data']['items'][1][1] = code
                self.assertEqual(self.parse(data)['status'], 'unavailable')

    def test_missing_nonfinite_and_boolean_values_remain_null_not_zero(self):
        for value in (None, '', '--', float('nan'), float('inf'), True):
            with self.subTest(value=value):
                data = payload()
                data['data']['items'][0][3:] = [value, value]
                result = self.parse(data)
                self.assertEqual(result['status'], 'partial')
                self.assertIsNone(result['rows'][0]['netYi'])
                self.assertIsNone(result['rows'][0]['changePct'])
                json.dumps(result, allow_nan=False)

    def test_no_usable_fund_flow_is_unavailable_not_empty_zero_rank(self):
        result = self.parse(payload([[DAY, '881101.TI', '种植业与林业', 1, None]]))
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['rows'], [])

    def test_response_limit_is_truncation_not_success(self):
        data = payload([[DAY, f'{880000+i}.TI', '行业', 1, 2] for i in range(5000)])
        result = self.parse(data)
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['error'], 'RESPONSE_TRUNCATED')
        self.assertFalse(result['coverage']['complete'])

    def test_malformed_and_empty_envelopes_do_not_pass(self):
        cases = [None, [], {}, {'code': 1, 'data': payload()['data']}, payload([])]
        for mutation in ('duplicate_field', 'missing_field', 'short_row', 'invalid_name', 'has_more'):
            data = deepcopy(payload())
            if mutation == 'duplicate_field':
                data['data']['fields'][0] = 'ts_code'
            elif mutation == 'missing_field':
                data['data']['fields'][0] = 'unknown'
            elif mutation == 'short_row':
                data['data']['items'][0].pop()
            elif mutation == 'invalid_name':
                data['data']['items'][0][2] = None
            else:
                data['data']['has_more'] = True
            cases.append(data)
        for data in cases:
            with self.subTest(data=data):
                self.assertEqual(self.parse(data)['status'], 'unavailable')

    def test_fetch_passes_exact_completed_day_and_does_not_write_cache(self):
        with patch('data_sources.tushare_client.query_via_curl', return_value=payload()) as query, \
                patch.object(self.module, 'local_now', return_value=NOW):
            result = self.module.fetch_dated_industry(NOW, DAY)
        self.assertEqual(query.call_args.args[:2], ('moneyflow_ind_ths', {'trade_date': DAY}))
        self.assertEqual(result['asOf'], DAY)
        self.assertEqual(result['attempts'][0]['status'], 'ok')
        self.assertIsNotNone(result['fetchedAt'])

    def test_fetch_rejects_uncompleted_or_invalid_day_without_network(self):
        intraday = datetime(2026, 10, 23, 14, tzinfo=ZoneInfo('Asia/Shanghai'))
        with patch('data_sources.tushare_client.query_via_curl') as query:
            for now, day in ((NOW, ''), (NOW, '20260230'), (NOW, '20261026'), (intraday, DAY)):
                with self.subTest(day=day, now=now):
                    result = self.module.fetch_dated_industry(now, day)
                    self.assertEqual(result['status'], 'unavailable')
            query.assert_not_called()

    def test_fetch_errors_are_sanitized(self):
        with patch('data_sources.tushare_client.query_via_curl', side_effect=RuntimeError('TOKEN-PRIVATE-URL')):
            result = self.module.fetch_dated_industry(NOW, DAY)
        self.assertEqual(result['error'], 'SOURCE_FAILED')
        self.assertNotIn('TOKEN-PRIVATE-URL', json.dumps(result))
        self.assertIsNone(result['asOf'])
        self.assertEqual(result['attempts'][0]['status'], 'failed')

    def test_reported_total_mismatch_cannot_claim_complete_response(self):
        for total in (1, 3, '2', True):
            for location in ('payload', 'data'):
                with self.subTest(total=total, location=location):
                    data = payload()
                    envelope = data if location == 'payload' else data['data']
                    envelope['total'] = total
                    self.assertEqual(self.parse(data)['error'], 'RESPONSE_TRUNCATED')

    def test_field_order_is_not_assumed(self):
        data = payload()
        data['data']['fields'].reverse()
        for row in data['data']['items']:
            row.reverse()
        self.assertEqual(self.parse(data)['rows'][1]['netYi'], 1.25)

    def test_intraday_previous_completed_date_never_becomes_live(self):
        now = datetime(2026, 10, 26, 10, tzinfo=ZoneInfo('Asia/Shanghai'))
        result = self.module.parse_dated_industry(payload(), now, DAY)
        self.assertEqual(result['dataMode'], 'daily_close')
        self.assertEqual(result['asOf'], DAY)

    def test_guard_compares_shanghai_time_and_rejects_naive_clock(self):
        utc_before_close = datetime(2026, 10, 23, 6, 59, tzinfo=ZoneInfo('UTC'))
        utc_after_close = datetime(2026, 10, 23, 7, 1, tzinfo=ZoneInfo('UTC'))
        self.assertEqual(self.module.parse_dated_industry(payload(), utc_before_close, DAY)['status'], 'unavailable')
        self.assertEqual(self.module.parse_dated_industry(payload(), utc_after_close, DAY)['dataMode'], 'daily_close')
        self.assertEqual(self.module.parse_dated_industry(payload(), NOW.replace(tzinfo=None), DAY)['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
