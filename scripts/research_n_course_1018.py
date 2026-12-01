"""Isolated course corrections, original A execution; known Jul-Sep 2026 data."""
from __future__ import annotations
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import argparse
import research_n_baseline_retest as baseline

recent = baseline.recent
base = recent.base
ctx = recent.ctx
BRANCHES = ('F0', 'F1', 'F2', 'F12')
SOURCE = base.ROOT / 'data/research/n-baseline-retest-20261007'
COMMON = base.ROOT / 'data/research/n-course-1018-backtest-20261021'
OUT = COMMON
load, save = base.load, base.save
calendar, pool_eligible, limits_equal = base.calendar, base.pool_eligible, base.limits_equal
ORIGINAL_FETCH = recent.fetch


def activate(branch):
    global OUT
    OUT = COMMON / branch
    recent.OUT = OUT
    recent.configure()
    recent.ten.OUT = COMMON
    recent.fetch = fetch
    ctx.fetch = fetch


def fetch(api, params, key):
    # Mature old caches are read only; all cache misses write to this experiment.
    for directory in (COMMON, SOURCE, baseline.SOURCE):
        p = directory / 'source' / api / (key + '.json.gz')
        if p.exists():
            with gzip.open(p, 'rt', encoding='utf-8') as f:
                return json.load(f)['rows']
    return ORIGINAL_FETCH(api, params, key)


