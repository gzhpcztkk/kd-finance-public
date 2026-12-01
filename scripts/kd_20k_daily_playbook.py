#!/usr/bin/env python3
"""Generate KD's daily 20k weekly-target trading playbook.

This is a planning/reporting layer. It does not place real or simulated trades.
It combines weekly progress, full-market state, and the execution-plan gate into
a repeatable daily output so the 20k weekly target is reviewed with discipline.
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

from scripts.kd_20k_market_plan import build_full_market_plan
from scripts.kd_20k_weekly_progress import build_progress_report

RULES_PATH = ROOT_DIR / "config" / "trading_rules.json"
DEFAULT_ROOT = ROOT_DIR / "data" / "sim" / "kd-20k"
DEFAULT_OUT_DIR = ROOT_DIR / "outputs" / "kd-20k"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate KD 20k daily playbook.")
    parser.add_argument("--trade-date", required=True, help="YYYYMMDD")
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    parser.add_argument("--rules", default=str(RULES_PATH))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--strategy-validated", action="store_true")
    parser.add_argument("--write", action="store_true", help="Write JSON and Markdown playbook files.")
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    payload = build_daily_playbook(
        trade_date=args.trade_date,
        root=Path(args.root),
        rules_path=Path(args.rules),
        strategy_validated=args.strategy_validated,
    )
    if args.write:
        written = write_playbook(payload, Path(args.out_dir))
        payload["written_files"] = {k: str(v) for k, v in written.items()}

    if args.pretty:
        print(render_markdown(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_daily_playbook(
    *,
    trade_date: str,
    root: Path,
    rules_path: Path,
    strategy_validated: bool,
) -> dict[str, Any]:
    progress = build_progress_report(root, rules_path, as_of=trade_date)
    plan = build_full_market_plan(
        trade_date=trade_date,
        root=root,
        rules_path=rules_path,
        strategy_validated=strategy_validated,
    )
    return {
        "mode": "simulation_planning_only",
        "trade_date": trade_date,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "weekly_progress": progress,
        "market_plan": plan,
        "tomorrow_script": tomorrow_script(plan),
        "post_review_checklist": [
            "是否按计划交易，而不是盘中临时起意？",
            "若赚钱：是模型内利润还是运气？",
            "若亏损：是模型内正常回撤还是违反纪律？",
            "是否记录了数据缺口、错误判断和下一次修正？",
        ],
    }


def tomorrow_script(plan: dict[str, Any]) -> dict[str, Any]:
    market = plan["market_context"]
    main_attack = plan["main_attack"]
    backup = plan["backup"]
    observe = plan["observe_only"]
    reject = plan["reject"]

    if main_attack:
        primary = main_attack[:2]
        return {
            "stance": "可进攻，但只做主攻池触发",
            "stronger_than_strong": [
                _trade_trigger(row, mode="竞价强承接后回踩不破可买") for row in primary
            ],
            "divergence_to_consensus": [
                _trade_trigger(row, mode="分歧回踩结构位不破再买") for row in primary
            ],
            "direct_weakness": [
                "主攻股低开低走、跌破结构止损或板块资金转负，取消买入。",
                "若炸板率继续高于35%，不新增隔夜风险。",
            ],
        }

    if market["market_regime"] in {"weak", "retreat"}:
        watch = observe[:3] or reject[:3]
        return {
            "stance": "退潮/弱势，默认不新开仓",
            "stronger_than_strong": [
                f"{row['name']} {row['code']} 只在板块修复、竞价强承接、回踩不破时重新评估"
                for row in watch
            ],
            "divergence_to_consensus": [
                "盘中若涨停家数扩张、炸板率下降到35%以下，再切回执行计划重算。",
            ],
            "direct_weakness": [
                "继续空仓/轻仓，保留现金，禁止为周10%目标硬买。",
            ],
        }

    watch = observe[:3] or backup[:3] or reject[:3]
    return {
        "stance": "中性观察，等待前排确认",
        "stronger_than_strong": [
            f"{row['name']} {row['code']} 若成为板块前排且量价继续确认，再进入主攻复核"
            for row in watch
        ],
        "divergence_to_consensus": [
            "只做回踩不破，不做直线追涨。",
        ],
        "direct_weakness": [
            "指数和板块转弱则放弃，等待尾盘模型。",
        ],
    }


def write_playbook(payload: dict[str, Any], out_dir: Path) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    date = str(payload["trade_date"])
    json_path = out_dir / f"{date}-playbook.json"
    md_path = out_dir / f"{date}-playbook.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return {"json": json_path, "markdown": md_path}


def render_markdown(payload: dict[str, Any]) -> str:
    progress = payload["weekly_progress"]["progress"]
    account = payload["weekly_progress"]["current_account"]
    risk = payload["weekly_progress"]["risk_budget"]["next_trade"]
    plan = payload["market_plan"]
    market = plan["market_context"]
    full = plan["full_market"]
    daily = full["daily_summary"]

    lines = [
        f"# KD 2万账户每日作战看板 {payload['trade_date']}",
        "",
        "## 1. 周目标",
        f"- 当前权益：{progress['current_equity']:.2f}",
        f"- 周目标权益：{payload['weekly_progress']['weekly_goal']['target_equity']:.2f}",
        f"- 当前收益率：{progress['return_percent']:.2f}%",
        f"- 距离目标：{progress['remaining_profit_to_target']:.2f}",
        f"- 现金：{account['cash']:.2f}，仓位：{account['exposure_percent']:.2f}%",
        f"- 下一笔风险预算：{risk['planned_loss_budget']:.2f}，最大开仓市值：{risk['max_position_value']:.2f}",
        "",
        "## 2. 全市场状态",
        f"- 全A：上涨{daily['up']}，下跌{daily['down']}，平盘{daily['flat']}",
        (
            f"- 扫描覆盖：Tushare全A{daily.get('valid_rows', 0)}只；"
            f"涨停池候选{full.get('limit_pool_candidate_count', 0)}只；"
            f"全A动量候选{full.get('daily_momentum_candidate_count', 0)}只；"
            f"名称行业映射{full.get('stock_basic_mapped_count', 0)}只"
        ),
        f"- 强涨：{daily['up_5pct_or_more']}，强跌：{daily['down_5pct_or_more']}",
        f"- 情绪：涨停{market['limit_up_count']}，跌停{market['limit_down_count']}，炸板率{market['failed_board_rate']}%",
        f"- 市场门控：{market['market_regime']} / 数据：{market['data_health']}",
        f"- 强方向：{', '.join(full['strong_industries'][:12]) or '无'}",
        "",
        "## 3. 今日执行结论",
        *_render_bucket("主攻", plan["main_attack"]),
        *_render_bucket("备选", plan["backup"]),
        *_render_bucket("只观察", plan["observe_only"][:5]),
        *_render_bucket("否决", plan["reject"][:5], include_reason=True),
        "",
        "## 4. 明日剧本",
        f"- 姿态：{payload['tomorrow_script']['stance']}",
        "- 强更强：" + _inline_items(payload["tomorrow_script"]["stronger_than_strong"]),
        "- 分歧转一致：" + _inline_items(payload["tomorrow_script"]["divergence_to_consensus"]),
        "- 直接走弱：" + _inline_items(payload["tomorrow_script"]["direct_weakness"]),
        "",
        "## 5. 复盘改进",
        *[f"- {item}" for item in payload["post_review_checklist"]],
    ]
    return "\n".join(lines) + "\n"


def _trade_trigger(row: dict[str, Any], *, mode: str) -> str:
    return (
        f"{row['name']} {row['code']}：{mode}，买入参考{row['entry_price']}，"
        f"止损{row['stop_price']}，2R目标{row['target_price']}"
    )


def _render_bucket(
    title: str,
    rows: list[dict[str, Any]],
    *,
    include_reason: bool = False,
) -> list[str]:
    lines = [f"### {title}"]
    if not rows:
        lines.append("- 无")
        return lines
    for row in rows:
        if row.get("actionable"):
            lines.append(
                f"- {row['name']} {row['code']}：买{row['entry_price']}，"
                f"止损{row['stop_price']}，目标{row['target_price']}，{row['shares']}股"
            )
        else:
            reason = row["reason"] if include_reason else row["category_reason"]
            lines.append(f"- {row['name']} {row['code']}：{reason}，分数{row['score']}")
    return lines


def _inline_items(items: list[str]) -> str:
    if not items:
        return "无"
    return "；".join(items)


if __name__ == "__main__":
    main()
