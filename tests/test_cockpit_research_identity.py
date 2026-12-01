"""Price identity is actual exact master evidence, never a symbol-prefix claim."""
import os
import unittest
from unittest.mock import patch

from data_sources import cockpit_research as cr
from tests.test_cockpit_research import NOW, CODE, calendar, daily, payload


def master(**changes):
    return dict(dict(ts_code=CODE, symbol='600519', name='贵州茅台', exchange='SSE',
                     market='主板', list_status='L', list_date='20010827', industry='白酒'), **changes)


class PriceIdentityTests(unittest.TestCase):
    def run_prices(self, identity_payload):
        def query(api, params, fields, deadline):
            if api == 'trade_cal': return payload(calendar())
            if api == 'daily': return payload([daily()])
            if api == 'adj_factor': return payload([dict(ts_code=CODE, trade_date='20261026', adj_factor=1)])
            self.assertEqual(api, 'stock_basic')
            self.assertEqual(params, dict(ts_code=CODE, list_status='L'))
            if isinstance(identity_payload, Exception): raise identity_payload
            return identity_payload
        with patch.object(cr, '_query', side_effect=query):
            return cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)

    def test_exact_master_enables_bound_price_identity_evidence(self):
        result = self.run_prices(payload([master()]))
        self.assertTrue(result['data']['stockIdentityVerified'])
        evidence = result['data']['identityEvidence']
        self.assertEqual(set(evidence), {'version', 'checkedAt', 'identity'})
        self.assertEqual(evidence['version'], 'active-stock-basic-exact-v1')
        self.assertEqual(evidence['checkedAt'], result['provenance']['fetchedAt'])
        self.assertEqual(evidence['identity']['code'], 'sh600519')
        self.assertEqual(evidence['identity']['provider'], 'Tushare')

    def test_bad_or_unavailable_master_does_not_erase_valid_bars(self):
        for value in [payload([]), payload([master(ts_code='000001.SZ')]),
                      payload([master(exchange='SZSE')]), payload([master(list_status='D')]), payload([master(market='基金')]),
                      payload([master(list_date='20990101')]), payload([master(), master()]),
                      cr.DataError('TIMEOUT'), RuntimeError('token=SENTINEL')]:
            with self.subTest(value=type(value).__name__):
                result = self.run_prices(value)
                self.assertEqual(len(result['data']['bars']), 1)
                self.assertFalse(result['data']['stockIdentityVerified'])
                self.assertIsNone(result['data'].get('identityEvidence'))
                self.assertNotIn('SENTINEL', str(result))

    def test_identity_deadline_exhausted_never_starts_query(self):
        with patch.object(cr.time, 'monotonic', return_value=10), patch.object(cr, '_query') as query:
            self.assertIsNone(cr._price_identity('sh600519', NOW, 9, [dict(date='2026-10-26')]))
            query.assert_not_called()

    def test_identity_listing_after_any_price_bar_is_not_bound(self):
        result = self.run_prices(payload([master(list_date='20261027')]))
        self.assertFalse(result['data']['stockIdentityVerified'])
        self.assertEqual(len(result['data']['bars']), 1)

    def test_worker_budget_bounds_python_deadline_and_rejects_unsafe_values(self):
        for value, expected in [('6000', 15.5), ('12000', 21.5), ('1000', 10.5)]:
            with patch.dict(os.environ, {'KD_RESEARCH_BUDGET_MS': value}), patch.object(cr.time, 'monotonic', return_value=10), \
                 patch.object(cr, '_query', side_effect=cr.DataError('TIMEOUT')) as query:
                result = cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)
                self.assertEqual(query.call_args.args[3], expected)
                self.assertEqual(result['status'], 'error')
        for value in ['NaN', 'inf', '-1', '12001', '1e4', '', '100', '0']:
            with patch.dict(os.environ, {'KD_RESEARCH_BUDGET_MS': value}), patch.object(cr, '_query') as query:
                result = cr.run_channel('sh600519', 'prices', 'tushare-qfq', now=NOW)
                self.assertEqual(result['status'], 'error')
                query.assert_not_called()

    def test_optional_identity_has_one_second_sub_budget_and_skips_near_deadline(self):
        with patch.object(cr.time, 'monotonic', return_value=10), patch.object(cr, '_query', return_value=payload([master()])) as query:
            evidence = cr._price_identity('sh600519', NOW, 20, [dict(date='2026-10-26')])
            self.assertIsNotNone(evidence)
            self.assertLessEqual(query.call_args.args[3], 11)
        with patch.object(cr.time, 'monotonic', return_value=10), patch.object(cr, '_query') as query:
            self.assertIsNone(cr._price_identity('sh600519', NOW, 10.2, [dict(date='2026-10-26')]))
            query.assert_not_called()


if __name__ == '__main__':
    unittest.main()
