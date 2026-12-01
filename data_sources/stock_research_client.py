"""Bounded, provenance-aware single-stock research (never places orders).

Run from the workspace: python3 -m data_sources.stock_research_client 002580.SZ
The external stock-data CLI is not patched: slow fetch chains are bypassed.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time as daytime, timedelta
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from typing import Any
from zoneinfo import ZoneInfo

import requests

SHANGHAI = ZoneInfo("Asia/Shanghai")
ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ("quote", "prices", "fund_flow", "industry")
SAFE_ERROR_TYPES = {"ValueError", "KeyError", "TypeError", "RuntimeError", "ConnectionError",
                    "Timeout", "ReadTimeout", "ConnectTimeout", "HTTPError", "JSONDecodeError",
                    "ResearchDataUnavailable"}


class ResearchDataUnavailable(ValueError):
    """Data-source failure with non-secret, controlled attempt labels."""

    def __init__(self, attempts: list[str]):
        super().__init__("No usable fund flow from direct hosts or dated fallback")
        self.attempts = attempts


def _now(now: datetime | None = None) -> datetime:
    value = now or datetime.now(SHANGHAI)
    return value.replace(tzinfo=SHANGHAI) if value.tzinfo is None else value.astimezone(SHANGHAI)


def _symbol(ts_code: str) -> tuple[str, str]:
    if not re.fullmatch(r"\d{6}\.(SZ|SH|BJ)", ts_code):
        raise ValueError("Expected a six-digit exchange-qualified symbol, e.g. 002580.SZ")
    return tuple(ts_code.split("."))


def _number(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("Boolean is not a market number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite market number")
    return result


def _mode(as_of: datetime, now: datetime) -> tuple[str, bool]:
    age = (now - as_of).total_seconds()
    if age < -60:
        raise ValueError("Market timestamp is in the future")
    if as_of.date() != now.date():
        return "historical", True
    if as_of.time() >= daytime(15) and now.time() >= daytime(15):
        return "latest_close", False
    if daytime(11, 30) <= now.time() < daytime(13) and as_of.time() >= daytime(11, 29):
        return "intraday_snapshot", False
    active = now.weekday() < 5 and (
        daytime(9, 30) <= now.time() < daytime(11, 30)
        or daytime(13) <= now.time() < daytime(15)
    )
    return ("live", False) if active and age <= 180 else ("delayed", True)


def _get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(url, params=params, timeout=5)
        response.raise_for_status()
        return response.json()


def parse_fund_flow(row: dict[str, Any], ts_code: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Only accept the Eastmoney ulist/clist schema; never stock/get fields.

    In ulist f62/f184 = main net yuan/percent, f124 = market epoch.
    In stock/get the corresponding net/percent are f137/f193, NOT f62/f184.
    """
    code, _ = _symbol(ts_code)
    if row.get("f12") != code:
        raise ValueError("Wrong stock code or wrong endpoint schema")
    now = _now(now)
    epoch = _number(row.get("f124", 0))
    if epoch <= 0:
        raise ValueError("Missing market timestamp")
    as_of = datetime.fromtimestamp(epoch, SHANGHAI)
    mode, stale = _mode(as_of, now)
    amount, main, large, extra, ratio, price = (
        _number(row[key]) for key in ("f6", "f62", "f72", "f66", "f184", "f2")
    )
    if amount <= 0 or price <= 0 or abs(main) > amount or abs(ratio) > 100:
        raise ValueError("Invalid flow amount/price bounds")
    if abs(main - large - extra) > max(2, abs(main) * 1e-6):
        raise ValueError("Main flow does not equal large plus extra-large")
    if abs(100 * main / amount - ratio) > .03:
        raise ValueError("Net amount and percentage disagree")
    return {
        "ts_code": ts_code, "name": row.get("f14"), "price": price,
        "main_net_yuan": main, "large_net_yuan": large,
        "extra_large_net_yuan": extra, "main_net_pct": ratio,
        "turnover_yuan": amount, "as_of": as_of.isoformat(timespec="seconds"),
        "fetched_at": now.isoformat(timespec="seconds"), "data_mode": mode,
        "stale": stale, "source": "Eastmoney ulist.np", "unit": "CNY",
        "definition": "supplier-classified large + extra-large net; not institutional accounts or CVD",
    }


