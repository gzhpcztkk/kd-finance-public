"""P1 close-confirmed profit floor vs P2 half realized + H2 remainder."""
import math
from pathlib import Path
import hashlib
import research_n_profit_hold as old
base=old.base
h=old.h
SOURCE=old.SOURCE
OUT=base.ROOT/'data/research/n-profit-protection-20261007'

def simulate(e,rows,lm,mode):
    if mode not in ('P1','P2'):raise ValueError('mode')
    entry=rows[0]['open']*1.0005;cost=entry*1.0003
    stop=e['stop'];target=entry*1.05;activated=None;pending=False;entry_break=False
    remaining=1.0;proceeds=0.0;legs=[];peak=0.0;high_close=None;floor=None;updates=[]
    def net_at(price):return (proceeds+remaining*price*.9995*.9992)/cost-1
    def sell(b,price,weight,reason):
        nonlocal remaining,proceeds
        w=min(remaining,weight);px=price*.9995
        proceeds+=w*px*.9992;remaining-=w
        legs.append(dict(time=b['trade_time'],weight=w,price=px,reason=reason))
    def result(status):
        out=dict(status=status,entry=entry,activated=activated,legs=legs,remaining=remaining,
                 proceeds=proceeds,entry_day_structure_break=entry_break,protection_updates=updates,
                 peak_completed_close_net=peak)
        if status=='closed':
            net=proceeds/cost-1;out.update(net_return=net,observed_giveback=max(0,peak-net))
        return out
    for b in rows:
        day=b['trade_time'][:10].replace('-','')
        if day==e['entry_date']:
            pending=pending or b['low']<=stop;entry_break=pending;peak=max(peak,net_at(b['close']));continue
        if day not in lm:return dict(status='unverified',reason='missing_limit')
        locked=b['high']==b['low'] and base.limits_equal(b['low'],lm[day]['down_limit'])
        if locked:
            pending=pending or b['low']<=stop;peak=max(peak,net_at(b['close']));continue
        if pending or b['open']<=stop:
            sell(b,b['open'],remaining,'deferred_or_gap_stop');return result('closed')
        # An executable open precedes all later unknown intrabar highs/lows.
        if mode=='P2' and activated is None and b['open']>=target:
            sell(b,b['open'],.5,'gap_half_target');activated=b['trade_time']
        if b['low']<=stop:
            sell(b,stop,remaining,'profit_stop' if updates else 'structural_stop');return result('closed')
        if activated is None and b['high']>=target:
            activated=b['trade_time']
            if mode=='P2':sell(b,target,.5,'half_target')
        peak=max(peak,net_at(b['close']))
        if activated is not None:
            if mode=='P1':
                close_net=b['close']*.9995*.9992/cost-1
                high_close=close_net if high_close is None else max(high_close,close_net)
                floor=max(floor or .02,.02,high_close*.5)
            else:floor=0.0
            next_stop=math.ceil(cost*(1+floor)/(.9995*.9992)*100)/100
            if next_stop>stop:
                stop=next_stop;updates.append(dict(known_at=b['trade_time'],effective='next_bar',stop=stop,net_floor=floor))
        if day==e['exit_deadline'] and b['trade_time'][11:16]=='15:00':
            sell(b,b['close'],remaining,'time_exit');return result('closed')
    return result('censored')

def giveback_observation(path,trade):
    """Portfolio P&L at completed closes before exit; never use later highs."""
    if trade['status']!='closed':return None
    end=trade['legs'][-1]['time'];cost=trade['entry']*1.0003;peak=0.0
    for b in path:
        if b['trade_time']>=end:break
        legs=[x for x in trade['legs'] if x['time']<=b['trade_time']]
        remaining=1-sum(x['weight'] for x in legs)
        proceeds=sum(x['weight']*x['price']*.9992 for x in legs)
        net=(proceeds+remaining*b['close']*.9995*.9992)/cost-1
        peak=max(peak,net)
    peak=max(peak,trade['net_return'])
    return dict(peak_completed_close_net=peak,giveback_net=max(0,peak-trade['net_return']))

def run():
    es=base.load(SOURCE/'events.json');results=[]
    for e in es:
        source=Path(e['source']);base.OUT=source;h.SOURCE=source
        rows,issue=base.check_minutes(e)
        lm={r['trade_date']:r for r in base.load(source/'stk_limit'/f"{e['code']}.json")['rows']}
        i,signal=h.find_entry(e,rows,lm)
        modes=dict(H1=h.execute(e))
        modes['H2']=dict(modes['H1']) if i is None else old.simulate(e,rows[i:],lm)
        for k in ('P1','P2'):
            t=dict(modes['H1']) if i is None else simulate(e,rows[i:],lm,k)
            if t['status']=='censored':
                expected=issue is None or (issue.startswith('minute_grid_missing:') and issue.split(':',1)[1]>'20260930')
                if rows[-1]['trade_time'][:10]=='2026-09-30' and expected and e['exit_deadline']>='20260930':
                    t.update(cutoff_status='open_at_asof',mark_to_market_net=(t['proceeds']+t['remaining']*rows[-1]['close']*.9995*.9992)/(t['entry']*1.0003)-1)
                else:raise ValueError('needs_extended_path:'+e['id'])
            if t['status']=='unverified':raise ValueError('unverified:'+e['id'])
            modes[k]=t
        if modes['H2']['status']=='censored':modes['H2']['cutoff_status']=modes['H1'].get('cutoff_status')
        for k,t in modes.items():
            if i is not None:t['giveback_observation']=giveback_observation(rows[i:],t)
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],cohort=e['cohort'],**modes))
    base.save(OUT/'results.json',results)
    sums={g:{k:h.summarize([r for r in results if g=='all' or r['cohort']==g],k) for k in ('H1','H2','P1','P2')} for g in ('expanded','development','all')}
    base.save(OUT/'summary.json',sums)
    prior={r['id']:r for r in base.load(old.OUT/'results.json')}
    mismatch=[(r['id'],k) for r in results for k in ('H1','H2') if r[k]['status']!=prior[r['id']][k]['status'] or r[k].get('net_return')!=prior[r['id']][k].get('net_return')]
    base.save(OUT/'comparison.json',dict(mismatches=mismatch))
    paths=[Path(__file__),base.ROOT/'docs/trading-models/2026-10-07-n-profit-protection-protocol.md']
    base.save(OUT/'manifest.json',dict(asof='20260930',hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}))
    print(sums,flush=True)
    for r in results:
        if r['P1'].get('activated') or r['P2'].get('activated'):print(r['name'],{k:r[k].get('net_return') for k in ('H1','H2','P1','P2')},flush=True)
if __name__=='__main__':run()
