"""Resilient all-A intraday breadth with Tencent as the verified fallback."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from data_sources.tencent_quote_client import fetch_quotes_batched
from data_sources.tushare_client import query_via_curl, rows_from_payload


@dataclass(frozen=True)
class TencentBreadth:
    total: int
    covered: int
    up: int
    down: int
    flat: int
    coverage_complete: bool
    failed_batches: int
    source: str = "Tushare stk_auction + Tencent realtime quotes"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["up_pct"] = round(self.up / self.covered * 100, 2) if self.covered else 0.0
        payload["down_pct"] = round(self.down / self.covered * 100, 2) if self.covered else 0.0
        return payload


def fetch_a_share_breadth_tencent(trade_date: str | None = None) -> TencentBreadth:
    """Return all-A intraday breadth for today's tradable auction universe."""
    date = trade_date or datetime.now().strftime("%Y%m%d")
    rows = rows_from_payload(query_via_curl("stk_auction", {"trade_date": date}, "ts_code"))
    if not rows:
        raise RuntimeError(f"stk_auction returned no tradable symbols for {date}")
    codes = [str(row["ts_code"]) for row in rows if str(row.get("ts_code") or "")]
    quotes, failed_batches = fetch_quotes_batched(codes, batch_size=250)
    valid = [quote for quote in quotes.values() if quote.price > 0 and quote.previous_close > 0]
    up = sum(quote.price > quote.previous_close for quote in valid)
    down = sum(quote.price < quote.previous_close for quote in valid)
    return TencentBreadth(
        total=len(codes),
        covered=len(valid),
        up=up,
        down=down,
        flat=len(valid) - up - down,
        coverage_complete=not failed_batches and len(valid) == len(codes),
        failed_batches=len(failed_batches),
    )
