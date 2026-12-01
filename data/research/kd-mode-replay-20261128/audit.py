"""Verify account paths, fee assumptions, turnover limits and reported statistics."""
import csv
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import numpy as np
from fetch import OUT
from selection import START,days,raw
from replay import market_data,INDEX

def read(name):
    with (OUT/name).open(encoding="utf-8-sig") as f:return list(csv.DictReader(f))
def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda:fh.read(1000000),b""):h.update(chunk)
    return h.hexdigest()
def verify():
    cal,daily,lim,tape,errs,missing=market_data()
    tr=read("trades.csv");eq=read("equity.csv");summary=read("summary.csv")
    by=defaultdict(list);nav=defaultdict(list);held=defaultdict(list)
    for r in tr:by[r["run"]].append(r)
    for r in eq:nav[r["run"]].append(r)
    for r in json.loads((OUT/"open-positions.json").read_text()):held[r["run"]].append(r)
    div={d:{b["ts_code"] for b in raw("dividend",d) if b.get("div_proc")=="实施" and ((b.get("stk_div") or 0)>0 or (b.get("cash_div_tax") or 0)>0)} for d in cal}
    checks=0;actions=[];suspended=[]
    for sm in summary:
        mode=sm["mode"];bp=int(sm["bp"]);gate=sm["gate"]=="True";market=sm["regime"]=="True"
        name=f"{mode}_{bp}bp_"+("2R" if gate else "structure")+("" if market else "_all")+("_adverse" if sm["adverse"]=="True" else "")+("_mixed" if sm["mixed"]=="True" else "")+("_first" if sm["first_print"]=="True" else "")+("_partial" if sm["partial"]=="True" else "")+("_hs" if sm["universe"]=="hs" else "")
        booked=defaultdict(list);pnl=[]
        def leg(d,code,clock,n,price,charge,buy):
            nonlocal checks
            ar=tape[code,d][INDEX[clock]]
            assert ar[2]-.005<=price<=ar[1]+.005 and n<=.01*ar[4]+.001,(name,d,code,clock)
            assert clock<="14:56" and n%100==0 and price>0
            expected=max(5,n*price*.0003)+n*price*(.00001+bp*.0001+(0 if buy else .0005))
            assert abs(charge-expected)<1e-5,(name,charge,expected)
            booked[d].append((code,n if buy else -n,(-1 if buy else 1)*price*n-charge))
            checks+=1
        for r in by[name]+held[name]:
            is_open="exit_day" not in r
            d=r["entry_day"];c=r["code"];out=cal[-1] if is_open else r["exit_day"]
            n=int(r["n"] if is_open else r["quantity"]);px=float(r["price"] if is_open else r["entry"]);bc=float(r["buy_cost"])
            signal=r["signal_time"];buy_bar=r["entry_bar"]
            assert signal<buy_bar
            if gate and sm["partial"]=="False":assert float(r["rr"] if is_open else r["planned_R"])>=2-1e-8
            leg(d,c,buy_bar,n,px,bc,True)
            legs=r["legs"] if is_open else json.loads(r["exit_legs"])
            total=0.;sold=0
            for ed,t,qn,ep,fc in legs:
                assert ed>d and ed in cal
                sold+=qn;total+=qn*ep-fc
                leg(ed,c,t,qn,ep,fc,False)
            if not is_open:
                assert sold==n and abs(total-n*px-bc-float(r["pnl"]))<.0001
                pnl.append(float(r["pnl"]))
            else:assert n-sold==r["qty"]
            for session in cal:
                if d<session<=out and c in div[session]:actions.append([name,c,session])
                if d<session<=out and (c not in daily[session] or not daily[session][c]["vol"]):suspended.append([name,c,session])
        assert len(pnl)==int(sm["settled"]) and sum(r>0 for r in pnl)==int(sm["wins"])
        cash=1e5;hold=defaultdict(int);last={};equity=[]
        for session,line in zip(cal,nav[name],strict=True):
            assert session==line["day"]
            for c,n,delta in booked[session]:
                cash+=delta;hold[c]+=n
            assert min(hold.values(),default=0)>=0 and cash>=-.001
            for c,n in hold.items():
                if n:
                    quote=daily[session].get(c)
                    if quote and quote["vol"]>0:last[c]=quote["close"]
            value=cash+sum(n*last[c] for c,n in hold.items() if n)
            assert abs(value-float(line["equity"]))<.001 and abs(cash-float(line["cash"]))<.001,(name,session)
            equity.append(value)
        series=np.array([1e5]+equity);dd=100*np.max(1-series/np.maximum.accumulate(series))
        assert abs(dd-float(sm["daily_max_dd_pct"]))<1e-8
        assert float(sm["minute_max_dd_pct"])+1e-7>=dd
        if bp==5 and gate and market and sm["adverse"]=="False" and sm["mixed"]=="False" and sm["partial"]=="False" and sm["first_print"]=="False":
            with gzip.open(OUT/(name+"-minute-equity.csv.gz"),"rt") as f:vals=[float(b["equity"]) for b in csv.DictReader(f)]
            series=np.array([1e5]+vals);dd=100*np.max(1-series/np.maximum.accumulate(series))
            assert len(vals)==len(cal)*241 and abs(dd-float(sm["minute_max_dd_pct"]))<1e-7
    if actions:raise ValueError(("corporate actions during holding",actions))
    res=dict(portfolios=len(summary),audited_buy_sell_legs=checks,account_days=len(eq),minute_points_per_base_portfolio=len(cal)*241,
             corporate_actions_while_held=actions,suspended_while_held=suspended,
             hashes={p.name:digest(p) for p in (OUT/f for f in ["protocol.md","selection.py","full_signals.py","replay.py","orders-frozen.json","orders-frozen-hs.json","summary.csv","trades.csv","equity.csv"])})
    (OUT/"audit.json").write_text(json.dumps(res,indent=2,ensure_ascii=False))
    print("audit",checks,"legs",len(eq),"account-days",len(suspended),"suspension marks")
if __name__=="__main__":verify()
