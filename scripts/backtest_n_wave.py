#!/usr/bin/env python3
"""Run the conservative N-wave research backtest on supplied Tushare bars."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from data_sources.tushare_client import pro_bar
from stock_selector.backtest import DailyBar, backtest_n_wave, summarize_backtest, walk_forward_validation
from stock_selector.strategy_validation import build_status


def load_bars(ts_code: str, limit: int) -> list[DailyBar]:
    frame = pro_bar(ts_code=ts_code, limit=limit)
    if frame is None or frame.empty:
        raise RuntimeError(f"no daily bars returned for {ts_code}")
    required = {"trade_date", "open", "high", "low", "close", "pct_chg", "vol"}
    missing = required.difference(frame.columns)
    if missing:
        raise RuntimeError(f"daily bars missing fields: {sorted(missing)}")
    bars = [
        DailyBar(
            str(row.trade_date), float(row.open), float(row.high), float(row.low),
            float(row.close), float(row.pct_chg), float(row.vol),
        )
        for row in frame.itertuples(index=False)
    ]
    return bars


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("codes", nargs="+", help="e.g. 300474.SZ 002156.SZ")
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--output", help="optional JSON output file")
    parser.add_argument("--validation-output", help="optional active strategy validation JSON output")
    args = parser.parse_args()
    results = {}
    aggregate_trades = []
    for code in args.codes:
        bars = load_bars(code, args.limit)
        trades = backtest_n_wave(code, bars)
        aggregate_trades.extend(trades)
        results[code] = {
            "bars_loaded": len(bars),
            "summary": summarize_backtest(trades),
            "walk_forward": walk_forward_validation(trades),
            "trades": [trade.__dict__ for trade in trades],
        }
    output = {
        "strategy": "N_wave_T_plus_1_conservative",
        "universe_size": len(args.codes),
        "aggregate_summary": summarize_backtest(aggregate_trades),
        "aggregate_walk_forward": walk_forward_validation(aggregate_trades),
        "results": results,
    }
    rendered = json.dumps(output, ensure_ascii=False, indent=2)
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered, encoding="utf-8")
    if args.validation_output:
        status = build_status(
            "N_wave_T_plus_1_conservative",
            aggregate_trades,
            source=str(args.output or "stdout"),
        )
        path = Path(args.validation_output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
