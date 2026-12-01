"""Read-only daily datasets with returned-date evidence; no cache writes.

THS contract: https://tushare.pro/document/2?doc_id=343
moneyflow_ind_ths is published after close, returns trade_date, and defines
net_amount in 亿元. The endpoint caps responses at 5000 rows and provides no
independent industry universe total; an accepted response is not proof of
full-industry coverage.
"""
from datetime import datetime, time
import re
from zoneinfo import ZoneInfo

from .market import component, finite
from .market_time import local_now


SOURCE = 'Tushare moneyflow_ind_ths / Tonghuashun daily industry flow'
FIELDS = 'trade_date,ts_code,industry,pct_change,net_amount'
ROW_LIMIT = 5000
SHANGHAI = ZoneInfo('Asia/Shanghai')


def _completed_day(now, day):
    """Sanity-check a date already selected by the verified trading calendar."""
    if not isinstance(day, str) or not re.fullmatch(r'[0-9]{8}', day):
        return False
    try:
        target = datetime.strptime(day, '%Y%m%d').date()
    except ValueError:
        return False
    if now.tzinfo is None:
        return False
    current = now.astimezone(SHANGHAI)
    return target < current.date() or (target == current.date() and current.time() >= time(15))


def parse_dated_industry(payload, now, day):
    """Validate every source row before granting daily-close date evidence."""
    result = component('industry', now, SOURCE, error='INVALID_RESPONSE')
    if not _completed_day(now, day):
        result['error'] = 'INVALID_COMPLETED_DAY'
        return result
    data = payload.get('data') if isinstance(payload, dict) else None
    if (not isinstance(data, dict) or type(payload.get('code')) is not int
            or payload['code'] != 0):
        return result
    fields, items = data.get('fields'), data.get('items')
    if (not isinstance(fields, list) or not all(isinstance(field, str) for field in fields)
            or len(set(fields)) != len(fields) or not set(FIELDS.split(',')).issubset(fields)
            or not isinstance(items, list) or not items):
        return result
    # Reaching the documented cap cannot prove absence of an omitted tail.
    if len(items) >= ROW_LIMIT or data.get('has_more') or payload.get('has_more'):
        result['error'] = 'RESPONSE_TRUNCATED'
        return result
    # Honor an optional reported total without inventing one when absent.
    for envelope in (payload, data):
        if 'total' in envelope and (type(envelope['total']) is not int or envelope['total'] != len(items)):
            result['error'] = 'RESPONSE_TRUNCATED'
            return result
    rows, codes, dates = [], set(), set()
    for values in items:
        if not isinstance(values, list) or len(values) != len(fields):
            return result
        row = dict(zip(fields, values))
        source_date, code, name = row['trade_date'], row['ts_code'], row['industry']
        if (not isinstance(source_date, str) or source_date != day
                or not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}\.TI', code)
                or code in codes or not isinstance(name, str) or not name.strip()):
            return result
        codes.add(code)
        dates.add(source_date)
        # Missing or non-finite values remain null; booleans are not prices.
        net = None if isinstance(row['net_amount'], bool) else finite(row['net_amount'])
        change = None if isinstance(row['pct_change'], bool) else finite(row['pct_change'])
        rows.append({'code': code, 'name': name.strip()[:40], 'changePct': change,
                     'netYi': net, 'asOf': source_date, 'dataMode': 'daily_close',
                     'stale': False})
    if not any(row['netYi'] is not None for row in rows):
        return result
    # asOf comes from validated returned fields, never the request or clock.
    source_day = dates.pop()
    result.update(
        status='partial', error=None, fetchedAt=now.isoformat(), asOf=source_day,
        dataMode='daily_close', stale=False, rows=rows,
        timeEvidence={'precision': 'trading_day', 'field': 'trade_date',
                      'value': source_day, 'basis': 'published_daily_dataset'},
        coverage={'expected': None, 'received': len(rows), 'complete': False},
        note='盘后日频数据，逐行 trade_date 已核对；日期精度仅交易日，非实时。'
             '净额单位亿元；仅代表接口返回行业样本，独立行业总数与全覆盖未核验。'
             '缺失数值保留为空，不补零。',
    )
    return result


def fetch_dated_industry(now, day):
    """Fetch the caller's verified last completed session in a bounded worker.

The caller must supply its calendar-selected completed trading day and enforce
the process deadline; this transport may retry. No other date is substituted.
"""
    if not _completed_day(now, day):
        return component('industry', now, SOURCE, error='INVALID_COMPLETED_DAY')
    try:
        from data_sources.tushare_client import query_via_curl
        payload = query_via_curl('moneyflow_ind_ths', {'trade_date': day}, FIELDS)
        result = parse_dated_industry(payload, local_now(), day)
    except Exception:
        # Provider exceptions can contain credentials, URLs, or response text.
        result = component('industry', now, SOURCE, error='SOURCE_FAILED')
    result['checkedAt'] = now.isoformat()
    result['attempts'] = [{'source': SOURCE, 'status': 'failed' if result.get('error') else 'ok'}]
    return result
