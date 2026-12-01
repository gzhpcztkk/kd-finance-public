"""Minute-tape execution replay. Price, capacity and account paths are kept separately."""
import csv
import gzip
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
from execution_data import requirements,execution_files,both_orders
from fetch import OUT
from selection import MODES, START, days, daily_map, raw, write_csv

O,H,L,C,V,A=range(6)
TIMES=["09:30"]+[f"{m//60:02}:{m%60:02}" for m in [*range(571,691),*range(781,901)]]
INDEX={t:i for i,t in enumerate(TIMES)}
def price_up(x):return math.ceil(x*100-1e-7)/100
def price_down(x):return math.floor(x*100+1e-7)/100
def fee(px,n,side,bp):
    total=px*n
    return max(5,total*.0003)+total*(.00001+(bp/10000)+(.0005 if side=="sell" else 0))
def bid_reference(b,buy):
    if not np.isfinite(b).all() or b[V]<=0 or b[A]<=0:return None
    vwap=b[A]/b[V]
    if not b[L]-.0051<=vwap<=b[H]+.0051:return None
    ref=price_up(vwap) if buy else price_down(vwap)
    return min(max(ref,round(b[L],2)),round(b[H],2))
def market_data():
    calendar=[d for d in days() if d>=START]
    daily={d:daily_map("daily",d) for d in calendar}
    limits={d:daily_map("stk_limit",d) for d in calendar}
    tape={};issues=Counter(); examples={}
    need=requirements(both_orders())
    for f in execution_files():
        with gzip.open(f,"rt") as fh: rows=json.load(fh)
        grouped=defaultdict(list)
        for b in rows:
            t=b["trade_time"];d=t[:10].replace("-","");code=b["ts_code"]
            if code in need.get(d,()):grouped[code,d].append(b)
        for (code,d),bs in grouped.items():
            if d not in daily:continue
            code=bs[0]["ts_code"];key=(code,d)
            ar=np.full((241,6),np.nan)
            for b in bs:
                j=INDEX.get(b["trade_time"][11:16])
                if j is None:continue
                if np.isfinite(ar[j,O]):raise ValueError(("duplicate minute",code,d,j))
                ar[j]=[round(b[k],2) for k in ("open","high","low","close")]+[b["vol"],b["amount"]]
            q=daily[d].get(code)
            if not q or not np.isfinite(ar[1:]).all():reason="incomplete_minutes_or_daily"
            elif (abs(ar[-1,C]-q["close"])>.011 or abs(np.nanmax(ar[:,H])-q["high"])>.011 or abs(np.nanmin(ar[:,L])-q["low"])>.011):
                reason="daily_OHLC_disagreement"
            elif abs(np.nansum(ar[:,V])-q["vol"]*100)>max(200,q["vol"]*100*.005):
                reason="daily_volume_disagreement"
            else:reason=""
            if reason:
                issues[reason]+=1;examples[key]=reason
                if reason=="incomplete_minutes_or_daily":continue
            if key in tape and not np.array_equal(tape[key],ar,equal_nan=True):raise ValueError(("overlap mismatch",key))
            tape[key]=ar
    return calendar,daily,limits,tape,issues,examples

def five(ar):
    r=ar[1:].reshape((48,5,6))
    return np.column_stack((r[:,0,O],r[:,:,H].max(1),r[:,:,L].min(1),r[:,-1,C],r[:,:,V].sum(1),r[:,:,A].sum(1)))

def target(prices,bars,sig,confirm,cap):
    levels=[p for p in prices if p>sig+.0049]
    for k in range(2,confirm-1):
        v=bars[k,H]
        if v>sig+.0049 and v>=max(bars[k-2:k+3,H]) and v>=max(bars[k+1:confirm+1,C])-.001:
            levels.append(v)
    if cap is not None:levels.append(cap)
    return min(levels) if levels else None

