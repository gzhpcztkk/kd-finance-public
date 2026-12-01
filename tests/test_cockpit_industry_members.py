"""Synthetic contract tests; no live provider dependencies."""
import copy
import importlib.util
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

NOW = datetime(2026,10,27,10,tzinfo=ZoneInfo('Asia/Shanghai'))
FIELDS = 'ts_code,con_code,con_name,in_date,out_date,is_new'


def payload(rows=None):
    return dict(code=0,data=dict(fields=FIELDS.split(','),items=rows if rows is not None else [
        ['881101.TI','600000.SH','浦发银行',None,None,'Y'],
        ['881101.TI','000001.SZ','平安银行',None,None,'Y'],
        ['881101.TI','600001.SH','历史成员',None,'20200101','N']]))


class IndustryMembersTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('a_share_cockpit.industry_members'), 'bounded industry member adapter must exist')
        from a_share_cockpit import industry_members
        return industry_members

    def test_exact_current_snapshot_membership_and_fixed_query(self):
        m = self.module(); calls=[]
        def query(api,params,fields,**options):
            calls.append((api,params,fields,options)); return payload()
        r=m.fetch_members(NOW,'881101.TI',query=query)
        self.assertEqual(r['state'],'ok'); self.assertIsNone(r['asOf'])
        self.assertEqual(r['rows'],[{'code':'sh600000','name':'浦发银行'},{'code':'sz000001','name':'平安银行'}])
        self.assertEqual(calls[0][:3],('ths_member',{'ts_code':'881101.TI'},FIELDS))
        self.assertEqual(calls[0][3]['attempts'],1)

    def test_membership_unknown_wrong_identity_duplicates_and_pagination_fail_closed(self):
        m=self.module()
        variants=[]
        for index,value in [(0,'881102.TI'),(1,'bad'),(2,'<script>'),(5,None),(5,'?'),(4,'20200101')]:
            p=payload();p['data']['items'][0][index]=value;variants.append(p)
        p=payload();p['data']['items'].append(p['data']['items'][0]);variants.append(p)
        for extra in ({'has_more':True},{'total':99}):
            p=payload();p['data'].update(extra);variants.append(p)
        variants.extend([payload([]),payload([payload()['data']['items'][0]]*2000)])
        for p in variants:
            r=m.fetch_members(NOW,'881101.TI',query=lambda *a,**kw:p)
            self.assertEqual(r['state'],'unavailable');self.assertEqual(r['rows'],[])

    def test_invalid_query_never_calls_source_and_errors_are_fixed(self):
        m=self.module()
        for code in ('881101','sh600000','881101.TI;curl','881101.TI\n'):
            with patch('data_sources.tushare_client.query_via_curl') as q:
                with self.assertRaises(ValueError):m.fetch_members(NOW,code)
                q.assert_not_called()
        def fail(*a,**kw):raise RuntimeError('SECRET credential')
        self.assertNotIn('SECRET',str(m.fetch_members(NOW,'881101.TI',query=fail)))

    def test_bounded_service_uses_only_validated_argument(self):
        m=self.module()
        with patch('a_share_cockpit.market.run_bounded', return_value={'error':'SOURCE_TIMEOUT'}) as run:
            result=m.get_members('881101.TI')
            self.assertEqual(result['state'],'unavailable')
            self.assertEqual(run.call_args.args[0][-1],'881101.TI')
            self.assertLessEqual(run.call_args.kwargs['timeout'],10)

