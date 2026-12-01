"""Run from anywhere with Python and DuckDB installed."""
import csv
import hashlib
import json
import random
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

import duckdb

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import research_n_confirm_hold as h

base = h.base
events_path = ROOT / 'data/research/n-h1-expanded-20261007/events.json'
inputs = {events_path, OUT/'protocol.md', Path(__file__), Path(base.__file__), Path(h.__file__)}
events = base.load(events_path)
records = []


def settle(event, bars, limits, index, entry, target, slip, optimistic):
    stop = event['stop']
    pending = False
    for bar in bars[index:]:
        day = bar['trade_time'][:10].replace('-', '')
        o, hi, lo = (bar[field] for field in ('open', 'high', 'low'))
        locked = day != event['entry_date'] and hi == lo and base.limits_equal(lo, limits[day]['down_limit'])
        if day == event['entry_date'] or locked:
            pending |= lo <= stop
            continue
        if pending or o <= stop or o >= target:
            price = o
        elif lo <= stop and not (optimistic and hi >= target):
            price = stop
        elif hi >= target:
            price = target
        elif day == event['exit_deadline'] and bar['trade_time'][11:16] == '15:00':
            price = bar['close']
        else:
            continue
        return price*(1-slip)*.9992/(entry*1.0003)-1, bar['trade_time']
    return None, None


for e in events:
    src = ROOT/'data/research'/Path(e['source']).name
    base.OUT = src
    inputs.update([src/'calendar.json', src/'daily'/f"{e['code']}.json", src/'stk_mins'/f"{e['id']}.json", src/'stk_limit'/f"{e['code']}.json"])
    bars, issue = base.check_minutes(e)
    if issue == 'minute_grid_missing:20261008' and e['id'] == '20260922_002313.SZ':
        with TemporaryDirectory() as folder:
            overlay = Path(folder)
            (overlay/'calendar.json').symlink_to(src/'calendar.json')
            for kind, key in [('daily','trade_date'),('stk_mins','trade_time')]:
                name = e['id'] if kind == 'stk_mins' else e['code']
                path = src/kind/(name+'.json')
                extension = OUT/(kind+'-extension.json')
                inputs.add(extension)
                combined = {r[key]:r for r in base.load(path)['rows']+base.load(extension)}
                base.save(overlay/kind/path.name, {'rows':list(combined.values())})
            base.OUT = overlay
            bars, issue = base.check_minutes(e)
            assert issue is None
        base.OUT = src
    day = e['entry_date']
    assert len([b for b in bars if b['trade_time'][:10].replace('-', '') == day]) == 48
    limits = {r['trade_date']:r for r in base.load(src/'stk_limit'/f"{e['code']}.json")['rows']}
    if e['id'] == '20260922_002313.SZ':
        extension = OUT/'stk_limit-extension.json'
        inputs.add(extension)
        limits.update({r['trade_date']:r for r in base.load(extension)})
    target, stop = e['d1_d2_d3'][0]['high'], e['stop']
    for slip in (.0005, .001):
        exit_factor = (1-slip)*.9992
        cap = (target+2*stop)*exit_factor/(3*1.0003)
        low, high = e['zone']
        # Legacy detector uses fixed 5bp internally. Rescale bounds for the stress run.
        scale = 1.0005/(1+slip)
        adjusted = dict(e,zone=[low*scale,min(high,cap)*scale])
        idx, signal = h.find_entry(adjusted,bars,limits)
        rec = dict(id=e['id'],day=day,group=e['cohort'],slip=slip,S=stop,T=target,coverage=issue)
        for arm,i in [('a',0),('h',idx)]:
            price = bars[i]['open'] if i is not None else None
            entry = price*(1+slip) if price is not None else None
            valid = entry is not None and low<=entry<=min(high,cap)+1e-10 and limits[day]['down_limit']<price<limits[day]['up_limit'] and price>stop
            rec[arm+'_entry'] = entry if valid else None
            rec[arm+'_bar_end'] = bars[i]['trade_time'] if valid else None
            rec[arm+'_signal'] = signal if arm=='h' else 'opening_attempt'
            weight = min(.05,.005/(1-stop*exit_factor/(entry*1.0003))) if valid else 0
            rec[arm+'_weight'] = weight
            for label,opt in [('lo',False),('hi',True)]:
                ret,when = settle(e,bars,limits,i,entry,target,slip,opt) if valid else (0,None)
                rec[arm+'_'+label] = weight*ret if ret is not None else None
                rec[arm+'_exit_'+label] = when
        records.append(rec)

with (OUT/'pairs.csv').open('w') as f:
    writer=csv.DictWriter(f,fieldnames=records[0]);writer.writeheader();writer.writerows(records)
db=duckdb.connect()
db.execute("create table pairs as select * from read_csv_auto(?)",[str(OUT/'pairs.csv')])
stats=[]
for slip in (.0005,.001):
    for group in ('all','expanded','development'):
        rs=db.execute("""select day,a_lo,h_lo,a_hi,h_hi,a_entry,h_entry from pairs
            where slip=? and (?='all' or "group"=?) order by day,id""",[slip,group,group]).fetchall()
        known=[r for r in rs if None not in r[1:5]]
        days={}
        avoided=missed=both=only_h=0
        for d,a,hv,_,__,ae,he in known:
            days.setdefault(d,[]).append(hv-a)
            if ae and not he:
                avoided+=max(-a,0);missed+=max(a,0)
            elif ae and he: both+=hv-a
            elif he: only_h+=hv
        rng=random.Random(1118);blocks=list(days.values());boot=[]
        for _ in range(10000):
            sample=[v for block in rng.choices(blocks,k=len(blocks)) for v in block]
            boot.append(sum(sample)/len(sample)*10000)
        boot.sort(); n=len(known)
        stats.append(dict(slip=slip,group=group,n=len(rs),resolved=n,days=len(days),a_fills=sum(r[5] is not None for r in rs),h_fills=sum(r[6] is not None for r in rs),a_bp=sum(r[1] for r in known)*10000/n,h_bp=sum(r[2] for r in known)*10000/n,delta_bp=sum(r[2]-r[1] for r in known)*10000/n,ci_bp=[boot[249],boot[9749]],path_bounds_bp=[sum(r[2]-r[3] for r in known)*10000/n,sum(r[4]-r[1] for r in known)*10000/n],attribution_bp=[x*10000/n for x in (avoided,-missed,both,only_h)],worst_bp=[min(r[i] for r in known)*10000 for i in (1,2)]))
(OUT/'summary.json').write_text(json.dumps(stats,indent=2))
(OUT/'sha256.txt').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(ROOT)}\n' for p in sorted(inputs)))
print(json.dumps(stats[:3]))
