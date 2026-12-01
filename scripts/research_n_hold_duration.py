"""Frozen duration grid after executable +5%; do not optimize per trade."""
from pathlib import Path
import hashlib
import research_n_profit_hold as prior
h=prior.h
base=h.base
ten=h.retest.recent.ten
SOURCE=base.ROOT/'data/research/n-h1-expanded-20261007'
OLD_H2=base.ROOT/'data/research/n-profit-hold-20261007'
OUT=base.ROOT/'data/research/n-hold-duration-20261007'
ASOF='20260930'
DURATIONS=(1,3,5,10)

def deadline_after(cal,day,n):
    return cal[cal.index(day)+n]

def simulate(e,rows,lm,cal,n):
    import math
    entry=rows[0]['open']*1.0005
    stop=e['stop'];breakeven=math.ceil(entry*1.0003/(.9995*.9992)*100)/100
    deadline=e['exit_deadline'];activated=None;pending=False;entry_break=False;overdue=False
    def finish(b,price,reason):
        px=price*.9995
        return dict(status='closed',entry=entry,net_return=px*.9992/(entry*1.0003)-1,activated=activated,
                    deadline=deadline,breakeven=breakeven,entry_day_structure_break=entry_break,
                    legs=[dict(time=b['trade_time'],weight=1,price=px,reason=reason)])
    for b in rows:
        d=b['trade_time'][:10].replace('-','')
        if d>ASOF:raise ValueError('future_price')
        if d==e['entry_date']:
            pending=pending or b['low']<=stop;entry_break=pending;continue
        if d not in lm:return dict(status='unverified',reason='missing_limit')
        locked=b['high']==b['low'] and base.limits_equal(b['low'],lm[d]['down_limit'])
        if locked:
            pending=pending or b['low']<=stop
            overdue=overdue or (d>=deadline and b['trade_time'][11:16]=='15:00')
            continue
        if overdue or d>deadline:return finish(b,b['open'],'overdue_first_sellable_open')
        if pending or b['open']<=stop:return finish(b,b['open'],'deferred_or_gap_stop')
        if b['low']<=stop:return finish(b,stop,'breakeven_stop' if activated else 'structural_stop')
        if activated is None and b['high']>=entry*1.05:
            activated=b['trade_time'];stop=max(stop,breakeven)
            deadline=deadline_after(cal,d,n)
        if d==deadline and b['trade_time'][11:16]=='15:00':return finish(b,b['close'],'duration_exit' if activated else 'time_exit')
    return dict(status='censored',entry=entry,activated=activated,deadline=deadline,breakeven=breakeven,entry_day_structure_break=entry_break,legs=[])

def ensure_extended(e,trigger,cal):
    """Fetch only necessary observed range; source daily files already cover it."""
    end=min(deadline_after(cal,trigger[:10].replace('-',''),max(DURATIONS)),ASOF)
    fmt=lambda x:x[:4]+'-'+x[4:6]+'-'+x[6:]
    params=dict(ts_code=e['code'],freq='5min',start_date=fmt(e['entry_date'])+' 09:00:00',end_date=fmt(end)+' 15:00:00')
    ten.OUT=OUT
    raw=ten.fetch('stk_mins',params,e['id']+'_through_'+end)
    if len(raw)>=8000:raise ValueError('possible_minute_truncation')
    base.save(OUT/'stk_mins'/f"{e['id']}.json",dict(rows=raw))
    for api in ('daily','stk_limit'):
        obj=base.load(Path(e['source'])/api/f"{e['code']}.json")
        base.save(OUT/api/f"{e['code']}.json",obj)
    base.OUT=OUT
    checked=dict(e,exit_deadline=end)
    rows,issue=base.check_minutes(checked)
    if issue:raise ValueError('extended_validation:'+issue)
    lm={r['trade_date']:r for r in base.load(OUT/'stk_limit'/f"{e['code']}.json")['rows']}
    return rows,lm,end

def run():
    es=base.load(SOURCE/'events.json')
    calrows={r['cal_date']:r for source in {e['source'] for e in es} for r in base.load(Path(source)/'calendar.json')}
    base.save(OUT/'calendar.json',list(calrows.values()));cal=sorted(d for d,r in calrows.items() if r['is_open']==1)
    results=[];coverage=[]
    for e in es:
        source=Path(e['source']);base.OUT=source;h.SOURCE=source
        rows,issue=base.check_minutes(e)
        lm={r['trade_date']:r for r in base.load(source/'stk_limit'/f"{e['code']}.json")['rows']}
        i,signal=h.find_entry(e,rows,lm);h1=h.execute(e)
        modes=dict(H1=h1)
        if i is None:
            modes.update(H2=dict(h1),**{f'D{n}':dict(h1) for n in DURATIONS})
        else:
            original=prior.simulate(e,rows[i:],lm)
            if original['status']=='censored':original.update(cutoff_status=h1.get('cutoff_status'))
            modes['H2']=original
            if original.get('activated'):
                rows,lm,end=ensure_extended(e,original['activated'],cal)
                i2,signal2=h.find_entry(e,rows,lm)
                if i2!=i or signal2!=signal:raise ValueError('entry_changed_after_extension')
                coverage.append(dict(id=e['id'],through=end,bars=len(rows)))
                print('extended',e['id'],end,len(rows),flush=True)
            for n in DURATIONS:
                t=simulate(e,rows[i:],lm,cal,n)
                if t['status']=='censored':
                    last=rows[-1]['trade_time'][:10].replace('-','')
                    if last==ASOF:
                        t.update(cutoff_status='open_at_asof',mark_to_market_net=rows[-1]['close']*.9995*.9992/(t['entry']*1.0003)-1)
                    else:raise ValueError('requires_overdue_or_missing_extension:'+e['id'])
                if t['status']=='unverified':raise ValueError('unverified:'+e['id'])
                modes[f'D{n}']=t
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],cohort=e['cohort'],**modes))
    base.save(OUT/'results.json',results);base.save(OUT/'extended_coverage.json',coverage)
    sums={}
    for g in ('expanded','development','all'):
        rr=[r for r in results if g=='all' or r['cohort']==g]
        sums[g]={k:h.summarize(rr,k) for k in ('H1','H2',*[f'D{n}' for n in DURATIONS])}
    base.save(OUT/'summary.json',sums)
    old={r['id']:r for r in base.load(OLD_H2/'results.json')}
    mismatch=[]
    for r in results:
        for k in ('H1','H2'):
            if r[k]['status']!=old[r['id']][k]['status'] or r[k].get('net_return')!=old[r['id']][k].get('net_return'):mismatch.append((r['id'],k))
    base.save(OUT/'comparison.json',dict(mismatches=mismatch))
    files=[Path(__file__),base.ROOT/'docs/trading-models/2026-10-07-n-hold-duration-protocol.md']
    base.save(OUT/'manifest.json',dict(asof=ASOF,hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}))
    print('SUMMARY',sums,flush=True)
if __name__=='__main__':run()
