"""Bounded read-only completed-day market evidence, never a trade signal.

All cycle metrics share a dated non-ST A-share universe definition. All-A
breadth is a separate fact. Actual stk_limit prices are used on every board.
Internal constituent maps never leave the worker. No source retries. A private
validated component cache preserves bounded partial progress between requests.
"""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import re
import sys
import time
from itertools import zip_longest
from datetime import datetime, timedelta

from data_sources.cockpit_research import DataError, SHANGHAI, _day, number, strict_rows

UNIVERSE = 'cn-a-non-st-daily-membership-v1'
METHOD = 'non-st-actual-limits-prior-basket-v3'
CHANNEL = 'tushare-emotion'
CODE = re.compile(r'(?:6\d{5}\.SH|[03]\d{5}\.SZ|[489]\d{5}\.BJ)')
# Adapter admission precision, not a trading threshold: pct_chg is accepted
# only within half a four-decimal percentage-point display unit of the exact
# unadjusted close/pre_close return. 1e-8 absorbs the observed source/float
# rounding tie: 688785.SH 20261023 is 0.0000500035488463 percentage points
# from its price-derived return. This epsilon still rejects ±0.000051.
# A source returning coarser or contradictory values must degrade, not widen
# this tolerance or silently replace its reported return.
RETURN_TOLERANCE_PP = 0.00005 + 1e-8


def canonical(code: str) -> str:
    if not isinstance(code, str) or not CODE.fullmatch(code):
        raise DataError('INVALID_UNIVERSE')
    return code[-2:].lower() + code[:6]


def master_rows(payload: dict, status: str) -> list[dict]:
    """Only stock_basic P's verified empty protocol permits empty fields."""
    if (status == 'P' and isinstance(payload, dict) and type(payload.get('code')) is int
            and payload['code'] == 0 and isinstance(payload.get('data'), dict)
            and payload['data'].get('fields') == [] and payload['data'].get('items') == []):
        for obj in (payload, payload['data']):
            if ('total' in obj and (type(obj['total']) is not int or obj['total'] != 0) or
                    'has_more' in obj and (type(obj['has_more']) not in (bool, int) or obj['has_more'] not in (False, 0))):
                raise DataError('PAGINATION_UNVERIFIED')
        return []
    rows = strict_rows(payload, required=status == 'L', cap=6000)
    if any(r.get('list_status') != status for r in rows):
        raise DataError('INVALID_UNIVERSE')
    return rows


def members(master: list[dict], day: str) -> set[str]:
    seen, result = set(), set()
    selected_day = _day(day)
    for row in master:
        code = row.get('ts_code')
        listed = _day(row.get('list_date'))
        removed = None if row.get('delist_date') in (None, '') else _day(row['delist_date'])
        if code in seen or row.get('list_status') not in ('L', 'D', 'P') or removed and removed < listed:
            raise DataError('INVALID_UNIVERSE')
        if row['list_status'] == 'D' and removed is None:
            raise DataError('INVALID_UNIVERSE')
        seen.add(code)
        # The retired master includes historical special identifiers (e.g.
        # T600018.SH). They cannot affect a window after their removal date;
        # unsupported identities effective in the requested window still fail.
        if removed is not None and removed <= selected_day: continue
        canonical(code)
        if listed <= selected_day and (removed is None or selected_day < removed): result.add(code)
    if not result: raise DataError('INVALID_UNIVERSE')
    return result


def indexed(rows: list[dict] | None, day: str, *, pool=False) -> dict:
    if rows is None: return {}
    result = {}
    selected_day = _day(day)
    verified_dates = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('trade_date'), str):
            raise DataError('INVALID_DATE')
        source_date = row['trade_date']
        if source_date not in verified_dates:
            if _day(source_date) != selected_day: raise DataError('INVALID_DATE')
            verified_dates.add(source_date)
        code = row.get('ts_code')
        # stk_limit also returns non-A securities. Validate identity shape here,
        # then intersect the independently verified A-share master below.
        if not isinstance(code, str) or not re.fullmatch(r'\d{6}\.(SH|SZ|BJ)', code):
            raise DataError('INVALID_ROWS')
        key = (code, row.get('limit')) if pool else code
        if key in result or pool and row.get('limit') not in ('U', 'D', 'Z'):
            raise DataError('INVALID_ROWS')
        result[key] = row
    return result


