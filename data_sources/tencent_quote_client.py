"""Minimal Tencent quote client used only to mark simulated A-share positions."""

from __future__ import annotations

from dataclasses import dataclass
import time

import requests


@dataclass(frozen=True)
class TencentQuote:
    ts_code: str
    name: str
    price: float
    previous_close: float


def to_tencent_symbol(ts_code: str) -> str:
    code, exchange = ts_code.split(".", 1)
    prefix = {"SH": "sh", "SZ": "sz", "BJ": "bj"}.get(exchange.upper())
    if prefix is None:
        raise ValueError(f"unsupported exchange for Tencent quote: {ts_code}")
    return f"{prefix}{code}"


def fetch_quotes(ts_codes: list[str], timeout: float = 5.0) -> dict[str, TencentQuote]:
    """Fetch current quotes without inheriting a local proxy configuration."""
    symbols = [to_tencent_symbol(code) for code in ts_codes]
    if not symbols:
        return {}
    session = requests.Session()
    session.trust_env = False
    response = session.get(
        f"https://qt.gtimg.cn/q={','.join(symbols)}",
        headers={"Referer": "https://gu.qq.com"},
        timeout=timeout,
    )
    response.raise_for_status()
    return parse_quotes(response.text)


def fetch_quotes_batched(
    ts_codes: list[str],
    *,
    batch_size: int = 80,
    timeout: float = 6.0,
    retries: int = 2,
    pause_seconds: float = 0.03,
) -> tuple[dict[str, TencentQuote], list[list[str]]]:
    """Fetch a large A-share universe without oversized Tencent quote URLs.

    Tencent is the fallback for all-A intraday breadth when Eastmoney's quote
    list is blocked by the desktop proxy.  The function deliberately runs in
    small sequential batches: breadth must be complete before it is used in a
    review, so failed batches are returned to the caller instead of hidden.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    quotes: dict[str, TencentQuote] = {}
    failed_batches: list[list[str]] = []
    for start in range(0, len(ts_codes), batch_size):
        batch = ts_codes[start : start + batch_size]
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                quotes.update(fetch_quotes(batch, timeout=timeout))
                last_error = None
                break
            except requests.RequestException as exc:
                last_error = exc
                if attempt < retries:
                    time.sleep(0.25 * (attempt + 1))
        if last_error is not None:
            failed_batches.append(batch)
        if start + batch_size < len(ts_codes):
            time.sleep(pause_seconds)
    return quotes, failed_batches


def parse_quotes(payload: str) -> dict[str, TencentQuote]:
    quotes: dict[str, TencentQuote] = {}
    for line in payload.splitlines():
        if "=" not in line or '"' not in line:
            continue
        symbol = line.split("=", 1)[0].strip().rsplit("_", 1)[-1]
        values = line.split('"', 2)[1].split("~")
        if len(values) < 5:
            continue
        try:
            exchange = {"sh": "SH", "sz": "SZ", "bj": "BJ"}[symbol[:2]]
            quote = TencentQuote(
                ts_code=f"{symbol[2:]}.{exchange}",
                name=values[1],
                price=float(values[3]),
                previous_close=float(values[4]),
            )
        except (KeyError, ValueError):
            continue
        if quote.price > 0:
            quotes[quote.ts_code] = quote
    return quotes