def signals(p,bars,prior_volumes=None):
    mode=p["mode"];cumvol=np.cumsum(bars[:,V]);cumamt=np.cumsum(bars[:,A])
    vw=cumamt/np.maximum(cumvol,1)
    if mode=="n_open":
        return [(0,p["stop"],target(p["supply"],bars,p["p0"],-1,p["roof"]),p["p0"])], "auction_zone"
    res=[];triggered_h1=False;first_pull=None;cap=p.get("roof") if mode.startswith("n_") else None
    for k in range(47):
        # 11:30 confirmations only for branches explicitly permitted to act after lunch.
        j=5*(k+1);a=bars[k];tm=TIMES[j]
        if a[V]<=0:continue
        if mode.startswith("n_") and a[L]<=p["stop"]:break
        if mode in ("auction","relay"):
            if k>5:break
            below=min(bars[:k+1,L])<p["p0"]-.0049
            swing=k>=2 and bars[k-1,L]<bars[k-2,L] and a[L]>=bars[k-1,L] and a[C]>bars[k-1,H]
            ok=(below or swing) and a[C]>a[O] and a[C]>=p["p0"] and a[C]>=vw[k]
            s=min(bars[:k+1,L]) if below or not swing else bars[k-1,L]
        elif mode=="breakout":
            s=p["stop"]
            if min(bars[:k+1,L])<=s:break
            if a[C]<=p["roof"]:continue
            if k<5 and prior_volumes is None:return [],"prior_volume_missing"
            history=bars[max(0,k-5):k,V].tolist()
            if k<5:history=prior_volumes[k:]+history
            if a[V]<2*np.mean(history):break
            ok=True
        elif mode=="repair":
            s=p["stop"]
            if min(bars[:k+1,L])<=s:break
            ok=k>=1 and k!=24 and bars[k-1,C]<=vw[k-1] and a[C]>vw[k] and a[C]>a[O] and a[V]>bars[k-1,V]
        elif mode=="tail":
            if not "14:30"<=tm<="14:50":continue
            prev=bars[k-1];gain=100*(a[C]/p["pre"]-1)
            turnover=100*cumvol[k]/p["float_shares"]
            ok=(3<=gain<=5 and 3<=turnover<=15 and cumvol[k]/((k+1)/48*p["avg5vol"])>1 and
                abs(prev[L]/vw[k-1]-1)<=.005 and prev[C]>=vw[k-1] and prev[V]<bars[k-2,V] and
                a[C]>a[O] and a[C]>prev[C] and a[C]>=vw[k])
            s=prev[L]
        else:
            s=p["stop"]
            h1=False
            if k>=3 and k not in (24,25) and "09:45"<=TIMES[5*k]<="14:30" and j!=120:
                prev,b,hold=bars[k-2:k+1]
                h1=(b[C]>prev[H] and b[C]>b[O] and b[L]>=prev[L] and hold[L]>=b[L] and hold[C]>=b[C])
            if mode=="n_h1":
                ok=h1
            elif not triggered_h1:
                if h1:
                    if a[C]<=p["hi"]:break
                    triggered_h1=True
                continue
            elif first_pull is None:
                if a[L]<=p["hi"] and a[H]>=p["lo"]:
                    if a[C]<p["lo"]:break
                    first_pull=k
                continue
            else:
                if k!=first_pull+1 or k==24:break
                ok=a[C]>a[O] and a[C]>bars[first_pull,H] and a[V]>bars[first_pull,V]
                if not ok:break
        if ok and j<236:
            t=target(p["supply"],bars,a[C],k,cap)
            res.append((j,float(s),float(t) if t else None,float(a[C])))
            if mode!="n_h1":break
    return res,"trigger" if res else "no_confirmation"

