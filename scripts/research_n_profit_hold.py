"""Frozen H2: after sellable +5%, hold to old deadline with next-bar break-even."""
import math
from pathlib import Path
import hashlib
import research_n_confirm_hold as h
base=h.base
SOURCE=base.ROOT/'data/research/n-h1-expanded-20261007'
OUT=base.ROOT/'data/research/n-profit-hold-20261007'

def simulate(e,rows,lm):
    entry=rows[0]['open']*1.0005
    stop=e['stop'];breakeven=math.ceil(entry*1.0003/(.9995*.9992)*100)/100
    activated=None;pending=False;entry_break=False
    def close(b,price,reason):
        px=price*.9995
        return dict(status='closed',entry=entry,net_return=px*.9992/(entry*1.0003)-1,
                    legs=[dict(time=b['trade_time'],weight=1,price=px,reason=reason)],
                    activated=activated,entry_day_structure_break=entry_break,breakeven=breakeven)
    for b in rows:
        day=b['trade_time'][:10].replace('-','')
        if day==e['entry_date']:
            pending=pending or b['low']<=stop;entry_break=pending;continue
        if day not in lm:return dict(status='unverified',reason='missing_limit')
        locked=b['high']==b['low'] and base.limits_equal(b['low'],lm[day]['down_limit'])
        if locked:
            pending=pending or b['low']<=stop;continue
        if pending or b['open']<=stop:return close(b,b['open'],'deferred_or_gap_stop')
        if b['low']<=stop:return close(b,stop,'breakeven_stop' if activated else 'structural_stop')
        if activated is None and b['high']>=entry*1.05:
            activated=b['trade_time'];stop=max(stop,breakeven)
        if day==e['exit_deadline'] and b['trade_time'][11:16]=='15:00':return close(b,b['close'],'time_exit')
    return dict(status='censored',entry=entry,activated=activated,entry_day_structure_break=entry_break,breakeven=breakeven,legs=[])

def run():
    es=base.load(SOURCE/'events.json');results=[]
    for e in es:
        base.OUT=Path(e['source']);h.SOURCE=base.OUT
        rows,issue=base.check_minutes(e)
        lm={r['trade_date']:r for r in base.load(base.OUT/'stk_limit'/f"{e['code']}.json")['rows']}
        i,signal=h.find_entry(e,rows,lm)
        h1=h.execute(e)
        if i is None:h2=dict(h1)
        else:
            h2=simulate(e,rows[i:],lm)
            if h2['status']=='censored':
                last=rows[-1]['trade_time'][:10].replace('-','')
                expected=issue is None or (issue.startswith('minute_grid_missing:') and issue.split(':',1)[1]>'20260930')
                if last=='20260930' and e['exit_deadline']>='20260930' and expected:
                    h2.update(cutoff_status='open_at_asof',mark_to_market_net=rows[-1]['close']*.9995*.9992/(h2['entry']*1.0003)-1)
                else:raise ValueError('extended_or_missing_path:'+e['id'])
            if h2['status']=='unverified':raise ValueError('unverified:'+e['id'])
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],cohort=e['cohort'],H1=h1,H2=h2))
    base.save(OUT/'results.json',results)
    prior={r['id']:r['H1'] for r in base.load(SOURCE/'results.json')}
    base.save(OUT/'comparison.json',dict(H1_mismatches=[r['id'] for r in results if r['H1']!=prior[r['id']]]))
    sums={}
    for g in (*[f'2026{m:02}' for m in range(1,10)],'expanded','development','all'):
        rr=[r for r in results if g=='all' or r['date'][:6]==g or r['cohort']==g]
        sums[g]={k:h.summarize(rr,k) for k in ('H1','H2')}
    base.save(OUT/'summary.json',sums)
    files=[Path(__file__),base.ROOT/'docs/trading-models/2026-10-07-n-profit-hold-protocol.md',base.ROOT/'scripts/research_n_confirm_hold.py']
    base.save(OUT/'manifest.json',dict(asof='20260930',hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}))
    print(sums['all'])
    for r in results:
        if r['H2'].get('activated'):print(r['name'],r['H1'].get('net_return'),r['H2'])
if __name__=='__main__':run()