def fetch_fund_flow(ts_code: str, *, now: datetime | None = None) -> dict[str, Any]:
    code, exchange = _symbol(ts_code)
    params = {
        "secids": f"{1 if exchange == 'SH' else 0}.{code}", "fltt": 2, "invt": 2,
        "fields": "f12,f14,f2,f6,f62,f66,f72,f78,f84,f124,f184",
    }
    warnings = []
    historical = []
    for host in ("push2.eastmoney.com", "82.push2.eastmoney.com"):
        endpoint = f"https://{host}/api/qt/ulist.np/get"
        try:
            payload = _get_json(endpoint, params)
            if payload.get("rc") != 0:
                raise ValueError("Supplier error")
            rows = (payload.get("data") or {}).get("diff") or []
            if isinstance(rows, dict):
                rows = list(rows.values())
            if len(rows) != 1:
                raise ValueError("Expected exactly one flow row")
            result = parse_fund_flow(rows[0], ts_code, now=now)
            if result["stale"]:
                historical.append({**result, "endpoint": endpoint})
                warnings.append(f"{host}: stale snapshot")
                continue
            return {**result, "endpoint": endpoint, "warnings": warnings}
        except (requests.RequestException, ValueError, KeyError, TypeError, OverflowError) as exc:
            warnings.append(f"{host}: {type(exc).__name__}")
    if historical:
        return {**max(historical, key=lambda item: item["as_of"]),
                "latest_session_verified": False,
                "warnings": warnings + ["latest trading session not verified; do not use as current flow"]}
    try:
        result = fetch_daily_fund_flow(ts_code, now=now)
        return {**result, "warnings": warnings + result["warnings"]}
    except Exception as exc:
        # SDK/curl errors may contain private endpoint or credential material.
        error_type = type(exc).__name__
        warnings.append("Tushare moneyflow_dc: " +
                        (error_type if error_type in SAFE_ERROR_TYPES else "RuntimeError"))
    raise ResearchDataUnavailable(warnings)


