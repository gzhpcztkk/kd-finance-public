"""Market data provider for the stock selector."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from data_sources.tushare_client import get_pro_api, pro_bar
from stock_selector.models import MarketRow

DEFAULT_WATCHLIST = [
    ("000001.SZ", "平安银行", "银行"),
    ("600519.SH", "贵州茅台", "白酒"),
    ("601088.SH", "中国神华", "煤炭"),
    ("600111.SH", "北方稀土", "稀土"),
    ("002594.SZ", "比亚迪", "汽车"),
]


def load_market_rows(watchlist: Iterable[tuple[str, str, str]] | None = None) -> tuple[list[MarketRow], list[str]]:
    warnings: list[str] = []
    selected = list(watchlist or DEFAULT_WATCHLIST)

    try:
        rows = _load_tushare_rows(selected)
        if rows:
            warnings.append("Tushare pro_bar is delayed K-line data and is excluded from automatic simulated entries.")
            return rows, warnings
        warnings.append("Tushare returned no rows; using marked sample data.")
    except Exception as exc:
        warnings.append(f"Live data unavailable: {_safe_error(exc)}. Using marked sample data.")

    return _sample_rows(), warnings


def _load_tushare_rows(watchlist: list[tuple[str, str, str]]) -> list[MarketRow]:
    get_pro_api()
    now = datetime.now().isoformat(timespec="seconds")
    rows: list[MarketRow] = []

    for rank, (code, name, sector) in enumerate(watchlist, start=1):
        bars = pro_bar(ts_code=code, limit=20)
        if bars is None or getattr(bars, "empty", True):
            continue

        latest = bars.iloc[0]
        previous_volume = float(bars["vol"].iloc[1:6].mean()) if len(bars) > 5 else float(latest.get("vol", 0))
        latest_volume = float(latest.get("vol", 0))
        volume_ratio = latest_volume / previous_volume if previous_volume else 0
        close = float(latest.get("close", 0))
        pct_change = float(latest.get("pct_chg", 0))
        low_20 = float(bars["low"].min()) if "low" in bars else close
        rise_from_low_pct = ((close - low_20) / low_20 * 100) if low_20 else 0
        pullback_shrink = latest_volume < previous_volume and pct_change > -2
        low_volume_cluster = len(bars) >= 5 and latest_volume <= float(bars["vol"].iloc[1:6].quantile(0.25))
        first_launch = rise_from_low_pct <= 22 and volume_ratio >= 2
        breakout_confirmed = close >= float(bars["close"].iloc[:10].max()) if "close" in bars else False

        rows.append(
            MarketRow(
                code=code,
                name=name,
                sector=sector,
                price=close,
                pct_change=pct_change,
                volume_ratio=round(volume_ratio, 2),
                turnover_rate=0,
                amount=0,
                days_from_low=rank * 3,
                rise_from_low_pct=round(rise_from_low_pct, 2),
                pullback_shrink=pullback_shrink,
                low_volume_cluster=low_volume_cluster,
                first_launch=first_launch,
                sector_rank=rank,
                breakout_confirmed=breakout_confirmed,
                source="tushare.pro_bar",
                data_mode="delayed",
                timestamp=now,
            )
        )

    return rows


def _sample_rows() -> list[MarketRow]:
    now = datetime.now().isoformat(timespec="seconds")
    return [
        MarketRow("600111.SH", "北方稀土", "稀土", 29.85, 4.2, 3.4, 6.1, 1_480_000_000, 6, 14.5, True, True, True, 1, True, "sample", "sample", now),
        MarketRow("601088.SH", "中国神华", "煤炭", 42.10, 1.8, 2.3, 2.7, 980_000_000, 9, 11.2, True, False, True, 2, True, "sample", "sample", now),
        MarketRow("002594.SZ", "比亚迪", "汽车", 238.60, 5.7, 1.4, 3.2, 2_100_000_000, 28, 46.0, False, False, False, 4, True, "sample", "sample", now),
        MarketRow("000001.SZ", "平安银行", "银行", 11.40, 0.3, 0.8, 0.9, 310_000_000, 15, 8.3, False, True, False, 5, False, "sample", "sample", now),
    ]


def _safe_error(exc: Exception) -> str:
    message = str(exc)
    if "token" in message.lower():
        return "token or endpoint configuration error"
    return message[:180]
