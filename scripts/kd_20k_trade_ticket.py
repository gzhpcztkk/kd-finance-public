#!/usr/bin/env python3
"""Export KD's compact trade tickets from opening execution cards.

This is a decision-support report only. It does not place real or simulated
orders. It compresses the OpenClaw/KD execution card into a price-first ticket
that KD can use during the next session.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser(description="Build compact KD 20k trade tickets.")
    parser.add_argument("--cards", required=True, help="Opening-card JSON path.")
    parser.add_argument("--out", help="Optional output Markdown path.")
    parser.add_argument("--include-rejects", action="store_true")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    card_payload = json.loads(Path(args.cards).read_text(encoding="utf-8"))
    payload = build_trade_tickets(card_payload, include_rejects=args.include_rejects)
    text = render_markdown(payload)

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")

    if args.pretty:
        print(text)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_trade_tickets(
    card_payload: dict[str, Any],
    *,
    include_rejects: bool = False,
) -> dict[str, Any]:
    tickets = []
    for card in card_payload["cards"]:
        if card["status"] == "不能买" and not include_rejects:
            continue
        tickets.append(ticket_from_card(card))

    target = target_progress(card_payload)
    total_2r_profit = round(sum(item["potential_profit_2r"] for item in tickets), 2)
    remaining_after_2r = (
        round(target["remaining_profit_to_target"] - total_2r_profit, 2)
        if target["remaining_profit_to_target"] is not None
        else None
    )
    return {
        "mode": "planning_only",
        "trade_date": card_payload["trade_date"],
        "market_gate": card_payload["market_gate"],
        "weekly_target_check": {
            **target,
            "ticket_counted_2r_profit": total_2r_profit,
            "remaining_after_all_tickets_2r": remaining_after_2r,
            "can_reach_weekly_target_with_listed_tickets": (
                remaining_after_2r is not None and remaining_after_2r <= 0
            ),
        },
        "weekly_bridge_plan": weekly_bridge_plan(
            tickets,
            market=card_payload["market_gate"],
            remaining_profit=target["remaining_profit_to_target"],
            remaining_after_2r=remaining_after_2r,
        ),
        "summary": {
            "direct_buy": sum(1 for item in tickets if item["decision"] == "买"),
            "wait_buy": sum(1 for item in tickets if item["decision"] == "等"),
            "reject": sum(1 for item in tickets if item["decision"] == "不买"),
        },
        "tickets": tickets,
        "discipline": [
            "只执行票面价格，不追超过买入区间上沿的直线拉升。",
            "买入后只看结构止损，不补仓摊低成本。",
            "若市场门控仍为退潮，条件买入必须等待盘中复查通过。",
        ],
    }


def weekly_bridge_plan(
    tickets: list[dict[str, Any]],
    *,
    market: dict[str, Any],
    remaining_profit: float | None,
    remaining_after_2r: float | None,
) -> dict[str, Any]:
    best_2r = max((item["potential_profit_2r"] for item in tickets), default=0.0)
    needed = max(float(remaining_after_2r or 0), 0.0)
    trades_needed_at_best_2r = math.ceil(needed / best_2r) if best_2r > 0 else None
    can_press = (
        market.get("market_regime") in {"strong", "repair"}
        and float(market.get("failed_board_rate") or 100) < 30
    )
    action = "寻找新主攻票"
    if remaining_profit is None:
        action = "补齐账户目标字段"
    elif needed <= 0:
        action = "目标可由当前票面覆盖，按执行卡机械执行"
    elif not can_press:
        action = "不放大风险，等待市场修复后再找主攻票"

    return {
        "best_ticket_2r_profit": round(best_2r, 2),
        "remaining_gap_after_listed_tickets": round(needed, 2),
        "extra_trades_needed_at_best_2r": trades_needed_at_best_2r,
        "risk_gate_allows_pressing": can_press,
        "action": action,
    }


def target_progress(card_payload: dict[str, Any]) -> dict[str, Any]:
    weekly_target = card_payload.get("weekly_target") or {}
    progress = card_payload.get("account_progress") or {}
    current_equity = progress.get("current_equity")
    target_equity = weekly_target.get("target_equity")
    remaining = progress.get("remaining_profit_to_target")
    if remaining is None and current_equity is not None and target_equity is not None:
        remaining = float(target_equity) - float(current_equity)
    return {
        "current_equity": round(float(current_equity), 2) if current_equity is not None else None,
        "target_equity": round(float(target_equity), 2) if target_equity is not None else None,
        "remaining_profit_to_target": round(float(remaining), 2) if remaining is not None else None,
    }


def ticket_from_card(card: dict[str, Any]) -> dict[str, Any]:
    decision = {
        "可以买入": "买",
        "条件买入": "等",
        "不能买": "不买",
    }[card["status"]]
    buy_high = float(card["buy_zone"][1])
    shares = int(card["shares"])
    potential_profit_1r = round(max(float(card["target_1r"]) - buy_high, 0) * shares, 2)
    potential_profit_2r = round(max(float(card["target_2r"]) - buy_high, 0) * shares, 2)
    return {
        "decision": decision,
        "status": card["status"],
        "code": card["code"],
        "name": card["name"],
        "buy_low": card["buy_zone"][0],
        "buy_high": buy_high,
        "trigger": card["trigger"],
        "stop": card["stop_price"],
        "target_1r": card["target_1r"],
        "target_2r": card["target_2r"],
        "shares": shares,
        "position_value": round(float(card["position_value"]), 2),
        "planned_risk": round(float(card["planned_risk"]), 2),
        "potential_profit_1r": potential_profit_1r,
        "potential_profit_2r": potential_profit_2r,
        "status_reason": card["status_reason"],
        "reject_if": card["reject_if"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    market = payload["market_gate"]
    summary = payload["summary"]
    target = payload["weekly_target_check"]
    bridge = payload["weekly_bridge_plan"]
    remaining_after = target["remaining_after_all_tickets_2r"]
    target_line = "周目标：缺少账户目标字段，无法计算贡献"
    if target["remaining_profit_to_target"] is not None:
        target_line = (
            f"周目标：当前{target['current_equity']:.2f}，目标{target['target_equity']:.2f}，"
            f"还差{target['remaining_profit_to_target']:.2f}；"
            f"票面全部到2R可贡献{target['ticket_counted_2r_profit']:.2f}，"
            f"之后仍差{max(remaining_after, 0):.2f}"
        )
    lines = [
        f"# KD 2万账户交易票 {payload['trade_date']}",
        "",
        (
            f"市场门控：{market['market_regime']}；涨停{market['limit_up_count']}；"
            f"跌停{market['limit_down_count']}；炸板率{market['failed_board_rate']}%"
        ),
        target_line,
        (
            f"补缺口计划：当前最好2R贡献{bridge['best_ticket_2r_profit']:.2f}；"
            f"剩余缺口{bridge['remaining_gap_after_listed_tickets']:.2f}；"
            f"还需同级别机会{bridge['extra_trades_needed_at_best_2r'] or '无法计算'}笔；"
            f"动作：{bridge['action']}"
        ),
        f"结论：买{summary['direct_buy']}，等{summary['wait_buy']}，不买{summary['reject']}",
        "",
    ]

    if not payload["tickets"]:
        lines.extend(["无模式内交易票。", ""])
    for ticket in payload["tickets"]:
        lines.extend(
            [
                (
                    f"## {ticket['decision']}：{ticket['name']} {ticket['code']}"
                    f"（{ticket['status']}）"
                ),
                f"- 买入价：{ticket['buy_low']}-{ticket['buy_high']}",
                f"- 触发：{ticket['trigger']}",
                f"- 止损：{ticket['stop']}",
                f"- 目标：1R {ticket['target_1r']}；2R {ticket['target_2r']}",
                (
                    f"- 仓位：{ticket['shares']}股，约{ticket['position_value']:.2f}元，"
                    f"计划风险{ticket['planned_risk']:.2f}元"
                ),
                (
                    f"- 周目标贡献：到1R约{ticket['potential_profit_1r']:.2f}元；"
                    f"到2R约{ticket['potential_profit_2r']:.2f}元"
                ),
                f"- 当前判断：{ticket['status_reason']}",
                f"- 否决：{'；'.join(ticket['reject_if'])}",
                "",
            ]
        )

    lines.extend(["纪律：", *[f"- {item}" for item in payload["discipline"]]])
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    main()
