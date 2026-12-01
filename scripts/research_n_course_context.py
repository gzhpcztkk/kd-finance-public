"""Frozen context v4 research. Historical proxies, never a trading instruction."""
from __future__ import annotations
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
import argparse
import gzip
import json
import research_n_course_v2 as base
import research_n_course_ten as ten

TEN = ten.OUT
OUT = base.ROOT / 'data/research/n-course-context-20261007'
ten.OUT = OUT
MODES = ('A', 'M', 'E', 'S', 'T', 'C', 'CI')


def fetch(api, params, key):
    old = TEN / 'source' / api / (key + '.json.gz')
    if old.exists() and api != 'trade_cal':
        with gzip.open(old, 'rt', encoding='utf-8') as f:
            return json.load(f)['rows']
    return ten.fetch(api, params, key)


@lru_cache(maxsize=32)
def market(api, date):
    size = 5800 if api == 'stk_limit' else 6000
    rows = []; seen = set(); offset = 0
    for _ in range(10):
        page = fetch(api, dict(trade_date=date, limit=size, offset=offset), f'{date}_{offset}')
        keys = [x['ts_code'] for x in page]
        if any(x['trade_date'] != date for x in page) or len(set(keys)) != len(keys) or seen.intersection(keys):
            raise ValueError('market_date_or_duplicates')
        rows.extend(page); seen.update(keys); offset += len(page)
        if len(page) < size:
            break
    else:
        raise ValueError('pagination')
    if not rows:
        raise ValueError('empty_market')
    return rows


@lru_cache(maxsize=512)
def pool(api, date):
    ths = api == 'limit_list_ths'
    r = fetch(api, dict(trade_date=date, limit_type='涨停池' if ths else 'U', limit=4000 if ths else 1000), date)
    if not r or len(r) >= (4000 if ths else 1000) or any(x['trade_date'] != date for x in r) or len({x['ts_code'] for x in r}) != len(r):
        raise ValueError('pool_empty_date_size_duplicate')
    return r


def batch(jobs, worker, name):
    errors = []
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs = {ex.submit(worker, job): job for job in jobs}
        for i, f in enumerate(as_completed(fs), 1):
            try:
                f.result()
            except Exception as exc:
                errors.append(dict(key=fs[f], error=type(exc).__name__))
            if i % 20 == 0 or i == len(fs):
                print(name, i, '/', len(fs), 'errors', len(errors), flush=True)
    return errors


def collect():
    cal = fetch('trade_cal', dict(exchange='SSE', start_date='20250701', end_date='20260831', is_open=1), 'context_calendar')
    if not cal or any(x['is_open'] != 1 or not '20250701' <= x['cal_date'] <= '20260831' for x in cal):
        raise ValueError('calendar')
    base.save(OUT / 'calendar.json', cal)
    dates = sorted(x['cal_date'] for x in cal)
    event_dates = [d for d in dates if d.startswith('202509')]
    errors = batch(event_dates, lambda d: pool('limit_list_d', d), 'September pools')
    base.save(OUT / 'collection_progress.json', dict(stage='pools', errors=errors))
    if errors: raise ValueError('pool_collection_failed')
    pools = [r for d in event_dates for r in pool('limit_list_d', d)]
    base.save(OUT / 'pool_events.json', pools)
    codes = {p['ts_code'] for p in pools if base.pool_eligible(p)}
    jobs = [(api, d) for d in dates if d <= '20251031' for api in ('daily', 'stk_limit')]
    errors += batch(jobs, lambda x: market(*x), 'warmup market')
    base.save(OUT / 'collection_progress.json', dict(stage='market', errors=errors))
    if errors: raise ValueError('market_collection_failed')
    grouped = {api: defaultdict(list) for api in ('daily', 'stk_limit')}
    for api, d in jobs:
        for r in market(api, d):
            if r['ts_code'] in codes:
                grouped[api][r['ts_code']].append(r)
    for api, groups in grouped.items():
        for code, rows in groups.items():
            base.save(OUT / api / (code + '.json'), dict(rows=rows))
    base.save(OUT / 'collection.json', dict(event_dates=event_dates, errors=errors, codes=len(codes), pool_rows=len(pools)))
    base.OUT = OUT
    base.select()
    ten.minutes()


def is_a(row):
    c = row['ts_code']
    return c[0] in '036' and c.endswith(('.SH', '.SZ'))


