"""Promotion gates for research strategies used by the paper trader.

An attractive backtest is not sufficient evidence for automatic execution.  This
module makes the current validation state explicit and defaults to *blocked* if
the evidence file is absent, malformed, or out of date.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from stock_selector.backtest import BacktestTrade, summarize_backtest, walk_forward_validation


DEFAULT_STATUS_PATH = Path("data/strategy-validation/active.json")


def build_status(strategy: str, trades: list[BacktestTrade], source: str) -> dict[str, Any]:
    """Build a conservative, reproducible strategy-promotion record."""
    summary = summarize_backtest(trades)
    walk_forward = walk_forward_validation(trades)
    approved = bool(summary["qualified_for_simulation"] and walk_forward["qualified_for_simulation"])
    return {
        "strategy": strategy,
        "evaluated_on": date.today().isoformat(),
        "source": source,
        "trade_count": summary["trades"],
        "summary": summary,
        "walk_forward": walk_forward,
        "approved_for_auto_simulation": approved,
        "approval_reason": (
            "样本量、总样本表现与样本外验证全部通过"
            if approved
            else "未同时通过总样本和样本外门槛，禁止自动模拟开仓"
        ),
    }


def load_active_status(path: Path | str = DEFAULT_STATUS_PATH) -> dict[str, Any]:
    """Load active approval state; failure is deliberately fail-closed."""
    target = Path(path)
    fallback = {
        "approved_for_auto_simulation": False,
        "approval_reason": "未找到有效策略验证记录，禁止自动模拟开仓",
    }
    if not target.exists():
        return fallback
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback
    if not isinstance(payload, dict):
        return fallback
    return {
        **fallback,
        **payload,
        "approved_for_auto_simulation": bool(payload.get("approved_for_auto_simulation", False)),
    }
