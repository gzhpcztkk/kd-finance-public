#!/usr/bin/env python3
"""Fetch a full A-share daily cross section through paginated Tushare requests."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from data_sources.tushare_client import query_via_curl

DAILY_FIELDS = "ts_code,close,pct_chg,amount"
STOCK_BASIC_FIELDS = "ts_code,name,industry,market,list_date"


def _rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data") or {}
    fields = data.get("fields") or []
    return [dict(zip(fields, item)) for item in data.get("items") or []]


def fetch_daily_cross_section(
    trade_date: str,
    *,
    page_size: int = 1000,
    max_pages: int = 12,
) -> list[dict[str, Any]]:
    """Return all available daily rows, failing loudly on an empty first page."""
    collected: dict[str, dict[str, Any]] = {}
    for page in range(max_pages):
        payload = query_via_curl(
            "daily",
            {
                "trade_date": trade_date,
                "offset": page * page_size,
                "limit": page_size,
            },
            DAILY_FIELDS,
        )
        rows = _rows(payload)
        if page == 0 and not rows:
            raise RuntimeError(f"Tushare daily returned no rows for {trade_date}")
        for row in rows:
            code = str(row.get("ts_code") or "")
            if code:
                collected[code] = row
        if len(rows) < page_size:
            return list(collected.values())
    raise RuntimeError(f"Tushare daily exceeded {max_pages} pages for {trade_date}")


def fetch_stock_basic_map() -> dict[str, dict[str, Any]]:
    """Return a code-keyed A-share name/industry map from Tushare stock_basic."""
    payload = query_via_curl(
        "stock_basic",
        {
            "exchange": "",
            "list_status": "L",
        },
        STOCK_BASIC_FIELDS,
    )
    rows = _rows(payload)
    return {
        str(row.get("ts_code")): row
        for row in rows
        if row.get("ts_code")
    }


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Build a compact, source-labelled market breadth summary."""
    data = list(rows)

    def pct(row: dict[str, Any]) -> float:
        return float(row.get("pct_chg") or 0)

    ranked = sorted(data, key=pct)
    return {
        "valid_rows": len(data),
        "up": sum(pct(row) > 0 for row in data),
        "down": sum(pct(row) < 0 for row in data),
        "flat": sum(pct(row) == 0 for row in data),
        "up_5pct_or_more": sum(pct(row) >= 5 for row in data),
        "down_5pct_or_more": sum(pct(row) <= -5 for row in data),
        "near_limit_up_threshold": sum(pct(row) >= 9.8 for row in data),
        "near_limit_down_threshold": sum(pct(row) <= -9.8 for row in data),
        "top_codes": [
            {"ts_code": row["ts_code"], "pct_chg": pct(row)}
            for row in ranked[-10:][::-1]
        ],
        "bottom_codes": [
            {"ts_code": row["ts_code"], "pct_chg": pct(row)} for row in ranked[:10]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trade-date", required=True, help="YYYYMMDD")
    parser.add_argument("--page-size", type=int, default=1000)
    args = parser.parse_args()

    rows = fetch_daily_cross_section(args.trade_date, page_size=args.page_size)
    print(
        json.dumps(
            {
                "source": "Tushare daily paginated",
                "trade_date": args.trade_date,
                "summary": summarize(rows),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
