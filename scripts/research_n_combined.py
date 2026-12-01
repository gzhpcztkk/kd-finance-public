"""Frozen recent-quarter paired composition; no new sample or live trading."""
from collections import Counter
from pathlib import Path
import csv
import hashlib
import research_n_profit_protection as protection
import research_n_r189_recent as recent

h = protection.h
base = h.base
ROOT = base.ROOT
OUT = ROOT / 'data/research/n-combined-20261011'
SOURCE = ROOT / 'data/research/n-baseline-retest-20261007'
FEATURES = ROOT / 'data/research/n-r189-recent-20261007/features.json'
MODES = ('H1', 'B', 'P')
ASOF = '20260930'


def valid_cutoff(e, rows, issue):
    expected = issue is None or (issue.startswith('minute_grid_missing:') and issue.split(':', 1)[1] > ASOF)
    return bool(rows) and rows[-1]['trade_time'][:10].replace('-', '') == ASOF and e['exit_deadline'] >= ASOF and expected


def summarize(rows, mode):
    result = h.summarize(rows, mode)
    if result['closed'] == 0:
        result['mean_per_candidate'] = None
    return result


def validate_feature(e, f):
    if e['id'] != f['id'] or e['entry_date'] != f['entry_date']:
        raise ValueError('context_identity_or_entry_date')
    if len(f['context_dates']) != 3 or any(d >= e['entry_date'] for d in f['context_dates']):
        raise ValueError('future_context')
    from research_n_course_context import tri_and, tri_or
    if f['C'] != tri_and(f['M'], f['E'], tri_or(f['S'], f['T'])):
        raise ValueError('inconsistent_context')


def decision(context, rr, has_entry):
    if not has_entry:
        return 'no_h1_confirmation'
    if context is False:
        return 'context_rejected'
    if context is None:
        return 'context_unknown'
    if rr is None:
        return 'rr_unknown'
    if rr < 1.89:
        return 'rr_rejected'
    return 'accepted'


