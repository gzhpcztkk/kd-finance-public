"""Strict, no-disk, one-channel cockpit research adapter.

Run ``python3 -B -m data_sources.cockpit_research sh600519 prices
--channel tencent-qfq``. A channel never retries, fans out, or selects a fallback.
The caller must kill the detached process group at its 12-second hard deadline.
All money outputs are CNY; retrieval time is never promoted to market time.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from datetime import datetime, time as daytime, timedelta
import json
import math
import os
import re
import time
from typing import Any
from zoneinfo import ZoneInfo

from a_share_cockpit.market_time import calendar_from_rows, classify_time

SHANGHAI = ZoneInfo('Asia/Shanghai')
CHANNELS = {
    'prices': ('tencent-qfq', 'tushare-qfq'),
    'flow': ('eastmoney-live', 'tushare-dc', 'tushare-moneyflow', 'tushare-ths'),
    'context': ('tushare-stock-basic',),
    'events': ('cninfo-filings',),
}
METHODS = {
    'tencent-qfq': 'tencent-qfq-volume-display-precision-verified-v3',
    'tushare-qfq': 'daily-adj-factor-latest-base-v1',
    'eastmoney-live': 'eastmoney-ulist-main-large-extra-v1',
    'tushare-dc': 'eastmoney-dc-main-large-extra-v1',
    'tushare-moneyflow': 'tushare-active-l2-net-not-bucket-sum-v1',
    'tushare-ths': 'ths-supplier-net-not-main-v1',
}
UNITS = {'cny': 1, 'thousand_cny': 1000, 'ten_thousand_cny': 10000,
         'hundred_million_cny': 100000000}


class DataError(ValueError):
    """Only controlled reason codes; never attach raw upstream material."""


def number(value: Any) -> float:
    if isinstance(value, bool) or value is None or not isinstance(value, (str, int, float)):
        raise ValueError('INVALID_NUMBER')
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError('INVALID_NUMBER') from None
    if not math.isfinite(result):
        raise ValueError('INVALID_NUMBER')
    return result


def yuan(value: Any, unit: str) -> float | None:
    """Strict, pure dimensional conversion. Missing is not zero."""
    if unit not in UNITS:
        raise ValueError('INVALID_UNIT')
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('INVALID_NUMBER')
    result = number(value) * UNITS[unit]
    if not math.isfinite(result):
        raise ValueError('INVALID_NUMBER')
    return result


def _source_yuan(value: Any, unit: str) -> float | None:
    """Parse provider numeric strings explicitly before pure unit conversion."""
    return yuan(None if value is None else number(value), unit)


def strict_rows(payload: Any, *, required: bool = True, cap: int = 6000) -> list[dict]:
    """Reject zip truncation, duplicate fields, nonzero codes, and truncation caps."""
    if not isinstance(payload, dict):
        raise DataError('INVALID_ENVELOPE')
    code = payload.get('code')
    if type(code) is not int or code != 0:
        # Do not propagate upstream messages, tokens, URLs, or account details.
        message = str(payload.get('msg', '')).lower()
        denied = code in (-2001, -2002, 2002) or any(
            word in message for word in ('权限', 'permission', '积分', '无权', 'token'))
        raise DataError('PERMISSION_DENIED' if denied else 'SOURCE_UNAVAILABLE')
    data = payload.get('data')
    if not isinstance(data, dict):
        raise DataError('INVALID_ENVELOPE')
    fields, items = data.get('fields'), data.get('items')
    if (not isinstance(fields, list) or not fields or
            any(not isinstance(f, str) or not f for f in fields) or
            len(set(fields)) != len(fields) or not isinstance(items, list)):
        raise DataError('INVALID_SCHEMA')
    for envelope in (payload, data):
        if 'total' in envelope and (type(envelope['total']) is not int or envelope['total'] != len(items)):
            raise DataError('PAGINATION_UNVERIFIED')
        if 'has_more' in envelope:
            more = envelope['has_more']
            if type(more) not in (bool, int) or more not in (False, 0):
                raise DataError('PAGINATION_UNVERIFIED')
    if (required and not items) or len(items) >= cap:
        raise DataError('EMPTY_DATA' if not items else 'PAGINATION_UNVERIFIED')
    rows = []
    for item in items:
        if not isinstance(item, list) or len(item) != len(fields):
            raise DataError('INVALID_SCHEMA')
        rows.append(dict(zip(fields, item)))
    return rows


def _day(value: Any) -> str:
    if not isinstance(value, str):
        raise DataError('INVALID_DATE')
    fmt = '%Y%m%d' if re.fullmatch(r'\d{8}', value) else '%Y-%m-%d'
    if not re.fullmatch(r'\d{8}|\d{4}-\d{2}-\d{2}', value):
        raise DataError('INVALID_DATE')
    try:
        return datetime.strptime(value, fmt).date().isoformat()
    except ValueError:
        raise DataError('INVALID_DATE') from None


def verified_calendar(rows: list[dict], now: datetime) -> dict:
    seen = set()
    for row in rows:
        day = _day(row.get('cal_date'))
        if (day in seen or row.get('exchange') != 'SSE' or
                type(row.get('is_open')) not in (str, int) or row['is_open'] not in (0, 1, '0', '1') or
                day > now.date().isoformat()):
            raise DataError('INVALID_CALENDAR')
        seen.add(day)
    cal = calendar_from_rows(rows, now)
    if cal['status'] != 'ok':
        raise DataError('CALENDAR_UNAVAILABLE')
    # Verify every calendar day in the returned interval: holes must not make
    # a partial history look like complete exchange coverage.
    if not seen:
        raise DataError('CALENDAR_UNAVAILABLE')
    cursor = datetime.fromisoformat(min(seen)).date()
    while cursor <= now.date():
        if cursor.isoformat() not in seen:
            raise DataError('INVALID_CALENDAR')
        cursor += timedelta(days=1)
    cal['completedSessions'] = sorted(
        _day(r['cal_date']) for r in rows if r['is_open'] in (1, '1') and
        r['cal_date'] <= cal['lastCompletedSession'])
    cal['openSessions'] = {_day(r['cal_date']) for r in rows if r['is_open'] in (1, '1')}
    return cal


def _checked_rows(rows: list[dict], ts_code: str, cal: dict, now: datetime,
                  *, max_rows: int = 600) -> list[dict]:
    if not isinstance(rows, list) or not rows or len(rows) > max_rows:
        raise DataError('INVALID_ROWS')
    seen, result = set(), []
    for row in rows:
        if not isinstance(row, dict) or row.get('ts_code') != ts_code:
            raise DataError('WRONG_SYMBOL')
        day = _day(row.get('trade_date'))
        if day in seen:
            raise DataError('DUPLICATE_DATE')
        if day > now.date().isoformat():
            raise DataError('FUTURE_DATA')
        if day not in cal['openSessions']:
            raise DataError('NON_SESSION_DATE')
        seen.add(day)
        if day <= _day(cal['lastCompletedSession']):
            result.append(dict(row, date=day))
    if not result:
        raise DataError('EMPTY_COMPLETED_DATA')
    return sorted(result, key=lambda r: r['date'])


def _bar(row: dict) -> dict:
    try:
        values = {k: number(row[k]) for k in ('open', 'high', 'low', 'close')}
        vol = number(row['vol'])
        amount = _source_yuan(row.get('amount'), 'thousand_cny')
        if not (0 < values['low'] <= min(values['open'], values['close']) <=
                max(values['open'], values['close']) <= values['high']) or vol < 0 or (
                amount is not None and amount < 0):
            raise ValueError('INVALID_OHLC')
    except (KeyError, ValueError, TypeError, OverflowError):
        raise DataError('INVALID_OHLC') from None
    return dict(date=row['date'], **values, volumeHands=vol, amountYuan=amount)


def tencent_bars(payload: Any, symbol: str, cal: dict, now: datetime) -> list[dict]:
    try:
        if type(payload.get('code')) is not int or payload['code'] != 0:
            raise DataError('INVALID_ENVELOPE')
        # qfqday only: do not accept day/hfqday as an equivalent fallback.
        raw = payload['data'][symbol]['qfqday']
        if not isinstance(raw, list) or not raw or len(raw) > 180:
            raise DataError('INVALID_ROWS')
        rows = []
        for values in raw:
            # Tencent may append metadata; six price/volume fields are fixed.
            if not isinstance(values, list) or len(values) < 6 or len(values) > 10:
                raise DataError('INVALID_SCHEMA')
            rows.append(dict(ts_code=symbol[2:] + '.' + symbol[:2].upper(),
                             trade_date=values[0], open=values[1], close=values[2],
                             high=values[3], low=values[4], vol=values[5]))
        return [_bar(r) for r in _checked_rows(rows, symbol[2:] + '.' + symbol[:2].upper(), cal, now)]
    except (KeyError, TypeError, AttributeError):
        raise DataError('INVALID_SCHEMA') from None


def qfq_bars(rows: list[dict], factors: list[dict], ts_code: str,
             cal: dict, now: datetime) -> list[dict]:
    daily_rows = _checked_rows(rows, ts_code, cal, now)
    factor_rows = _checked_rows(factors, ts_code, cal, now)
    requested = set(cal['completedSessions'][-180:])
    if any(r['date'] not in requested for r in daily_rows + factor_rows):
        raise DataError('OUT_OF_WINDOW')
    by_day = {}
    for row in factor_rows:
        try:
            factor = number(row['adj_factor'])
        except (KeyError, ValueError):
            raise DataError('INVALID_ADJ_FACTOR') from None
        if factor <= 0:
            raise DataError('INVALID_ADJ_FACTOR')
        by_day[row['date']] = factor
    # Latest completed session base is required; a stale base is not qfq today.
    base_day = _day(cal['lastCompletedSession'])
    if base_day not in by_day or any(r['date'] not in by_day for r in daily_rows):
        raise DataError('ADJ_FACTOR_COVERAGE')
    bars = []
    for row in daily_rows[-180:]:
        bar = _bar(row)
        ratio = by_day[row['date']] / by_day[base_day]
        for field in ('open', 'high', 'low', 'close'):
            bar[field] *= ratio
            if not math.isfinite(bar[field]) or bar[field] <= 0:
                raise DataError('INVALID_ADJ_FACTOR')
        bars.append(bar)
    return bars


def provenance(dataset: str, channel: str, dates: list[str], expected: int,
               cal: dict, now: datetime) -> dict:
    day = max(dates) if dates else None
    expected_dates = cal['completedSessions'][-expected:]
    active_prior = (day is not None and day < now.date().isoformat() and cal['isOpen'] and
                    now.time() >= daytime(9, 15))
    latest = day == _day(cal['lastCompletedSession']) and not active_prior
    complete = len(expected_dates) == expected and sorted(dates) == expected_dates
    return dict(dataset=dataset, frequency='daily', universeId=None,
                timestampPrecision='trade_date', provider='Tencent' if channel == 'tencent-qfq' else 'Tushare',
                channel=channel, upstreamOrigin={'tencent-qfq': 'Tencent', 'tushare-dc': 'Eastmoney',
                                                'tushare-ths': 'THS'}.get(channel),
                methodologyVersion=METHODS[channel], tradeDate=day, asOf=day,
                fetchedAt=now.isoformat(timespec='seconds'),
                dataMode='latest_close' if latest else 'historical', stale=not latest,
                unit='CNY', adjustment='qfq' if dataset == 'prices' else 'none',
                expected=expected, received=len(dates), complete=complete)


def _flow_day(day: str) -> dict:
    return dict(date=_day(day), mainNetYuan=None, mainNetPct=None, largeNetYuan=None,
                extraLargeNetYuan=None, buyYuan=None, sellYuan=None)


def moneyflow_day(row: dict) -> dict:
    """Docs170: active-L2 net is NOT bucket buy/sell difference or main net."""
    result = _flow_day(row['trade_date'])
    result.update(netYuan=_source_yuan(row['net_mf_amount'], 'ten_thousand_cny'),
                  netDefinition='supplier active-order L2 net; not bucket difference or main net')
    buckets = {}
    for size in ('sm', 'md', 'lg', 'elg'):
        for side in ('buy', 'sell'):
            value = _source_yuan(row.get(f'{side}_{size}_amount'), 'ten_thousand_cny')
            if value is not None and value < 0:
                raise DataError('INVALID_FLOW')
            buckets[f'{side}_{size}'] = value
    result['supplierBucketsYuan'] = buckets
    for side in ('buy', 'sell'):
        values = [buckets[f'{side}_{size}'] for size in ('sm', 'md', 'lg', 'elg')]
        total = sum(values) if all(v is not None for v in values) else None
        if total is not None and not math.isfinite(total):
            raise DataError('INVALID_FLOW_SUM')
        result[side + 'Yuan'] = total
    return result


def ths_day(row: dict) -> dict:
    """Docs348: buy_* fields are net buckets, not gross purchases."""
    result = _flow_day(row['trade_date'])
    result.update(netYuan=_source_yuan(row['net_amount'], 'ten_thousand_cny'),
                  netDefinition='THS supplier net; not asserted equivalent to Eastmoney main net',
                  supplierBucketsYuan={size + 'Net': _source_yuan(row.get('buy_' + size + '_amount'),
                                                        'ten_thousand_cny')
                                       for size in ('lg', 'md', 'sm')})
    # Retain bucket definitions without imposing a guessed sum identity.
    return result


def dc_day(row: dict, daily: dict) -> dict:
    result = _flow_day(row['trade_date'])
    main, large, extra = [_source_yuan(row[k], 'ten_thousand_cny') for k in
                          ('net_amount', 'buy_lg_amount', 'buy_elg_amount')]
    amount = _source_yuan(daily.get('amount'), 'thousand_cny')
    pct, close, reference = number(row['net_amount_rate']), number(row['close']), number(daily['close'])
    if (any(v is None for v in (main, large, extra, amount)) or amount <= 0 or close <= 0 or
            abs(close - reference) > .011 or any(abs(v) > amount for v in (main, large, extra)) or abs(pct) > 100 or
            abs(main - large - extra) > 201 or abs(100 * main / amount - pct) > .03):
        raise DataError('FLOW_CROSSCHECK_FAILED')
    result.update(mainNetYuan=main, mainNetPct=pct, largeNetYuan=large, extraLargeNetYuan=extra)
    return result


def eastmoney_day(row: dict, symbol: str, cal: dict, now: datetime) -> tuple[dict, dict]:
    if (row.get('f12') != symbol[2:] or row.get('f13') != (1 if symbol.startswith('sh') else 0)):
        raise DataError('WRONG_SYMBOL')
    try:
        epoch = number(row['f124'])
        if epoch <= 0 or not epoch.is_integer():
            raise DataError('INVALID_TIMESTAMP')
        stamp = datetime.fromtimestamp(epoch, SHANGHAI)
        if stamp > now or stamp.date().isoformat() not in cal['openSessions']:
            raise DataError('INVALID_TIMESTAMP')
        mode, stale, source_iso = classify_time(stamp.isoformat(), now, cal)
        if mode in ('snapshot_unverified', 'auction_snapshot'):
            mode = 'unverified' if mode == 'snapshot_unverified' else 'intraday_snapshot'
        if source_iso is None or mode == 'unverified':
            raise DataError('INVALID_TIMESTAMP')
        amount, main, pct, large, extra, price = [number(row[k]) for k in
                                                ('f6', 'f62', 'f184', 'f72', 'f66', 'f2')]
        if (amount <= 0 or price <= 0 or any(abs(v) > amount for v in (main, large, extra)) or abs(pct) > 100 or
                abs(main - large - extra) > max(2, abs(main) * 1e-6) or
                abs(100 * main / amount - pct) > .03):
            raise DataError('FLOW_CROSSCHECK_FAILED')
    except (KeyError, ValueError, OverflowError, OSError) as exc:
        if isinstance(exc, DataError):
            raise
        raise DataError('INVALID_FLOW') from None
    result = _flow_day(stamp.date().isoformat())
    result.update(mainNetYuan=main, mainNetPct=pct, largeNetYuan=large, extraLargeNetYuan=extra)
    p = dict(dataset='flow', frequency='tick', universeId=None, timestampPrecision='second',
             provider='Eastmoney', channel='eastmoney-live', upstreamOrigin='Eastmoney',
             methodologyVersion=METHODS['eastmoney-live'], tradeDate=result['date'],
             asOf=source_iso, fetchedAt=now.isoformat(timespec='seconds'), dataMode=mode,
             stale=stale, unit='CNY', adjustment='none', expected=1, received=1, complete=True)
    return result, p


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= .05:
        raise DataError('TIMEOUT')
    return min(3.0, left)


def _query(api: str, params: dict, fields: str, deadline: float) -> dict:
    from data_sources.tushare_client import query_via_curl
    try:
        return query_via_curl(api, params, fields, attempts=1, timeout=_remaining(deadline),
                              max_response_bytes=2000000)
    except RuntimeError as exc:
        if str(exc) in ('RESPONSE_TOO_LARGE', 'TIMEOUT', 'REQUEST_TOO_LARGE'):
            raise DataError(str(exc)) from None
        raise


def _get_json(url: str, params: dict, deadline: float) -> dict:
    import requests
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(url, params=params, timeout=_remaining(deadline),
                               allow_redirects=False, stream=True)
        try:
            if 300 <= response.status_code < 400:
                raise DataError('SOURCE_UNAVAILABLE')
            response.raise_for_status()
            body = bytearray()
            # iter_content counts decoded bytes, not compressed Content-Length.
            for chunk in response.iter_content(chunk_size=65536):
                if len(body) + len(chunk) > 2000000:
                    raise DataError('RESPONSE_TOO_LARGE')
                body.extend(chunk)
            return json.loads(body)
        finally:
            response.close()


def _request(symbol: str, part: str, channel: str) -> str:
    if (not isinstance(symbol, str) or not re.fullmatch(r'(sh|sz|bj)\d{6}', symbol) or
            part not in CHANNELS or channel not in CHANNELS[part]):
        raise DataError('INVALID_REQUEST')
    if channel == 'eastmoney-live' and symbol.startswith('bj'):
        raise DataError('UNSUPPORTED_MARKET')
    return symbol[2:] + '.' + symbol[:2].upper()


def _price_identity(symbol: str, now: datetime, deadline: float, bars: list[dict]) -> dict | None:
    """One optional exact master check; failure never discards valid prices."""
    try:
        from data_sources.cockpit_research_context import FIELDS, parse_master
        current = time.monotonic()
        if current >= deadline - .25:
            return None
        identity_deadline = min(deadline - .1, current + 1.0)
        raw = _query('stock_basic', dict(ts_code=symbol[2:] + '.' + symbol[:2].upper(),
                                        list_status='L'), FIELDS, identity_deadline)
        master = parse_master(raw, symbol, now)
        identity = master.get('identity')
        if (master.get('securityKind') != 'stock' or not identity or not bars or
                identity.get('market') not in ('主板', '创业板', '科创板', '北交所', '中小板', 'CDR') or
                identity['listDate'] > bars[0]['date']):
            return None
        return dict(version='active-stock-basic-exact-v1',
                    checkedAt=now.isoformat(timespec='seconds'), identity=identity)
    except Exception:
        # Includes unavailable/denied/timed-out master. Never expose raw errors.
        return None


def run_channel(symbol: str, part: str, channel: str, *, now: datetime | None = None) -> dict:
    """Execute exactly the named dataset plus its sequential calendar companions."""
    now = now or datetime.now(SHANGHAI)
    now = now.replace(tzinfo=SHANGHAI) if now.tzinfo is None else now.astimezone(SHANGHAI)
    started = time.monotonic()
    deadline = started + 11.5
    attempts = []
    try:
        # The Node scheduler may give this channel less than the full request
        # budget. Reserve startup/output time; never let optional evidence
        # extend the trusted per-attempt limit or the original 11.5 seconds.
        budget = os.environ.get('KD_RESEARCH_BUDGET_MS')
        if budget is not None:
            if not re.fullmatch(r'\d{1,5}', budget) or not 500 < int(budget) <= 12000:
                raise DataError('TIMEOUT')
            deadline = started + min(11.5, int(budget) / 1000 - .5)
        ts_code = _request(symbol, part, channel)
        if part == 'context':
            from data_sources.cockpit_research_context import run
            return run(symbol, now, deadline)
        if part == 'events':
            from data_sources.cockpit_research_events import run
            return run(symbol, now, deadline)
        params = dict(exchange='SSE', start_date=(now - timedelta(days=400)).strftime('%Y%m%d'),
                      end_date=now.strftime('%Y%m%d'))
        attempts.append(dict(dataset='trade_cal', status='attempted'))
        cal = verified_calendar(strict_rows(_query('trade_cal', params,
                                                  'exchange,cal_date,is_open', deadline)), now)
        attempts[-1]['status'] = 'ok'
        expected = 180 if part == 'prices' else 20
        sessions = cal['completedSessions'][-expected:]
        if not sessions:
            raise DataError('CALENDAR_UNAVAILABLE')
        window = dict(ts_code=ts_code, start_date=sessions[0].replace('-', ''),
                      end_date=cal['lastCompletedSession'])
        attempts.append(dict(dataset=channel, status='attempted'))
        warnings = ['Symbol syntax is validated; stock identity requires separate instrument context.']
        if channel == 'tencent-qfq':
            raw = _get_json('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get',
                            {'param': f'{symbol},day,,,180,qfq'}, deadline)
            bars = tencent_bars(raw, symbol, cal, now)
            attempts[-1]['status'] = 'ok'
            attempts.append(dict(dataset='daily-volume-validation', status='attempted'))
            try:
                from data_sources.cockpit_research_volumes import normalize_tencent_volumes
                volume_rows = _checked_rows(strict_rows(_query(
                    'daily', window, 'ts_code,trade_date,vol', deadline)), ts_code, cal, now)
                bars, multiplier, positive_sessions = normalize_tencent_volumes(bars, volume_rows)
            except Exception:
                raise DataError('VOLUME_UNIT_UNVERIFIED') from None
            attempts[-1].update(status='ok', rawUnitsPerHand=multiplier,
                                verifiedPositiveSessions=positive_sessions)
            warnings.append('Tencent volume units verified against same-stock/date Tushare daily vol: '
                            f'raw/{multiplier}=hands; positive sessions={positive_sessions}; '
                            'absolute raw tolerance=0.5+1e-9 for integer display, 0.011 for decimal; '
                            'integer-display rounding retained in normalized hands.')
            data = dict(bars=bars, stockIdentityVerified=False)
            p = provenance(part, channel, [r['date'] for r in bars], expected, cal, now)
        elif channel == 'tushare-qfq':
            rows = strict_rows(_query('daily', window,
                                     'ts_code,trade_date,open,high,low,close,vol,amount', deadline))
            factors = strict_rows(_query('adj_factor', window, 'ts_code,trade_date,adj_factor', deadline))
            bars = qfq_bars(rows, factors, ts_code, cal, now)
            data = dict(bars=bars, stockIdentityVerified=False)
            p = provenance(part, channel, [r['date'] for r in bars], expected, cal, now)
        elif channel == 'eastmoney-live':
            params = dict(secids=f'{1 if symbol.startswith("sh") else 0}.{symbol[2:]}', fltt=2,
                          invt=2, fields='f12,f13,f2,f6,f62,f66,f72,f124,f184')
            raw = _get_json('https://push2.eastmoney.com/api/qt/ulist.np/get', params, deadline)
            if not isinstance(raw, dict) or type(raw.get('rc')) is not int or raw['rc'] != 0:
                raise DataError('INVALID_ENVELOPE')
            diff = (raw.get('data') or {}).get('diff')
            if isinstance(diff, dict):
                diff = list(diff.values())
            if not isinstance(diff, list) or len(diff) != 1:
                raise DataError('INVALID_ROWS')
            day, p = eastmoney_day(diff[0], symbol, cal, now)
            data = dict(snapshot=day, snapshotProvenance=p, series=[])
        else:
            api = {'tushare-dc': 'moneyflow_dc', 'tushare-moneyflow': 'moneyflow',
                   'tushare-ths': 'moneyflow_ths'}[channel]
            fields = {
                'tushare-dc': 'ts_code,trade_date,close,net_amount,net_amount_rate,buy_lg_amount,buy_elg_amount',
                'tushare-ths': 'ts_code,trade_date,net_amount,buy_lg_amount,buy_md_amount,buy_sm_amount',
                'tushare-moneyflow': 'ts_code,trade_date,net_mf_amount,' + ','.join(
                    f'{side}_{size}_amount' for size in ('sm', 'md', 'lg', 'elg') for side in ('buy', 'sell')),
            }[channel]
            raw_rows = strict_rows(_query(api, window, fields, deadline))
            rows = _checked_rows(raw_rows, ts_code, cal, now, max_rows=20)
            if any(r['date'] not in sessions for r in rows):
                raise DataError('OUT_OF_WINDOW')
            if channel == 'tushare-dc':
                daily_rows = _checked_rows(strict_rows(_query('daily', window,
                              'ts_code,trade_date,close,amount', deadline)), ts_code, cal, now, max_rows=20)
                by_day = {r['date']: r for r in daily_rows}
                if any(r['date'] not in by_day for r in rows):
                    raise DataError('DAILY_CROSSCHECK_COVERAGE')
                values = [dc_day(r, by_day[r['date']]) for r in rows]
            else:
                values = [moneyflow_day(r) if channel == 'tushare-moneyflow' else ths_day(r) for r in rows]
                warnings.append('Supplier net is not Eastmoney main net; no bucket sum identity asserted.')
            p = provenance(part, channel, [r['date'] for r in values], expected, cal, now)
            data = dict(snapshot=None, snapshotProvenance=None,
                        series=[dict(methodologyVersion=METHODS[channel], provenance=p, rows=values)])
            warnings.append('Completed daily series only; not current-session order flow.')
        attempts[-1]['status'] = 'ok'
        if part == 'prices':
            identity = _price_identity(symbol, now, deadline, data['bars'])
            data.update(stockIdentityVerified=identity is not None, identityEvidence=identity)
        if not p['complete']:
            warnings.append('PARTIAL_COVERAGE: actual rows retained; missing sessions are not filled.')
        return dict(status='ok' if p['complete'] else 'partial', data=data, provenance=p,
                    warnings=warnings, attempts=attempts)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, DataError) else 'SOURCE_UNAVAILABLE'
        if not isinstance(exc, DataError) and any(s in str(exc).lower() for s in
                                                 ('permission', '权限', '积分', '无权',
                                                  'code=-2001', 'code=-2002', 'code=2002')):
            reason = 'PERMISSION_DENIED'
        if attempts and attempts[-1]['status'] == 'attempted':
            attempts[-1].update(status='error', reason=reason)
        return dict(status='error', reason=reason, data=None, provenance=None,
                    warnings=[], attempts=attempts)


def main(argv: list[str] | None = None) -> int:
    """JSON-only, including invalid requests; never print argparse or raw errors."""
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 4 or argv[2] != '--channel':
        result = dict(status='error', reason='INVALID_REQUEST', data=None,
                      provenance=None, warnings=[], attempts=[])
    else:
        result = run_channel(argv[0], argv[1], argv[3])
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
    return 0 if result['status'] in ('ok', 'partial') else 1


if __name__ == '__main__':
    raise SystemExit(main())
