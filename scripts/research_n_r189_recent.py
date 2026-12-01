"""Frozen N-C-R189 v1.0, July–September 2026 as-of replication."""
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
OUT = base.ROOT/'data/research/n-r189-recent-20261007'
MONTHS = ('202607','202608','202609')
ASOF = '20260930'
WARMUP = '20260501'
V2 = base.ROOT/'data/research/n-course-v2-20261007'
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
    plain = V2/api/(key+'.json')
    if api in ('limit_list_d','stk_mins') and plain.exists(): return base.load(plain)['rows']
    return ten.fetch(api, params, key)


def collect():
    cal=fetch('trade_cal',dict(exchange='SSE',start_date=WARMUP,end_date='20261030',is_open=1),'recent_calendar')
    if not cal or any(r['is_open']!=1 or not WARMUP<=r['cal_date']<='20261030' for r in cal): raise ValueError('calendar')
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
    jobs=[(api,d) for d in dates if d<=ASOF for api in ('daily','stk_limit')]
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
    classify_pending()
    minutes()


def candidates():
    return [e for e in base.load(OUT/'events.json') if e['reason']=='candidate']


def audit():
    events=base.load(OUT/'events.json');cal=base.calendar()
    stocks=fetch('stock_basic',dict(list_status='L',limit=6000),'absence_listed')+fetch('stock_basic',dict(list_status='D',limit=6000),'absence_delisted')
    listed={r['ts_code']:r['list_date'] for r in stocks}
    susp=fetch('suspend_d',dict(start_date=WARMUP,end_date=ASOF,suspend_type='S',limit=6000),'recent_suspensions')
    if len(susp)>=6000 or any(not WARMUP<=r['trade_date']<=ASOF for r in susp):raise ValueError('suspension_coverage')
    suspended={(r['ts_code'],r['trade_date']) for r in susp if r.get('suspend_type')=='S' and not r.get('suspend_timing')}
    details=[]
    for e in events:
        if e['reason'] not in ('history_missing','source_missing','waiting_data_missing','calendar_tail'):continue
        missing=[];c=e['code'];i=cal.index(e['date'])
        if e['reason']=='history_missing':
            for api in ('daily','stk_limit'):
                p=OUT/api/(c+'.json');have={r['trade_date'] for r in base.load(p)['rows']} if p.exists() else set()
                for d in cal[i-30:i+3]:
                    if d>ASOF: continue
                    if d not in have:
                        reason='pre_listing' if listed.get(c) and d<listed[c] else 'suspended' if api=='daily' and (c,d) in suspended else 'unexplained'
                        missing.append(dict(api=api,date=d,reason=reason))
        details.append(dict(id=e['id'],missing=missing,explained=bool(missing) and all(r['reason']!='unexplained' for r in missing)))
    coll=base.load(OUT/'collection.json');got={r['trade_date'] for r in base.load(OUT/'pool_events.json')}
    uncovered=[d for d in coll['event_dates'] if d not in got]
    covered={(r['api'],r['date']) for r in coll['coverage']}
    gaps=[(api,d) for api in ('daily','stk_limit') for d in cal if d<=ASOF and (api,d) not in covered]
    unresolved=[r['id'] for r in details if not r['explained']]
    base.save(OUT/'selection_coverage.json',dict(complete=not(unresolved or uncovered or gaps or coll['errors']),firstboards=len(events),rejections=dict(Counter(e['reason'] for e in events)),history_exclusions=len(details),unresolved=unresolved,pool_gaps=uncovered,market_gaps=gaps,details=details))
    free=[r for r in base.load(PREVIOUS/'unrestricted_days.json')['entries'] if r.get('reason')=='delisting_first_session' and WARMUP<=r['date']<=ASOF]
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
    known=prior_evidence();events=base.load(OUT/'events.json')
    for e in events:e.update(known.get(e['id'],dict(prior_screened_runs=[],prior_return_runs=[])))
    base.save(OUT/'events.json',events)
    for e in candidates():
        f=fs[e['id']];rr=planned_rr(e['entry_open'],e['stop']);issue=None
        try:
            trade,issue=execute_path(e)
            if trade.get('status')=='closed' and abs(trade['net_rr']-rr)>1e-9:raise ValueError('planned_vs_fill_rr_mismatch')
        except Exception as exc:trade=dict(status='unverified',reason=type(exc).__name__)
        strategies={'A':trade}
        for mode,threshold in (('C',0),('R189',MIN_R),('R200',2.0)):
            flag=gate(f['C'],rr,threshold)
            strategies[mode]=dict(status='no_trade',reason='context_or_R_rejected') if flag is False else dict(status='unverified',reason='context_unknown') if flag is None else trade
        band=tri_band(f['C'],rr)
        strategies['R189_200']=trade if band is True else dict(status='no_trade' if band is False else 'unverified',reason='band_filter')
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],entry_date=e['entry_date'],net_rr_before_entry=rr,path_issue=issue,strategies=strategies))
    known=prior_evidence()
    for r in results:r.update(known.get(r['id'],dict(prior_screened_runs=[],prior_return_runs=[])))
    base.save(OUT/'results.json',results)
    coverage=base.load(OUT/'selection_coverage.json');summary={}
    for group in (*MONTHS,'all'):
        subset=[r for r in results if group=='all' or r['date'][:6]==group]
        summary[group]={mode:metrics(subset,mode) for mode in ('A','C','R189','R200','R189_200')}
        for st in summary[group].values():
            st['known_candidate_contribution']=st['mean_per_candidate']
            if not coverage['complete']:st['mean_per_candidate']=None
    for group in (*MONTHS,'all'):
        subset=[r for r in results if group=='all' or r['date'][:6]==group]
        for mode,st in summary[group].items():
            st['open_at_asof']=sum(r['strategies'][mode].get('cutoff_status')=='open_at_asof' for r in subset)
            st['data_unverified']=sum(r['strategies'][mode]['status'] not in ('closed','no_trade') and r['strategies'][mode].get('cutoff_status')!='open_at_asof' for r in subset)
    z=summary['all']['R189'];ci=z['cluster']['interval95']
    checks=dict(coverage_complete=coverage['complete'] and z['data_unverified']==0,outcomes_finalized=z['unresolved']==0,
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


def pending_reason(e,cal,by,lm):
    i=cal.index(e['date'])
    if e['reason']=='history_missing':
        missing=[d for d in cal[i-30:i+3] if d not in by or d not in lm]
        if missing and all(d>ASOF for d in missing): return 'formation_pending_at_asof'
    if e['reason']=='waiting_data_missing':
        missing=[d for d in cal[i+3:i+8] if d not in by or d not in lm]
        if missing and min(missing)>ASOF:return 'entry_pending_at_asof'
    return e['reason']


def classify_pending():
    events=base.load(OUT/'events.json');cal=base.calendar()
    for e in events:
        if e['reason'] not in ('history_missing','waiting_data_missing'):continue
        try:
            by={r['trade_date']:r for r in base.load(OUT/'daily'/(e['code']+'.json'))['rows']}
            lm={r['trade_date']:r for r in base.load(OUT/'stk_limit'/(e['code']+'.json'))['rows']}
            e['reason']=pending_reason(e,cal,by,lm)
        except FileNotFoundError:pass
    base.save(OUT/'events.json',events)
    print('pending',dict(Counter(e['reason'] for e in events if 'pending' in e['reason'])),flush=True)


def minutes():
    es=candidates()
    def one(e):
        fmt=lambda d:d[:4]+'-'+d[4:6]+'-'+d[6:]
        end=min(e['exit_deadline'],ASOF)
        params=dict(ts_code=e['code'],freq='5min',start_date=fmt(e['entry_date'])+' 09:00:00',end_date=fmt(end)+' 15:00:00')
        # Reuse mature windows only; cutoff windows have distinct cache keys.
        key=e['id'] if end==e['exit_deadline'] else e['id']+'_cutoff_'+ASOF
        rows=fetch('stk_mins',params,key)
        if not rows:raise ValueError('empty_minutes')
        if any(r['trade_time'][:10].replace('-','')>ASOF for r in rows):raise ValueError('future_minute')
        base.save(OUT/'stk_mins'/(e['id']+'.json'),dict(rows=rows))
    errors=ctx.batch(es,one,'minutes')
    base.save(OUT/'minute_collection.json',dict(candidates=len(es),errors=errors))


def finish_overdue(e,rows,lm,trade):
    """An already-due exit is pending until the first sellable bar."""
    if trade['status']!='censored':return trade
    seen=[]
    for b in rows:
        d=b['trade_time'][:10].replace('-','')
        if d<=e['exit_deadline']:
            seen.append(b);continue
        if d not in lm:return dict(status='unverified',reason='missing_overdue_limit')
        if b['high']==b['low'] and base.limits_equal(b['low'],lm[d]['down_limit']):
            seen.append(b);continue
        entry=trade['entry'];weight=trade['remaining'];price=b['open']*.9995
        legs=trade['legs']+[dict(time=b['trade_time'],weight=weight,price=price,reason='overdue_first_sellable_open')]
        proceeds=sum(x['weight']*x['price']*.9992 for x in legs)
        return dict(status='closed',entry=entry,entry_bar_end=rows[0]['trade_time'],signal_time=None,
                    net_return=proceeds/(entry*1.0003)-1,net_rr=planned_rr(e['entry_open'],e['stop']),
                    kd2r=planned_rr(e['entry_open'],e['stop'])>=2,legs=legs,
                    entry_day_structure_break=any(x['low']<=e['stop'] for x in seen if x['trade_time'][:10].replace('-','')==e['entry_date']),
                    mae_5min_proxy=min([0,b['open']/entry-1]+[x['low']/entry-1 for x in seen]),overdue_extension=True)
    return trade


def execute_path(e):
    rows,issue=base.check_minutes(e)
    lm={r['trade_date']:r for r in base.load(OUT/'stk_limit'/(e['code']+'.json'))['rows']}
    trade=base.simulate(e,rows,lm,'A')
    last=rows[-1]['trade_time'][:10].replace('-','')
    if trade['status']=='censored' and e['exit_deadline']<ASOF and last>=e['exit_deadline']:
        fmt=lambda d:d[:4]+'-'+d[4:6]+'-'+d[6:]
        params=dict(ts_code=e['code'],freq='5min',start_date=fmt(e['entry_date'])+' 09:00:00',end_date=fmt(ASOF)+' 15:00:00')
        raw=fetch('stk_mins',params,e['id']+'_overdue_'+ASOF)
        check_e=dict(e,id=e['id']+'_overdue',exit_deadline=ASOF)
        base.save(OUT/'stk_mins'/(check_e['id']+'.json'),dict(rows=raw))
        rows,issue=base.check_minutes(check_e)
        trade=finish_overdue(e,rows,lm,trade)
        last=rows[-1]['trade_time'][:10].replace('-','')
    if issue and issue.startswith('minute_grid_missing:') and issue.split(':',1)[1]>ASOF:issue='data_cutoff:'+ASOF
    if trade['status']=='censored' and last==ASOF and (issue is None or issue=='data_cutoff:'+ASOF):
        trade.update(cutoff_status='open_at_asof',asof=ASOF,
                     mark_to_market_net=(sum(x['weight']*x['price']*.9992 for x in trade['legs'])+trade['remaining']*rows[-1]['close']*.9995*.9992)/(trade['entry']*1.0003)-1)
    return trade,issue


def normalize_identity(identity):
    if not identity:return None
    date,code=identity.split('_',1)
    if '.' not in code:code+=('.SH' if code.startswith('6') else '.SZ')
    return date+'_'+code


def prior_evidence():
    result=defaultdict(lambda:dict(prior_screened_runs=[],prior_return_runs=[]))
    runs=[TEN,V2,PREVIOUS,base.ROOT/'data/research/n-r189-20261007',base.ROOT/'data/research/n-course-validation-20261007']
    for run in runs:
        p=run/'events.json'
        if not p.exists():continue
        es=base.load(p)
        if not isinstance(es,list):continue
        for e in es:
            identity=normalize_identity(e.get('id'))
            if identity:
                result[identity]['prior_screened_runs'].append(run.name)
        p=run/'results.json'
        if p.exists():
            for r in base.load(p):
                if r.get('id'):result[normalize_identity(r['id'])]['prior_return_runs'].append(run.name)
        else:
            # Initial daily proxy stores simulations inside each event.
            for e in es:
                if e.get('id') and any(k in e for k in ('trade','simulation','simulations','shape_control')):
                    result[normalize_identity(e['id'])]['prior_return_runs'].append(run.name)
    return dict(result)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=('collect','audit','context','analyze','all'));a=p.parse_args();configure()
    if a.stage=='all':collect();audit();context();analyze()
    else:globals()[a.stage]()
