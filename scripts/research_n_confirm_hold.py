"""Frozen H1 next-bar confirmation study, paired with original A."""
from datetime import datetime, timedelta
from pathlib import Path
import hashlib
import research_n_baseline_retest as retest
base=retest.base
SOURCE=base.ROOT/'data/research/n-baseline-retest-20261007'
OUT=base.ROOT/'data/research/n-confirm-hold-20261007'

def adjacent(a,b):
    return datetime.fromisoformat(b['trade_time'])-datetime.fromisoformat(a['trade_time'])==timedelta(minutes=5)

def find_entry(e,rows,lm):
    day=e['entry_date'];stop=e['stop'];lo,hi=e['zone']
    indices=[i for i,b in enumerate(rows) if b['trade_time'][:10].replace('-','')==day]
    for j in indices:
        hold=rows[j]
        if hold['low']<=stop:return None,'structure_broken_before_confirmation'
        if j<2:continue
        prev,b=rows[j-2],rows[j-1]
        if not ('09:45'<=b['trade_time'][11:16]<='14:30'):continue
        if not adjacent(prev,b) or not adjacent(b,hold):continue
        if not(b['close']>prev['high'] and b['close']>b['open'] and b['low']>=prev['low']):continue
        if not(hold['low']>=b['low'] and hold['close']>=b['close']):continue
        if j+1>=len(rows) or not adjacent(hold,rows[j+1]):continue
        o=rows[j+1]['open']
        if lo<=o*1.0005<=hi and stop<o and lm[day]['down_limit']<o<lm[day]['up_limit']:
            return j+1,hold['trade_time']
    return None,'no_confirmed_fill'

def execute(e):
    rows,issue=base.check_minutes(e)
    lm={x['trade_date']:x for x in base.load(SOURCE/'stk_limit'/f"{e['code']}.json")['rows']}
    i,signal=find_entry(e,rows,lm)
    if i is None:
        complete=sum(b['trade_time'][:10].replace('-','')==e['entry_date'] for b in rows)==48
        return dict(status='no_trade' if complete else 'unverified',reason=signal)
    path=rows[i:];t=base.simulate(e,path,lm,'A')
    if t['status']=='censored' and e['exit_deadline']<retest.recent.ASOF:
        # Never quietly label a due but unfilled exit as an ordinary cutoff.
        return dict(status='unverified',reason='overdue_requires_extension',entry=t['entry'])
    if t['status']=='censored':
        last=path[-1]['trade_time'][:10].replace('-','')
        expected=issue is None or (issue.startswith('minute_grid_missing:') and issue.split(':',1)[1]>retest.recent.ASOF)
        if last==retest.recent.ASOF and expected:
            t.update(cutoff_status='open_at_asof',mark_to_market_net=path[-1]['close']*.9995*.9992/(t['entry']*1.0003)-1)
        else:return dict(status='unverified',reason=issue or 'incomplete_path')
    t.update(signal_time=signal,entry_bar_end=path[0]['trade_time'])
    return t

def summarize(rows,key):
    ts=[r[key] for r in rows];vs=[t['net_return'] for t in ts if t['status']=='closed']
    wins=[v for v in vs if v>0];losses=[v for v in vs if v<0]
    unresolved=sum(t['status'] not in ('closed','no_trade') for t in ts)
    return dict(candidates=len(rows),closed=len(vs),wins=len(wins),no_trade=sum(t['status']=='no_trade' for t in ts),unresolved=unresolved,
                win_rate=len(wins)/len(vs) if vs else None,mean_net=sum(vs)/len(vs) if vs else None,
                mean_per_candidate=sum(vs)/len(rows) if rows and not unresolved else None,
                avg_win=sum(wins)/len(wins) if wins else None,avg_loss=sum(losses)/len(losses) if losses else None,
                profit_factor=sum(wins)/-sum(losses) if losses else None,worst=min(vs) if vs else None,
                entry_day_breaks=sum(t.get('entry_day_structure_break',False) for t in ts))

def run():
    base.OUT=SOURCE
    originals=base.load(SOURCE/'results.json')
    results=[]
    for e in originals:
        t=execute(e)
        results.append(dict(id=e['id'],name=e['name'],date=e['date'],A=e['trade'],H1=t))
    base.save(OUT/'results.json',results)
    summaries={m:{k:summarize([r for r in results if m=='all' or r['date'][:6]==m],k) for k in ('A','H1')} for m in ('202607','202608','202609','all')}
    base.save(OUT/'summary.json',summaries)
    paired=[]
    for r in results:
        a,h=r['A'],r['H1']
        if a['status']=='closed' and h['status']=='closed':
            paired.append(dict(id=r['id'],entry_change=h['entry']/a['entry']-1,return_change=h['net_return']-a['net_return']))
    skipped=[r for r in results if r['H1']['status']=='no_trade' and r['A']['status']=='closed']
    diag=dict(paired=paired,skipped_A_winners=[r['id'] for r in skipped if r['A']['net_return']>0],skipped_A_losers=[r['id'] for r in skipped if r['A']['net_return']<0],skipped_A_net_sum=sum(r['A']['net_return'] for r in skipped))
    base.save(OUT/'diagnosis.json',diag)
    files=[Path(__file__),base.ROOT/'docs/trading-models/2026-10-07-n-confirm-hold-protocol.md',SOURCE/'results.json',base.ROOT/'scripts/research_n_course_v2.py']
    base.save(OUT/'manifest.json',dict(asof='20260930',development_sample=True,hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}))
    print(summaries);print(diag)
if __name__=='__main__':run()