def peer(row, code):
    return is_a(row) and row['ts_code'] != code and not any(s in row.get('name', '').upper() for s in ('ST', '退'))


def tags(row):
    return {''.join(t.split()) for t in (row.get('lu_desc') or '').split('+')} - {'', 'ST板块', '其他', '公告', '次新股'}


def tri_and(*xs):
    return False if False in xs else None if None in xs else True


def tri_or(*xs):
    return True if True in xs else None if None in xs else False


@lru_cache(maxsize=1)
def unrestricted():
    path = OUT/'unrestricted_days.json'
    return {(r['code'],r['date']) for r in base.load(path)['entries']} if path.exists() else set()


@lru_cache(maxsize=256)
def market_features(d):
    rows = [r for r in market('daily', d) if is_a(r) and r['vol'] > 0]
    up = sum(r['close'] > r['pre_close'] for r in rows)
    down = sum(r['close'] < r['pre_close'] for r in rows)
    lm = {r['ts_code']: r for r in market('stk_limit', d)}
    free = {r['ts_code'] for r in rows if (r['ts_code'],d) in unrestricted()}
    missing = [r['ts_code'] for r in rows if r['ts_code'] not in free and (not lm.get(r['ts_code'], {}).get('up_limit') or not lm.get(r['ts_code'], {}).get('down_limit'))]
    # Zero/absent limits require evidence of an unrestricted listing day.
    # Until verified, treat as unknown, never as zero sentiment counts.
    n_up = n_down = failed = 0
    for r in rows:
        if r['ts_code'] in free: continue
        ll = lm.get(r['ts_code'], {})
        if not ll.get('up_limit') or not ll.get('down_limit'):
            continue
        hit = r['high'] >= ll['up_limit'] - .0051
        close_up = base.limits_equal(r['close'], ll['up_limit'])
        n_up += close_up
        n_down += base.limits_equal(r['close'], ll['down_limit'])
        failed += hit and not close_up
    return dict(date=d, breadth=up/(up+down) if up+down else None, advances=up, declines=down,
                limit_up=n_up, limit_down=n_down, failed=failed,
                failed_ratio=failed/(n_up+failed) if n_up+failed else None, missing_limits=missing, unrestricted_codes=sorted(free))


def features(e, cal):
    idx = cal.index(e['entry_date']); ds = cal[idx-3:idx]
    if len(ds) != 3 or any(d >= e['entry_date'] for d in ds):
        raise ValueError('context_dates')
    out = dict(id=e['id'], entry_date=e['entry_date'], context_dates=ds)
    errors = {}
    try:
        m1, m2 = market_features(ds[-1]), market_features(ds[-2])
        out.update(market_previous=m1, market_before_previous=m2)
        out['M'] = m1['breadth'] >= .5 if m1['breadth'] is not None else None
        out['E'] = None if m1['missing_limits'] or m2['missing_limits'] or m1['failed_ratio'] is None else m1['limit_down'] <= m2['limit_down'] and m1['failed_ratio'] <= .35
    except Exception as exc:
        out['M'] = out['E'] = None; errors['market'] = type(exc).__name__
    for mode, api, field in [('S', 'limit_list_d', 'industry'), ('T', 'limit_list_ths', 'lu_desc')]:
        try:
            original = next((r for r in pool(api, e['date']) if r['ts_code'] == e['code']), {})
            labels = tags(original) if mode == 'T' else {original[field]} if original.get(field) else set()
            matches = {}
            for label in sorted(labels):
                all_codes = set(); prev_codes = set()
                for d in ds:
                    for r in pool(api, d):
                        match = label in tags(r) if mode == 'T' else r.get(field) == label
                        if peer(r, e['code']) and match:
                            all_codes.add(r['ts_code'])
                            if d == ds[-1]: prev_codes.add(r['ts_code'])
                matches[label] = dict(codes=sorted(all_codes), previous_codes=sorted(prev_codes))
            out[mode] = any(len(v['codes']) >= 2 and v['previous_codes'] for v in matches.values()) if labels else None
            out[mode] = bool(out[mode]) if out[mode] is not None else None
            out[mode+'_evidence'] = matches
        except Exception as exc:
            out[mode] = None; errors[mode] = type(exc).__name__
    out['C'] = tri_and(out['M'], out['E'], tri_or(out['S'], out['T']))
    out['errors'] = errors
    return out


