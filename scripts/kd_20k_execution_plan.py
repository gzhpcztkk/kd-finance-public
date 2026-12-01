#!/usr/bin/env python3
"""Build KD 20k weekly-goal execution plan from reviewed candidates.

This script does not place trades. It turns already-reviewed candidates into a
clear action board for the 20k simulation account: main attack, backup,
observe-only, and reject.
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

from scripts.kd_20k_daily_check import _candidate_from_dict, _load_list
from scripts.kd_20k_weekly_progress import build_progress_report
from stock_selector.models import Candidate
from stock_selector.simulation import (
    MarketContext,
    SimBroker,
    evaluate_kd_20k_buy,
)

RULES_PATH = ROOT_DIR / "config" / "trading_rules.json"
DEFAULT_ROOT = ROOT_DIR / "data" / "sim" / "kd-20k"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build KD 20k account weekly-goal execution plan."
    )
    parser.add_argument("--candidates", required=True, help="JSON file with candidate list.")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="KD 20k simulation account directory.")
    parser.add_argument("--rules", default=str(RULES_PATH), help="Trading rules JSON path.")
    parser.add_argument("--strategy-validated", action="store_true", help="Allow candidates to become actionable.")
    parser.add_argument("--data-health", default="ok", choices=["ok", "degraded", "partial", "missing"])
    parser.add_argument("--market-regime", default="neutral", choices=["strong", "neutral", "weak", "retreat", "unknown"])
    parser.add_argument("--limit-up-count", type=int, required=True)
    parser.add_argument("--limit-down-count", type=int, required=True)
    parser.add_argument("--failed-board-rate", type=float, required=True)
    parser.add_argument("--max-main", type=int, default=None, help="Override max main-attack candidates.")
    parser.add_argument("--pretty", action="store_true", help="Print concise Chinese execution plan.")
    args = parser.parse_args()

    payload = build_execution_plan(
        candidates=[_candidate_from_dict(item) for item in _load_list(Path(args.candidates))],
        root=Path(args.root),
        rules_path=Path(args.rules),
        market_context=MarketContext(
            data_health=args.data_health,
            market_regime=args.market_regime,
            limit_up_count=args.limit_up_count,
            limit_down_count=args.limit_down_count,
            failed_board_rate=args.failed_board_rate,
        ),
        strategy_validated=args.strategy_validated,
        max_main=args.max_main,
    )
    if args.pretty:
        print(_pretty(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_execution_plan(
    *,
    candidates: list[Candidate],
    root: Path,
    rules_path: Path,
    market_context: MarketContext,
    strategy_validated: bool,
    max_main: int | None = None,
) -> dict[str, Any]:
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    account_rules = rules["accounts"]["kd-20k"]
    max_main_count = int(max_main or account_rules.get("max_new_positions_per_day", 2))

    broker = SimBroker(root, strategy="kd-20k")
    account = broker.load_account()
    progress = build_progress_report(root, rules_path)

    evaluated: list[dict[str, Any]] = []
    for candidate in sorted(
        candidates,
        key=lambda item: (item.score.total, item.volume_ratio, item.amount),
        reverse=True,
    ):
        decision = evaluate_kd_20k_buy(
            account,
            candidate,
            market_context,
            strategy_validated=strategy_validated,
        )
        evaluated.append(_decision_row(candidate, decision))

    main_attack: list[dict[str, Any]] = []
    backup: list[dict[str, Any]] = []
    observe_only: list[dict[str, Any]] = []
    reject: list[dict[str, Any]] = []

    for row in evaluated:
        if row["actionable"] and len(main_attack) < max_main_count:
            row["category_reason"] = "满足KD 2万账户开仓条件，进入主攻池"
            main_attack.append(row)
        elif row["actionable"]:
            row["category_reason"] = "可买但超过每日新开仓上限，列为备选"
            backup.append(row)
        elif _is_full_market_secondary_setup(row):
            row["market_status"] = "observe"
            row["category_reason"] = "全A动量二级候选：只做次日竞价/分时承接确认，不直接追涨"
            observe_only.append(row)
        elif row["score"] >= 70 and row["market_status"] != "reject":
            row["category_reason"] = "分数尚可但买入门槛未过，继续观察"
            observe_only.append(row)
        else:
            row["category_reason"] = "硬条件不足，否决"
            reject.append(row)

    return {
        "mode": "simulation_only",
        "strategy": "kd-20k",
        "account_progress": progress["progress"],
        "risk_budget": progress["risk_budget"],
        "market_context": {
            "data_health": market_context.data_health,
            "market_regime": market_context.market_regime,
            "limit_up_count": market_context.limit_up_count,
            "limit_down_count": market_context.limit_down_count,
            "failed_board_rate": market_context.failed_board_rate,
        },
        "limits": {
            "max_main_attack": max_main_count,
            "min_reward_risk": float(account_rules.get("min_reward_risk", 2.0)),
            "preferred_loss_per_trade": float(account_rules.get("preferred_loss_per_trade", 100)),
            "weekly_target_profit": float(account_rules.get("weekly_target_profit", 2000)),
        },
        "main_attack": main_attack,
        "backup": backup,
        "observe_only": observe_only,
        "reject": reject,
        "discipline": [
            "周盈利10%是目标，不是强迫交易理由。",
            "主攻只取最多2只，且必须有结构止损和2R目标。",
            "弱势或炸板率过高时，宁可无交易。",
        ],
    }


def _is_full_market_secondary_setup(row: dict[str, Any]) -> bool:
    """Keep broad-market momentum ideas visible without calling them buyable."""
    if row.get("source") != "Tushare daily full-market momentum scan":
        return False
    if float(row.get("score") or 0) < 70:
        return False
    if str(row.get("data_mode") or "") != "live":
        return False
    risks = "；".join(str(risk) for risk in row.get("risks", []))
    if "非实时" in risks or "结构破坏" in risks:
        return False
    if float(row.get("entry_price") or 0) <= 0:
        return False
    return True


def _decision_row(candidate: Candidate, decision: Any) -> dict[str, Any]:
    actionable = bool(decision.should_buy)
    risk_per_share = round(candidate.price - decision.stop_price, 4) if actionable else 0.0
    return {
        "code": candidate.code,
        "name": candidate.name,
        "sector": candidate.sector,
        "score": candidate.score.total,
        "entry_price": candidate.price,
        "pct_change": candidate.pct_change,
        "volume_ratio": candidate.volume_ratio,
        "turnover_rate": candidate.turnover_rate,
        "amount": candidate.amount,
        "actionable": actionable,
        "market_status": "buy" if actionable else "reject",
        "reason": decision.reason,
        "shares": decision.shares,
        "position_value": decision.position_value,
        "stop_price": decision.stop_price,
        "risk_per_share": risk_per_share,
        "target_price": decision.target_price,
        "planned_reward_risk": 2.0 if actionable else 0.0,
        "reasons": candidate.reasons,
        "risks": candidate.risks,
        "next_validation": candidate.next_validation,
        "source": candidate.source,
        "data_mode": candidate.data_mode,
    }


def _pretty(payload: dict[str, Any]) -> str:
    progress = payload["account_progress"]
    risk = payload["risk_budget"]["next_trade"]
    market = payload["market_context"]
    lines = [
        "KD 2万周目标执行计划",
        f"当前权益：{progress['current_equity']:.2f}，距离周目标还差：{progress['remaining_profit_to_target']:.2f}",
        (
            "市场状态："
            f"{market['market_regime']}，涨停{market['limit_up_count']}，"
            f"跌停{market['limit_down_count']}，炸板率{market['failed_board_rate']}%"
        ),
        f"下一笔风险预算：{risk['planned_loss_budget']:.2f}，单股最大市值：{risk['max_position_value']:.2f}",
        "",
        "主攻：",
    ]
    lines.extend(_pretty_rows(payload["main_attack"]))
    lines.append("")
    lines.append("备选：")
    lines.extend(_pretty_rows(payload["backup"]))
    lines.append("")
    lines.append("只观察：")
    lines.extend(_pretty_rows(payload["observe_only"][:5]))
    lines.append("")
    lines.append("否决：")
    lines.extend(_pretty_rows(payload["reject"][:5], include_reason=True))
    return "\n".join(lines)


def _pretty_rows(rows: list[dict[str, Any]], *, include_reason: bool = False) -> list[str]:
    if not rows:
        return ["- 无"]
    lines: list[str] = []
    for row in rows:
        if row["actionable"]:
            lines.append(
                f"- {row['name']} {row['code']}：买入价{row['entry_price']}，"
                f"{row['shares']}股，止损{row['stop_price']}，2R目标{row['target_price']}，"
                f"分数{row['score']}"
            )
        else:
            reason = row["reason"] if include_reason else row["category_reason"]
            lines.append(f"- {row['name']} {row['code']}：{reason}，分数{row['score']}")
    return lines


if __name__ == "__main__":
    main()
