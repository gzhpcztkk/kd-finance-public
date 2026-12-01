"""Derived, read-only evidence over an existing market response; never fetches.

Quote verification proves only the quoted member's observation time, not pool
membership freshness or that a member is currently at its daily price limit.
"""
from collections import Counter
from datetime import time
import math
import re

from .market_time import SHANGHAI, classify_time, parse_time

VERSION = 'intraday-breadth-index-v1'
INDEX_CODES = frozenset(('sh000001', 'sz399001', 'sz399006'))
POOL_IDS = frozenset(('limit_up', 'limit_down', 'failed_board'))
MEMBER_CODE = re.compile(r'(?:sh6\d{5}|sz[03]\d{5}|bj[489]\d{5})')
MAX_MEMBERS = 18000


def _integer(value):
    return type(value) is int and value >= 0


def _number(value, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value) and (not positive or value > 0)
    except OverflowError:
        return False


def _session(calendar, now):
    today = now.strftime('%Y%m%d')
    if (not isinstance(calendar, dict) or calendar.get('status') != 'ok'
            or calendar.get('date') != today or type(calendar.get('isOpen')) is not bool):
        return 'unavailable', '暂不能判断', 'CALENDAR_UNVERIFIED'
    if not calendar['isOpen']:
        return 'closed', '非盘中时段', 'MARKET_CLOSED'
    if calendar.get('session') != today:
        return 'unavailable', '暂不能判断', 'CALENDAR_UNVERIFIED'
    clock = now.time()
    if time(11, 30) < clock < time(13):
        return 'paused', '午间暂停', 'LUNCH_PAUSE'
    if time(9, 30) <= clock <= time(11, 30) or time(13) <= clock < time(14, 57):
        return 'ok', '', ''
    if time(9, 15) <= clock < time(9, 30) or time(14, 57) <= clock < time(15):
        return 'closed', '非连续交易时段', 'NON_CONTINUOUS_SESSION'
    return 'closed', '非盘中时段', 'MARKET_CLOSED'


def _quote(row, now, calendar, member=False):
    if (not isinstance(row, dict) or row.get('dataMode') != 'live' or row.get('stale') is not False
            or not _number(row.get('price'), True) or not _number(row.get('previousClose'), True)):
        return None
    try:
        stamp = parse_time(row.get('asOf'))
    except (OverflowError, ValueError):
        return None
    if (stamp is None or stamp.date() != now.date() or not 0 <= (now-stamp).total_seconds() <= 120
            or classify_time(row.get('asOf'), now, calendar)[:2] != ('live', False)):
        return None
    if member:
        volume = row.get('volumeLots')
        if not _number(volume) or volume < 0 or row.get('reason'):
            return None
        actual = ('noTrade' if volume == 0 else 'up' if row['price'] > row['previousClose']
                  else 'down' if row['price'] < row['previousClose'] else 'flat')
        if row.get('classification') != actual:
            return None
    return stamp


def _members(part, now, calendar):
    """Return only unambiguous, canonical quote identities, independently of coverage."""
    if (not part or part.get('status') not in ('ok', 'partial')
            or part.get('dataMode') in ('cached_stale', 'unavailable', 'conflict')):
        return {}
    rows = part.get('constituents')
    if not isinstance(rows, list) or len(rows) > MAX_MEMBERS:
        return {}
    codes = Counter(row.get('code') for row in rows if isinstance(row, dict) and isinstance(row.get('code'), str))
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = row.get('code')
        if not isinstance(code, str) or not MEMBER_CODE.fullmatch(code) or codes[code] != 1:
            continue
        stamp = _quote(row, now, calendar, member=True)
        if stamp is not None:
            result[code] = (row, stamp)
    return result


def _breadth(part, members, today):
    if (not part or part.get('status') != 'ok' or part.get('dataMode') != 'live'
            or part.get('stale') is not False):
        return None
    coverage, universe = part.get('coverage'), part.get('universeEvidence')
    rows, constituents = part.get('rows'), part.get('constituents')
    if (not isinstance(coverage, dict) or not isinstance(universe, dict)
            or not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
            or not isinstance(constituents, list) or not 0 < len(constituents) <= MAX_MEMBERS):
        return None
    total = len(constituents)
    if (coverage.get('complete') is not True or any(not _integer(coverage.get(k)) or coverage[k] != total for k in ('expected', 'received'))
            or not _integer(universe.get('members')) or universe['members'] != total
            or universe.get('listingCutoff') != today
            or not isinstance(universe.get('exchanges'), list)
            or sorted(universe['exchanges'], key=str) != ['BJ', 'SH', 'SZ']
            or len(members) != total):
        return None
    counts = rows[0]
    fields = ('up', 'down', 'flat', 'noTrade', 'missing', 'total', 'covered')
    if (counts.get('scope') != 'all_A_listed' or any(not _integer(counts.get(k)) for k in fields)
            or counts['missing'] != 0 or counts['total'] != total or counts['covered'] != total
            or sum(counts[k] for k in ('up', 'down', 'flat', 'noTrade')) != total):
        return None
    observed = Counter(row['classification'] for row, _ in members.values())
    if any(observed[k] != counts[k] for k in ('up', 'down', 'flat', 'noTrade')):
        return None
    return counts