def fetch_daily_fund_flow(ts_code: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Same supplier's daily series; never substitute it for live order flow."""
    from data_sources.tushare_client import query_via_curl, rows_from_payload

    _symbol(ts_code)
    now = _now(now)
    today = now.strftime("%Y%m%d")
    calendar = rows_from_payload(query_via_curl("trade_cal", {
        "exchange": "SSE", "start_date": (now - timedelta(days=45)).strftime("%Y%m%d"),
        "end_date": today}))
    current = [r for r in calendar if r.get("cal_date") == today]
    if len(current) != 1 or current[0].get("is_open") not in (0, 1):
        raise ValueError("Missing current calendar day")
    completed = [str(r["cal_date"]) for r in calendar if r.get("is_open") == 1
                 and (str(r["cal_date"]) < today or
                      (str(r["cal_date"]) == today and now.time() >= daytime(15)))]
    if not completed:
        raise ValueError("No completed trading session")
    expected = max(completed)
    params = {"ts_code": ts_code, "trade_date": expected}
    with ThreadPoolExecutor(max_workers=2) as pool:
        flow_future = pool.submit(query_via_curl, "moneyflow_dc", params)
        daily_future = pool.submit(query_via_curl, "daily", params)
        flow_rows = rows_from_payload(flow_future.result())
        daily_rows = rows_from_payload(daily_future.result())
    for rows in (flow_rows, daily_rows):
        if len(rows) != 1 or rows[0].get("ts_code") != ts_code or rows[0].get("trade_date") != expected:
            raise ValueError("Daily fallback returned wrong symbol/session or missing data")
    row, daily = flow_rows[0], daily_rows[0]
    main, large, extra = (_number(row[k]) * 10000 for k in
                          ("net_amount", "buy_lg_amount", "buy_elg_amount"))
    amount = _number(daily["amount"]) * 1000  # daily amounts are thousand CNY
    ratio, price = _number(row["net_amount_rate"]), _number(row["close"])
    if amount <= 0 or price <= 0 or abs(main) > amount or abs(ratio) > 100:
        raise ValueError("Invalid daily flow bounds")
    if abs(price - _number(daily["close"])) > .011:
        raise ValueError("Daily flow price disagrees with dated close")
    # DC daily buckets are rounded to .01 ten-thousand CNY (100 yuan).
    if abs(main - large - extra) > 201 or abs(main / amount * 100 - ratio) > .03:
        raise ValueError("Daily flow amount/percentage/buckets disagree")
    intraday = current[0]["is_open"] == 1 and daytime(9, 15) <= now.time() < daytime(15)
    return {
        "ts_code": ts_code, "name": row.get("name"), "price": price,
        "main_net_yuan": main, "large_net_yuan": large, "extra_large_net_yuan": extra,
        "main_net_pct": ratio, "turnover_yuan": amount,
        "as_of": datetime.strptime(expected, "%Y%m%d").date().isoformat(),
        "timestamp_precision": "trade_date", "fetched_at": now.isoformat(timespec="seconds"),
        "data_mode": "historical" if intraday else "latest_close",
        "stale": intraday, "latest_session_verified": not intraday,
        "latest_completed_session_verified": True, "intraday_confirmation_available": False,
        "source": "Eastmoney daily via Tushare moneyflow_dc", "unit": "CNY",
        "definition": "supplier-classified large + extra-large net; not institutional accounts or CVD",
        "warnings": ["daily close only; cannot confirm current-session order flow"],
    }


def fetch_daily_prices(ts_code: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Completed prior-session qfq bars only; no mixed live candle indicators."""
    code, exchange = _symbol(ts_code)
    symbol = exchange.lower() + code
    now = _now(now)
    payload = _get_json("https://ifzq.gtimg.cn/appstock/app/fqkline/get",
                        {"param": f"{symbol},day,,,180,qfq"})
    raw = payload.get("data", {}).get(symbol, {}).get("qfqday")
    if not raw:
        raise ValueError("No verified qfq prices; unadjusted fallback is not equivalent")
    rows = []
    for bar in raw:
        date = datetime.strptime(bar[0], "%Y-%m-%d").date()
        if date > now.date():
            raise ValueError("Future daily bar")
        if date == now.date():
            continue
        open_, close, high, low, volume = map(_number, bar[1:6])
        if low <= 0 or not low <= min(open_, close) <= max(open_, close) <= high or volume < 0:
            raise ValueError("Invalid daily OHLC/volume")
        rows.append(dict(date=bar[0], open=open_, close=close, high=high,
                         low=low, volume_hands=volume))
    if not rows or len({row["date"] for row in rows}) != len(rows):
        raise ValueError("Empty or duplicate daily bars")
    rows.sort(key=lambda row: row["date"])
    return {"ts_code": ts_code, "source": "Tencent fqkline", "adjustment": "qfq",
            "data_mode": "historical", "as_of": rows[-1]["date"],
            "fetched_at": now.isoformat(timespec="seconds"), "rows": rows,
            "note": "Excludes today's candle even after close; completed prior-session indicators only"}


def fetch_industry_snapshot() -> dict[str, Any]:
    from data_sources.fund_flow_client import industry_fund_flow_with_status

    frame, meta = industry_fund_flow_with_status(timeout=4, prefer_dated=True)
    return {"as_of": None, "data_mode": "snapshot_unverified",
            "classification": "Tonghuashun industry", "unit": "亿元", **meta,
            "rows": json.loads(frame.to_json(orient="records", force_ascii=False)),
            "note": "fetched_at is retrieval time; compare only within the reported industry classification"}


def fetch_quote(ts_code: str) -> dict[str, Any]:
    """Prefer the configured provider and reserve time for a dated fallback."""
    code, exchange = _symbol(ts_code)
    try:
        from data_sources.tushare_client import fetch_realtime_quote

        row = fetch_realtime_quote(ts_code, attempts=1, timeout=4)
        low, high, close = (_number(row[key]) for key in ("low", "high", "close"))
        if not 0 < low <= close <= high:
            raise ValueError("Invalid realtime OHLC")
        return {**row, "as_of": None, "data_mode": "snapshot_unverified", "stale": None,
                "volume_unit": "hands", "amount_unit": "CNY"}
    except (ImportError, RuntimeError, ValueError, TypeError, KeyError):
        pass

    symbol = exchange.lower() + code
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(f"https://qt.gtimg.cn/q={symbol}", timeout=5)
        response.raise_for_status()
    match = re.fullmatch(r'v_' + symbol + r'="([^"]*)";', response.content.decode("gbk").strip())
    fields = match[1].split("~") if match else []
    if len(fields) < 38 or fields[2] != code or not re.fullmatch(r"\d{14}", fields[30]):
        raise ValueError("Invalid Tencent identity or timestamp")
    as_of = datetime.strptime(fields[30], "%Y%m%d%H%M%S").replace(tzinfo=SHANGHAI)
    now = _now()
    mode, stale = _mode(as_of, now)
    close, prev, opening, high, low, volume, amount = (
        _number(fields[i]) for i in (3, 4, 5, 33, 34, 36, 37))
    if not (0 < low <= min(opening, close) <= max(opening, close) <= high
            and prev > 0 and volume > 0 and amount >= 0):
        raise ValueError("Invalid Tencent quote")
    return {"ts_code": ts_code, "name": fields[1], "close": close, "pre_close": prev,
            "open": opening, "high": high, "low": low, "vol": volume, "amount": amount * 10000,
            "volume_unit": "hands", "amount_unit": "CNY", "source": "Tencent qt.gtimg.cn",
            "warnings": ["Tushare rt_k unavailable"], "as_of": as_of.isoformat(),
            "fetched_at": now.isoformat(timespec="seconds"), "data_mode": mode, "stale": stale}


def run_bounded(command: list[str], *, timeout: float) -> dict[str, Any]:
    """Kill only our isolated process group on deadline, including curl children."""
    start = time.monotonic()
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, start_new_session=True) as proc:
        try:
            output, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return {"status": "timeout", "timeout_seconds": timeout,
                    "elapsed_seconds": round(time.monotonic() - start, 3)}
        if proc.returncode:
            failure = {"status": "unavailable", "error": "worker_failed", "exit_code": proc.returncode}
            try:
                details = json.loads(output)
                if isinstance(details, dict):
                    if details.get("error_type") in SAFE_ERROR_TYPES:
                        failure["error_type"] = details["error_type"]
                    attempts = details.get("attempts")
                    if isinstance(attempts, list):
                        allowed = {f"{host}: {reason}" for host in
                                   ("push2.eastmoney.com", "82.push2.eastmoney.com", "Tushare moneyflow_dc")
                                   for reason in SAFE_ERROR_TYPES | {"stale snapshot"}}
                        failure["attempts"] = [item for item in attempts
                                               if isinstance(item, str) and item in allowed]
            except (ValueError, TypeError):
                pass
            return failure
        try:
            data = json.loads(output)
            if not isinstance(data, dict):
                raise ValueError("Worker result must be an object")
        except (ValueError, TypeError):
            return {"status": "unavailable", "error": "invalid_worker_payload"}
        return {"status": "ok", "data": data,
                "elapsed_seconds": round(time.monotonic() - start, 3)}


def fetch_snapshot(ts_code: str, *, timeout: float = 18) -> dict[str, Any]:
    _symbol(ts_code)
    if not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError("Component timeout must be between 0 and 60 seconds")
    start = time.monotonic()
    def collect(component: str) -> tuple[str, dict[str, Any]]:
        command = [sys.executable, "-m", "data_sources.stock_research_client",
                   ts_code, "--component", component]
        return component, run_bounded(command, timeout=timeout)
    with ThreadPoolExecutor(max_workers=len(COMPONENTS)) as pool:
        components = dict(pool.map(collect, COMPONENTS))
    return {"ts_code": ts_code, "fetched_at": _now().isoformat(timespec="seconds"),
            "elapsed_seconds": round(time.monotonic() - start, 3), "components": components}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ts_code")
    parser.add_argument("--timeout", type=float, default=18)
    parser.add_argument("--component", choices=COMPONENTS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        _symbol(args.ts_code)
        if args.component == "industry":
            result = fetch_industry_snapshot()
        elif args.component:
            fetch = {"quote": fetch_quote, "prices": fetch_daily_prices, "fund_flow": fetch_fund_flow}[args.component]
            result = fetch(args.ts_code)
        else:
            result = fetch_snapshot(args.ts_code, timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except Exception as exc:
        # Do not publish SDK messages/URLs, which could contain credentials.
        error = {"status": "unavailable", "error_type": type(exc).__name__}
        if isinstance(exc, ResearchDataUnavailable):
            error["attempts"] = exc.attempts
        print(json.dumps(error))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
