"""Stream the native five-minute tapes; rank only by time and already-known priority."""
import gzip,json
from collections import defaultdict,Counter
import numpy as np
from fetch import OUT
from broad import batches,key_for
from selection import raw,days,START,write_csv
from replay import signals,INDEX,TIMES

def main(partial=False):
    with gzip.open(OUT/"plans-full.json.gz","rt") as f:plans=json.load(f)
    plans=[p for p in plans if p["prior_positive"]]
    prior=json.loads((OUT/"prior-volume.json").read_text())
    cal=days();prev={d:cal[i-1] for i,d in enumerate(cal) if i}
    by=defaultdict(list)
    for p in plans:by[p["day"],p["code"]].append(p)
    records=[];issues=[];obs=Counter();triggers=[];absent=[]
    last_day=None
    for d,codes in batches():
        if d!=last_day:
            daily={r["ts_code"]:r for r in raw("daily",d)};last_day=d
        path=OUT/"raw"/"stk_mins"/(key_for(d,codes)+".json.gz")
        if not path.exists():
            absent.extend([(d,code) for code in codes]);continue
        with gzip.open(path,"rt") as f:bs=json.load(f)
        sets=defaultdict(dict)
        for b in bs:
            t=b["trade_time"];code=b["ts_code"];clock=t[11:16]
            if clock in sets[code]:raise ValueError(("duplicate",code,d))
            sets[code][clock]=b
        for code in codes:
            if (d,code) not in by:continue
            pp=by[d,code];table=sets.get(code,{});q=daily.get(code)
            reason=None
            if not q or q["vol"]<=0:reason="no_daily_trade"
            elif len(table)!=48 or set(table)!=set(TIMES[5::5]):reason="five_min_grid"
            else:
                ordered=[table[k] for k in TIMES[5::5]]
                ar=np.array([[round(b[v],2) for v in ("open","high","low","close")]+[b["vol"],b["amount"]] for b in ordered])
                if abs(ar[-1,3]-q["close"])>.011 or abs(ar[:,1].max()-q["high"])>.011 or abs(ar[:,2].min()-q["low"])>.011:reason="five_min_ohlc"
                elif abs(ar[:,4].sum()-100*q["vol"])>max(200,.005*100*q["vol"]):reason="five_min_volume"
            if reason:issues.append([code,d,reason])
            for p in pp:
                found=[]
                if p["mode"]=="n_open":
                    from replay import target
                    t=target(p["supply"],[],p["p0"],-1,p["roof"])
                    found=[(0,p["stop"],t,p["p0"])];why="auction_zone"
                elif reason in ("no_daily_trade","five_min_grid"):why=reason
                else:found,why=signals(p,ar,prior.get(prev[d]+code))
                obs[why]+=1
                records.append(dict(day=d,code=code,mode=p["mode"],rank=p["rank"],prior_positive=p["prior_positive"],tape_quality=reason or "ok",reason=why,n_signals=len(found)))
                for j,stop,targ,ref in found:
                    triggers.append(dict(plan=p,minute=j+1,stop=stop,target=targ,signal_price=ref))
    if not partial and len(records)!=len(plans):raise ValueError(("incomplete plan coverage",len(records),len(plans)))
    if absent and not partial:raise ValueError(("missing symbol receipts",len(absent)))
    return records,triggers,issues,absent

def freeze():
    records,triggers,issues,absent=main()
    write_csv(OUT/"signal-audit.csv",records)
    (OUT/"five-quality.json").write_text(json.dumps(dict(flagged=issues,absent=absent)))
    by=defaultdict(list)
    for t in triggers:
        p=t["plan"];by[p["mode"],p["day"]].append(t)
    for suffix in ("","-hs"):
        shortlisted=[]
        for key,ls in by.items():
            codes=set()
            for t in sorted(ls,key=lambda q:(q["minute"],q["plan"]["rank"])):
                code=t["plan"]["code"]
                if suffix and code.endswith(".BJ"):continue
                if code not in codes and len(codes)>=5:continue
                codes.add(code);shortlisted.append(t)
        (OUT/("orders-frozen"+suffix+".json")).write_text(json.dumps(shortlisted,ensure_ascii=False,separators=(",",":")))
        print("universe",suffix or "all","plan rows",len(records),"trigger events",len(triggers),"frozen events",len(shortlisted),"flagged tapes",len(issues),flush=True)
if __name__=="__main__":freeze()