def _indexes(part, now, calendar):
    if (not part or part.get('status') not in ('ok', 'partial')
            or part.get('dataMode') in ('cached_stale', 'unavailable', 'conflict')):
        return None
    rows = part.get('rows')
    if not isinstance(rows, list) or len(rows) > 100:
        return None
    selected = [row for row in rows if isinstance(row, dict) and isinstance(row.get('code'), str) and row['code'] in INDEX_CODES]
    if len(selected) != 3 or {row['code'] for row in selected} != INDEX_CODES:
        return None
    result = []
    for row in selected:
        stamp = _quote(row, now, calendar)
        if row.get('kind') != 'index' or stamp is None or not _number(row.get('changePct')):
            return None
        calculated = (row['price']/row['previousClose']-1)*100
        if not _number(calculated) or abs(calculated-row['changePct']) > 0.000051:
            return None
        # Direction follows actual prices, not a rounded percentage at zero.
        direction = 1 if row['price'] > row['previousClose'] else -1 if row['price'] < row['previousClose'] else 0
        result.append((direction, stamp))
    return result


def _pool(part, members, now, enabled):
    coverage = part.get('coverage')
    coverage = coverage if isinstance(coverage, dict) else {}
    expected = coverage.get('expected') if _integer(coverage.get('expected')) else None
    verification = {'state':'unavailable', 'expected':expected, 'verified':0, 'minTime':None, 'maxTime':None}
    part['quoteVerification'] = verification
    rows = part.get('rows')
    if not isinstance(rows, list):
        return
    for row in rows:
        if isinstance(row, dict):
            row.update(quoteAsOf=None, quoteStatus='unavailable')
    evidence = part.get('timeEvidence')
    today = now.strftime('%Y%m%d')
    if (not enabled or not 0 < len(rows) <= 300 or part.get('status') not in ('ok', 'partial')
            or part.get('dataMode') != 'session_date_verified' or part.get('stale') is True
            or part.get('asOf') != today or not isinstance(evidence, dict)
            or any(evidence.get(k) != v for k, v in {'precision':'trading_day','field':'qdate','value':today,'basis':'pool_date'}.items())):
        return
    codes = [row.get('code') if isinstance(row, dict) else None for row in rows]
    if any(not isinstance(code, str) or not re.fullmatch(r'\d{6}', code) for code in codes) or len(set(codes)) != len(codes):
        return
    by_symbol = {}
    ambiguous = set()
    for code, quote in members.items():
        symbol = code[2:]
        if symbol in by_symbol:
            ambiguous.add(symbol)
        by_symbol[symbol] = quote
    stamps = []
    for row in rows:
        quote = by_symbol.get(row['code'])
        if quote is None or row['code'] in ambiguous or quote[0]['volumeLots'] <= 0:
            continue
        stamp = quote[1]
        row.update(quoteAsOf=stamp.isoformat(), quoteStatus='verified')
        stamps.append(stamp)
    if stamps:
        full = (part.get('status') == 'ok' and coverage.get('complete') is True
                and expected == len(rows) == len(stamps)
                and _integer(coverage.get('received')) and coverage['received'] == expected
                and _integer(part.get('total')) and part['total'] == expected)
        verification.update(state='verified' if full else 'partial', verified=len(stamps),
                            minTime=min(stamps).isoformat(), maxTime=max(stamps).isoformat())


def apply_intraday_layers(data, now):
    """Mutate only derived fields on a per-serve copy; no retained evidence/cache."""
    now = now.astimezone(SHANGHAI)
    calendar = data.get('calendar')
    state, label, reason = _session(calendar, now)
    value = {'version':VERSION, 'state':state, 'label':label, 'asOf':None, 'latestAsOf':None,
             'tradeDate':now.date().isoformat() if reason != 'CALENDAR_UNVERIFIED' else None,
             'checkedAt':now.isoformat(), 'reasons':[reason] if reason else [], 'metrics':None}
    data['intraday'] = value
    parts = data.get('components', [])
    parts = parts if isinstance(parts, list) else []
    # Duplicate components cannot silently win by order.
    identities = Counter(p.get('id') for p in parts if isinstance(p, dict) and isinstance(p.get('id'), str))
    indexed = {p['id']:p for p in parts if isinstance(p, dict) and isinstance(p.get('id'), str) and identities[p['id']] == 1}
    members = _members(indexed.get('breadth'), now, calendar) if state == 'ok' else {}
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get('id'), str) and part['id'] in POOL_IDS:
            _pool(part, members, now, state == 'ok' and identities[part['id']] == 1)
    if state != 'ok':
        return
    counts = _breadth(indexed.get('breadth'), members, now.strftime('%Y%m%d'))
    indexes = _indexes(indexed.get('quotes'), now, calendar)
    reasons = []
    if counts is None:
        reasons.append('BREADTH_UNVERIFIED')
    elif counts['up'] + counts['down'] == 0:
        reasons.append('NO_DIRECTIONAL_BREADTH')
    if indexes is None:
        reasons.append('INDEXES_UNVERIFIED')
    if reasons:
        value.update(state='unavailable', label='暂不能判断', reasons=reasons)
        return
    stamps = [stamp for _, stamp in members.values()] + [stamp for _, stamp in indexes]
    if (max(stamps)-min(stamps)).total_seconds() > 120:
        value.update(state='unavailable', label='暂不能判断', reasons=['SOURCE_TIME_SKEW'])
        return
    ratio = counts['up']/(counts['up']+counts['down'])
    directions = Counter(direction for direction, _ in indexes)
    label = ('偏强' if ratio > 0.5 and directions[1] >= 2 else
             '偏弱' if ratio < 0.5 and directions[-1] >= 2 else '信号混合')
    value.update(label=label, asOf=min(stamps).isoformat(), latestAsOf=max(stamps).isoformat(),
                 metrics={**{k:counts[k] for k in ('up','down','flat','noTrade','total')},
                          'breadthRatio':ratio,'indexUp':directions[1], 'indexDown':directions[-1], 'indexFlat':directions[0]})
