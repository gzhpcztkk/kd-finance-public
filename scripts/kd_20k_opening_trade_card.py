#!/usr/bin/env python3
"""Generate KD's opening execution cards from a daily playbook.

This is a planning/reporting layer only. It never places real or simulated
orders. The card translates the full-market playbook into explicit buy zones,
stops, targets, sizing, and rejection triggers for KD's 20k weekly-goal account.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from stock_selector.risk import calculate_position_size


def main() -> None:
    parser = argparse.ArgumentParser(description="Build KD 20k opening trade cards.")
    parser.add_argument("--playbook", required=True, help="Daily playbook JSON path.")
    parser.add_argument("--max-cards", type=int, default=5)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    playbook = json.loads(Path(args.playbook).read_text(encoding="utf-8"))
    payload = build_opening_trade_cards(playbook, max_cards=args.max_cards)
    if args.pretty:
        print(render_pretty(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_opening_trade_cards(
    playbook: dict[str, Any],
    *,
    max_cards: int = 5,
) -> dict[str, Any]:
    progress = playbook["weekly_progress"]["progress"]
    risk = playbook["weekly_progress"]["risk_budget"]["next_trade"]
    market = playbook["market_plan"]["market_context"]
    plan = playbook["market_plan"]
    capital = float(progress["current_equity"])
    planned_loss = float(risk["planned_loss_budget"])
    max_position_value = float(risk["max_position_value"])
    rows = select_card_rows(
        plan,
        max_cards=max_cards,
        capital=capital,
        planned_loss=planned_loss,
        max_position_value=max_position_value,
    )

    cards = [
        build_trade_card(
            row,
            market=market,
            capital=capital,
            planned_loss=planned_loss,
            max_position_value=max_position_value,
        )
        for row in rows
    ]
    return {
        "mode": "planning_only",
        "trade_date": playbook["trade_date"],
        "market_gate": market,
        "weekly_target": playbook["weekly_progress"]["weekly_goal"],
        "account_progress": progress,
        "cards": cards,
        "summary": summarize_cards(cards, market),
        "discipline": [
            "先看市场门控，再看个股触发。",
            "只有执行卡状态为可以买入，且盘中触发条件同时满足，才允许出手。",
            "状态为条件买入的票，必须等炸板率和板块承接修复后重算。",
            "状态为不能买的票，即使盘中拉升也不追。",
        ],
    }


def select_card_rows(
    plan: dict[str, Any],
    *,
    max_cards: int,
    capital: float,
    planned_loss: float,
    max_position_value: float,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for bucket in ("main_attack", "backup", "observe_only", "reject"):
        rows = sorted(
            plan.get(bucket) or [],
            key=lambda row: _card_selection_rank(
                row,
                capital=capital,
                planned_loss=planned_loss,
                max_position_value=max_position_value,
            ),
            reverse=True,
        )
        for row in rows:
            if row.get("code") and row["code"] not in {item["code"] for item in selected}:
                selected.append(row)
            if len(selected) >= max_cards:
                return selected
    return selected


def _card_selection_rank(
    row: dict[str, Any],
    *,
    capital: float,
    planned_loss: float,
    max_position_value: float,
) -> tuple[int, int, float, float]:
    """Prefer rows that KD's 20k account can actually size."""
    entry = float(row.get("entry_price") or 0)
    if entry <= 0:
        return (0, 0, 0.0, 0.0)
    stop = round(entry * 0.95, 2)
    sizing = calculate_position_size(
        capital=capital,
        risk_percent=planned_loss / capital * 100,
        entry_price=entry,
        stop_price=stop,
        max_single_exposure_percent=max_position_value / capital * 100,
    )
    affordable = 1 if sizing.shares > 0 else 0
    clean = 1 if not row.get("risks") else 0
    return (
        affordable,
        clean,
        float(row.get("score") or 0),
        float(row.get("amount") or 0),
    )


