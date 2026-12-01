"""Rerun original A from raw cached inputs; tags never gate entry."""
from __future__ import annotations
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import research_n_r189_recent as recent

base=recent.base
SOURCE=recent.OUT
OUT=base.ROOT/'data/research/n-baseline-retest-20261007'
ORIGINAL_FETCH=recent.fetch


def fetch(api,params,key):
    path=SOURCE/'source'/api/(key+'.json.gz')
    if path.exists():
        with gzip.open(path,'rt',encoding='utf-8') as f:return json.load(f)['rows']
    return ORIGINAL_FETCH(api,params,key)


def configure():
    recent.OUT=OUT
    recent.configure()
    recent.fetch=fetch
    recent.ctx.fetch=fetch


def touch_diagnostic(e,trade,rows,issue):
    if 'entry' not in trade:return dict(status='unverified')
    # Validate the whole original observation window, including after exit.
    target=trade['entry']*1.05
    hits=[b for b in rows if b['high']>=target]
    first=hits[0]['trade_time'] if hits else None
    last_date=rows[-1]['trade_time'][:10].replace('-','') if rows else None
    complete=issue is None and last_date==e['exit_deadline']
    end=(trade.get('legs') or [{}])[-1].get('time')
    return dict(observed_touch=bool(hits),first_touch=first,full_window=complete,
                status='touched' if hits else 'not_touched' if complete else 'unknown',
                entry_day_touch=bool(first and first[:10].replace('-','')==e['entry_date']),
                first_touch_after_exit=bool(first and end and first>end),
                first_touch_same_exit_bar=bool(first and end and first==end),path_issue=issue)


def summary(rows):
    trades=[r['trade'] for r in rows if r['trade']['status']=='closed']
    vals=[t['net_return'] for t in trades];gains=sum(max(0,x) for x in vals);loss=-sum(min(0,x) for x in vals)
    unresolved=sum(r['trade']['status']!='closed' for r in rows)
    return dict(candidates=len(rows),closed=len(vals),wins=sum(x>0 for x in vals),losses=sum(x<0 for x in vals),
                win_rate=sum(x>0 for x in vals)/len(vals) if vals else None,
                mean_net=sum(vals)/len(vals) if vals else None,
                avg_win=gains/sum(x>0 for x in vals) if gains else None,
                avg_loss=-loss/sum(x<0 for x in vals) if loss else None,
                profit_factor=gains/loss if loss else None,worst_net=min(vals) if vals else None,
                mean_per_candidate=sum(vals)/len(rows) if rows and not unresolved else None,
                open_at_asof=sum(r['trade'].get('cutoff_status')=='open_at_asof' for r in rows),
                unverified=sum(r['trade']['status']!='closed' and r['trade'].get('cutoff_status')!='open_at_asof' for r in rows),
                target_exits=sum(t['legs'][-1]['reason'] in ('gap_target','target_5pct') for t in trades),
                exit_reasons=dict(Counter(t['legs'][-1]['reason'] for t in trades)),
                entry_day_breaks=sum(t.get('entry_day_structure_break',False) for t in trades),
                observed_touch_5=sum(r['touch'].get('observed_touch',False) for r in rows),
                touch_unknown=sum(r['touch']['status'] in ('unknown','unverified') for r in rows),
                first_touch_on_entry_day=sum(r['touch'].get('entry_day_touch',False) for r in rows),
                first_touch_after_exit=sum(r['touch'].get('first_touch_after_exit',False) for r in rows))


def analyze():
    results=[]
    for e in recent.candidates():
        try:
            trade,issue=recent.execute_path(e)
            bars,touch_issue=base.check_minutes(e)
            touch=touch_diagnostic(e,trade,bars,touch_issue)
        except Exception as exc:
            trade=dict(status='unverified',reason=type(exc).__name__);issue=type(exc).__name__;touch=dict(status='unverified')
        results.append(dict(id=e['id'],code=e['code'],name=e['name'],date=e['date'],entry_date=e['entry_date'],exit_deadline=e['exit_deadline'],stop=e['stop'],zone=e['zone'],trade=trade,path_issue=issue,touch=touch))
    # Persist freshly calculated outcomes before reading any former outcome file.
    base.save(OUT/'results.json',results)
    sums={month:summary([r for r in results if month=='all' or r['date'][:6]==month]) for month in (*recent.MONTHS,'all')}
    coverage=base.load(OUT/'selection_coverage.json')
    for st in sums.values():
        if not coverage['complete']:st['mean_per_candidate']=None
    base.save(OUT/'summary.json',sums)
    # Post-result diagnostics, explicitly outside the primary decision path.
    old={r['id']:r for r in base.load(SOURCE/'results.json')}
    features={r['id']:r for r in base.load(SOURCE/'features.json')}
    comparison=dict(new_ids=sorted(r['id'] for r in results),prior_ids=sorted(old),trade_mismatches=[])
    tagged=[]
    for r in results:
        previous=old.get(r['id'])
        if previous is None or r['trade']!=previous['strategies']['A']:comparison['trade_mismatches'].append(r['id'])
        f=features.get(r['id'],{})
        tagged.append(dict(id=r['id'],name=r['name'],net_rr=recent.planned_rr(next(e['entry_open'] for e in recent.candidates() if e['id']==r['id']),r['stop']),
                           context_tags={k:f.get(k) for k in 'MESTC'},role='diagnostic_only'))
    base.save(OUT/'prior_comparison.json',comparison)
    base.save(OUT/'diagnostic_tags.json',tagged)
    for month,st in sums.items():print(month,st,flush=True)


def run():
    configure()
    recent.collect()
    recent.audit()
    analyze()
    paths=[Path(__file__),base.ROOT/'scripts/research_n_course_v2.py',base.ROOT/'scripts/research_n_r189_recent.py',base.ROOT/'docs/trading-models/2026-10-07-n-baseline-retest-protocol.md']
    base.save(OUT/'run_manifest.json',dict(rule='v2 A only; no context or R gate',asof=recent.ASOF,source_cache=str(SOURCE),old_results_read_only_after_new_results_saved=True,
        hashes={str(p.relative_to(base.ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))


if __name__=='__main__':run()
