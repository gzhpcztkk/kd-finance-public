"""Discover intraday candidates and merge them into KD's watchlist."""

from __future__ import annotations

from dataclasses import dataclass
import csv
import subprocess
from typing import Iterable


@dataclass(frozen=True)
class DiscoveredStock:
    code: str
    name: str
    sector: str
    price: float
    amount: float
    turnover_rate: float
    limit_up_count: int = 1
    board: str = "main"


def normalize_a_share_code(raw_code: str) -> str:
    code = raw_code.strip().upper()
    if code.endswith((".SZ", ".SH", ".BJ")):
        return code
    if code.startswith(("60", "68", "90")):
        return f"{code}.SH"
    if code.startswith(("00", "30", "20")):
        return f"{code}.SZ"
    if code.startswith(("8", "4", "9")):
        return f"{code}.BJ"
    return code


def is_real_trade_candidate(stock: DiscoveredStock) -> bool:
    if stock.board in {"star", "bj"}:
        return False
    if stock.price <= 0:
        return False
    if stock.price > 25:
        return False
    if stock.amount < 100_000_000:
        return False
    if stock.turnover_rate < 1:
        return False
    return True


def filter_discovered_stocks(stocks: Iterable[DiscoveredStock], limit: int = 20) -> list[dict[str, str]]:
    filtered: list[DiscoveredStock] = []
    for stock in stocks:
        if is_real_trade_candidate(stock):
            filtered.append(stock)

    filtered.sort(
        key=lambda item: (item.limit_up_count, item.amount, item.turnover_rate),
        reverse=True,
    )
    return [
        {"code": stock.code, "name": stock.name, "sector": stock.sector}
        for stock in filtered[:limit]
    ]


def discover_limit_up_candidates(date: str | None = None, limit: int = 20) -> tuple[list[dict[str, str]], list[str]]:
    command = ["stock-data", "stock_zt_pool"]
    if date:
        command.append(f"date={date}")
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except Exception as exc:
        return [], [f"market discovery unavailable: {str(exc)[:160]}"]

    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or "unknown error"
        return [], [f"market discovery failed: {message[:160]}"]

    stocks = parse_limit_up_csv(result.stdout)
    return filter_discovered_stocks(stocks, limit=limit), []


def parse_limit_up_csv(output: str) -> list[DiscoveredStock]:
    data_lines = [
        line
        for line in output.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if not data_lines:
        return []

    stocks: list[DiscoveredStock] = []
    reader = csv.DictReader(data_lines)
    for row in reader:
        code = normalize_a_share_code(str(row.get("代码", "")))
        if not code:
            continue
        board = "star" if code.startswith("688") else "main"
        stocks.append(
            DiscoveredStock(
                code=code,
                name=str(row.get("名称", "")).strip(),
                sector=str(row.get("所属行业", "")).strip() or "未知",
                price=_float(row.get("最新价")),
                amount=_float(row.get("成交额")),
                turnover_rate=_float(row.get("换手率")),
                limit_up_count=int(_float(row.get("连板数"), 1)),
                board=board,
            )
        )
    return stocks


def _float(value: object, default: float = 0.0) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default
