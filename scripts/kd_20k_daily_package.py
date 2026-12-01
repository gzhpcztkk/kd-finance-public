#!/usr/bin/env python3
"""Build KD's full daily-to-next-session trading package.

This command is a planning/reporting layer only. It never places real or
simulated orders. It exists so daily review, opening execution cards, and
intraday recheck commands are generated together instead of drifting apart.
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

from scripts.kd_20k_daily_playbook import (
    DEFAULT_OUT_DIR,
    DEFAULT_ROOT,
    RULES_PATH,
    build_daily_playbook,
    write_playbook,
)
from scripts.kd_20k_opening_trade_card import (
    build_opening_trade_cards,
    render_pretty as render_opening_cards,
)
from scripts.kd_20k_trade_ticket import build_trade_tickets, render_markdown as render_tickets


def main() -> None:
    parser = argparse.ArgumentParser(description="Build KD 20k daily trading package.")
    parser.add_argument("--trade-date", required=True, help="YYYYMMDD")
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    parser.add_argument("--rules", default=str(RULES_PATH))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--strategy-validated", action="store_true")
    parser.add_argument("--max-cards", type=int, default=5)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    payload = build_daily_package(
        trade_date=args.trade_date,
        root=Path(args.root),
        rules_path=Path(args.rules),
        strategy_validated=args.strategy_validated,
        max_cards=args.max_cards,
    )
    if args.write:
        written = write_daily_package(payload, Path(args.out_dir))
        payload["written_files"] = {key: str(value) for key, value in written.items()}

    if args.pretty:
        print(render_package_pretty(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_daily_package(
    *,
    trade_date: str,
    root: Path,
    rules_path: Path,
    strategy_validated: bool,
    max_cards: int = 5,
) -> dict[str, Any]:
    playbook = build_daily_playbook(
        trade_date=trade_date,
        root=root,
        rules_path=rules_path,
        strategy_validated=strategy_validated,
    )
    opening_cards = build_opening_trade_cards(playbook, max_cards=max_cards)
    trade_tickets = build_trade_tickets(opening_cards)
    return {
        "mode": "simulation_planning_only",
        "trade_date": trade_date,
        "playbook": playbook,
        "opening_trade_cards": opening_cards,
        "trade_tickets": trade_tickets,
        "next_commands": next_commands(trade_date),
        "discipline": [
            "收盘复盘必须先看全市场，再看观察池。",
            "开盘只执行执行卡，不能盘中临时追未研究标的。",
            "盘中复查必须使用实时源；失败就明确失败，不用旧数据冒充。",
            "为周10%目标服务，但不为目标硬买。",
        ],
    }


def next_commands(trade_date: str) -> dict[str, str]:
    playbook = f"outputs/kd-20k/{trade_date}-playbook.json"
    return {
        "daily_playbook": (
            f"python3 scripts/kd_20k_daily_playbook.py --trade-date {trade_date} "
            "--strategy-validated --write --pretty"
        ),
        "opening_cards": (
            f"python3 scripts/kd_20k_opening_trade_card.py --playbook {playbook} --pretty"
        ),
        "trade_tickets": (
            f"python3 scripts/kd_20k_trade_ticket.py --cards "
            f"outputs/kd-20k/{trade_date}-opening-card.json --pretty"
        ),
        "intraday_recheck": (
            f"python3 scripts/kd_20k_intraday_recheck.py --playbook {playbook} "
            f"--trade-date {trade_date} --strategy-validated --pretty"
        ),
    }


def write_daily_package(payload: dict[str, Any], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    trade_date = str(payload["trade_date"])

    written = write_playbook(payload["playbook"], out_dir)
    card_json = out_dir / f"{trade_date}-opening-card.json"
    card_md = out_dir / f"{trade_date}-opening-card.md"
    package_json = out_dir / f"{trade_date}-daily-package.json"
    package_md = out_dir / f"{trade_date}-daily-package.md"
    ticket_json = out_dir / f"{trade_date}-trade-ticket.json"
    ticket_md = out_dir / f"{trade_date}-trade-ticket.md"

    card_json.write_text(
        json.dumps(payload["opening_trade_cards"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    card_md.write_text(render_opening_cards(payload["opening_trade_cards"]), encoding="utf-8")
    ticket_json.write_text(
        json.dumps(payload["trade_tickets"], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    ticket_md.write_text(render_tickets(payload["trade_tickets"]), encoding="utf-8")
    package_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    package_md.write_text(render_package_pretty(payload), encoding="utf-8")

    return {
        "playbook_json": written["json"],
        "playbook_markdown": written["markdown"],
        "opening_card_json": card_json,
        "opening_card_markdown": card_md,
        "trade_ticket_json": ticket_json,
        "trade_ticket_markdown": ticket_md,
        "daily_package_json": package_json,
        "daily_package_markdown": package_md,
    }


def render_package_pretty(payload: dict[str, Any]) -> str:
    playbook = payload["playbook"]
    progress = playbook["weekly_progress"]["progress"]
    goal = playbook["weekly_progress"]["weekly_goal"]
    market = playbook["market_plan"]["market_context"]
    full_market = playbook["market_plan"]["full_market"]
    daily = full_market["daily_summary"]
    card_summary = payload["opening_trade_cards"]["summary"]
    ticket_summary = payload["trade_tickets"]["summary"]

    lines = [
        f"KD 2万账户每日执行包 {payload['trade_date']}",
        (
            f"周目标：当前{progress['current_equity']:.2f}，目标{goal['target_equity']:.2f}，"
            f"距离周目标{progress['remaining_profit_to_target']:.2f}"
        ),
        (
            f"全市场：上涨{daily['up']}，下跌{daily['down']}，强涨{daily['up_5pct_or_more']}，"
            f"强跌{daily['down_5pct_or_more']}"
        ),
        (
            f"扫描覆盖：Tushare全A{daily.get('valid_rows', 0)}只；"
            f"涨停池候选{full_market.get('limit_pool_candidate_count', 0)}只；"
            f"全A动量候选{full_market.get('daily_momentum_candidate_count', 0)}只；"
            f"名称行业映射{full_market.get('stock_basic_mapped_count', 0)}只"
        ),
        (
            f"情绪：{market['market_regime']}，涨停{market['limit_up_count']}，"
            f"跌停{market['limit_down_count']}，炸板率{market['failed_board_rate']}%"
        ),
        (
            f"开盘执行卡：可以买{card_summary['can_buy_count']}，"
            f"条件买入{card_summary['conditional_count']}，不能买{card_summary['reject_count']}"
        ),
        (
            f"交易票：买{ticket_summary['direct_buy']}，等{ticket_summary['wait_buy']}，"
            f"不买{ticket_summary['reject']}"
        ),
        "",
        "下一步命令：",
        f"- 收盘/盘前复盘：{payload['next_commands']['daily_playbook']}",
        f"- 开盘执行卡：{payload['next_commands']['opening_cards']}",
        f"- 交易票：{payload['next_commands']['trade_tickets']}",
        f"- 盘中复查：{payload['next_commands']['intraday_recheck']}",
        "",
        render_tickets(payload["trade_tickets"]).rstrip(),
        "",
        render_opening_cards(payload["opening_trade_cards"]).rstrip(),
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
