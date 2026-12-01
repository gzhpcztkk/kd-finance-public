"""Frozen N-C-R189 v1.0, three new historical event months."""
from __future__ import annotations
import argparse
from collections import defaultdict, Counter
from functools import lru_cache
import gzip
import hashlib
import json
import random
import research_n_course_context as ctx

base = ctx.base
ten = ctx.ten
PREVIOUS = ctx.OUT
TEN = ctx.TEN
OUT = base.ROOT/'data/research/n-r189-20261007'
MONTHS = ('202506','202507','202508')
MIN_R = 1.89


def configure():
    ctx.OUT = OUT; ten.OUT = OUT; base.OUT = OUT
    ctx.fetch = fetch
    for fn in (ctx.market, ctx.pool, ctx.market_features, ctx.unrestricted): fn.cache_clear()


def fetch(api, params, key):
    for directory in (PREVIOUS, TEN):
        path = directory/'source'/api/(key+'.json.gz')
        if path.exists() and api != 'trade_cal':
            with gzip.open(path,'rt',encoding='utf-8') as f: return json.load(f)['rows']
    return ten.fetch(api, params, key)


def collect():
    cal=fetch('trade_cal',dict(exchange='SSE',start_date='20250401',end_date='20250930',is_open=1),'r189_calendar')
    if not cal or any(r['is_open']!=1 or not '20250401'<=r['cal_date']<='20250930' for r in cal): raise ValueError('calendar')
    base.save(OUT/'calendar.json',cal)
    dates=sorted(r['cal_date'] for r in cal)
    event_dates=[d for d in dates if d[:6] in MONTHS]
    errors=ctx.batch(event_dates,lambda d:ctx.pool('limit_list_d',d),'event pools')
    base.save(OUT/'collection_progress.json',dict(stage='pools',initial_errors=errors))
    pools=[];remaining=[]
    for d in event_dates:
        try: pools.extend(ctx.pool('limit_list_d',d))
        except Exception as x:remaining.append(dict(api='limit_list_d',date=d,error=type(x).__name__))
    if remaining:
        base.save(OUT/'collection_progress.json',dict(stage='pools',initial_errors=errors,unresolved=remaining));raise ValueError('pool_gap')
    base.save(OUT/'pool_events.json',pools)
    codes={p['ts_code'] for p in pools if base.pool_eligible(p)}
    jobs=[(api,d) for d in dates for api in ('daily','stk_limit')]
    errors+=ctx.batch(jobs,lambda x:ctx.market(*x),'market batches')
    base.save(OUT/'collection_progress.json',dict(stage='market',initial_errors=errors))
    groups={api:defaultdict(list) for api in ('daily','stk_limit')};coverage=[]
    for api,d in jobs:
        try:
            rows=ctx.market(api,d);coverage.append(dict(api=api,date=d,rows=len(rows)))
            for r in rows:
                if r['ts_code'] in codes:groups[api][r['ts_code']].append(r)
        except Exception as x:remaining.append(dict(api=api,date=d,error=type(x).__name__))
    base.save(OUT/'collection.json',dict(event_dates=event_dates,codes=len(codes),pool_rows=len(pools),initial_errors=errors,errors=remaining,coverage=coverage))
    if remaining:raise ValueError('market_gap')
    for api,bycode in groups.items():
        for c,rows in bycode.items():base.save(OUT/api/(c+'.json'),dict(rows=rows))
    base.select()
    ten.minutes()


def candidates():
    return [e for e in base.load(OUT/'events.json') if e['reason']=='candidate']


