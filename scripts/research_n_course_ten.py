"""Ten frozen monthly replications of v2 A; historical research only."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import gzip
import json
from pathlib import Path
import threading
import time
from statistics import median

import research_n_course_v2 as base

OUT = base.ROOT / 'data/research/n-course-ten-20261007'
MONTHS = ['202510','202511','202512','202601','202602','202603','202604','202605','202606','202607']
LOCK = threading.Lock()
LAST = 0.0


def fetch(api, params, key):
    """Cache response rows without credentials; pace all worker requests."""
    global LAST
    p=OUT/'source'/api/(key+'.json.gz')
    if p.exists():
        try:
            with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)['rows']
        except (OSError,EOFError,ValueError,KeyError):
            p.rename(p.with_name(p.name+'.invalid.'+str(time.time_ns())))
    for attempt in range(3):
        try:
            with LOCK:
                time.sleep(max(0,1.2-(time.monotonic()-LAST)))
                LAST=time.monotonic()
            rows=base.rows_from_payload(base.query_via_curl(api,params))
            p.parent.mkdir(parents=True,exist_ok=True)
            temp=p.with_name(p.name+'.tmp.'+str(threading.get_ident()))
            with gzip.open(temp,'wt',encoding='utf-8') as f:
                json.dump(dict(api=api,params=params,rows=rows,fetched_at=datetime.now().astimezone().isoformat()),f,ensure_ascii=False)
            temp.replace(p)
            return rows
        except Exception:
            if attempt==2:raise
            time.sleep(5*(attempt+1))


def full_day(api, d):
    threshold=5800 if api=='stk_limit' else 6000
    rows=[];seen=set();offset=0
    for _ in range(10):
        page=fetch(api,dict(trade_date=d,limit=threshold,offset=offset),f'{d}_{offset}')
        if any(x['trade_date']!=d for x in page):raise ValueError('wrong_date')
        keys=[x['ts_code'] for x in page]
        if len(set(keys))!=len(keys) or seen.intersection(keys):raise ValueError('duplicate_or_ignored_offset')
        rows.extend(page);seen.update(keys);offset+=len(page)
        if len(page)<threshold:break
    else:raise ValueError('pagination_limit')
    if not rows:raise ValueError('empty_market_day')
    return rows


def collect():
    cal=fetch('trade_cal',dict(exchange='SSE',start_date='20250801',end_date='20260831',is_open=1),'calendar')
    if not cal or any(not '20250801'<=x['cal_date']<='20260831' or x['is_open']!=1 for x in cal):
        raise ValueError('calendar_invalid')
    base.save(OUT/'calendar.json',cal)
    dates=sorted(x['cal_date'] for x in cal)
    event_dates=[d for d in dates if d[:6] in MONTHS]
    errors=[];pools=[]
    def pool(d):
        r=fetch('limit_list_d',dict(trade_date=d,limit_type='U',limit=1000),d)
        if not r:
            r=fetch('limit_list_d',dict(trade_date=d,limit_type='U',limit=1000),d+'_empty_recheck')
        if not r or len(r)>=1000 or any(x['trade_date']!=d for x in r):raise ValueError('empty_or_invalid_pool')
        if len({x['ts_code'] for x in r})!=len(r):raise ValueError('duplicate_pool')
        return r
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs={ex.submit(pool,d):d for d in event_dates}
        for i,f in enumerate(as_completed(fs),1):
            try:pools.extend(f.result())
            except Exception as x:errors.append(dict(stage='pool',date=fs[f],error=type(x).__name__))
            if i%20==0 or i==len(fs):print('pools',i,len(fs),'errors',len(errors),flush=True)
    base.save(OUT/'pool_events.json',sorted(pools,key=lambda x:(x['trade_date'],x['ts_code'])))
    codes={x['ts_code'] for x in pools if base.pool_eligible(x)}
    # All days are fetched once for all historical eligible securities, rather
    # than asking for the same dates thousands of times per security.
    grouped={api:defaultdict(list) for api in ('daily','stk_limit')}
    coverage=[]
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs={ex.submit(full_day,api,d):(api,d) for d in dates for api in ('daily','stk_limit')}
        for i,f in enumerate(as_completed(fs),1):
            api,d=fs[f]
            try:
                rows=f.result();coverage.append(dict(api=api,date=d,total_rows=len(rows)))
                for r in rows:
                    if r['ts_code'] in codes:grouped[api][r['ts_code']].append(r)
            except Exception as x:errors.append(dict(stage=api,date=d,error=type(x).__name__))
            if i%40==0 or i==len(fs):print('market_days',i,len(fs),'errors',len(errors),flush=True)
    for api,groups in grouped.items():
        for code,rows in groups.items():base.save(OUT/api/(code+'.json'),dict(rows=rows,source='Tushare date batches'))
    base.save(OUT/'collection.json',dict(event_dates=event_dates,calendar_days=len(dates),pool_rows=len(pools),eligible_codes=len(codes),errors=errors,coverage=coverage))
    print('collection finished',len(errors),'errors',flush=True)


def select():
    base.OUT=OUT
    base.select()
    events=base.load(OUT/'events.json')
    for e in events:e['segment']=e['date'][:6]
    base.save(OUT/'events.json',events)


def minutes():
    events=[e for e in base.load(OUT/'events.json') if e['reason']=='candidate'];errors=[]
    def one(e):
        fmt=lambda d:d[:4]+'-'+d[4:6]+'-'+d[6:]
        r=fetch('stk_mins',dict(ts_code=e['code'],freq='5min',start_date=fmt(e['entry_date'])+' 09:00:00',end_date=fmt(e['exit_deadline'])+' 15:00:00'),e['id'])
        if not r:raise ValueError('empty_minutes')
        base.save(OUT/'stk_mins'/(e['id']+'.json'),dict(rows=r))
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs={ex.submit(one,e):e['id'] for e in events}
        for i,f in enumerate(as_completed(fs),1):
            try:f.result()
            except Exception as x:errors.append(dict(id=fs[f],error=type(x).__name__))
            if i%10==0 or i==len(fs):print('minutes',i,len(fs),'errors',len(errors),flush=True)
    base.save(OUT/'minute_collection.json',dict(candidates=len(events),errors=errors))


def stats(results, kd=False):
    completed=[r['trade'] for r in results if r.get('trade',{}).get('status')=='closed' and (not kd or r['trade']['kd2r'])]
    unresolved=sum(r.get('trade',{}).get('status')!='closed' and (not kd or r.get('trade',{}).get('kd2r',True)) for r in results)
    vals=[t['net_return'] for t in completed];gain=sum(max(0,v) for v in vals);loss=-sum(min(0,v) for v in vals)
    return dict(candidates=len(results),completed=len(vals),unresolved=unresolved,wins=sum(v>0 for v in vals),
                win_rate=sum(v>0 for v in vals)/len(vals) if vals else None,
                mean_net=sum(vals)/len(vals) if vals else None,
                median_net=median(vals) if vals else None,
                avg_win=gain/sum(v>0 for v in vals) if gain else None,
                avg_loss=-loss/sum(v<0 for v in vals) if loss else None,
                mean_per_candidate=sum(vals)/len(results) if results and not unresolved else None,
                worst_net=min(vals) if vals else None,profit_factor=gain/loss if loss else None,
                gross_gain=gain,gross_loss=loss,
                target_exits=sum(t['legs'][-1]['reason'] in ('target_5pct','gap_target') for t in completed),
                entry_day_breaks=sum(t.get('entry_day_structure_break',False) for t in completed))


def analyze():
    base.OUT=OUT;events=base.load(OUT/'events.json');results=[]
    collection=base.load(OUT/'collection.json')
    cal=base.calendar()
    pool_dates={x['trade_date'] for x in base.load(OUT/'pool_events.json')}
    covered={(x['api'],x['date']) for x in collection['coverage']}
    absence=base.load(OUT/'absence_audit.json') if (OUT/'absence_audit.json').exists() else {}
    explained={x['id'] for x in absence.get('events',[]) if x.get('all_explained') is True
               and x.get('reasons') and set(x['reasons'])<={'suspended','pre_listing'}}
    for e in events:
        if e['reason']!='candidate':continue
        r={k:e[k] for k in ('id','code','name','date','segment','entry_date','exit_deadline')}
        try:
            rows,issue=base.check_minutes(e)
            lm={x['trade_date']:x for x in base.load(OUT/'stk_limit'/(e['code']+'.json'))['rows']}
            if e['entry_date'] not in lm:raise ValueError('missing_entry_limit')
            r.update(path_issue=issue,trade=base.simulate(e,rows,lm,'A'))
        except (ValueError,KeyError,FileNotFoundError,ZeroDivisionError) as x:
            r.update(error=str(x) if isinstance(x,ValueError) else type(x).__name__,trade=dict(status='unverified'))
        results.append(r)
    base.save(OUT/'results.json',results)
    summary={}
    for month in MONTHS+['all']:
        ev=[e for e in events if month=='all' or e['segment']==month]
        rr=[r for r in results if month=='all' or r['segment']==month]
        expected=[d for d in collection['event_dates'] if month=='all' or d[:6]==month]
        required=cal[max(0,cal.index(expected[0])-30):cal.index(expected[-1])+13] if expected else []
        gaps=[dict(api=api,date=d) for d in required for api in ('daily','stk_limit') if (api,d) not in covered]
        uncertain=sum(e['reason'] in ('source_missing','history_missing','waiting_data_missing','calendar_tail') for e in ev)
        explained_n=sum(e['reason']=='history_missing' and e['id'] in explained for e in ev)
        complete=bool(expected) and not (set(expected)-pool_dates) and not gaps and uncertain==explained_n
        summary[month]=dict(firstboards=len(ev),rejections=dict(Counter(e['reason'] for e in ev)),all=stats(rr),kd2r=stats(rr,True),
            coverage=dict(expected_pool_days=len(expected),received_pool_days=len(set(expected)&pool_dates),missing_pool_days=sorted(set(expected)-pool_dates),
                          market_day_gaps=gaps,selection_data_exclusions=uncertain,explained_history_exclusions=explained_n,
                          unexplained_selection_gaps=uncertain-explained_n,complete=complete))
        for group in ('all','kd2r'):
            s=summary[month][group]
            s['known_candidate_contribution']=s['mean_per_candidate']
            if not complete:s['mean_per_candidate']=None
    base.save(OUT/'summary.json',summary)
    for k,v in summary.items():print(k,v['all'],flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['collect','select','minutes','analyze','all']);a=p.parse_args()
    if a.stage=='all':
        collect();select();minutes();analyze()
    else:globals()[a.stage]()
