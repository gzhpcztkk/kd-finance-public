"""One exact active-equity master query. No snapshots or inferred instrument kinds."""
import re
from datetime import datetime, timedelta
from typing import Any

FIELDS = 'ts_code,symbol,name,exchange,market,list_status,list_date,industry'
MEMBER_FIELDS = 'l1_code,l1_name,ts_code,in_date,out_date,is_new'
METHOD = 'active-stock-basic-exact-identity-v1'


def parse_master(payload: Any, symbol: str, now: datetime) -> dict[str, Any]:
    from data_sources.cockpit_research import strict_rows, DataError
    from a_share_cockpit.breadth import validated_listing, listed_codes
    rows = strict_rows(payload, required=False, cap=2)
    result = dict(securityKind='unknown', industry=None, stockReturnPct=None,
                  industryReturnPct=None, indexReturnPct=None, comparisonDate=None,
                  frontRowEvidence=[], identity=None,
                  coverageReasons=['INDUSTRY_BOARD_ID_UNAVAILABLE', 'COMPARISON_DATES_UNVERIFIED'])
    if not rows:
        result['coverageReasons'].append('INSTRUMENT_TYPE_UNVERIFIED')
        return result
    ts_code = symbol[2:] + '.' + symbol[:2].upper()
    exchange = {'sh': 'SSE', 'sz': 'SZSE', 'bj': 'BSE'}[symbol[:2]]
    try:
        validated = validated_listing(payload, exchange)
        codes = listed_codes(validated, now.strftime('%Y%m%d'))
        row = rows[0]
        if (len(rows) != 1 or codes != [symbol] or row.get('ts_code') != ts_code or
                row.get('symbol') != symbol[2:] or row.get('exchange') != exchange or
                row.get('list_status') != 'L' or not isinstance(row.get('name'), str) or
                not row['name'].strip() or len(row['name']) > 80 or
                re.search(r'[<>\x00-\x1f\x7f]', row['name'])):
            raise ValueError('INVALID_IDENTITY')
        result.update(securityKind='stock', identity=dict(code=symbol, tsCode=ts_code,
                      name=row['name'], exchange=exchange, market=row.get('market'),
                      listDate=datetime.strptime(row['list_date'], '%Y%m%d').date().isoformat(),
                      listStatus='L', provider='Tushare'))
        return result
    except (ValueError, KeyError, TypeError):
        raise DataError('INVALID_IDENTITY') from None


def parse_membership(rows: list[dict[str, Any]], symbol: str, now: datetime) -> dict[str, Any]:
    from data_sources.cockpit_research import DataError
    if len(rows) != 1: raise DataError('INVALID_MEMBERSHIP')
    r = rows[0]
    try:
        start = datetime.strptime(r['in_date'], '%Y%m%d').date()
        end = None if r.get('out_date') in (None, '') else datetime.strptime(r['out_date'], '%Y%m%d').date()
        if (r.get('ts_code') != symbol[2:]+'.'+symbol[:2].upper() or r.get('is_new') != 'Y' or
                start > now.date() or end is not None and end <= now.date() or
                not re.fullmatch(r'\d{6}\.SI', r.get('l1_code', '')) or
                not isinstance(r.get('l1_name'), str) or not 0 < len(r['l1_name']) <= 80 or
                re.search(r'[<>\x00-\x1f\x7f]', r['l1_name'])):
            raise ValueError('INVALID_MEMBERSHIP')
        return dict(code=r['l1_code'], name=r['l1_name'], provider='Tushare/SW', membershipAsOf=start.isoformat())
    except (KeyError, ValueError, TypeError):
        raise DataError('INVALID_MEMBERSHIP') from None


