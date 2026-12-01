"""Bounded, reproducible daily-data audit; not the full N-course strategy."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import sys

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from data_sources.limit_pool_client import fetch_limit_pool

OUT = ROOT / "data/research/n-course-validation-20261007"
DATES = [f"202609{x:02}" for x in (7, 8, 9, 10, 11, 14, 15, 16, 17, 18)]
END = "2026-09-30"


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pool(day):
    dest = OUT / "pools" / f"{day}.json"
    if dest.exists():
        return load(dest)
    base = ROOT / "data/research/one-to-two"
    if day in ("20260907", "20260908"):
        src = base / "2026-09-09-pool-evidence.json"
        p = load(src)["pools"]["U7" if day.endswith("07") else "U8"]
        rows, n, stamp = p["rows"], p["total"], p["date"]
    elif day == "20260909":
        src = base / "2026-09-09-close-pools.json"
        p = load(src)["pools"]["zt"]
        rows, n, stamp = p["rows"], p["count"], p["date"]
    elif day == "20260910":
        src = base / "2026-09-10-close-pools.json"
        p = load(src)["data"]
        rows, n, stamp = p["limit_up"], p["limit_up_count"], p["date"]
    else:
        p = fetch_limit_pool("zt", date=day, timeout=8)
        rows, n, stamp, src = p.rows, p.total, p.date, p.source
    obj = dict(requested_date=day, response_date=stamp, total=n, rows=rows,
               source=str(src), fetched_at=datetime.now().astimezone().isoformat())
    save(dest, obj)
    return obj


def prices(code):
    dest = OUT / "prices" / f"{code}.json"
    if dest.exists():
        return load(dest)
    symbol = ("sh" if code.startswith("6") else "sz") + code
    data = {}
    for adjustment, key in (("", "day"), ("qfq", "qfqday")):
        res = requests.get("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get",
                           params={"param": f"{symbol},day,,,180,{adjustment}"}, timeout=12)
        res.raise_for_status()
        payload = res.json()
        block = payload.get("data", {}).get(symbol, {})
        # No-adjustment aliases are not silently called verified qfq.
        bars = block.get(key)
        if not bars and adjustment == "qfq":
            bars = block.get("day")
            data["qfq_alias_day"] = bool(bars)
        if not bars:
            raise ValueError(f"missing {key}")
        clean = []
        for b in bars:
            if b[0] > END:
                continue
            o, c, h, l, v = map(float, b[1:6])
            if not (0 < l <= min(o, c) <= max(o, c) <= h and v >= 0):
                raise ValueError("invalid OHLCV")
            clean.append(dict(date=b[0], open=o, close=c, high=h, low=l, volume=v))
        if len({x["date"] for x in clean}) != len(clean):
            raise ValueError("duplicate bars")
        data[key] = sorted(clean, key=lambda x: x["date"])
    data.update(code=code, source="Tencent fqkline raw + qfq", fetched_at=datetime.now().astimezone().isoformat())
    save(dest, data)
    return data


def collect():
    errors = []
    pools = []
    for d in DATES:
        try:
            p = pool(d)
            pools.append(p)
            print("pool", d, len(p["rows"]), "response", p["response_date"], flush=True)
        except Exception as e:
            errors.append(dict(stage="pool", code=d, error=type(e).__name__))
    codes = {str(r["c"]) for p in pools for r in p["rows"] if str(r["c"]).startswith(("0", "3", "6"))}
    codes.add("000001")
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(prices, c): c for c in sorted(codes)}
        for i, f in enumerate(as_completed(futures), 1):
            try:
                f.result()
            except Exception as e:
                errors.append(dict(stage="prices", code=futures[f], error=type(e).__name__))
            if i % 30 == 0 or i == len(codes):
                print("prices", i, "/", len(codes), "errors", len(errors), flush=True)
    save(OUT / "collection.json", dict(dates=DATES, unique_codes=len(codes), errors=errors))


def rounded_limit(previous, rate):
    return float((Decimal(str(previous)) * (Decimal("1") + Decimal(str(rate)))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def is_limit(bar, previous, rate):
    return abs(bar["close"] - rounded_limit(previous, rate)) < 0.0051


def shadow(b):
    return min(b["open"], b["close"]) - b["low"]


def simulate(bars, entry_i, stop, rate, target_pct=0.05):
    """Five sessions after entry; never sell entry day; conservative dual touch."""
    e = bars[entry_i]
    entry = e["open"] * 1.0005
    target = entry * (1 + target_pct)
    end_i = entry_i + 5
    complete_window = end_i < len(bars)
    pending = e["low"] <= stop
    exit_price = None
    cause = None
    j = entry_i
    for j in range(entry_i + 1, len(bars)):
        b = bars[j]
        down_locked = b["high"] == b["low"] and is_limit(b, bars[j-1]["close"], -rate)
        if down_locked:
            pending = pending or b["low"] <= stop or j >= end_i
            continue
        if pending or b["open"] <= stop:
            exit_price, cause = b["open"] * 0.9995, "deferred_or_gap_stop"
        elif b["open"] >= target:
            exit_price, cause = b["open"] * 0.9995, "gap_target"
        elif b["low"] <= stop:
            exit_price, cause = stop * 0.9995, "stop_first_if_dual_touch"
        elif b["high"] >= target:
            exit_price, cause = target * 0.9995, "target"
        elif j >= end_i:
            exit_price, cause = b["close"] * 0.9995, "time_exit"
        if exit_price is not None:
            break
    if exit_price is None:
        return dict(status="censored", entry_date=e["date"], entry=entry)
    net = exit_price * (1 - 0.0008) / (entry * 1.0003) - 1
    forward_high = max(x["high"] for x in bars[entry_i+1:end_i+1])
    return dict(status="closed", entry_date=e["date"], exit_date=bars[j]["date"], entry=entry,
                stop=stop, target=target, exit=exit_price, reason=cause, net_return=net,
                entry_day_stop=e["low"] <= stop,
                touch_window_complete=complete_window,
                touches={str(p): True if forward_high >= entry * (1 + p) else (False if complete_window else None)
                         for p in (0.05, 0.06, 0.08, 0.10)})


def analyze():
    datasets = {p.stem: load(p) for p in (OUT / "prices").glob("*.json")}
    calendar = [r["date"] for r in datasets["000001"]["day"]]
    events, coverage = [], []
    for day in DATES:
        path = OUT / "pools" / f"{day}.json"
        if not path.exists():
            continue
        p = load(path)
        date = f"{day[:4]}-{day[4:6]}-{day[6:]}"
        matches = 0
        for r in p["rows"]:
            ds = datasets.get(str(r["c"]), {})
            bar = next((b for b in ds.get("day", []) if b["date"] == date), None)
            matches += bool(bar and abs(bar["close"] - float(r["p"])/1000) < 0.011)
        cov = dict(date=date, reported=p["total"], rows=len(p["rows"]), price_matches=matches,
                   response_date=p["response_date"], source=p["source"], metadata_match=p["response_date"]==day)
        # Keep metadata-mismatched pools only in an explicitly secondary cohort.
        cov["cohort"] = "archived_dated" if cov["metadata_match"] else "requested_date_price_correlated"
        coverage.append(cov)
        for r in p["rows"]:
            if r.get("lbc") != 1:
                continue
            code = str(r["c"])
            event = dict(id=day+"_"+code, date=date, code=code, name=r["n"], cohort=cov["cohort"],
                         total_mv_yi=float(r.get("tshare", 0))/1e8, zbc=r.get("zbc"), flags={})
            events.append(event)
            ds = datasets.get(code)
            if not ds or date not in calendar:
                event["error"] = "missing_prices_or_calendar"
                continue
            bydate = {b["date"]: b for b in ds["day"]}
            qdate = {b["date"]: b for b in ds["qfqday"]}
            i = calendar.index(date)
            dates = calendar[max(0,i-31):min(len(calendar),i+14)]
            if i < 31 or any(d not in bydate or d not in qdate for d in dates):
                event["error"] = "incomplete_or_suspended_window"
                continue
            bars = [bydate[d] for d in dates]
            b1, b2, b3 = bars[31:34]
            rate = 0.2 if code.startswith(("30", "688")) else 0.1
            corporate = any(abs(bars[k]["close"]/bars[k-1]["close"] - qdate[dates[k]]["close"]/qdate[dates[k-1]]["close"]) > 0.003 for k in range(1,len(bars)))
            up = [is_limit(bars[k],bars[k-1]["close"],rate) for k in range(1,31)]
            down = [is_limit(bars[k],bars[k-1]["close"],-rate) for k in range(24,31)]
            f = event["flags"]
            f["data_valid"] = (not corporate and abs(b1["close"]-float(r["p"])/1000)<0.011 and b1["high"]==b1["close"])
            f["universe"] = code.startswith(("0","3","6")) and not any(x in r["n"].upper() for x in ("ST","退"))
            f["cap_30_200"] = 30 <= event["total_mv_yi"] <= 200
            f["open_count_lt3"] = r.get("zbc") is not None and r["zbc"] < 3
            f["prior30_up"] = any(up)
            f["prior7_clean"] = not up[-1] and not any(down) and not any(a and b for a,b in zip(up[-7:],up[-6:]))
            f["d2_close_above_h1"] = b2["close"] > b1["high"]
            f["d3_close_le_d2"] = b3["close"] <= b2["close"]
            f["shadow_shortening"] = shadow(b2) > shadow(b3)+1e-8
            f["share_volume_lt2"] = b3["volume"] < 2*b2["volume"]
            event["d1_d2_d3"] = [b1,b2,b3]
            event["prior30_up_count"] = sum(up)
            if f["data_valid"] and f["universe"] and all(f[x] for x in ("d2_close_above_h1","d3_close_le_d2","shadow_shortening")):
                if bars[34]["open"] < rounded_limit(bars[33]["close"],rate)-0.0051:
                    event["shape_control"] = simulate(bars,34,bars[34]["open"]*1.0005*0.95,rate)
                else:
                    event["control_rejection"] = "open_at_limit_up_unfilled"
            filters = ("data_valid","universe","cap_30_200","open_count_lt3","prior30_up","prior7_clean","d2_close_above_h1","d3_close_le_d2","shadow_shortening","share_volume_lt2")
            event["first_rejection"] = next((x for x in filters if not f[x]), None)
            if event["first_rejection"]:
                continue
            event["plans"] = {}
            for mode, low_anchor in (("d1_full_range",b1["low"]),("d1_previous_close",bars[30]["close"])):
                h = b1["high"]
                lo,hi = h-0.8*(h-low_anchor),h-0.6*(h-low_anchor)
                plan = dict(zone=[lo,hi], stop=b1["low"], status="no_entry")
                event["plans"][mode] = plan
                if h <= low_anchor or b3["low"] <= b1["low"]:
                    plan["status"] = "zero_range_or_structure_broken"
                    continue
                for k in range(34,min(39,len(bars))):
                    b = bars[k]
                    if b["open"] <= b1["low"]:
                        plan["status"] = "structure_broken_before_entry"
                        break
                    entry = b["open"]*1.0005
                    open_at_limit = b["open"] >= rounded_limit(bars[k-1]["close"],rate)-0.0051
                    if lo <= entry <= hi and not open_at_limit:
                        # Only open-time information can authorize this hypothetical fill.
                        gain = 1.05*0.9995*0.9992/1.0003-1
                        risk = 1-b1["low"]*0.9995*0.9992/(entry*1.0003)
                        plan.update(status="simulated", net_planned_rr=gain/risk, kd_2r=gain/risk>=2,
                                    trade=simulate(bars,k,b1["low"],rate))
                        break
                    if b["low"] <= b1["low"]:
                        plan["status"] = "structure_broken_before_entry"
                        break
    save(OUT/"coverage.json",coverage)
    save(OUT/"events.json",events)
    summary = {}
    order = ("data_valid","universe","cap_30_200","open_count_lt3","prior30_up","prior7_clean","d2_close_above_h1","d3_close_le_d2","shadow_shortening","share_volume_lt2")
    for cohort in ("all", "archived_dated", "requested_date_price_correlated"):
        selected = [e for e in events if cohort=="all" or e["cohort"]==cohort]
        stage = selected
        funnel = {"firstboards":len(stage)}
        for key in order:
            stage=[e for e in stage if e["flags"].get(key)]
            funnel[key]=len(stage)
        stats = {"funnel":funnel}
        for mode in ("shape_control","d1_full_range","d1_previous_close","d1_full_range_kd2r","d1_previous_close_kd2r"):
            trades=[]
            for e in selected:
                plan=e.get("plans",{}).get(mode.replace("_kd2r",""),{})
                t=e.get(mode) if mode=="shape_control" else plan.get("trade")
                if mode.endswith("_kd2r") and not plan.get("kd_2r"):
                    continue
                if t and t["status"]=="closed":trades.append(t)
            stats[mode]=dict(n=len(trades),wins=sum(t["net_return"]>0 for t in trades),
                             mean_net_return=sum(t["net_return"] for t in trades)/len(trades) if trades else None,
                             target_exits=sum(t["reason"] in ("target","gap_target") for t in trades),
                             full_touch_window_n=sum(t["touch_window_complete"] for t in trades),
                             raw_touch_counts={str(p):sum(t["touches"][str(p)] is True for t in trades if t["touch_window_complete"]) for p in (0.05,0.06,0.08,0.1)})
        summary[cohort]=stats
    save(OUT/"summary.json",summary)
    hashes={str(p.relative_to(OUT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(OUT.rglob('*.json')) if p.name!='hashes.json'}
    save(OUT/"hashes.json",hashes)
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("collect","analyze"))
    args=parser.parse_args()
    collect() if args.mode=="collect" else analyze()
