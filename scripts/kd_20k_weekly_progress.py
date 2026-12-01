#!/usr/bin/env python3
"""Track KD's 20k weekly target and risk budget.

This is a simulation/account-planning helper. It does not place orders.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from stock_selector.simulation import SimBroker

RULES_PATH = ROOT_DIR / "config" / "trading_rules.json"
DEFAULT_ROOT = ROOT_DIR / "data" / "sim" / "kd-20k"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Report KD 20k weekly target progress and next-trade risk budget."
    )
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="KD 20k simulation account directory.")
    parser.add_argument("--rules", default=str(RULES_PATH), help="Trading rules JSON path.")
    parser.add_argument("--as-of", default=None, help="Optional timestamp label.")
    parser.add_argument("--entry-price", type=float, default=None, help="Optional candidate entry price.")
    parser.add_argument("--stop-price", type=float, default=None, help="Optional candidate structural stop.")
    parser.add_argument("--pretty", action="store_true", help="Print concise Chinese text instead of JSON.")
    args = parser.parse_args()

    payload = build_progress_report(
        Path(args.root),
        Path(args.rules),
        as_of=args.as_of,
        entry_price=args.entry_price,
        stop_price=args.stop_price,
    )
    if args.pretty:
        print(_pretty(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_progress_report(
    root: Path,
    rules_path: Path,
    *,
    as_of: str | None = None,
    entry_price: float | None = None,
    stop_price: float | None = None,
) -> dict[str, Any]:
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    account_rules = rules["accounts"]["kd-20k"]
    broker = SimBroker(root, strategy="kd-20k")
    account = broker.load_account()

    starting_capital = float(account_rules["capital"])
    target_equity = float(account_rules.get("target_equity") or starting_capital * 1.1)
    weekly_target_profit = float(account_rules.get("weekly_target_profit") or target_equity - starting_capital)
    preferred_loss = float(account_rules.get("preferred_loss_per_trade", 100))
    max_loss = float(account_rules.get("max_loss_per_trade", 200))
    max_daily_loss = float(account_rules.get("max_daily_loss", max_loss))

    equity = account.equity
    realized_plus_unrealized = round(equity - starting_capital, 2)
    return_pct = _pct(realized_plus_unrealized, starting_capital)
    remaining_profit = round(max(0.0, target_equity - equity), 2)
    remaining_pct_of_start = _pct(remaining_profit, starting_capital)
    remaining_pct_of_equity = _pct(remaining_profit, equity)

    open_position_risk = _open_position_risk(account.to_dict().get("positions", []))
    next_trade = _next_trade_budget(
        account_cash=account.cash,
        equity=equity,
        exposure=account.exposure,
        preferred_loss=preferred_loss,
        max_loss=max_loss,
        max_daily_loss=max_daily_loss,
        existing_open_risk=open_position_risk,
        entry_price=entry_price,
        stop_price=stop_price,
    )

    status = "on_track" if equity >= starting_capital else "defense"
    if equity >= target_equity:
        status = "target_reached"
    elif remaining_profit > weekly_target_profit * 0.8 and account.exposure == 0:
        status = "needs_high_quality_setup"

    return {
        "mode": "simulation_only",
        "strategy": "kd-20k",
        "as_of": as_of or datetime.now().isoformat(timespec="seconds"),
        "weekly_goal": {
            "starting_capital": starting_capital,
            "target_equity": target_equity,
            "target_profit": weekly_target_profit,
            "target_return_percent": _pct(weekly_target_profit, starting_capital),
            "rule": account_rules.get("rule", ""),
        },
        "current_account": account.to_dict(),
        "progress": {
            "current_equity": equity,
            "pnl": realized_plus_unrealized,
            "return_percent": return_pct,
            "remaining_profit_to_target": remaining_profit,
            "remaining_percent_of_start": remaining_pct_of_start,
            "remaining_percent_of_current_equity": remaining_pct_of_equity,
            "status": status,
        },
        "risk_budget": {
            "preferred_loss_per_trade": preferred_loss,
            "max_loss_per_trade": max_loss,
            "max_daily_loss": max_daily_loss,
            "open_position_risk_to_stop": open_position_risk,
            "next_trade": next_trade,
        },
        "discipline": [
            "周盈利10%是目标，不是强迫交易理由。",
            "只做OpenClaw通过且计划盈亏比不低于2:1的机会。",
            "亏损后降频，不加码摊平。",
        ],
    }


def _next_trade_budget(
    *,
    account_cash: float,
    equity: float,
    exposure: float,
    preferred_loss: float,
    max_loss: float,
    max_daily_loss: float,
    existing_open_risk: float,
    entry_price: float | None,
    stop_price: float | None,
) -> dict[str, Any]:
    remaining_daily_risk = max(0.0, max_daily_loss - existing_open_risk)
    planned_loss = round(min(preferred_loss, max_loss, remaining_daily_risk), 2)
    max_single_exposure = round(equity * 0.10, 2)
    max_total_exposure = round(equity * 0.40, 2)
    remaining_exposure = round(max(0.0, max_total_exposure - exposure), 2)
    allowed_value = round(max(0.0, min(account_cash, max_single_exposure, remaining_exposure)), 2)
    payload: dict[str, Any] = {
        "planned_loss_budget": planned_loss,
        "max_position_value": allowed_value,
        "requires_reward_risk_at_least": 2.0,
        "can_add_risk": planned_loss > 0 and allowed_value > 0,
    }
    if entry_price is not None and stop_price is not None:
        risk_per_share = round(max(0.0, entry_price - stop_price), 4)
        shares_by_risk = int(planned_loss / risk_per_share / 100) * 100 if risk_per_share else 0
        shares_by_value = int(allowed_value / entry_price / 100) * 100 if entry_price > 0 else 0
        shares = max(0, min(shares_by_risk, shares_by_value))
        target_price = round(entry_price + 2 * risk_per_share, 4) if shares > 0 else 0.0
        payload.update(
            {
                "entry_price": entry_price,
                "stop_price": stop_price,
                "risk_per_share": risk_per_share,
                "max_shares": shares,
                "position_value": round(shares * entry_price, 2),
                "two_r_target_price": target_price,
            }
        )
    return payload


def _open_position_risk(positions: list[dict[str, Any]]) -> float:
    risk = 0.0
    for position in positions:
        shares = int(position.get("shares") or 0)
        price = float(position.get("last_price") or position.get("avg_price") or 0)
        stop = float(position.get("stop_price") or 0)
        risk += max(0.0, price - stop) * shares
    return round(risk, 2)


def _pct(value: float, base: float) -> float:
    if base <= 0:
        return 0.0
    return round(value / base * 100, 2)


def _pretty(payload: dict[str, Any]) -> str:
    progress = payload["progress"]
    account = payload["current_account"]
    next_trade = payload["risk_budget"]["next_trade"]
    lines = [
        f"KD 2万周目标进度：{progress['current_equity']:.2f} / {payload['weekly_goal']['target_equity']:.2f}",
        f"当前收益：{progress['pnl']:.2f}，收益率：{progress['return_percent']:.2f}%",
        f"距离目标还差：{progress['remaining_profit_to_target']:.2f}，还需：{progress['remaining_percent_of_current_equity']:.2f}%",
        f"现金：{account['cash']:.2f}，仓位：{account['exposure_percent']:.2f}%",
        f"下一笔计划亏损预算：{next_trade['planned_loss_budget']:.2f}，最大开仓市值：{next_trade['max_position_value']:.2f}",
        f"状态：{progress['status']}",
    ]
    if "max_shares" in next_trade:
        lines.append(
            "候选股预算："
            f"{next_trade['max_shares']}股，"
            f"2R目标价 {next_trade['two_r_target_price']}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    main()