def parse_comparison(rows: list[dict[str, Any]], symbol: str, industry_code: str, day: str) -> dict[str, Any]:
    from data_sources.cockpit_research import DataError, number
    specs = [(symbol[2:]+'.'+symbol[:2].upper(), 'pct_chg'), (industry_code, 'pct_change'), ('399300.SZ', 'pct_chg')]
    if len(rows) != 3: raise DataError('INVALID_COMPARISON')
    values = []
    for row, (code, field) in zip(rows, specs):
        if row.get('ts_code') != code or row.get('trade_date') != day: raise DataError('INVALID_COMPARISON')
        try:
            value = number(row[field])
            if not -100 <= value <= 10000: raise ValueError('INVALID_COMPARISON')
        except (KeyError, ValueError): raise DataError('INVALID_COMPARISON') from None
        values.append(value)
    comparison_day = datetime.strptime(day, '%Y%m%d').date().isoformat()
    return dict(stockReturnPct=values[0], industryReturnPct=values[1], indexReturnPct=values[2], comparisonDate=comparison_day,
                comparisonEvidence=dict(frequency='daily', tradeDate=comparison_day, stockCode=symbol,
                    industryCode=industry_code, indexCode='399300.SZ', indexName='沪深300', stockProvider='Tushare',
                    industryProvider='Tushare/SW', indexProvider='Tushare'))


def run(symbol: str, now: datetime, deadline: float) -> dict[str, Any]:
    from data_sources.cockpit_research import _query, strict_rows, DataError, verified_calendar
    p = _query('stock_basic', {'ts_code': symbol[2:] + '.' + symbol[:2].upper(), 'list_status': 'L'}, FIELDS, deadline)
    data = parse_master(p, symbol, now)
    if data['securityKind'] == 'stock':
        try:
            rows = strict_rows(_query('index_member_all', {'ts_code': symbol[2:]+'.'+symbol[:2].upper(), 'is_new': 'Y'}, MEMBER_FIELDS, deadline), cap=100)
            data['industry'] = parse_membership(rows, symbol, now)
            r = rows[0]
            data['membershipEvidence'] = dict(inDate=r['in_date'], outDate=r.get('out_date'), isNew=r['is_new'])
            data['coverageReasons'].remove('INDUSTRY_BOARD_ID_UNAVAILABLE')
        except Exception as exc:
            data['coverageReasons'].append('MEMBERSHIP_RESTRICTED' if isinstance(exc, DataError) and str(exc) == 'PERMISSION_DENIED' else 'MEMBERSHIP_UNAVAILABLE')
    if data['industry'] is not None:
        try:
            cal = verified_calendar(strict_rows(_query('trade_cal', dict(exchange='SSE', start_date=(now-timedelta(days=400)).strftime('%Y%m%d'), end_date=now.strftime('%Y%m%d')),
                       'exchange,cal_date,is_open', deadline)), now)
            day = cal['lastCompletedSession']
            validity = data['membershipEvidence']
            if validity['inDate'] > day or validity['outDate'] and validity['outDate'] <= day:
                raise DataError('INVALID_COMPARISON')
            specs = [('daily', symbol[2:]+'.'+symbol[:2].upper(), 'pct_chg'),
                     ('sw_daily', data['industry']['code'], 'pct_change'), ('index_daily', '399300.SZ', 'pct_chg')]
            comparison = []
            for api, code, field in specs:
                rows = strict_rows(_query(api, dict(ts_code=code, trade_date=day), 'ts_code,trade_date,'+field, deadline), cap=2)
                if len(rows) != 1: raise DataError('INVALID_COMPARISON')
                comparison.append(rows[0])
            data.update(parse_comparison(comparison, symbol, data['industry']['code'], day))
            data['coverageReasons'].remove('COMPARISON_DATES_UNVERIFIED')
            data['coverageReasons'].append('FRONT_ROW_UNVERIFIED')
        except Exception as exc:
            data['coverageReasons'].append('COMPARISON_RESTRICTED' if isinstance(exc, DataError) and str(exc) == 'PERMISSION_DENIED' else 'COMPARISON_UNAVAILABLE')
    return dict(status='partial', data=data, provenance=dict(dataset='context', frequency='reference',
                universeId=None, timestampPrecision='unknown', provider='Tushare', channel='tushare-stock-basic',
                upstreamOrigin=None, methodologyVersion=METHOD, tradeDate=None, asOf=None,
                fetchedAt=now.isoformat(timespec='seconds'), dataMode='unverified', stale=True,
                unit='none', adjustment='none', expected=1, received=int(data['securityKind'] == 'stock'),
                complete=False), warnings=[], attempts=[])