def summarize_day(*, day: str, master: list[dict], daily: list[dict], limits: list[dict] | None,
                  st: list[dict] | None, suspensions: list[dict] | None,
                  pools: list[dict] | None) -> dict:
    universe = members(master, day)
    quotes, bounds = indexed(daily, day), indexed(limits, day)
    excluded, halts, pool = indexed(st, day), indexed(suspensions, day), indexed(pools, day, pool=True)
    if any(code not in universe for code, _ in pool):
        raise DataError('INVALID_UNIVERSE')
    if not set(quotes).issubset(universe) or not set(excluded).issubset(universe):
        raise DataError('INVALID_UNIVERSE')
    valid, returns, open_returns, suspended, no_trade = {}, {}, {}, set(), set()
    return_conflicts = set()
    for code in universe:
        row = quotes.get(code)
        full_halt = code in halts and halts[code].get('suspend_type') == 'S' and halts[code].get('suspend_timing') in (None, '')
        if row is None:
            if full_halt: suspended.add(code)
            continue
        try:
            values = {k: number(row.get(k)) for k in ('close', 'pre_close', 'high', 'low', 'vol', 'pct_chg')}
            if values['vol'] == 0 and values['close'] > 0 and values['pre_close'] > 0:
                if full_halt: suspended.add(code)
                else: no_trade.add(code)
                continue
            if (min(values[k] for k in ('close', 'pre_close', 'high', 'low')) <= 0 or values['vol'] < 0 or
                    values['low'] > values['close'] or values['high'] < values['close'] or
                    not -100 <= values['pct_chg'] <= 10000):
                raise ValueError('INVALID_VALUES')
        except ValueError: continue
        if values['vol'] == 0:
            if full_halt: suspended.add(code)
            else: no_trade.add(code)
        else:
            if full_halt: raise DataError('SOURCE_CONFLICT')
            valid[code] = values
            computed_pct = (values['close'] / values['pre_close'] - 1) * 100
            if abs(values['pct_chg'] - computed_pct) > RETURN_TOLERANCE_PP:
                return_conflicts.add(code)
            else:
                returns[canonical(code)] = values['pct_chg'] / 100
            # Opening and closing evidence have independent coverage. A
            # conflicting reported pct_chg must not erase a valid raw opening
            # price; the closing conflict still blocks base completeness.
            try:
                opening = number(row.get('open'))
                if values['low'] <= opening <= values['high'] and opening > 0:
                    open_returns[canonical(code)] = opening / values['pre_close'] - 1
            except ValueError:
                pass

    def counts(scope):
        traded = scope & valid.keys()
        up = sum(valid[c]['close'] > valid[c]['pre_close'] for c in traded)
        down = sum(valid[c]['close'] < valid[c]['pre_close'] for c in traded)
        covered = len(traded) + len(scope & suspended) + len(scope & no_trade)
        return dict(total=len(scope), covered=covered, up=up, down=down, flat=len(traded)-up-down,
                    suspended=len(scope & suspended), noTrade=len(scope & no_trade), missing=len(scope)-covered)

    scope = universe - excluded.keys()
    result = dict(date=_day(day), universeId=UNIVERSE, **counts(scope), allA=counts(universe),
                  limitUp=None, failedClose=None, limitDown=None, height=None, breadth=None, seal=None,
                  coreReturn=None, basketDate=None, basket=[], supplierU=None, supplierD=None,
                  supplierZ=None, downVerifiedCodes=[], upVerified=[], gaps=[], complete=False, ladder=None,
                  _returns=returns, _open_returns=open_returns, _ladder=[], _full_ladder=None, _quotes=valid, _suspended=suspended,
                  _down_missing=[], _down_extra=[], _up_missing=[], _up_extra=[],
                  _ups=set(), _scope=scope, _pool_ladder=[])
    gaps = result['gaps']
    if scope & return_conflicts: gaps.append('RETURN_PRICE_CONFLICT')
    if st is None: gaps.append('ST_MEMBERSHIP_UNAVAILABLE')
    if suspensions is None: gaps.append('SUSPENSION_UNAVAILABLE')
    if result['missing']: gaps.append('DAILY_COVERAGE_INCOMPLETE')
    if result['noTrade']: gaps.append('NO_TRADE_UNRESOLVED')
    denominator = result['up'] + result['down']
    if denominator: result['breadth'] = result['up'] / denominator
    else: gaps.append('BREADTH_ZERO_DENOMINATOR')
    ups, downs, failed, limit_missing = set(), set(), set(), False
    # BSE IPO first session has no price limit. Require BOTH dated membership
    # and the observed explicit no-limit sentinel, never infer from a null/0.
    bse_ipo = {r['ts_code'] for r in master if r['ts_code'].endswith('.BJ')
               and _day(r['list_date']) == _day(day)}
    for code in scope & valid.keys():
        row = bounds.get(code)
        try:
            high, low = number(row.get('up_limit')), number(row.get('down_limit'))
            if code in bse_ipo and high == 99999.99 and low == 0:
                continue
            if low <= 0 or high <= low: raise ValueError('INVALID_LIMIT')
        except (ValueError, AttributeError): limit_missing = True; continue
        quote = valid[code]
        if (quote['close'] > high + .005001 or quote['close'] < low - .005001 or
                quote['high'] > high + .005001 or quote['low'] < low - .005001):
            limit_missing = True; continue
        if abs(quote['close'] - high) < .005001: ups.add(code)
        elif quote['high'] >= high - .005001: failed.add(code)
        if abs(quote['close'] - low) < .005001: downs.add(code)
    if limits is None or limit_missing:
        gaps.append('ACTUAL_LIMITS_INCOMPLETE')
    else:
        result['_ups'] = ups
        result.update(limitUp=len(ups), failedClose=len(failed), limitDown=len(downs))
        if ups or failed: result['seal'] = len(ups) / (len(ups) + len(failed))
        else: gaps.append('SEAL_ZERO_DENOMINATOR')
    if pools is None:
        gaps.append('LADDER_UNAVAILABLE')
    else:
        by_type = {kind: {code for code, kind_ in pool if kind_ == kind and code in scope} for kind in ('U', 'D', 'Z')}
        result.update(supplierU=len(by_type['U']), supplierD=len(by_type['D']), supplierZ=len(by_type['Z']))
        # Z is a different event definition; retain count, never demand equality.
        if result['limitUp'] is not None and by_type['U'] != ups:
            gaps.append('UP_POOL_CONFLICT')
            result['_up_missing'] = sorted(ups - by_type['U'])
            result['_up_extra'] = sorted(by_type['U'] - ups)
        if result['limitDown'] is not None and by_type['D'] != downs:
            gaps.append('DOWN_POOL_CONFLICT')
            result['_down_missing'] = sorted(downs - by_type['D'])
            result['_down_extra'] = sorted(by_type['D'] - downs)
        ladder = []
        for code in by_type['U']:
            height = pool[(code, 'U')].get('limit_times')
            if isinstance(height, bool) or not isinstance(height, (int, float)) or int(height) != height or not 1 <= height <= 100:
                raise DataError('INVALID_LADDER')
            ladder.append(dict(code=canonical(code), height=int(height)))
        result['_pool_ladder'] = ladder
        if 'UP_POOL_CONFLICT' not in gaps and result['limitUp'] is not None and st is not None:
            result['height'] = max((r['height'] for r in ladder), default=0)
            result['_full_ladder'] = sorted(ladder, key=lambda r: (-r['height'], r['code']))
            result['_ladder'] = result['_full_ladder'][:5]
    result['complete'] = not gaps
    result['ladder'] = result['_full_ladder'] if result['complete'] else None
    return result