def prepare():
    COMMON.mkdir(parents=True, exist_ok=True)
    (COMMON / 'stk_mins').mkdir(exist_ok=True)
    hashes = {}
    for name in ('research_n_course_v2.py', 'research_n_r189_recent.py', 'research_n_baseline_retest.py'):
        p = base.ROOT / 'scripts' / name
        hashes[str(p.relative_to(base.ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    save(COMMON / 'pre_run_manifest.json', dict(asof=recent.ASOF, months=recent.MONTHS,
         source=str(SOURCE), frozen_code_hashes=hashes,
         protocol_hash=hashlib.sha256((base.ROOT/'docs/trading-models/2026-10-21-n-course-1018-backtest-protocol.md').read_bytes()).hexdigest()))
    for branch in BRANCHES:
        activate(branch)
        OUT.mkdir(exist_ok=True)
        for name in ('daily', 'stk_limit'):
            p=OUT/name
            if not p.exists(): p.symlink_to(SOURCE/name, target_is_directory=True)
        if not (OUT/'stk_mins').exists(): (OUT/'stk_mins').symlink_to(COMMON/'stk_mins', target_is_directory=True)
        for name in ('calendar.json', 'pool_events.json', 'unrestricted_days.json', 'selection_coverage.json'):
            shutil.copy2(SOURCE/name, OUT/name)
        select_branch(branch)
        recent.classify_pending()
    old=load(SOURCE/'events.json'); new=load(COMMON/'F0/events.json')
    if old != new: raise AssertionError('F0 selection differs from frozen baseline')
    diagnostic={r['id']:r for r in load(base.ROOT/'data/research/n-course-20261018/formation-decisions.json')}
    post={'candidate','no_open_in_zone','broken_before_entry','corporate_action_wait','entry_pending_at_asof'}
    for branch in BRANCHES:
        actual={e['id'] for e in load(COMMON/branch/'events.json') if e['reason'] in post}
        expected={k for k,r in diagnostic.items() if r[branch]}
        if actual != expected: raise AssertionError(f'{branch} differs from prior formation diagnostic')
    save(COMMON/'selection_checks.json', dict(F0_matches_original=True, all_branches_match_formation_diagnostic=True))


def select_branch(branch):
    if branch not in BRANCHES:
        raise ValueError("unknown branch")
    cal=calendar();events=[]
    for p in sorted(load(OUT/'pool_events.json'),key=lambda x:(x['trade_date'],x['ts_code'])):
        if p.get('limit_times')!=1:continue
        d,c=p['trade_date'],p['ts_code'];i=cal.index(d)
        e=dict(id=d+'_'+c,code=c,name=p['name'],date=d,segment='first' if d<='20260814' else 'second',reason=None)
        events.append(e)
        if not pool_eligible(p):e['reason']='universe_cap_open_times';continue
        try:
            raw=load(OUT/'daily'/f'{c}.json')['rows'];lim=load(OUT/'stk_limit'/f'{c}.json')['rows']
        except FileNotFoundError:e['reason']='source_missing';continue
        by={x['trade_date']:x for x in raw};lm={x['trade_date']:x for x in lim}
        dates=cal[i-30:i+3]
        if i<30 or len(dates)!=33 or any(x not in by or x not in lm for x in dates):
            e['reason']='history_missing';continue
        b=[by[x] for x in dates];b1,b2,b3=b[-3:]
        if any(abs(b[k]['pre_close']-b[k-1]['close'])>0.011 for k in range(1,len(b))):
            e['reason']='corporate_action_history';continue
        if not limits_equal(b1['close'],lm[d]['up_limit']) or not limits_equal(b1['close'],p['close']):
            e['reason']='pool_price_disagreement';continue
        up=[limits_equal(by[x]['close'],lm[x]['up_limit']) for x in cal[i-30:i]]
        down=[limits_equal(by[x]['close'],lm[x]['down_limit']) for x in cal[i-7:i]]
        if not any(up):e['reason']='no_prior30_limit_up';continue
        if up[-1] or any(down) or any(a and z for a,z in zip(up[-7:],up[-6:])):
            e['reason']='prior7_unclean';continue
        if b2['high' if branch in ('F1', 'F12') else 'close']<=b1['high']:e['reason']='d2_close';continue
        if b3['close']>b2['close']:e['reason']='d3_close';continue
        sh=lambda x:min(x['open'],x['close'])-x['low']
        if sh(b2)<=(0 if branch in ('F2', 'F12') else sh(b3))+1e-8:e['reason']='shadow';continue
        if b3['amount']>=2*b2['amount']:e['reason']='amount';continue
        h,s=b1['high'],b1['low'];lo,hi=h-.8*(h-s),h-.6*(h-s)
        e.update(stop=s,zone=[lo,hi],d1_d2_d3=[b1,b2,b3])
        if h<=s or b3['low']<=s:e['reason']='broken_by_d3';continue
        e['reason']='no_open_in_zone'
        for j in range(i+3,min(i+8,len(cal))):
            dd=cal[j];bar=by.get(dd);ll=lm.get(dd)
            if not bar or not ll:e['reason']='waiting_data_missing';break
            if j>0 and cal[j-1] in by and abs(bar['pre_close']-by[cal[j-1]]['close'])>.011:
                e['reason']='corporate_action_wait';break
            if bar['open']<=s:e['reason']='broken_before_entry';break
            entry=bar['open']*1.0005
            if lo<=entry<=hi and ll['down_limit']<bar['open']<ll['up_limit']:
                if j+5>=len(cal):e['reason']='calendar_tail';break
                e.update(reason='candidate',entry_date=dd,exit_deadline=cal[j+5],entry_open=bar['open'])
                break
            if bar['low']<=s:e['reason']='broken_before_entry';break
    save(OUT/'events.json',events)
    print('firstboards',len(events),'candidates',sum(e['reason']=='candidate' for e in events),flush=True)


def union_candidates():
    union = {}
    for branch in BRANCHES:
        for e in load(COMMON/branch/'events.json'):
            if e['reason'] != 'candidate': continue
            if e['id'] in union and union[e['id']] != e:
                raise AssertionError('shared event changed execution inputs')
            union[e['id']] = e
    return list(union.values())


def collect_minutes():
    es=union_candidates(); old={e['id']:e for e in load(SOURCE/'events.json') if e['reason']=='candidate'}
    activate('F0')
    def one(e):
        dest=COMMON/'stk_mins'/(e['id']+'.json')
        if dest.exists(): return 'new_cache'
        prior=SOURCE/'stk_mins'/(e['id']+'.json')
        if e['id'] in old and old[e['id']]==e and prior.exists():
            shutil.copy2(prior,dest); return 'baseline_cache'
        fmt=lambda d:d[:4]+'-'+d[4:6]+'-'+d[6:]
        end=min(e['exit_deadline'],recent.ASOF)
        params=dict(ts_code=e['code'],freq='5min',start_date=fmt(e['entry_date'])+' 09:00:00',end_date=fmt(end)+' 15:00:00')
        key=e['id']+'_'+e['entry_date']+'_'+end
        rows=fetch('stk_mins',params,key)
        if not rows or any(r.get('ts_code')!=e['code'] or not e['entry_date']<=r['trade_time'][:10].replace('-','')<=end for r in rows):
            raise ValueError('empty_or_invalid_minute_window')
        save(dest,dict(rows=rows)); return 'fetched'
    errors=[];counts=Counter()
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs={ex.submit(one,e):e['id'] for e in es}
        for i,f in enumerate(as_completed(fs),1):
            try:counts[f.result()]+=1
            except Exception as exc:errors.append(dict(id=fs[f],error=type(exc).__name__))
            if i%10==0 or i==len(fs): print('minutes',i,len(fs),dict(counts),'errors',len(errors),flush=True)
    save(COMMON/'minute_collection.json',dict(unique_candidates=len(es),counts=dict(counts),errors=errors))


def metrics(rows):
    st=baseline.summary(rows)
    vals=[r['trade']['net_return'] for r in rows if r['trade']['status']=='closed']
    n=len(vals); wins=st['wins']; z=1.959963984540054
    if n:
        ph=wins/n;den=1+z*z/n;center=(ph+z*z/(2*n))/den
        half=z*((ph*(1-ph)/n+z*z/(4*n*n))**.5)/den
        st['win_rate_wilson95']=[center-half,center+half]
    else:st['win_rate_wilson95']=None
    st['realized_payoff']=st['avg_win']/abs(st['avg_loss']) if st['avg_win'] is not None and st['avg_loss'] else None
    st['break_even_win_rate']=1/(1+st['realized_payoff']) if st['realized_payoff'] is not None else None
    st['mean_without_best']=(sum(vals)-max(vals))/(n-1) if n>1 else None
    stress=[x-.003 for x in vals]
    gain=sum(max(x,0) for x in stress);loss=-sum(min(x,0) for x in stress)
    st['extra_30bp_mean']=statistics.mean(stress) if stress else None
    st['extra_30bp_pf']=gain/loss if loss else None
    st['cluster']=recent.cluster_interval([dict(entry_date=r['entry_date'],strategies={'A':r['trade']}) for r in rows],'A')
    st['median_planned_rr']=statistics.median(r['net_rr_before_entry'] for r in rows) if rows else None
    st['entry_months']=sorted({r['entry_date'][:6] for r in rows if r['trade']['status']=='closed'})
    return st


def no_overlap(rows):
    kept=[]; rejected=[]; occupied={}
    for r in sorted(rows,key=lambda r:(r['entry_date'],r['date'],r['id'])):
        code=r['code']; entry=r['entry_date']
        if entry<=occupied.get(code,''):
            rejected.append(r['id']);continue
        kept.append(r)
        t=r['trade']
        # Unknown paths conservatively reserve that stock through cutoff.
        occupied[code]=t['legs'][-1]['time'][:10].replace('-','') if t['status']=='closed' else recent.ASOF
    return kept,rejected


def analyze():
    activate('F0');cal=base.calendar();unique={};features=[]
    for i,e in enumerate(union_candidates(),1):
        try:
            trade,issue=recent.execute_path(e)
            bars,touch_issue=base.check_minutes(e)
            touch=baseline.touch_diagnostic(e,trade,bars,touch_issue)
        except Exception as exc:
            trade=dict(status='unverified',reason=type(exc).__name__); issue=type(exc).__name__;touch=dict(status='unverified')
        unique[e['id']]=dict(id=e['id'],code=e['code'],name=e['name'],date=e['date'],entry_date=e['entry_date'],exit_deadline=e['exit_deadline'],stop=e['stop'],zone=e['zone'],trade=trade,path_issue=issue,touch=touch,net_rr_before_entry=recent.planned_rr(e['entry_open'],e['stop']))
        if i%20==0:print('simulated',i,flush=True)
    # Save raw freshly computed outcomes before accessing any previous outcomes.
    save(COMMON/'unique_results.json',list(unique.values()))
    old={r['id']:r for r in load(SOURCE/'results.json')}
    f0ids={e['id'] for e in load(COMMON/'F0/events.json') if e['reason']=='candidate'}
    mismatch=[k for k in f0ids if k not in old or unique[k]['trade']!=old[k]['trade']]
    save(COMMON/'baseline_comparison.json',dict(ids_equal=f0ids==set(old),trade_mismatches=mismatch))
    if mismatch or f0ids!=set(old):raise AssertionError('original execution regression')
    for i,e in enumerate(union_candidates(),1):
        features.append(ctx.features(e,cal))
        if i%20==0:print('context',i,flush=True)
    save(COMMON/'features.json',features);fs={r['id']:r for r in features}
    summary={};allcsv=[]
    for branch in BRANCHES:
        events=load(COMMON/branch/'events.json')
        rows=[dict(unique[e['id']],context_tags={k:fs[e['id']].get(k) for k in 'MESTC'},added_vs_F0=e['id'] not in f0ids) for e in events if e['reason']=='candidate']
        save(COMMON/branch/'results.json',rows)
        kept,rejected=no_overlap(rows)
        subsets={'all':rows,'added_vs_F0':[r for r in rows if r['added_vs_F0']]}
        subsets.update({m:[r for r in rows if r['date'][:6]==m] for m in recent.MONTHS})
        stats={k:metrics(v) for k,v in subsets.items()}
        stats['by_entry_month']={m:metrics([r for r in rows if r['entry_date'][:6]==m]) for m in recent.MONTHS}
        stats['no_same_stock_overlap']=dict(rejected_ids=rejected,metrics=metrics(kept))
        stats['selection_reasons']=dict(Counter(e['reason'] for e in events))
        for mode,threshold in [('C',0),('R189',1.89)]:
            accepted=[];unknown=[];excluded=[]
            for r in rows:
                flag=recent.gate(r['context_tags']['C'],r['net_rr_before_entry'],threshold)
                (accepted if flag is True else unknown if flag is None else excluded).append(r)
            stats[mode]=dict(metrics=metrics(accepted),unknown_ids=[r['id'] for r in unknown],excluded=len(excluded),accepted_ids=[r['id'] for r in accepted])
        summary[branch]=stats
        for r in rows:
            t=r['trade'];allcsv.append(dict(branch=branch,id=r['id'],code=r['code'],name=r['name'],first_board_date=r['date'],entry_date=r['entry_date'],status=t['status'],cutoff_status=t.get('cutoff_status'),net_return=t.get('net_return'),planned_rr=r['net_rr_before_entry'],exit_reason=(t.get('legs') or [{}])[-1].get('reason'),C=r['context_tags']['C'],added_vs_F0=r['added_vs_F0']))
    save(COMMON/'summary.json',summary)
    if allcsv:
        with (COMMON/'trades.csv').open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=list(allcsv[0]));w.writeheader();w.writerows(allcsv)
    for b,s in summary.items():print(b,s['all'],flush=True)
    manifest=load(COMMON/'pre_run_manifest.json')
    for name,digest in manifest['frozen_code_hashes'].items():
        if hashlib.sha256((base.ROOT/name).read_bytes()).hexdigest()!=digest:raise AssertionError('frozen code changed')
    save(COMMON/'completion.json',dict(frozen_code_unchanged=True,script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),unique_candidates=len(unique),context_unknown={k:sum(f[k] is None for f in features) for k in 'MESTC'}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=('prepare','minutes','analyze','all'));args=p.parse_args()
    if args.stage=='all':prepare();collect_minutes();analyze()
    else:globals()[{'prepare':'prepare','minutes':'collect_minutes','analyze':'analyze'}[args.stage]]()