def prepare_order(cash,eq,stock_value,ref,s,t,bp,p,gate):
    """Freeze quantity and maximum price before seeing the execution minute."""
    if t is None or t<=s:return None,"no_target"
    budget=min(eq*.10,cash,eq*.30-stock_value)
    low=max(price_up(s+.00999),p["limit_down"]+.01,price_up(p.get("lo",0)))
    high=min(price_down(t-.00999),p["limit_up"]-.01,price_down(p.get("hi",1e8)))
    if low>high:return None,"empty_price_band"
    anchor=min(max(ref,low),high)
    minimum=200 if p["code"].startswith(("688","689")) else 100
    n=int(min(budget/anchor,eq*.005/max(.01,anchor-s))//100)*100
    def costs(e):return fee(e,n,"buy",bp)
    def risk(e):return (e-s)*n+costs(e)+fee(s,n,"sell",bp)
    def rr(e):return ((t-e)*n-costs(e)-fee(t,n,"sell",bp))/risk(e)
    while n>=minimum and (anchor*n+costs(anchor)>budget or risk(anchor)>eq*.005):n-=100
    if n<minimum:return None,"size_or_portfolio"
    def eligible(e):
        return e*n+costs(e)<=budget and risk(e)<=eq*.005 and (not gate or rr(e)>=2)
    if not eligible(low):return None,"no_price_at_2R_or_budget"
    left,right=round(low*100),round(high*100)
    while left<right:
        mid=(left+right+1)//2
        if eligible(mid/100):left=mid
        else:right=mid-1
    limit=left/100
    return (n,low,limit,limit*n+costs(limit)),"order"

def run(mode,bp,require_r,calendar,daily,limits,tape,orders,auction,market_gate=True,adverse=False,mixed=False,universe="all",partial=False,first_print=False):
    cash=100000.; pos={};trades=[];curve=[];decisions=[]
    test=f"{mode}_{bp}bp_"+("2R" if require_r else "structure")+("" if market_gate else "_all")+("_adverse" if adverse else "")+("_mixed" if mixed else "")+("_first" if first_print else "")+("_partial" if partial else "")+("_hs" if universe=="hs" else "")
    peak=100000.; peak_time="initial"; worst=0.; dd_start=dd_end="initial"
    minute_curve=[]
    def mark_equity(at, value):
        nonlocal peak,peak_time,worst,dd_start,dd_end
        if value>peak:peak=value;peak_time=at
        drawdown=1-value/peak
        if drawdown>worst:worst=drawdown;dd_start=peak_time;dd_end=at
        if bp==5 and require_r and market_gate and not adverse and not mixed and not partial and not first_print:minute_curve.append((at,round(value,6)))
    suspensions={d:{r["ts_code"] for r in raw("suspend_d",d) if r.get("suspend_type")=="S"} for d in calendar}
    for day in calendar:
        for code,p in pos.items():
            ar=tape.get((code,day))
            ap=auction[day].get(code) or {}
            if (ap.get("price") or 0)>0 and (ap.get("vol") or 0)>0:
                p["mark"]=ap["price"]
                if not p["pending"] and ap["price"]<=p["stop"]:p["pending"]="opening_stop"
                if not p["pending"] and ap["price"]>=p["target"]:p["pending"]="opening_target"
        stock_value=lambda:sum(p["qty"]*p["mark"] for p in pos.values())
        mark_equity(day+" 09:30",cash+stock_value())
        used=0;traded=set();sectors=set()
        timeline=defaultdict(list)
        for item in sorted(orders.get((mode,day),[]),key=lambda x:(x[0],x[1])):timeline[item[0]].append(item)
        for j in range(1,241):
            used_at_start=used; cash_before=cash; sv_before=stock_value(); eq=cash_before+sv_before
            held_before=set(pos); spend=0; reserved_count=0; reserved_sectors=set()
            for code,p in list(pos.items()):
                ar=tape.get((code,day)); q=daily[day].get(code)
                can_sell=day>p["entry_day"]
                if can_sell and not p["pending"] and j==231:p["pending"]="T+1_time"
                if ar is None:
                    if q and q["vol"]>0:raise ValueError(("missing held tape",code,day))
                    if code not in suspensions[day]:raise ValueError(("unverified suspension",code,day))
                    continue
                b=ar[j]
                if can_sell and p["pending"] and j<=236:
                    ref=bid_reference(b,False);lo=limits[day].get(code,{}).get("down_limit")
                    if ref and lo and b[L]>lo+.0049:
                        if adverse:ref=round(b[L],2)
                        elif first_print:ref=round(b[O],2)
                        cap=int(b[V]*.01//100)*100
                        sell_n=min(p["qty"],cap)
                        if code.startswith(("688","689")) and sell_n<200 and sell_n!=p["qty"]:sell_n=0
                        if sell_n and (not code.startswith(("688","689")) or p["qty"]-sell_n!=100 or sell_n==p["qty"]):
                            gross=sell_n*ref;cost=fee(ref,sell_n,"sell",bp)
                            cash+=gross-cost;p["qty"]-=sell_n;p["proceeds"]+=gross-cost;p["sell_fees"]+=cost
                            p["legs"].append([day,TIMES[j],sell_n,ref,round(cost,6)])
                            if p["qty"]==0:
                                pnl=p["proceeds"]-p["basis"]
                                trades.append(dict(run=test,code=code,industry=p["industry"],entry_day=p["entry_day"],
                                    signal_time=p["signal_time"],entry_bar=p["entry_bar"],entry=p["price"],quantity=p["n"],
                                    stop=p["stop"],target=p["target"],planned_R=p["rr"],buy_cost=p["buy_cost"],
                                    exit_day=day,exit_bar=TIMES[j],exit_reason=p["pending"],sell_cost=p["sell_fees"],
                                    pnl=pnl,net_pct=100*pnl/p["basis"],exit_legs=json.dumps(p["legs"])))
                                del pos[code];continue
                if b[V]>0:p["mark"]=b[C]
                if j==240 and q and q["vol"]>0:p["mark"]=q["close"]
                if not p["pending"] and b[V]>0:
                    if b[L]<=p["stop"]:p["pending"]="stop"
                    elif can_sell and b[H]>=p["target"]:p["pending"]="target"
            for _,rank,plan,s,t,indicative in timeline[j]:
                code=plan["code"];sector=plan["industry"]
                record=dict(run=test,day=day,code=code,rank=rank,bar=TIMES[j],stop=s,target=t)
                decisions.append(record)
                if used_at_start+reserved_count>=2 or code in held_before or code in traded or sector in sectors or sector in reserved_sectors:
                    record["status"]="portfolio_limit";continue
                ticket,why=prepare_order(cash_before-spend,eq,sv_before+spend,indicative,s,t,bp,plan,require_r)
                if not ticket:record["status"]=why;continue
                n,lo,cap,reserve=ticket
                reserved_count+=1;reserved_sectors.add(sector);spend+=reserve
                record.update(requested=n,order_limit=cap)
                b=tape[code,day][j]
                px=bid_reference(b,True)
                if px is None or b[O]<lo-.000001 or b[O]>cap+.000001:
                    record["status"]="opening_outside_or_no_volume";continue
                capacity=int(b[V]*.01//100)*100
                if n>capacity and not partial:
                    record["status"]="capacity_unproven";continue
                n=min(n,capacity)
                minimum=200 if code.startswith(("688","689")) else 100
                if n<minimum:
                    record["status"]="capacity_unproven";continue
                if b[H]>cap+.000001:
                    record["status"]="mixed_limit_minute"
                    if not mixed:continue
                    px=b[O]
                elif adverse:px=b[H]
                elif first_print:px=b[O]
                elif b[L]<lo-.000001:px=max(px,b[O])
                paid=fee(px,n,"buy",bp);basis=px*n+paid
                risk=(px-s)*n+paid+fee(s,n,"sell",bp)
                rr=((t-px)*n-paid-fee(t,n,"sell",bp))/risk
                assert partial or not require_r or rr>=2-1e-8
                cash-=basis
                pos[code]=dict(n=n,qty=n,entry_day=day,mark=b[C],basis=basis,proceeds=0.,sell_fees=0.,buy_cost=paid,
                   signal_time=TIMES[j-1] if j>1 else "09:25",entry_bar=TIMES[j],price=px,rr=rr,industry=sector,
                   stop=s,target=t,pending="stop" if b[L]<=s else "",legs=[])
                used+=1;traded.add(code);sectors.add(sector)
                record.update(reference=px,rr=rr,qty=n,status="filled")
            mark_equity(day+" "+TIMES[j],cash+stock_value())
        for code,p in pos.items():
            q=daily[day].get(code)
            if q and q["vol"]>0:p["mark"]=q["close"]
        curve.append(dict(run=test,day=day,cash=cash,positions=len(pos),market_value=stock_value(),equity=cash+stock_value()))
    if minute_curve:
        with gzip.open(OUT/(test+"-minute-equity.csv.gz"),"wt") as out:
            w=csv.writer(out);w.writerow(["Beijing_time","equity"]);w.writerows(minute_curve)
    return trades,curve,decisions,pos,(100*worst,dd_start,dd_end)

def main():
    cal,daily,lim,tape,issues,missing=market_data()
    auction={d:daily_map("stk_auction",d) for d in cal}
    alltr=[];allnav=[];alldec=[];stats=[];held=[]
    for universe in ("all","hs"):
        frozen=json.loads((OUT/("orders-frozen-hs.json" if universe=="hs" else "orders-frozen.json")).read_text())
        orders=defaultdict(list);orders_all=defaultdict(list)
        for event in frozen:
            p=event["plan"];key=(p["mode"],p["day"])
            if (p["code"],p["day"]) not in tape:
                raise ValueError(("missing execution tape",p["code"],p["day"]))
            item=(event["minute"],p["rank"],p,event["stop"],event["target"],event["signal_price"])
            orders_all[key].append(item)
            if p["prior_positive"]:orders[key].append(item)
        for mode in MODES:
            for bp,gate,regime,adverse,mixed,partial,first_print in [(*z,False) for z in [(5,True,True,False,False,False),(10,True,True,False,False,False),(5,False,True,False,False,False),(5,True,False,False,False,False),(5,False,False,False,False,False),(5,True,True,True,False,False),(5,True,True,False,True,False),(5,True,True,False,False,True)]]+[(5,True,True,False,False,False,True)]:
                tr,nav,dec,pos,mdd=run(mode,bp,gate,cal,daily,lim,tape,orders if regime else orders_all,auction,regime,adverse,mixed,universe,partial,first_print)
                alltr.extend(tr);allnav.extend(nav);alldec.extend(dec)
                for code,p in pos.items():held.append(dict(run=nav[0]["run"],code=code,**p))
                eq=np.array([100000]+[r["equity"] for r in nav]);peak=np.maximum.accumulate(eq);dd=1-eq/peak
                trough=int(np.argmax(dd));top=int(np.argmax(eq[:trough+1]))
                n=len(tr);wins=sum(r["pnl"]>0 for r in tr)
                stats.append(dict(universe=universe,mode=mode,bp=bp,gate=gate,regime=regime,adverse=adverse,mixed=mixed,partial=partial,first_print=first_print,signals=len(dec),fills=n+len(pos),settled=n,unsettled=len(pos),
                    wins=wins,win_rate=100*wins/n if n else None,mean_yuan=np.mean([r["pnl"] for r in tr]) if n else None,
                    mean_pct=np.mean([r["net_pct"] for r in tr]) if n else None,return_pct=100*(eq[-1]/1e5-1),
                    minute_max_dd_pct=mdd[0],minute_peak=mdd[1],minute_trough=mdd[2],daily_max_dd_pct=100*max(dd),peak_day=cal[top-1] if top else "initial",
                    trough_day=cal[trough-1] if trough else "initial"))
    write_csv(OUT/"summary.csv",stats)
    write_csv(OUT/"trades.csv",alltr)
    write_csv(OUT/"equity.csv",allnav)
    write_csv(OUT/"order-audit.csv",alldec,["run","day","code","rank","bar","stop","target","status","reference","rr","requested","order_limit","qty"])
    (OUT/"open-positions.json").write_text(json.dumps(held,ensure_ascii=False,indent=2))
    (OUT/"tape-quality.json").write_text(json.dumps(dict(stock_days=len(tape),exceptions=dict(issues),flagged={k+"_"+d:v for (k,d),v in missing.items()}),ensure_ascii=False))
    print("quality",len(tape),issues,"summary",len(stats),"settled across runs",len(alltr),flush=True)
if __name__=="__main__":main()