def verify_up_height(rows, code, day, completed, prepared):
    """An omitted U member needs an exact chain ending at a verified non-U day.

    The independent bars are unadjusted and match close/high/low on every
    session; every up day links its pre-close to the previous independent bar.
    Actual per-date limits, valid non-ST membership and complete quotes come
    from summarize_day. No missing date, guessed board rate or assumed height.
    """
    try:
        dates = [_day(r['trade_date']) for r in rows]
        if not 2 <= len(rows) <= 4 or any(r['ts_code'] != code for r in rows): return None
        if dates != sorted(set(dates)) or dates[-1] != _day(day): return None
        if dates[0] not in completed or dates[-1] not in completed: return None
        if dates != completed[completed.index(dates[0]):completed.index(dates[-1])+1]: return None
        for i, (d, row) in enumerate(zip(dates, rows)):
            item = prepared.get(d)
            if (not item or code not in item['_scope'] or item['limitUp'] is None or
                    'ST_MEMBERSHIP_UNAVAILABLE' in item['gaps'] or code not in item['_quotes']): return None
            quote = item['_quotes'][code]
            if any(number(row[k]) <= 0 or abs(number(row[k])-quote[k]) >= 1e-8 for k in ('close','high','low')): return None
            if (code in item['_ups']) != (i > 0): return None
            if i and abs(number(rows[i-1]['close'])-quote['pre_close']) >= 1e-8: return None
        return len(rows)-1
    except (ValueError, TypeError, KeyError): return None