def context():
    events = candidates()
    cal = sorted(r['cal_date'] for r in base.load(OUT/'calendar.json'))
    dates = set()
    for e in events:
        i = cal.index(e['entry_date']); dates.update(cal[i-3:i]); dates.add(e['date'])
    errors = batch([(api, d) for d in sorted(dates) for api in ('limit_list_d', 'limit_list_ths')], lambda x: pool(*x), 'context pools')
    result = [features(e, cal) for e in events]
    base.save(OUT/'features.json', result)
    base.save(OUT/'context_collection.json', dict(errors=errors, required_pool_dates=sorted(dates), feature_count=len(result)))
    print('features', len(result), 'unknown', {m:sum(r[m] is None for r in result) for m in 'MESTC'}, flush=True)


def candidates():
    return [dict(e, dataset=label) for path, label in ((TEN, 'exploration'), (OUT, 'September')) for e in base.load(path/'events.json') if e['reason'] == 'candidate']


def confirmed(e, rows, lm):
    for i, b in enumerate(rows):
        if b['trade_time'][:10].replace('-', '') != e['entry_date']:
            break
        if b['low'] <= e['stop']:
            return dict(status='no_trade', reason='structure_broken_before_confirmation')
        clock = b['trade_time'][11:16]
        if i == 0 or not '09:45' <= clock <= '10:30': continue
        prev = rows[i-1]
        if not (b['close'] > prev['high'] and b['close'] > b['open'] and b['vol'] >= prev['vol']): continue
        if i+1 >= len(rows) or rows[i+1]['trade_time'][:10] != b['trade_time'][:10]: break
        op = rows[i+1]['open']; price = op*1.0005
        ll = lm[e['entry_date']]
        if e['zone'][0] <= price <= e['zone'][1] and e['stop'] < op and ll['down_limit'] < op < ll['up_limit']:
            result = base.simulate(e, rows[i+1:], lm, 'A')
            result['signal_time'] = b['trade_time']
            return result
    return dict(status='no_trade', reason='no_confirmation_in_zone')


def stats(results, mode, kd=False):
    tt = [r['strategies'][mode] for r in results]
    trades = [t for t in tt if t['status']=='closed' and (not kd or t['kd2r'])]
    vals = [t['net_return'] for t in trades]
    unresolved = sum(t['status'] not in ('closed', 'no_trade') for t in tt)
    gains = sum(max(v, 0) for v in vals); losses = -sum(min(v, 0) for v in vals)
    blocked = [r['strategies']['A'] for r in results if r['strategies'][mode]['status']=='no_trade' and r['strategies']['A']['status']=='closed']
    return dict(candidates=len(results), n=len(vals), wins=sum(v>0 for v in vals),
                win_rate=sum(v>0 for v in vals)/len(vals) if vals else None,
                mean_net=sum(vals)/len(vals) if vals else None,
                mean_per_candidate=sum(vals)/len(results) if results and not unresolved else None,
                worst_net=min(vals) if vals else None, profit_factor=gains/losses if losses else None,
                no_trade=sum(t['status']=='no_trade' for t in tt), unresolved=unresolved,
                net2r_rejected=sum(t['status']=='closed' and not t['kd2r'] for t in tt) if kd else 0,
                blocked_winners=sum(t['net_return']>0 for t in blocked), blocked_losers=sum(t['net_return']<0 for t in blocked),
                entry_day_breaks=sum(t['entry_day_structure_break'] for t in trades))


