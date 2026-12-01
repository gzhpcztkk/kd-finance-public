"""Frozen Tushare historical replication: entry confirmation / partial exit."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data_sources.tushare_client import query_via_curl, rows_from_payload

OUT = ROOT / 'data/research/n-course-v2-20261007'


def save(p, x):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2), encoding='utf-8')


def load(p):
    return json.loads(p.read_text(encoding='utf-8'))


def query(api, params, key):
    p = OUT / api / (key + '.json')
    if p.exists():
        return load(p)['rows']
    rows = rows_from_payload(query_via_curl(api, params))
    save(p, dict(api=api, params=params, rows=rows, fetched_at=datetime.now().astimezone().isoformat()))
    return rows


def calendar():
    return sorted(x['cal_date'] for x in load(OUT/'calendar.json') if x['is_open']==1)


def pool_eligible(p):
    return (p['ts_code'].endswith(('.SZ','.SH')) and not any(s in p['name'].upper() for s in ('ST','退'))
            and p.get('limit_times')==1 and p.get('total_mv') is not None
            and 3e9 <= p['total_mv'] <= 2e10 and p.get('open_times') is not None and p['open_times']<3)


def collect():
    dates=[d for d in calendar() if '20260803'<=d<='20260828']
    errors=[]
    def fp(d):
        r=query('limit_list_d',dict(trade_date=d,limit_type='U',limit=1000),d)
        if any(x['trade_date']!=d for x in r) or len(r)>=1000 or not r:
            raise ValueError('pool date/size/empty')
        return r
    pools=[]
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs={ex.submit(fp,d):d for d in dates}
        for f in as_completed(fs):
            try:
                r=f.result();pools.extend(r);print('pool',fs[f],len(r),flush=True)
            except Exception as e:
                errors.append(dict(stage='pool',key=fs[f],error=type(e).__name__))
    eligible=[p for p in pools if pool_eligible(p)]
    codes=sorted({p['ts_code'] for p in eligible}|{'002957.SZ','000020.SZ','002040.SZ','603105.SH','600744.SH'})
    save(OUT/'pool_events.json',pools)
    def fd(c):
        for api in ('daily','stk_limit'):
            r=query(api,dict(ts_code=c,start_date='20260601',end_date='20260918',limit=6000),c)
            if not r or any(x['ts_code']!=c or not '20260601'<=x['trade_date']<='20260918' for x in r):
                raise ValueError('daily date/code')
        return c
    with ThreadPoolExecutor(max_workers=3) as ex:
        fs={ex.submit(fd,c):c for c in codes}
        for i,f in enumerate(as_completed(fs),1):
            try:f.result()
            except Exception as e:errors.append(dict(stage='daily',key=fs[f],error=type(e).__name__))
            if i%25==0 or i==len(codes):print('daily',i,'/',len(codes),'errors',len(errors),flush=True)
    save(OUT/'collection.json',dict(dates=dates,pool_rows=len(pools),eligible_events=len(eligible),codes=len(codes),errors=errors))


def limits_equal(a,b):
    return a is not None and b is not None and abs(float(a)-float(b))<0.0051


def select():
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
        if b2['close']<=b1['high']:e['reason']='d2_close';continue
        if b3['close']>b2['close']:e['reason']='d3_close';continue
        sh=lambda x:min(x['open'],x['close'])-x['low']
        if sh(b2)<=sh(b3)+1e-8:e['reason']='shadow';continue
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


def collect_minutes():
    events=[e for e in load(OUT/'events.json') if e['reason']=='candidate']
    errors=[]
    def fm(e):
        fmt=lambda d:d[:4]+'-'+d[4:6]+'-'+d[6:]
        r=query('stk_mins',dict(ts_code=e['code'],freq='5min',start_date=fmt(e['entry_date'])+' 09:00:00',end_date=fmt(e['exit_deadline'])+' 15:00:00'),e['id'])
        if not r:raise ValueError('empty')
        return len(r)
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs={ex.submit(fm,e):e['id'] for e in events}
        for f in as_completed(fs):
            try:print('minutes',fs[f],f.result(),flush=True)
            except Exception as x:errors.append(dict(id=fs[f],error=type(x).__name__))
    save(OUT/'minute_collection.json',dict(candidates=len(events),errors=errors))


def check_minutes(e):
    r=load(OUT/'stk_mins'/f"{e['id']}.json")['rows']
    r=sorted(r,key=lambda b:b['trade_time'])
    expected=[]
    for hour,minutes in ((9,range(35,60,5)),(10,range(0,60,5)),(11,range(0,31,5)),(13,range(5,60,5)),(14,range(0,60,5)),(15,[0])):
        expected.extend(f'{hour:02}:{m:02}:00' for m in minutes)
    by={x['trade_date']:x for x in load(OUT/'daily'/f"{e['code']}.json")['rows']}
    cal=[d for d in calendar() if e['entry_date']<=d<=e['exit_deadline']]
    if any(x.get('ts_code',e['code'])!=e['code'] or not e['entry_date']<=x['trade_time'][:10].replace('-','')<=e['exit_deadline'] for x in r):
        raise ValueError('minute_wrong_code_or_date')
    verified=[];issue=None;previous_close=None
    for d in cal:
        day=[x for x in r if x['trade_time'][:10].replace('-','')==d]
        if [x['trade_time'][11:] for x in day]!=expected:
            issue='minute_grid_missing:'+d;break
        if d not in by:
            issue='daily_missing:'+d;break
        b=by[d]
        if previous_close is not None and abs(b['pre_close']-previous_close)>.011:
            issue='corporate_action:'+d;break
        if any(abs(x-y)>.011 for x,y in ((day[0]['open'],b['open']),(day[-1]['close'],b['close']),(max(x['high'] for x in day),b['high']),(min(x['low'] for x in day),b['low']))):
            issue='minute_daily_price_mismatch:'+d;break
        if any(not (0<x['low']<=min(x['open'],x['close'])<=max(x['open'],x['close'])<=x['high'] and x['vol']>=0 and x['amount']>=0) for x in day):
            issue='bad_minute_ohlcv:'+d;break
        # Daily volume is hands and amount is thousand yuan; minutes use shares/yuan.
        if b['vol']<=0 or b['amount']<=0:
            issue='nonpositive_daily_volume:'+d;break
        if abs(sum(x['vol'] for x in day)/(b['vol']*100)-1)>.02 or abs(sum(x['amount'] for x in day)/(b['amount']*1000)-1)>.02:
            issue='minute_daily_units_or_volume_mismatch:'+d;break
        verified.extend(day);previous_close=b['close']
    if not verified:raise ValueError(issue or 'no_verified_minutes')
    return verified,issue


def simulate(e, rows, lm, mode):
    s=e['stop'];lo,hi=e['zone'];entry_day=e['entry_date']
    day=lambda b:b['trade_time'][:10].replace('-','')
    eligible=[i for i,b in enumerate(rows) if day(b)==entry_day]
    fill_i=eligible[0];signal=None
    if mode=='B':
        fill_i=None;amount=volume=0;broken=False
        for i in eligible:
            b=rows[i];amount+=b['amount'];volume+=b['vol'];broken=broken or b['low']<=s
            if broken:break
            clock=b['trade_time'][11:16]
            if not ('10:00'<=clock<='10:30') or i==0 or volume<=0:continue
            if b['close']>rows[i-1]['high'] and b['close']>b['open'] and b['close']>amount/volume:
                if i+1>=len(rows) or day(rows[i+1])!=entry_day:break
                o=rows[i+1]['open'];entry=o*1.0005
                if lo<=entry<=hi and s<o and lm[entry_day]['down_limit']<o<lm[entry_day]['up_limit']:
                    fill_i=i+1;signal=b['trade_time'];break
        if fill_i is None:return dict(status='no_trade',reason='no_confirmed_entry')
    entry=rows[fill_i]['open']*1.0005
    full_net=1.05*.9995*.9992/1.0003-1
    reward=(.5*1.03+.5*1.05)*.9995*.9992/1.0003-1 if mode=='C' else full_net
    risk=1-s*.9995*.9992/(entry*1.0003)
    rr=reward/risk
    pending=False;entry_day_break=False;remaining=1.0;proceeds=0;legs=[];mae=0.0
    def sell(weight,price,b,reason):
        nonlocal remaining,proceeds
        w=min(weight,remaining);px=price*.9995;proceeds+=w*px*.9992;remaining-=w
        legs.append(dict(time=b['trade_time'],weight=w,price=px,reason=reason))
    for i in range(fill_i,len(rows)):
        b=rows[i];d=day(b)
        mae=min(mae,b['open']/entry-1)
        if d==entry_day:
            mae=min(mae,b['low']/entry-1)
            pending=pending or b['low']<=s
            entry_day_break=pending
            continue
        if d not in lm:return dict(status='unverified',reason='missing_limit_price')
        locked=b['high']==b['low'] and limits_equal(b['low'],lm[d]['down_limit'])
        if locked:
            mae=min(mae,b['low']/entry-1)
            pending=pending or b['low']<=s
            continue
        if pending or b['open']<=s:
            sell(remaining,b['open'],b,'deferred_or_gap_stop')
        elif b['open']>=entry*1.05:
            sell(remaining,b['open'],b,'gap_target')
        else:
            # Intrabar order is unknown; retain a conservative 5-minute
            # excursion proxy, but never include lows after an open full exit.
            mae=min(mae,b['low']/entry-1)
            # An opening fill precedes later intrabar lows; unknown high/low
            # order is conservative only for targets not already met at open.
            if mode=='C' and remaining>.5+1e-9 and b['open']>=entry*1.03:
                sell(.5,b['open'],b,'gap_partial_3pct')
            if b['low']<=s:
                sell(remaining,s,b,'structural_stop')
            elif mode=='C' and remaining>.5+1e-9 and b['high']>=entry*1.03:
                sell(.5,max(b['open'],entry*1.03),b,'partial_3pct')
            if remaining>0 and b['high']>=entry*1.05:
                sell(remaining,entry*1.05,b,'target_5pct')
            if remaining>0 and d==e['exit_deadline'] and b['trade_time'][11:16]=='15:00':
                sell(remaining,b['close'],b,'time_exit')
        if remaining<1e-9:break
    if remaining>1e-9:return dict(status='censored',entry=entry,remaining=remaining,legs=legs,kd2r=rr>=2)
    return dict(status='closed',entry=entry,entry_bar_end=rows[fill_i]['trade_time'],signal_time=signal,
                net_return=proceeds/(entry*1.0003)-1,net_rr=rr,kd2r=rr>=2,legs=legs,
                mae_5min_proxy=mae,entry_day_structure_break=entry_day_break)


def analyze():
    events=load(OUT/'events.json');results=[]
    for e in events:
        if e['reason']!='candidate':continue
        out=dict(id=e['id'],code=e['code'],name=e['name'],segment=e['segment'],date=e['date'])
        try:
            rows,issue=check_minutes(e)
            lm={x['trade_date']:x for x in load(OUT/'stk_limit'/f"{e['code']}.json")['rows']}
            if e['entry_date'] not in lm:raise ValueError('missing_entry_limit_price')
            out['quality']='passed'
            out['path_issue']=issue
            out['strategies']={m:simulate(e,rows,lm,m) for m in ('A','B','C')}
        except (ValueError,KeyError,FileNotFoundError,ZeroDivisionError) as x:
            out.update(quality='unverified',error=str(x) if isinstance(x,ValueError) else type(x).__name__)
        results.append(out)
    save(OUT/'results.json',results)
    summary={}
    for seg in ('all','first','second'):
        raw_subset=[r for r in results if seg=='all' or r['segment']==seg]
        subset=[r for r in raw_subset if r['quality']=='passed']
        missing=len(raw_subset)-len(subset)
        stats={'candidate_count':len(raw_subset),'verified_count':len(subset),'unverified_count':missing}
        for mode in ('A','B','C'):
            rr=[r['strategies'][mode] for r in subset]
            for kd in (False,True):
                trades=[r for r in rr if r['status']=='closed' and (not kd or r['kd2r'])]
                vals=[r['net_return'] for r in trades]
                unresolved=missing+sum(t['status'] in ('censored','unverified') and (not kd or t.get('kd2r',True)) for t in rr)
                stats[mode+('_kd2r' if kd else '')]=dict(n=len(vals),wins=sum(v>0 for v in vals),
                    mean_net=sum(vals)/len(vals) if vals else None,mean_per_candidate=sum(vals)/len(raw_subset) if raw_subset and not unresolved else None,
                    unresolved=unresolved,
                    worst_net=min(vals) if vals else None,mean_mae=sum(t['mae_5min_proxy'] for t in trades)/len(trades) if trades else None,
                    no_trade=sum(t['status']=='no_trade' for t in rr),censored=sum(t['status']=='censored' for t in rr),
                    target_final=sum(t['legs'][-1]['reason'] in ('target_5pct','gap_target') for t in trades))
        summary[seg]=stats
    save(OUT/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('collect','select','minutes','analyze'));args=p.parse_args()
    {'collect':collect,'select':select,'minutes':collect_minutes,'analyze':analyze}[args.mode]()