def run():
    events = [e for e in base.load(ROOT/'data/research/n-h1-expanded-20261007/events.json')
              if '202607' <= e['date'][:6] <= '202609']
    features = {f['id']: f for f in base.load(FEATURES)}
    if len(events) != 27 or len({e['id'] for e in events}) != 27 or set(features) != {e['id'] for e in events}:
        raise ValueError('candidate_coverage')
    coverage = base.load(SOURCE/'selection_coverage.json')
    if not coverage['complete']:
        raise ValueError('selection_incomplete')
    prior = {r['id']: r for r in base.load(ROOT/'data/research/n-profit-protection-20261007/results.json')}
    results = []
    hashes = {}
    def remember(p):
        hashes[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    for e in events:
        f = features[e['id']]
        validate_feature(e, f)
        base.OUT = SOURCE
        h.SOURCE = SOURCE
        rows, issue = base.check_minutes(e)
        if issue is not None and not valid_cutoff(e, rows, issue):
            raise ValueError('path_issue:'+str(issue))
        lm = {r['trade_date']: r for r in base.load(SOURCE/'stk_limit'/f"{e['code']}.json")['rows']}
        i, signal = h.find_entry(e, rows, lm)
        a = h.execute(e)
        if a['status'] == 'unverified':
            raise ValueError('unverified_h1:'+e['id'])
        p2 = dict(a) if i is None else protection.simulate(e, rows[i:], lm, 'P2')
        if p2['status'] == 'unverified':
            raise ValueError('unverified_p2:'+e['id'])
        if p2['status'] == 'censored' and not valid_cutoff(e, rows, issue):
            raise ValueError('unverified_p2_cutoff')
        # Recompute both engines even if gates reject, for old-result regression only.
        for key, trade in (('H1', a), ('P2', p2)):
            old = prior[e['id']][key]
            if any(trade.get(k) != old.get(k) for k in ('status', 'entry', 'net_return', 'legs')):
                raise ValueError('prior_mismatch:'+e['id']+':'+key)
        rr = recent.planned_rr(rows[i]['open'], e['stop']) if i is not None else None
        if i is not None:
            assert rows[i]['trade_time'][:10].replace('-', '') == e['entry_date']
            assert abs(a['entry'] - rows[i]['open']*1.0005) < 1e-10
            if a['status'] == 'closed':
                assert abs(a['net_rr'] - rr) < 1e-10
        why = decision(f['C'], rr, i is not None)
        if why == 'accepted':
            b, p = dict(a), dict(p2)
            if p['status'] == 'censored':
                p.update(cutoff_status='open_at_asof', mark_to_market_net=(p['proceeds']+p['remaining']*rows[-1]['close']*.9995*.9992)/(p['entry']*1.0003)-1)
        else:
            b = dict(status='unverified' if why.endswith('unknown') else 'no_trade', reason=why)
            p = dict(b)
        record = dict(id=e['id'], name=e['name'], date=e['date'], entry_date=e['entry_date'],
                      signal_time=signal, actual_entry=a.get('entry'), original_open=e['entry_open'],
                      net_rr=rr, decision=why, context={k:f[k] for k in ('M','E','S','T','C')},
                      path_issue=issue, H1=a, B=b, P=p)
        for k in MODES:
            t = record[k]
            if i is not None and t['status'] == 'closed':
                t['giveback'] = protection.giveback_observation(rows[i:], t)
        results.append(record)
        for folder, file in [('stk_mins', e['id']), ('daily', e['code']), ('stk_limit', e['code'])]:
            remember(SOURCE/folder/(file+'.json'))
    summaries = {}
    for month in ('202607','202608','202609','all'):
        subset = [r for r in results if month == 'all' or r['date'][:6] == month]
        summaries[month] = {k:summarize(subset, k) for k in MODES}
    confirmed = [r for r in results if r['net_rr'] is not None]
    diag = dict(reasons=dict(Counter(r['decision'] for r in results)),
                environment_pass=sum(r['context']['C'] is True for r in results),
                h1_confirmed=len(confirmed),
                h1_context_pass=sum(r['context']['C'] is True for r in confirmed),
                h1_rr_pass=sum(r['net_rr'] >= 1.89 for r in confirmed),
                h1_both_pass=sum(r['decision']=='accepted' for r in confirmed),
                context_unknown=sum(r['context']['C'] is None for r in results),
                p2_activated=sum(bool(r['P'].get('activated')) for r in results),
                prior_regression_mismatches=[],
                portfolio_drawdown=None,
                portfolio_note='Not evaluated; no claim that single-trade statistics are portfolio returns.')
    OUT.mkdir(parents=True, exist_ok=True)
    for filename, value in [('results',results),('summary',summaries),('diagnosis',diag),('events',events)]:
        base.save(OUT/(filename+'.json'), value)
    with (OUT/'decisions.csv').open('w') as file:
        fields=['id','name','date','entry_date','actual_entry','net_rr','M','E','S','T','C','decision','H1_status','B_status','P_status']
        w=csv.DictWriter(file, fieldnames=fields);w.writeheader()
        for r in results:
            w.writerow({**{k:r[k] for k in fields if k in r}, **r['context'], **{k+'_status':r[k]['status'] for k in MODES}})
    for path in [Path(__file__), FEATURES, SOURCE/'selection_coverage.json',
                 ROOT/'docs/trading-models/2026-10-11-n-combined-protocol.md',
                 ROOT/'scripts/research_n_confirm_hold.py', ROOT/'scripts/research_n_profit_protection.py',
                 ROOT/'scripts/research_n_course_v2.py',ROOT/'scripts/research_n_r189_recent.py']:
        remember(path)
    base.save(OUT/'manifest.json',dict(asof='20260930', window=['20260701','20260930'],
                                    research_only=True, independent_sample=False, hashes=hashes))
    print(summaries['all']);print(diag)
    for r in confirmed:
        print(r['name'], r['net_rr'], r['context'], r['decision'])

if __name__ == '__main__':
    run()