def analyze():
    ff = {r['id']: r for r in base.load(OUT/'features.json')}
    results = []
    for e in candidates():
        base.OUT = TEN if e['dataset']=='exploration' else OUT
        f = ff[e['id']]; issue = None
        try:
            rows, issue = base.check_minutes(e)
            lm = {r['trade_date']:r for r in base.load(base.OUT/'stk_limit'/(e['code']+'.json'))['rows']}
            a = base.simulate(e, rows, lm, 'A')
        except Exception as exc:
            rows = []; lm = {}; a = dict(status='unverified', reason=type(exc).__name__)
        st = {'A':a}
        for mode in MODES[1:]:
            flag = f['C' if mode=='CI' else mode]
            st[mode] = dict(status='no_trade', reason='context_rejected') if flag is False else dict(status='unverified', reason='context_unknown') if flag is None else confirmed(e, rows, lm) if mode=='CI' and rows else a
        results.append(dict(id=e['id'], name=e['name'], date=e['date'], dataset=e['dataset'], entry_date=e['entry_date'], path_issue=issue, strategies=st))
    base.save(OUT/'results.json', results)
    summary = {}
    for group in ('exploration', 'September', 'September_first', 'September_second'):
        subset = [r for r in results if r['dataset']==group or (group.startswith('September_') and r['dataset']=='September' and (r['date']<='20250915')==(group=='September_first'))]
        summary[group] = {m+('_kd2r' if kd else ''):stats(subset, m, kd) for m in MODES for kd in (False, True)}
    coverage = base.load(OUT/'selection_coverage.json') if (OUT/'selection_coverage.json').exists() else dict(complete=False, reason='audit_pending')
    summary['selection_coverage'] = coverage
    for group in ('September', 'September_first', 'September_second'):
        for st in summary[group].values():
            st['known_candidate_contribution'] = st['mean_per_candidate']
            if not coverage['complete']: st['mean_per_candidate'] = None
    base.save(OUT/'summary.json', summary)
    for group, ss in summary.items():
        if group == 'selection_coverage': continue
        print(group, {m: (ss[m]['n'], ss[m]['wins'], ss[m]['mean_net'], ss[m]['mean_per_candidate'], ss[m]['unresolved']) for m in MODES}, flush=True)


def audit():
    """Explain complete-window exclusions without hindsight replacements."""
    events = base.load(OUT/'events.json')
    cal = sorted(r['cal_date'] for r in base.load(OUT/'calendar.json'))
    stocks = fetch('stock_basic', dict(list_status='L', limit=6000), 'absence_listed') + fetch('stock_basic', dict(list_status='D', limit=6000), 'absence_delisted')
    listed = {r['ts_code']:r['list_date'] for r in stocks}
    susp = fetch('suspend_d', dict(start_date='20250701', end_date='20251031', suspend_type='S', limit=6000), 'context_suspensions')
    if len(susp)>=6000 or any(not '20250701'<=r['trade_date']<='20251031' for r in susp): raise ValueError('suspension_coverage')
    suspended = {(r['ts_code'],r['trade_date']) for r in susp if r.get('suspend_type')=='S' and not r.get('suspend_timing')}
    details = []; unresolved = []
    for e in events:
        if e['reason'] not in ('history_missing','source_missing','waiting_data_missing','calendar_tail'): continue
        c=e['code'];i=cal.index(e['date']); missing=[]
        if e['reason']=='history_missing':
            for api in ('daily','stk_limit'):
                path=OUT/api/(c+'.json')
                have={r['trade_date'] for r in base.load(path)['rows']} if path.exists() else set()
                for d in cal[i-30:i+3]:
                    if d in have: continue
                    why='pre_listing' if listed.get(c) and d<listed[c] else 'suspended' if api=='daily' and (c,d) in suspended else 'unexplained'
                    missing.append(dict(api=api,date=d,reason=why))
        explained=bool(missing) and all(r['reason']!='unexplained' for r in missing)
        if not explained: unresolved.append(e['id'])
        details.append(dict(id=e['id'], reason=e['reason'], missing=missing, explained=explained))
    coll=base.load(OUT/'collection.json')
    remaining_errors=[]; recovered=[]
    for err in coll['errors']:
        key=err['key']
        try:
            market(*key) if isinstance(key,list) else pool('limit_list_d',key)
            recovered.append(err)
        except Exception: remaining_errors.append(err)
    got={r['trade_date'] for r in base.load(OUT/'pool_events.json')}
    gaps=sorted(set(coll['event_dates'])-got)
    result=dict(complete=not unresolved and not gaps and not remaining_errors, firstboards=len(events),
                rejections=dict(Counter(e['reason'] for e in events)), excluded_history=len(details),
                unexplained=unresolved, missing_pool_days=gaps, collection_errors=remaining_errors, recovered_collection_errors=recovered, details=details)
    base.save(OUT/'selection_coverage.json', result)
    print('selection audit',result['complete'],'history exclusions',len(details),'unexplained',len(unresolved),flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('stage', choices=('collect', 'context', 'analyze', 'audit', 'all')); args=p.parse_args()
    if args.stage == 'all': collect(); audit(); context(); analyze()
    else: globals()[args.stage]()
