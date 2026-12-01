"""Bounded THS current-membership snapshots; never historical industry joins.

Contract: https://tushare.pro/document/2?doc_id=261 (checked 2026-10-27).
in_date/out_date are documented as not yet available. Only explicit is_new=Y
qualifies; a successful undated response never inherits the flow trading date.
"""
from datetime import datetime
import re
import sys
import threading

from .market_time import local_now, parse_time

FIELDS = 'ts_code,con_code,con_name,in_date,out_date,is_new'
CAP = 2000
NOTE_OK = '同花顺当前成员快照（is_new=Y）；无成员生效时间，不代表资金流日期的历史成分。'
NOTE_UNAVAILABLE = '同行业当前成员未验证；不使用同名板块或其他供应商替代。'
_slots = threading.BoundedSemaphore(2)


def valid_code(code):
    return isinstance(code, str) and re.fullmatch(r'[0-9]{6}\.TI', code) is not None


def safe_name(name):
    return isinstance(name, str) and name == name.strip() and bool(re.fullmatch(r'[\w\u4e00-\u9fff *().（）&·-]{1,40}', name))


def unavailable(code, now=None):
    return dict(readOnly=True, code=code, state='unavailable', fetchedAt=(now or local_now()).isoformat(),
                asOf=None, rows=[], note=NOTE_UNAVAILABLE)


def fetch_members(now, code, *, query=None):
    if not valid_code(code):
        raise ValueError('INVALID_CODE')
    from data_sources.cockpit_research import strict_rows
    from data_sources.cockpit_emotion import CODE, canonical
    from data_sources.tushare_client import query_via_curl
    try:
        payload = (query or query_via_curl)('ths_member', {'ts_code':code}, FIELDS,
            attempts=1, timeout=6, max_response_bytes=1_000_000)
        rows = strict_rows(payload, cap=CAP)
        if set(payload['data']['fields']) != set(FIELDS.split(',')):
            raise ValueError('INVALID_SCHEMA')
        seen, members = set(), []
        for row in rows:
            stock = row['con_code']
            if (row['ts_code'] != code or not isinstance(stock,str) or
                    not re.fullmatch(r'[0-9]{6}\.(SH|SZ|BJ)',stock) or stock in seen or
                    row['is_new'] not in ('Y','N') or not safe_name(row['con_name'])):
                raise ValueError('INVALID_MEMBERS')
            seen.add(stock)
            for field in ('in_date','out_date'):
                value = row[field]
                if value not in (None,''):
                    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{8}',value):
                        raise ValueError('INVALID_DATE')
                    datetime.strptime(value,'%Y%m%d')
            if row['is_new'] == 'Y':
                if row['out_date'] not in (None,'') or row['in_date'] and row['in_date'] > now.strftime('%Y%m%d'):
                    raise ValueError('CONFLICTING_MEMBERSHIP')
                if CODE.fullmatch(stock):
                    members.append(dict(code=canonical(stock),name=row['con_name']))
        if not members:
            raise ValueError('NO_VERIFIED_MEMBERS')
        return dict(readOnly=True,code=code,state='ok',fetchedAt=local_now().isoformat(),asOf=None,
                    rows=sorted(members,key=lambda r:r['code']),note=NOTE_OK)
    except Exception:
        return unavailable(code)


def get_members(code):
    """No cache or background refresh; one isolated fixed worker per request."""
    if not valid_code(code):
        raise ValueError('INVALID_CODE')
    from .market import run_bounded
    if not _slots.acquire(blocking=False):
        return unavailable(code)
    try:
        result = run_bounded([sys.executable,'-B','-m','a_share_cockpit.market_worker',
                              'industry_members',local_now().isoformat(),code], timeout=8, max_bytes=500_000)
        rows = result.get('rows')
        if (result.get('readOnly') is not True or result.get('code') != code or result.get('state') != 'ok' or
                result.get('asOf') is not None or parse_time(result.get('fetchedAt')) is None or
                not isinstance(rows,list) or not 0 < len(rows) < CAP or
                any(not isinstance(r,dict) or set(r) != {'code','name'} or not isinstance(r['code'],str) or
                    not re.fullmatch(r'(sh6[0-9]{5}|sz[03][0-9]{5}|bj[489][0-9]{5})',r['code']) or
                    not safe_name(r['name']) for r in rows) or
                [r['code'] for r in rows] != sorted({r['code'] for r in rows})):
            return unavailable(code)
        return dict(readOnly=True,code=code,state='ok',fetchedAt=result['fetchedAt'],asOf=None,rows=rows,note=NOTE_OK)
    finally:
        _slots.release()