def audit():
    events=base.load(OUT/'events.json');cal=base.calendar()
    stocks=fetch('stock_basic',dict(list_status='L',limit=6000),'absence_listed')+fetch('stock_basic',dict(list_status='D',limit=6000),'absence_delisted')
    listed={r['ts_code']:r['list_date'] for r in stocks}
    susp=fetch('suspend_d',dict(start_date='20250401',end_date='20250930',suspend_type='S',limit=6000),'r189_suspensions')
    if len(susp)>=6000 or any(not '20250401'<=r['trade_date']<='20250930' for r in susp):raise ValueError('suspension_coverage')
    suspended={(r['ts_code'],r['trade_date']) for r in susp if r.get('suspend_type')=='S' and not r.get('suspend_timing')}
    details=[]
    for e in events:
        if e['reason'] not in ('history_missing','source_missing','waiting_data_missing','calendar_tail'):continue
        missing=[];c=e['code'];i=cal.index(e['date'])
        if e['reason']=='history_missing':
            for api in ('daily','stk_limit'):
                p=OUT/api/(c+'.json');have={r['trade_date'] for r in base.load(p)['rows']} if p.exists() else set()
                for d in cal[i-30:i+3]:
                    if d not in have:
                        reason='pre_listing' if listed.get(c) and d<listed[c] else 'suspended' if api=='daily' and (c,d) in suspended else 'unexplained'
                        missing.append(dict(api=api,date=d,reason=reason))
        details.append(dict(id=e['id'],missing=missing,explained=bool(missing) and all(r['reason']!='unexplained' for r in missing)))
    coll=base.load(OUT/'collection.json');got={r['trade_date'] for r in base.load(OUT/'pool_events.json')}
    uncovered=[d for d in coll['event_dates'] if d not in got]
    covered={(r['api'],r['date']) for r in coll['coverage']}
    gaps=[(api,d) for api in ('daily','stk_limit') for d in cal if (api,d) not in covered]
    unresolved=[r['id'] for r in details if not r['explained']]
    base.save(OUT/'selection_coverage.json',dict(complete=not(unresolved or uncovered or gaps or coll['errors']),firstboards=len(events),rejections=dict(Counter(e['reason'] for e in events)),history_exclusions=len(details),unresolved=unresolved,pool_gaps=uncovered,market_gaps=gaps,details=details))
    free=[]
    for c,d in listed.items():
        if d in cal:
            for dd in cal[cal.index(d):cal.index(d)+5]:free.append(dict(code=c,date=dd,reason='IPO_first_five_sessions',list_date=d))
    # Verified delisting exceptions, if needed, are separately sourced inputs.
    extra=OUT/'unrestricted_exceptions.json'
    if extra.exists():free.extend(base.load(extra)['entries'])
    base.save(OUT/'unrestricted_days.json',dict(entries=free,rule_sources=base.load(PREVIOUS/'unrestricted_days.json')['rule_sources']))
    print('selection coverage',not(unresolved or uncovered or gaps or coll['errors']),'exclusions',len(details),'unknown',len(unresolved),flush=True)


def context():
    es=candidates();cal=base.calendar();dates=set()
    for e in es:
        i=cal.index(e['entry_date']);dates.update(cal[i-3:i]);dates.add(e['date'])
    errors=ctx.batch([(api,d) for d in sorted(dates) for api in ('limit_list_d','limit_list_ths')],lambda x:ctx.pool(*x),'context pools')
    fs=[ctx.features(e,cal) for e in es]
    base.save(OUT/'features.json',fs)
    base.save(OUT/'context_collection.json',dict(required_dates=sorted(dates),initial_errors=errors,unknown={m:sum(r[m] is None for r in fs) for m in 'MESTC'}))
    print('features',len(fs),'unknown',{m:sum(r[m] is None for r in fs) for m in 'MESTC'},flush=True)


def planned_rr(open_price, stop):
    entry=open_price*1.0005
    reward=1.05*.9995*.9992/1.0003-1
    risk=1-stop*.9995*.9992/(entry*1.0003)
    if risk<=0:raise ValueError('nonpositive_risk')
    return reward/risk


def gate(flag, rr, threshold):
    if flag is False or rr < threshold:return False
    return None if flag is None else True


def cluster_interval(rows, mode):
    groups=defaultdict(list)
    for r in rows:
        t=r['strategies'][mode]
        if t['status']=='closed':groups[r['entry_date']].append(t['net_return'])
    if len(groups)<10:return dict(independent_dates=len(groups),interval95=None,reason='fewer_than_10_entry_dates')
    values=list(groups.values());rng=random.Random(189);means=[]
    for _ in range(5000):
        draw=[v for _ in values for v in rng.choice(values)];means.append(sum(draw)/len(draw))
    means.sort()
    return dict(independent_dates=len(groups),interval95=[means[124],means[4874]],iterations=5000,seed=189)