def build_trade_card(
    row: dict[str, Any],
    *,
    market: dict[str, Any],
    capital: float,
    planned_loss: float,
    max_position_value: float,
) -> dict[str, Any]:
    entry = float(row["entry_price"])
    stop = round(entry * 0.95, 2)
    target_1r = round(entry + (entry - stop), 2)
    target_2r = round(entry + 2 * (entry - stop), 2)
    buy_low = round(entry * 0.985, 2)
    buy_high = round(entry * 1.01, 2)
    status = decide_card_status(row, market, entry=entry, stop=stop, capital=capital)

    sizing = None
    shares = 0
    position_value = 0.0
    planned_risk = 0.0
    if stop > 0 and stop < entry:
        sizing = calculate_position_size(
            capital=capital,
            risk_percent=planned_loss / capital * 100,
            entry_price=entry,
            stop_price=stop,
            max_single_exposure_percent=max_position_value / capital * 100,
        )
        shares = sizing.shares
        position_value = sizing.position_value
        planned_risk = round(shares * (entry - stop), 2)

    if shares <= 0 and status["status"] != "不能买":
        status = {
            "status": "不能买",
            "reason": "2万账户按一手和止损风险计算无法开仓",
        }

    return {
        "code": row["code"],
        "name": row["name"],
        "sector": row.get("sector"),
        "score": row.get("score"),
        "status": status["status"],
        "status_reason": status["reason"],
        "buy_zone": [buy_low, buy_high],
        "trigger": (
            f"竞价不弱于板块，开盘后回踩{buy_low}-{buy_high}区间不破，"
            "重新放量站回分时均价线"
        ),
        "entry_price": entry,
        "stop_price": stop,
        "target_1r": target_1r,
        "target_2r": target_2r,
        "shares": shares,
        "position_value": position_value,
        "planned_risk": planned_risk,
        "reject_if": [
            f"跌破{stop}且不能快速收回",
            "开盘直线冲高超过买入区间上沿仍无回踩，视为追高，放弃",
            "板块前排转弱或炸板率继续高于35%",
            "成交量无法维持放大，分时跌破均价线后无承接",
        ],
        "reasons": row.get("reasons") or [],
        "risks": row.get("risks") or [],
    }


def decide_card_status(
    row: dict[str, Any],
    market: dict[str, Any],
    *,
    entry: float,
    stop: float,
    capital: float,
) -> dict[str, str]:
    if market["data_health"] != "ok":
        return {"status": "不能买", "reason": "市场数据健康度不足"}
    if market["market_regime"] in {"weak", "retreat"} or float(market["failed_board_rate"]) >= 35:
        return {"status": "条件买入", "reason": "当前弱势，只能等情绪修复后盘中重算"}
    if row.get("risks"):
        return {"status": "条件买入", "reason": "个股有风险标签，必须等盘口确认"}
    if float(row.get("score") or 0) < 85:
        return {"status": "不能买", "reason": "OpenClaw分数不足85"}
    if stop <= 0 or stop >= entry:
        return {"status": "不能买", "reason": "止损结构无效"}
    if (entry - stop) * 100 > capital * 0.01:
        return {"status": "不能买", "reason": "一手潜在亏损超过账户1%"}
    return {"status": "可以买入", "reason": "市场和个股硬条件通过，等待触发价"}


def summarize_cards(cards: list[dict[str, Any]], market: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for card in cards:
        counts[card["status"]] = counts.get(card["status"], 0) + 1
    return {
        "can_buy_count": counts.get("可以买入", 0),
        "conditional_count": counts.get("条件买入", 0),
        "reject_count": counts.get("不能买", 0),
        "market_read": (
            f"{market['market_regime']}，涨停{market['limit_up_count']}，"
            f"跌停{market['limit_down_count']}，炸板率{market['failed_board_rate']}%"
        ),
    }


def render_pretty(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        f"KD 2万账户开盘执行卡 {payload['trade_date']}",
        f"市场：{summary['market_read']}",
        (
            f"结论：可以买{summary['can_buy_count']}，条件买入{summary['conditional_count']}，"
            f"不能买{summary['reject_count']}"
        ),
        "",
    ]
    for card in payload["cards"]:
        lines.extend(
            [
                f"{card['name']} {card['code']}：{card['status']}",
                f"- 原因：{card['status_reason']}",
                f"- 买入区间：{card['buy_zone'][0]}-{card['buy_zone'][1]}",
                f"- 触发：{card['trigger']}",
                f"- 止损：{card['stop_price']}；1R：{card['target_1r']}；2R目标：{card['target_2r']}",
                f"- 仓位：{card['shares']}股，约{card['position_value']:.2f}元，计划风险{card['planned_risk']:.2f}元",
                f"- 否决：{'；'.join(card['reject_if'])}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    main()