def verify_down_close(rows, code, day, previous_day, quote):
    """Resolve an omitted pool member only with exact unadjusted daily prices.

    Previous close must match the actual preceding session too. A matching
    count, adjusted series, stale date, or current quote is not evidence.
    """
    try:
        if len(rows) != 2 or any(r.get('ts_code') != code for r in rows): return False
        by_date = {_day(r['trade_date']): r for r in rows}
        if set(by_date) != {_day(previous_day), _day(day)}: return False
        current, previous = by_date[_day(day)], by_date[_day(previous_day)]
        return (all(number(current[k]) > 0 and abs(number(current[k])-quote[k]) < 1e-8
                    for k in ('close','high','low')) and
                number(previous['close']) > 0 and abs(number(previous['close'])-quote['pre_close']) < 1e-8)
    except (ValueError, TypeError, KeyError): return False


def suspension_previous(rows, code, day, completed, halts):
    """An earlier last close is usable only across individually verified halts."""
    try:
        if not 2 <= len(rows) < 32 or any(r['ts_code'] != code for r in rows): return None
        dates = [_day(r['trade_date']) for r in rows]
        if dates != sorted(set(dates)) or dates[-1] != _day(day): return None
        previous = dates[-2]
        if previous not in completed or any(d not in completed for d in dates): return None
        needed = {d for d in completed if previous < d < _day(day)}
        confirmed, seen = set(), set()
        for row in halts:
            d = _day(row['trade_date'])
            if row['ts_code'] != code or d in seen: return None
            seen.add(d)
            if row.get('suspend_type') == 'S' and row.get('suspend_timing') in (None,''):
                if d in dates: return None  # A traded daily bar cannot also be fully suspended.
                confirmed.add(d)
        return previous if needed and needed <= confirmed else None
    except (ValueError, TypeError, KeyError): return None


def attach_basket(current: dict, previous: dict | None) -> dict:
    current = dict(current, gaps=list(current['gaps']))
    if previous is None or previous['height'] is None or not previous['_ladder'] or not previous['complete']:
        current['gaps'].append('PRIOR_BASKET_UNAVAILABLE')
    else:
        current['basketDate'] = previous['date']
        current['basket'] = [dict(row, **{'return': current['_returns'].get(row['code'])}) for row in previous['_ladder']]
        values = [r['return'] for r in current['basket']]
        if any(v is None for v in values): current['gaps'].append('SELECTED_RETURN_MISSING')
        else: current['coreReturn'] = sum(values) / len(values)
    current['complete'] = not current['gaps']
    current['ladder'] = current.get('_full_ladder') if current['complete'] else None
    samples = [dict(code=r['code'], height=r['height'],
                    openReturn=current.get('_open_returns', {}).get(r['code']), closeReturn=r['return'])
               for r in current['basket']]
    opens = [r['openReturn'] for r in samples]
    current['t1Premium'] = dict(version='prior-fixed-basket-t1-v1', basketDate=current['basketDate'],
        observationDate=current['date'], adjustment='none', sampleCount=len(samples),
        missingCount=sum(r['openReturn'] is None or r['closeReturn'] is None for r in samples),
        openMean=sum(opens)/len(opens) if opens and all(v is not None for v in opens) else None,
        closeMean=current['coreReturn'], samples=samples)
    return current


def run_request(argv: list[str]) -> dict:
    if argv != ['--days', '3']:
        return dict(status='error', reason='INVALID_REQUEST', data=None, provenance=None, warnings=[], attempts=[])
    return run()