def metrics(rows, mode):
    z=ctx.stats(rows,mode)
    vals=[r['strategies'][mode]['net_return'] for r in rows if r['strategies'][mode]['status']=='closed']
    stress=[v-.003 for v in vals];gain=sum(max(0,v) for v in stress);loss=-sum(min(0,v) for v in stress)
    wins=[v for v in vals if v>0]
    z.update(largest_profit_share=max(wins)/sum(wins) if wins else None,
             mean_without_best=(sum(vals)-max(vals))/(len(vals)-1) if len(vals)>1 else None,
             total_without_best=sum(vals)-max(vals) if vals else None,stress_mean=sum(stress)/len(stress) if stress else None,stress_pf=gain/loss if loss else None,
             cluster=cluster_interval(rows,mode),entry_months=sorted({r['entry_date'][:6] for r in rows if r['strategies'][mode]['status']=='closed'}))
    return z


def analyze():
    fs={r['id']:r for r in base.load(OUT/'features.json')};results=[]
    for e in candidates():
        f=fs[e['id']];rr=planned_rr(e['entry_open'],e['stop']);issue=None
        try:
            rows,issue=base.check_minutes(e)
            lm={r['trade_date']:r for r in base.load(OUT/'stk_limit'/(e['code']+'.json'))['rows']}
            trade=base.simulate(e,rows,lm,'A')
            if trade.get('status')=='closed' and abs(trade['net_rr']-rr)>1e-9:raise ValueError('planned_vs_fill_rr_mismatch')
        except Exception as exc:trade=dict(status='unverified',reason=type(exc).__name__)
        strategies={'A':trade}
        for mode,threshold in (('C',0),('R189',MIN_R),('R200',2.0)):
            flag=gate(f['C'],rr,threshold)
            strategies[mode]=dict(status='no_trade',reason='context_or_R_rejected') if flag is False else dict(status='unverified',reason='context_unknown') if flag is None else trade
        band=tri_band(f['C'],rr)
        strategies['R189_200']=trade if band is True else dict(status='no_trade' if band is False else 'unverified',reason='band_filter')
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],entry_date=e['entry_date'],net_rr_before_entry=rr,path_issue=issue,strategies=strategies))
    base.save(OUT/'results.json',results)
    coverage=base.load(OUT/'selection_coverage.json');summary={}
    for group in (*MONTHS,'all'):
        subset=[r for r in results if group=='all' or r['date'][:6]==group]
        summary[group]={mode:metrics(subset,mode) for mode in ('A','C','R189','R200','R189_200')}
        for st in summary[group].values():
            st['known_candidate_contribution']=st['mean_per_candidate']
            if not coverage['complete']:st['mean_per_candidate']=None
    z=summary['all']['R189'];ci=z['cluster']['interval95']
    checks=dict(coverage_complete=coverage['complete'] and z['unresolved']==0,
                at_least_30_closed=z['n']>=30,at_least_three_entry_months=len(z['entry_months'])>=3,
                positive_mean=z['mean_net'] is not None and z['mean_net']>0,
                base_pf_ge_1_2=z['profit_factor'] is not None and z['profit_factor']>=1.2,
                bootstrap_lower_positive=ci is not None and ci[0]>0,
                stress_positive=z['stress_mean'] is not None and z['stress_mean']>0 and z['stress_pf'] is not None and z['stress_pf']>=1,
                concentration_review_completed=False,auction_orderflow_capacity_verified=False,portfolio_constraints_verified=False,forward_paper_20days_completed=False)
    summary['readiness']=dict(checks=checks,live_ready=False,reason='live decision requires all evidence; no real trades authorized')
    base.save(OUT/'summary.json',summary)
    for group in (*MONTHS,'all'):print(group,{m:(z['n'],z['wins'],z['mean_net'],z['mean_per_candidate']) for m,z in summary[group].items()},flush=True)
    print('readiness',checks,flush=True)


def tri_band(flag,rr):
    if flag is False or not 1.89<=rr<2:return False
    return None if flag is None else True


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=('collect','audit','context','analyze','all'));a=p.parse_args();configure()
    if a.stage=='all':collect();audit();context();analyze()
    else:globals()[a.stage]()
