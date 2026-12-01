#!/usr/bin/env python3
"""Audit KD recommendation events with Tushare daily/minute bars.

The ledger is the source of truth. A recommendation only enters win-rate
statistics after its documented trigger occurs. Exits start on T+1.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from data_sources.tushare_client import query_via_curl, rows_from_payload


ROOT = Path(__file__).resolve().parents[1]


def load_ledger(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        for key in ("entry_low", "entry_high", "trigger_price", "stop", "target1", "target2"):
            row[key] = float(row[key])
    return rows


def get_minutes_for_day(row: dict, trade_date: str, start_clock: str = "09:30") -> list[dict]:
    day = datetime.strptime(trade_date, "%Y%m%d").strftime("%Y-%m-%d")
    payload = query_via_curl(
        "stk_mins",
        {
            "ts_code": row["ts_code"],
            "start_date": f"{day} {start_clock}:00",
            "end_date": f"{day} 15:00:00",
            "freq": "1min",
        },
    )
    return sorted(rows_from_payload(payload), key=lambda x: x["trade_time"])


def get_entry_minutes(row: dict) -> list[dict]:
    start_clock = row["signal_at"].split()[1] if row["signal_at"].replace("-", "").startswith(row["activation_date"][:4]) else "09:30"
    signal_day = row["signal_at"].split()[0].replace("-", "")
    if signal_day != row["activation_date"]:
        start_clock = "09:30"
    return get_minutes_for_day(row, row["activation_date"], start_clock)


def find_entry(row: dict, bars: list[dict]) -> tuple[bool, str | None, float | None]:
    mode = row["mode"]
    touched = False
    for bar in bars:
        low, high, close = float(bar["low"]), float(bar["high"]), float(bar["close"])
        overlap = low <= row["entry_high"] and high >= row["entry_low"]
        if mode == "range" and overlap:
            price = min(max(close, row["entry_low"]), row["entry_high"])
            return True, bar["trade_time"], price
        if mode == "breakout" and high >= row["trigger_price"]:
            return True, bar["trade_time"], max(row["trigger_price"], float(bar["open"]))
        if mode == "pullback_reclaim":
            touched = touched or low <= row["entry_high"]
            if touched and close >= row["trigger_price"]:
                return True, bar["trade_time"], max(row["trigger_price"], float(bar["open"]))
    return False, None, None


def get_daily(ts_code: str, end_date: str) -> list[dict]:
    payload = query_via_curl(
        "daily", {"ts_code": ts_code, "start_date": "20260709", "end_date": end_date}
    )
    return sorted(rows_from_payload(payload), key=lambda x: x["trade_date"])


def first_hit(row: dict, sessions: list[dict]) -> tuple[str, str | None, float | None]:
    for bar in sessions:
        day_open = float(bar["open"])
        if day_open <= row["stop"]:
            return "loss", bar["trade_date"], day_open
        if day_open >= row["target1"]:
            return "win", bar["trade_date"], day_open
        hit_stop = float(bar["low"]) <= row["stop"]
        hit_target = float(bar["high"]) >= row["target1"]
        if hit_target and not hit_stop:
            return "win", bar["trade_date"], row["target1"]
        if hit_stop and not hit_target:
            return "loss", bar["trade_date"], row["stop"]
        if hit_stop and hit_target:
            minutes = get_minutes_for_day(row, bar["trade_date"])
            for minute in minutes:
                minute_open = float(minute["open"])
                if minute_open <= row["stop"]:
                    return "loss", bar["trade_date"], minute_open
                if minute_open >= row["target1"]:
                    return "win", bar["trade_date"], minute_open
                minute_stop = float(minute["low"]) <= row["stop"]
                minute_target = float(minute["high"]) >= row["target1"]
                if minute_stop and not minute_target:
                    return "loss", bar["trade_date"], row["stop"]
                if minute_target and not minute_stop:
                    return "win", bar["trade_date"], row["target1"]
                if minute_stop and minute_target:
                    return "same_minute_ambiguous", bar["trade_date"], None
            return "data_gap", bar["trade_date"], None
    return "open", None, None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--end-date", default="20260806", help="Last completed trading date")
    args = parser.parse_args()

    ledger = load_ledger(args.ledger)
    daily = {code: get_daily(code, args.end_date) for code in sorted({r["ts_code"] for r in ledger})}
    output = []
    for row in ledger:
        bars = get_entry_minutes(row)
        triggered, entry_time, entry_price = find_entry(row, bars)
        record = dict(row)
        record.update({"triggered": triggered, "entry_time": entry_time or "", "entry_price": entry_price or ""})
        if not triggered:
            record.update({"outcome_5d": "not_triggered", "exit_date": "", "exit_price": "", "realized_r": "", "ret_1d": "", "ret_3d": "", "ret_5d": "", "mature_5d": False})
            output.append(record)
            continue

        future = [d for d in daily[row["ts_code"]] if d["trade_date"] > row["activation_date"]]
        horizon = future[:5]
        outcome, exit_date, exit_price = first_hit(row, horizon)
        record["outcome_5d"] = outcome
        record["exit_date"] = exit_date or ""
        record["exit_price"] = exit_price or ""
        risk = float(entry_price) - row["stop"]
        record["realized_r"] = round((float(exit_price) - float(entry_price)) / risk, 3) if exit_price is not None and risk > 0 else ""
        for n in (1, 3, 5):
            key = f"ret_{n}d"
            record[key] = round((float(future[n - 1]["close"]) / float(entry_price) - 1) * 100, 3) if len(future) >= n else ""
        record["mature_5d"] = len(future) >= 5
        output.append(record)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(output[0].keys()))
        writer.writeheader()
        writer.writerows(output)

    formal = [r for r in output if r["count_policy"] == "formal"]
    triggered = [r for r in formal if r["triggered"]]
    mature = [r for r in triggered if r["mature_5d"]]
    decided = [r for r in mature if r["outcome_5d"] in {"win", "loss"}]
    all_triggered = [r for r in output if r["triggered"]]
    all_mature = [r for r in all_triggered if r["mature_5d"]]
    all_decided = [r for r in all_mature if r["outcome_5d"] in {"win", "loss"}]
    returns = {}
    for n in (1, 3, 5):
        values = [float(r[f"ret_{n}d"]) for r in triggered if r[f"ret_{n}d"] != ""]
        returns[f"{n}d"] = {
            "n": len(values),
            "positive": sum(value > 0 for value in values),
            "positive_pct": round(sum(value > 0 for value in values) / len(values) * 100, 2) if values else None,
            "mean_pct": round(statistics.mean(values), 2) if values else None,
            "median_pct": round(statistics.median(values), 2) if values else None,
        }
    summary = {
        "ledger_events": len(output),
        "formal_events": len(formal),
        "triggered": len(triggered),
        "trigger_rate_pct": round(len(triggered) / len(formal) * 100, 2) if formal else None,
        "mature_5d": len(mature),
        "decided_target_or_stop": len(decided),
        "wins": sum(r["outcome_5d"] == "win" for r in decided),
        "losses": sum(r["outcome_5d"] == "loss" for r in decided),
        "target_before_stop_win_rate_pct": round(sum(r["outcome_5d"] == "win" for r in decided) / len(decided) * 100, 2) if decided else None,
        "strict_all_including_reversed_signal": {
            "triggered": len(all_triggered),
            "mature_5d": len(all_mature),
            "decided": len(all_decided),
            "wins": sum(r["outcome_5d"] == "win" for r in all_decided),
            "losses": sum(r["outcome_5d"] == "loss" for r in all_decided),
            "target_before_stop_win_rate_pct": round(sum(r["outcome_5d"] == "win" for r in all_decided) / len(all_decided) * 100, 2) if all_decided else None,
            "positive_1d_pct": round(
                sum(float(r["ret_1d"]) > 0 for r in all_triggered if r["ret_1d"] != "")
                / sum(r["ret_1d"] != "" for r in all_triggered)
                * 100,
                2,
            ) if any(r["ret_1d"] != "" for r in all_triggered) else None,
        },
        "returns": returns,
        "by_tier": {},
        "by_mode_1d": {},
    }
    for tier in ("A", "B"):
        xs = [r for r in mature if r["tier"] == tier]
        ds = [r for r in xs if r["outcome_5d"] in {"win", "loss"}]
        summary["by_tier"][tier] = {
            "mature": len(xs),
            "decided": len(ds),
            "wins": sum(r["outcome_5d"] == "win" for r in ds),
            "win_rate_pct": round(sum(r["outcome_5d"] == "win" for r in ds) / len(ds) * 100, 2) if ds else None,
        }
    for mode in sorted({r["mode"] for r in triggered}):
        values = [float(r["ret_1d"]) for r in triggered if r["mode"] == mode and r["ret_1d"] != ""]
        summary["by_mode_1d"][mode] = {
            "n": len(values),
            "positive_pct": round(sum(value > 0 for value in values) / len(values) * 100, 2) if values else None,
            "mean_pct": round(statistics.mean(values), 2) if values else None,
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