def run(*, now=None, query=None, cache_dir=None) -> dict:
    from data_sources.cockpit_research import _query, verified_calendar
    from data_sources.cockpit_emotion_cache import ComponentCache
    now = now or datetime.now(SHANGHAI)
    now = now.replace(tzinfo=SHANGHAI) if now.tzinfo is None else now.astimezone(SHANGHAI)
    production = query is None
    query = query or _query
    deadline = time.monotonic() + 11.2
    try:
        cache = None
        epoch = 'injected-query'
        if production:
            from data_sources.tushare_client import TUSHARE_TOKEN_ENV, _load_local_token, get_http_url
            token = os.environ.get(TUSHARE_TOKEN_ENV) or _load_local_token()
            if token:
                epoch = hashlib.sha256(json.dumps([get_http_url(), token]).encode()).hexdigest()
                cache = ComponentCache(cache_dir or Path.home() / '.kd-cockpit-emotion-cache')
        elif cache_dir is not None:
            cache = ComponentCache(cache_dir)
        acquisitions = []
        exception_requests = 0

        def cache_key(api, params, fields, scope=''):
            return dict(method=METHOD, universe=UNIVERSE, channel=CHANNEL, epoch=epoch,
                       api=api, params=params, fields=fields, scope=scope)

        def fetch(api, params, fields, validate, ttl, *, scope='', exception=False, evidence_date=None):
            nonlocal exception_requests
            key = cache_key(api, params, fields, scope)
            # Historical query bounds do not determine which day's proof this
            # serves: latest-day resumption checks end at the prior session.
            if cache and (not exception or evidence_date is not None and _day(evidence_date) < dates[-1]):
                cache.protect(key)
            cached = cache.get(key, now=now.timestamp(), ttl=ttl) if cache else None
            if isinstance(cached, dict):
                try:
                    acquired = datetime.fromisoformat(cached['fetchedAt'])
                    if acquired.tzinfo is None or acquired > now: raise ValueError('INVALID_CACHE')
                    value = validate(cached['payload'])
                    acquisitions.append(acquired.isoformat(timespec='seconds'))
                    return value
                except (ValueError, TypeError, KeyError): pass
            if time.monotonic() >= deadline - .05: raise DataError('TIMEOUT')
            # A validated cache hit above is free. Count external exception
            # requests only, otherwise an older day can starve on every run.
            if exception:
                if exception_requests >= 12: raise DataError('TIMEOUT')
                exception_requests += 1
            if production and api == 'tencent_unadjusted':
                from data_sources.cockpit_research import _get_json
                symbol = canonical(params['ts_code'])
                raw = _get_json('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get',
                    dict(param=f"{symbol},day,{_day(params.get('start_date',params['previous_date']))},{_day(params['trade_date'])},32,"), deadline)
                if type(raw.get('code')) is not int or raw['code'] != 0: raise DataError('INVALID_ENVELOPE')
                bars = raw.get('data', {}).get(symbol, {}).get('day')
                if not isinstance(bars, list) or not 2 <= len(bars) < 32: raise DataError('INVALID_ROWS')
                if any(not isinstance(r,list) or len(r)<6 for r in bars): raise DataError('INVALID_ROWS')
                payload = dict(code=0,data=dict(fields=fields.split(','),items=[
                    [params['ts_code'],r[0],r[2],r[3],r[4]] for r in bars]))
            else:
                payload = query(api, params, fields, deadline)
            value = validate(payload)
            # Only requested table cells survive; provider messages, metadata,
            # URLs and credentials must never be written into the cache.
            clean = dict(code=0, data=dict(fields=payload['data']['fields'], items=payload['data']['items']))
            acquired = now.isoformat(timespec='seconds')
            if cache:
                cache.put(key, dict(payload=clean, fetchedAt=acquired), now=now.timestamp(), ttl=ttl)
            acquisitions.append(acquired)
            return value

        def schema(payload, fields, *, required=False, cap=6000, empty_fields=False):
            # The stock-specific suspension endpoint has a verified empty
            # protocol (fields=[], items=[]). Still validate return code and
            # pagination metadata; never apply this to required price tables.
            if (empty_fields and isinstance(payload, dict) and isinstance(payload.get('data'), dict)
                    and payload['data'].get('fields') == [] and payload['data'].get('items') == []):
                payload = dict(payload, data=dict(payload['data'], fields=fields.split(',')))
            rows = strict_rows(payload, required=required, cap=cap)
            if set(payload['data']['fields']) != set(fields.split(',')): raise DataError('INVALID_SCHEMA')
            return rows

        calendar_fields = 'exchange,cal_date,is_open'
        calendar = fetch('trade_cal', dict(exchange='SSE',
            start_date=(now-timedelta(days=30)).strftime('%Y%m%d'), end_date=now.strftime('%Y%m%d')),
            calendar_fields, lambda p: verified_calendar(schema(p, calendar_fields, required=True), now), 300)
        dates = calendar['completedSessions'][-4:]
        if len(dates) != 4: raise DataError('CALENDAR_UNAVAILABLE')
        master = []
        for status in ('L', 'D', 'P'):
            fields = 'ts_code,list_date,delist_date,list_status'
            def validate_master(payload):
                rows = master_rows(payload, status)
                if rows and set(payload['data']['fields']) != set(fields.split(',')): raise DataError('INVALID_SCHEMA')
                seen = set()
                for row in rows:
                    code = row.get('ts_code')
                    if not isinstance(code, str) or code in seen: raise DataError('INVALID_UNIVERSE')
                    seen.add(code); _day(row.get('list_date'))
                    if row.get('delist_date') not in (None, ''): _day(row['delist_date'])
                return rows
            master.extend(fetch('stock_basic', dict(list_status=status), fields,
                validate_master, 3600, scope=now.date().isoformat()))
        window = dict(start_date=dates[0].replace('-', ''), end_date=dates[-1].replace('-', ''))

        def read(api, params, fields, cap):
            try:
                target = [_day(params['trade_date'])] if 'trade_date' in params else dates
                def validate(payload):
                    rows = schema(payload, fields, required=api in ('daily', 'stk_limit'), cap=cap,
                                  empty_fields=api == 'limit_list_d' and 'trade_date' in params)
                    if any(_day(r.get('trade_date')) not in target for r in rows): raise DataError('INVALID_DATE')
                    if api == 'stock_st' and {_day(r['trade_date']) for r in rows} != set(dates): raise DataError('INVALID_DATE')
                    for day in target:
                        indexed([r for r in rows if _day(r['trade_date']) == day], day, pool=api == 'limit_list_d')
                    return rows
                # Freshest completed day and range endpoints may still be
                # corrected after close. Older immutable query dates get 6 h.
                ttl = 300 if len(target) != 1 or target[0] == dates[-1] else 21600
                return fetch(api, params, fields, validate, ttl)
            except Exception: return None

        st = read('stock_st', window, 'ts_code,trade_date', 1000)
        # A range response omitting a date is not evidence of no ST membership.
        if st is not None and {_day(r['trade_date']) for r in st} != set(dates): st = None
        pools = read('limit_list_d', window, 'ts_code,trade_date,limit,limit_times', 2500)
        # A range omitting a session is not proof of an empty dated pool.
        # Query that date once under the same shared deadline. Keep confirmed
        # empty responses (and their observed conflicts), never infer winners.
        pool_days = {}
        for day in reversed(dates):
            rows = None if pools is None else [r for r in pools if _day(r['trade_date']) == day]
            if not rows:
                rows = read('limit_list_d', dict(trade_date=day.replace('-', '')),
                            'ts_code,trade_date,limit,limit_times', 2500)
            pool_days[day] = rows
        suspensions = read('suspend_d', window, 'ts_code,trade_date,suspend_type,suspend_timing', 6000)
        prepared = {}
        def on_day(rows, day):
            return None if rows is None else [r for r in rows if _day(r['trade_date']) == day]
        # Fetch latest facts first; one failed older day must not erase them.
        for day in reversed(dates):
            params = dict(trade_date=day.replace('-', ''))
            daily = read('daily', params, 'ts_code,trade_date,open,close,pre_close,high,low,vol,pct_chg', 6000)
            limits = read('stk_limit', params, 'ts_code,trade_date,up_limit,down_limit', 6000)
            if daily is None or not daily: continue
            try:
                prepared[day] = summarize_day(day=day, master=master, daily=daily, limits=limits,
                    st=on_day(st, day), pools=pool_days[day], suspensions=on_day(suspensions, day))
            except (ValueError, TypeError, KeyError): continue
        # At most 12 external exception requests, inside the existing deadline.
        # Successes use the same private cache; no retries or background work.
        completed = calendar['completedSessions']
        # Pre-protect old proofs before either direction can insert/evict.
        # Protection is request-local and does not confer validity or freshness.
        if cache:
            for day in dates[:-1]:
                for code in prepared.get(day, {}).get('_up_missing', []):
                    chain = []
                    for d in reversed(completed[:completed.index(day)+1]):
                        known = prepared.get(d)
                        if not known or code not in known['_quotes'] or known['limitUp'] is None: break
                        chain.insert(0,d)
                        if code not in known['_ups']: break
                    if 2 <= len(chain) <= 4 and code not in prepared[chain[0]]['_ups']:
                        params=dict(ts_code=code,trade_date=day.replace('-',''),previous_date=chain[0].replace('-',''))
                        cache.protect(cache_key('tencent_unadjusted',params,'ts_code,trade_date,close,high,low','tencent-unadjusted-up-chain-v2'))
                index = completed.index(day)
                if index == 0: continue
                for code in prepared.get(day, {}).get('_down_missing', []):
                    params = dict(ts_code=code,trade_date=day.replace('-',''),previous_date=completed[index-1].replace('-',''))
                    cache.protect(cache_key('tencent_unadjusted',params,'ts_code,trade_date,close,high,low','tencent-unadjusted-exact-close-v2'))
                    extended = dict(params,start_date=completed[0].replace('-',''))
                    cache.protect(cache_key('tencent_unadjusted',extended,'ts_code,trade_date,close,high,low','tencent-unadjusted-exact-close-v2'))
                    halt_params=dict(ts_code=code,start_date=completed[0].replace('-',''),end_date=params['previous_date'])
                    cache.protect(cache_key('suspend_d',halt_params,'ts_code,trade_date,suspend_type,suspend_timing','dated-suspension-proof-v2'))

        def reconcile_up(day):
            item = prepared.get(day)
            if not item or not item['_up_missing'] or item['_up_extra']: return
            proof_ttl = 300 if day == dates[-1] else 21600
            for code in item['_up_missing']:
                yield  # Alternate bounded up/down candidates within this date.
                if code.endswith('.BJ'): continue
                chain = []
                for d in reversed(completed[:completed.index(day)+1]):
                    known = prepared.get(d)
                    if not known or code not in known['_quotes'] or known['limitUp'] is None: break
                    chain.insert(0, d)
                    if code not in known['_ups']: break
                if not 2 <= len(chain) <= 4 or code in prepared[chain[0]]['_ups']: continue
                fields = 'ts_code,trade_date,close,high,low'
                params = dict(ts_code=code, trade_date=day.replace('-',''),
                              previous_date=chain[0].replace('-',''))
                def validate_up(payload):
                    rows = schema(payload, fields, required=True, cap=5)
                    height = verify_up_height(rows, code, day, completed, prepared)
                    if height is None: raise DataError('SOURCE_CONFLICT')
                    return height
                try:
                    height = fetch('tencent_unadjusted',params,fields,validate_up,proof_ttl,
                                   scope='tencent-unadjusted-up-chain-v2',exception=True,evidence_date=day)
                    item['upVerified'].append(dict(code=canonical(code), height=height))
                except Exception: continue
            item['upVerified'].sort(key=lambda r: r['code'])
            if len(item['upVerified']) == len(item['_up_missing']):
                item['gaps'].remove('UP_POOL_CONFLICT')
                item['_full_ladder'] = sorted(item['_pool_ladder'] + item['upVerified'],
                                               key=lambda r: (-r['height'], r['code']))
                item['_ladder'] = item['_full_ladder'][:5]
                item['height'] = max((r['height'] for r in item['_full_ladder']), default=0)
                item['complete'] = not item['gaps']
        def reconcile_down(day):
            item = prepared.get(day)
            if not item or not item['_down_missing'] or item['_down_extra']: return
            # Match the dated daily facts' lifetime. Cache hits are still
            # revalidated against this run's quotes and suspension evidence.
            proof_ttl = 300 if day == dates[-1] else 21600
            index = completed.index(day)
            if index == 0: return
            previous_day = completed[index-1]
            for code in item['_down_missing']:
                yield
                if code.endswith('.BJ'): continue  # Unqualified history path stays conflicted.
                fields = 'ts_code,trade_date,close,high,low'
                params = dict(ts_code=code,trade_date=day.replace('-',''),previous_date=previous_day.replace('-',''))
                history_halts = None
                known_halt = code in prepared.get(previous_day, {}).get('_suspended', set()) or any(
                    r['ts_code'] == code and r['suspend_type'] == 'S' and r['suspend_timing'] in (None,'')
                    for r in (on_day(suspensions, previous_day) or []))
                if previous_day not in prepared or known_halt:
                    # A resumption can follow weeks without bars. Do not treat
                    # an arbitrary older close as yesterday's without a dated
                    # full-session suspension record for every missing session.
                    halt_fields = 'ts_code,trade_date,suspend_type,suspend_timing'
                    def validate_halts(payload):
                        rows = schema(payload,halt_fields,cap=6000,empty_fields=True)
                        if any(r['ts_code'] != code or _day(r['trade_date']) not in completed or
                               not completed[0] <= _day(r['trade_date']) <= previous_day for r in rows):
                            raise DataError('INVALID_DATE')
                        # A longer-lived detail proof cannot override fresh,
                        # explicit S/R evidence for the same code and date in
                        # this run's verified range. Outside that range an
                        # absent row is not evidence of a non-suspension.
                        current_events = {_day(r['trade_date']): r for r in (suspensions or [])
                                          if r['ts_code'] == code}
                        for row in rows:
                            current_event = current_events.get(_day(row['trade_date']))
                            if current_event is not None and (
                                    row['suspend_type'], row['suspend_timing'] or None) != (
                                    current_event['suspend_type'], current_event['suspend_timing'] or None):
                                raise DataError('SOURCE_CONFLICT')
                        return rows
                    try:
                        history_halts = fetch('suspend_d',dict(ts_code=code,start_date=completed[0].replace('-',''),
                            end_date=params['previous_date']),halt_fields,validate_halts,proof_ttl,
                            scope='dated-suspension-proof-v2',exception=True,evidence_date=day)
                        if any(_day(r['trade_date']) == previous_day and r['suspend_type'] == 'S'
                               and r['suspend_timing'] in (None,'') for r in history_halts):
                            params['start_date'] = completed[0].replace('-','')
                        else:
                            # An empty/contrary detail response cannot erase an
                            # affirmative full halt in the dated market facts.
                            # In particular, a bar on that halted day is not an
                            # admissible ordinary previous-session crosscheck.
                            if known_halt: continue
                            history_halts = None
                    except Exception: continue
                def validate_cross(payload):
                    rows = schema(payload, fields, required=True, cap=32)
                    effective_previous = previous_day if history_halts is None else suspension_previous(rows,code,day,completed,history_halts)
                    if effective_previous is None or not verify_down_close(rows[-2:] if history_halts is not None else rows,
                            code,day,effective_previous,item['_quotes'][code]):
                        raise DataError('SOURCE_CONFLICT')
                    return rows
                try:
                    fetch('tencent_unadjusted',params,fields,validate_cross,proof_ttl,
                          scope='tencent-unadjusted-exact-close-v2',exception=True,evidence_date=day)
                    item['downVerifiedCodes'].append(canonical(code))
                except Exception: continue
            item['downVerifiedCodes'].sort()
            if len(item['downVerifiedCodes']) == len(item['_down_missing']):
                item['gaps'].remove('DOWN_POOL_CONFLICT')
                item['complete'] = not item['gaps']
        # Prior-day evidence defines today's fixed basket. Complete older
        # dates first; latest missing pools cannot consume all 12 requests.
        for day in dates:
            for _ in zip_longest(reconcile_up(day), reconcile_down(day)):
                pass
        days = []
        for index, day in enumerate(dates[1:], 1):
            if day not in prepared: continue
            item = attach_basket(prepared[day], prepared.get(dates[index-1]))
            days.append({k: v for k, v in item.items() if not k.startswith('_')})
        if not days: raise DataError('SOURCE_UNAVAILABLE')
        complete = len(days) == 3 and all(d['complete'] for d in days)
        latest = days[-1]['date']
        data = dict(universeId=UNIVERSE, expectedDates=dates[1:], priorDate=dates[0], days=days)
        return dict(status='ok' if complete else 'partial', data=data,
            provenance=dict(dataset='market', frequency='daily', universeId=UNIVERSE,
                timestampPrecision='trade_date', provider='Tushare', channel=CHANNEL, upstreamOrigin=None,
                methodologyVersion=METHOD, tradeDate=latest, asOf=latest, fetchedAt=min(acquisitions),
                dataMode='latest_close' if latest == dates[-1] else 'historical', stale=latest != dates[-1],
                unit='ratio', adjustment='none', expected=3, received=len(days), complete=complete),
            warnings=[], attempts=[])
    except Exception as exc:
        reason = str(exc) if isinstance(exc, DataError) and str(exc) in ('PERMISSION_DENIED', 'TIMEOUT', 'CALENDAR_UNAVAILABLE', 'INVALID_CALENDAR') else 'SOURCE_UNAVAILABLE'
        return dict(status='error', reason=reason, data=None, provenance=None, warnings=[], attempts=[])


if __name__ == '__main__':
    result = run_request(sys.argv[1:])
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(',', ':')))
    raise SystemExit(1 if result['status'] == 'error' else 0)
