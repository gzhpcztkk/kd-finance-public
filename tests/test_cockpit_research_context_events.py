"""Source admission fixtures: never production fallback data."""
import builtins
import importlib
import inspect
import json
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

NOW = datetime(2026, 10, 26, 8, 50, tzinfo=ZoneInfo('Asia/Shanghai'))


class ContextEventsTests(unittest.TestCase):
    def test_public_adapter_functions_have_parameter_and_return_annotations(self):
        for module, names in ((self.context(), ('parse_master', 'parse_membership', 'parse_comparison', 'run')),
                              (self.events(), ('safe_url', 'request_json', 'search_links', 'parse_page', 'run'))):
            for name in names:
                with self.subTest(function=f'{module.__name__}.{name}'):
                    signature = inspect.signature(getattr(module, name))
                    self.assertIsNot(signature.return_annotation, inspect.Signature.empty)
                    self.assertTrue(all(p.annotation is not inspect.Parameter.empty for p in signature.parameters.values()))

    def context(self):
        return importlib.import_module('data_sources.cockpit_research_context')

    def events(self):
        return importlib.import_module('data_sources.cockpit_research_events')

    def master(self, **changes):
        row = dict(ts_code='600519.SH', symbol='600519', name='贵州茅台', exchange='SSE',
                   market='主板', list_status='L', list_date='20010827', industry='白酒')
        row.update(changes)
        return {'code': 0, 'data': {'fields': list(row), 'items': [list(row.values())]}}

    def test_stock_requires_exact_active_master_record(self):
        c = self.context()
        result = c.parse_master(self.master(), 'sh600519', NOW)
        self.assertEqual(result['securityKind'], 'stock')
        self.assertIsNone(result['industry'])  # stock_basic has no provider board ID
        for changes in (dict(ts_code='000001.SH'), dict(symbol='000001'),
                        dict(list_status='D'), dict(list_date='20271026'), dict(exchange='SZSE')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                c.parse_master(self.master(**changes), 'sh600519', NOW)

    def test_empty_master_is_unknown_not_index_or_fund(self):
        p = self.master(); p['data']['items'] = []
        self.assertEqual(self.context().parse_master(p, 'sh000001', NOW)['securityKind'], 'unknown')

    def test_context_fixed_single_query_and_no_writes(self):
        from data_sources import cockpit_research as cr
        with patch.object(cr, '_query', side_effect=[self.master(), ValueError('no membership')]) as q, patch.object(builtins, 'open', side_effect=AssertionError('WRITE')):
            result = cr.run_channel('sh600519', 'context', 'tushare-stock-basic', now=NOW)
        self.assertEqual(result['data']['securityKind'], 'stock')
        self.assertEqual(q.call_count, 2)
        self.assertEqual(q.call_args_list[0].args[0], 'stock_basic')
        self.assertEqual(q.call_args_list[0].args[1], {'ts_code': '600519.SH', 'list_status': 'L'})
        self.assertEqual(q.call_args_list[1].args[0], 'index_member_all')
        self.assertEqual(q.call_args_list[1].args[1], {'ts_code': '600519.SH', 'is_new': 'Y'})

    def test_membership_requires_exact_current_effective_record(self):
        c = self.context()
        row = dict(ts_code='600519.SH', l1_code='801120.SI', l1_name='食品饮料',
                   in_date='20210101', out_date=None, is_new='Y')
        self.assertEqual(c.parse_membership([row], 'sh600519', NOW),
                         dict(code='801120.SI', name='食品饮料', provider='Tushare/SW', membershipAsOf='2021-01-01'))
        for changed in (dict(ts_code='000001.SZ'), dict(in_date='20271026'), dict(out_date='20261023'), dict(is_new='N')):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                c.parse_membership([dict(row, **changed)], 'sh600519', NOW)

    def test_comparisons_are_all_same_completed_date_or_rejected(self):
        c = self.context(); rows = [dict(ts_code='600519.SH', trade_date='20261023', pct_chg=1),
                                   dict(ts_code='801120.SI', trade_date='20261023', pct_change=2),
                                   dict(ts_code='399300.SZ', trade_date='20261023', pct_chg=3)]
        r = c.parse_comparison(rows, 'sh600519', '801120.SI', '20261023')
        self.assertEqual(r['comparisonDate'], '2026-10-23'); self.assertEqual(r['stockReturnPct'], 1)
        for changed in (dict(trade_date='20261022'), dict(ts_code='801780.SI'), dict(pct_change=True)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                c.parse_comparison([rows[0], dict(rows[1], **changed), rows[2]], 'sh600519', '801120.SI', '20261023')

    def test_official_url_allowlist_rejects_unsafe_forms(self):
        e = self.events()
        good = 'https://static.cninfo.com.cn/finalpage/2026-10-23/123.PDF'
        self.assertEqual(e.safe_url(good), good)
        for url in ('http://static.cninfo.com.cn/finalpage/a.pdf', 'https://127.0.0.1/a',
                    'https://static.cninfo.com.cn:444/finalpage/a.pdf',
                    'https://u:user@example.test/finalpage/a.pdf',
                    'https://static.cninfo.com.cn/finalpage/../a.pdf',
                    'https://static.cninfo.com.cn/finalpage/%2e%2e/a.pdf',
                    good+'?token=SECRET', 'https://evil.test/a'):
            with self.subTest(url=url), self.assertRaises(ValueError): e.safe_url(url)

    def row(self, **changes):
        row = dict(secCode='600519', orgId='gssh0600519', announcementId='123',
                   announcementTime=int(NOW.timestamp()*1000)-86400000,
                   announcementTitle='<em>公告</em>\x00 <script>x</script>',
                   adjunctUrl='finalpage/2026-10-25/123.PDF')
        row.update(changes)
        return row

    def test_events_exact_issuer_separate_dates_dedupe_and_sanitize(self):
        e = self.events()
        data = e.parse_page({'totalAnnouncement': 2, 'hasMore': False,
                             'announcements': [self.row(), self.row()]},
                            'sh600519', 'gssh0600519', NOW)
        self.assertEqual(len(data['items']), 1)
        item = data['items'][0]
        self.assertTrue(item['verifiedIssuer'])
        self.assertIsNone(item['eventAt'])
        self.assertNotIn('<', item['title']); self.assertNotIn('\x00', item['title'])
        self.assertTrue(data['coverage']['complete'])
        for changes in (dict(secCode='000001'), dict(orgId='wrong'), dict(announcementTime=True), dict(announcementId='wrong-id')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                e.parse_page({'totalAnnouncement': 1, 'announcements': [self.row(**changes)]},
                             'sh600519', 'gssh0600519', NOW)

    def test_paginated_partial_and_verified_empty(self):
        e = self.events()
        partial = e.parse_page({'totalAnnouncement': 21, 'hasMore': True, 'announcements': [self.row()]}, 'sh600519', 'gssh0600519', NOW)
        self.assertFalse(partial['coverage']['complete'])
        empty = e.parse_page({'totalAnnouncement': 0, 'hasMore': False, 'announcements': None}, 'sh600519', 'gssh0600519', NOW)
        self.assertEqual(empty['sourceStatus'], 'verified_empty_window')
        self.assertTrue(empty['coverage']['complete'])
        with self.assertRaises(ValueError): e.parse_page({'totalAnnouncement': 0, 'hasMore': True, 'announcements': []}, 'sh600519', 'gssh0600519', NOW)

    def test_missing_issuer_and_event_transport_redirect_are_rejected(self):
        from data_sources.cockpit_research_transport import bounded_curl
        e = self.events(); row = self.row(); del row['orgId']
        with self.assertRaises(ValueError):
            e.parse_page({'totalAnnouncement': 1, 'hasMore': False, 'announcements': [row]}, 'sh600519', 'gssh0600519', NOW)
        with patch('data_sources.cockpit_research_transport.bounded_curl', return_value='{}\n302') as q:
            with self.assertRaises(ValueError): e.request_json(e.DIRECTORY, None, 10**20)
        argv = q.call_args.args[0]
        self.assertEqual(argv[:2], ['curl', '-q']); self.assertNotIn('-L', argv)
        self.assertEqual(q.call_args.kwargs['max_response_bytes'], 2000000)

    def test_bj_unsupported_and_failures_never_become_empty_success(self):
        from data_sources import cockpit_research as cr
        for symbol in ('bj920001', 'sh000001', 'sz600519'):
            with patch('data_sources.cockpit_research_events.request_json') as q:
                result = cr.run_channel(symbol, 'events', 'cninfo-filings', now=NOW)
            q.assert_not_called()
            self.assertEqual(result['status'], 'error')
        with patch('data_sources.cockpit_research_events.request_json', side_effect=ValueError('token=SECRET')):
            result = cr.run_channel('sh600519', 'events', 'cninfo-filings', now=NOW)
        self.assertEqual(result['status'], 'error')
        self.assertNotIn('SECRET', json.dumps(result))


if __name__ == '__main__': unittest.main()
