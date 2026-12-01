#!/usr/bin/env python3
"""Recheck a KD 20k playbook during the next trading session.

This script reads the previous playbook, refreshes limit-pool sentiment and
current quotes, then re-runs the KD 20k risk gate. It is simulation/planning
only and never places real trades.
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

from data_sources.limit_pool_client import summarize_limit_pools
from data_sources.tushare_client import fetch_realtime_quote
from scripts.kd_20k_execution_plan import DEFAULT_ROOT, RULES_PATH
from stock_selector.models import Candidate, ScoreBreakdown
from stock_selector.simulation import MarketContext, SimBroker, evaluate_kd_20k_buy


def main() -> None:
    parser = argparse.ArgumentParser(description="Recheck KD 20k playbook intraday.")
    parser.add_argument("--playbook", required=True, help="Playbook JSON path.")
    parser.add_argument("--trade-date", required=True, help="YYYYMMDD for current session.")
    parser.add_argument("--root", default=str(DEFAULT_ROOT))
    parser.add_argument("--strategy-validated", action="store_true")
    parser.add_argument("--max-rows", type=int, default=10)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    playbook = json.loads(Path(args.playbook).read_text(encoding="utf-8"))
    payload = build_intraday_recheck(
        playbook=playbook,
        trade_date=args.trade_date,
        root=Path(args.root),
        strategy_validated=args.strategy_validated,
        max_rows=args.max_rows,
    )
    if args.pretty:
        print(_pretty(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_intraday_recheck(
    *,
    playbook: dict[str, Any],
    trade_date: str,
    root: Path,
    strategy_validated: bool,
    max_rows: int = 10,
    pool_summary: dict[str, Any] | None = None,
    quotes: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pool = pool_summary or summarize_limit_pools(trade_date)
    market_context = derive_intraday_market_context(pool)
    account = SimBroker(root, strategy="kd-20k").load_account()
    rows = extract_recheck_rows(playbook, max_rows=max_rows)

    results: list[dict[str, Any]] = []
    warnings: list[str] = []
    provided_quotes = quotes or {}
    for row in rows:
        code = str(row.get("code") or "")
        try:
            quote = provided_quotes.get(code) or fetch_realtime_quote(code)
            candidate = candidate_from_plan_row(row, quote)
            decision = evaluate_kd_20k_buy(
                account,
                candidate,
                market_context,
                strategy_validated=strategy_validated,
            )
            results.append(_result_row(row, candidate, quote, decision))
        except Exception as exc:  # pragma: no cover - live data failure path
            warnings.append(f"{code} 实时复查失败：{type(exc).__name__}: {exc}")
            results.append(
                {
                    "code": code,
                    "name": row.get("name") or code,
                    "actionable": False,
                    "decision": "实时数据失败，禁止买入",
                }
            )

    return {
        "mode": "simulation_planning_only",
        "trade_date": trade_date,
        "source_playbook_date": playbook.get("trade_date"),
        "market_context": {
            "data_health": market_context.data_health,
            "market_regime": market_context.market_regime,
            "limit_up_count": market_context.limit_up_count,
            "limit_down_count": market_context.limit_down_count,
            "failed_board_rate": market_context.failed_board_rate,
        },
        "recheck_count": len(results),
        "actionable": [item for item in results if item.get("actionable")],
        "blocked": [item for item in results if not item.get("actionable")],
        "warnings": warnings,
        "discipline": [
            "只有情绪门控修复后才允许重新评估买入。",
            "实时价偏离计划买点过大视为追高，禁止买入。",
            "2万账户单笔计划亏损优先控制在100元附近。",
        ],
    }


def derive_intraday_market_context(pool_summary: dict[str, Any]) -> MarketContext:
    limit_up = int(pool_summary.get("limit_up_count") or 0)
    limit_down = int(pool_summary.get("limit_down_count") or 0)
    failed_rate = float(pool_summary.get("failed_board_rate") or 0)
    if limit_down >= limit_up:
        regime = "retreat"
    elif failed_rate >= 35:
        regime = "weak"
    elif limit_up >= 60 and failed_rate < 25:
        regime = "strong"
    else:
        regime = "neutral"
    return MarketContext(
        data_health="ok",
        market_regime=regime,
        limit_up_count=limit_up,
        limit_down_count=limit_down,
        failed_board_rate=round(failed_rate, 2),
    )


def extract_recheck_rows(playbook: dict[str, Any], *, max_rows: int) -> list[dict[str, Any]]:
    plan = playbook["market_plan"]
    ordered: list[dict[str, Any]] = []
    for bucket in ("main_attack", "backup", "observe_only", "reject"):
        ordered.extend(plan.get(bucket) or [])
    dedup: dict[str, dict[str, Any]] = {}
    for row in ordered:
        code = str(row.get("code") or "")
        if code and code not in dedup:
            dedup[code] = row
        if len(dedup) >= max_rows:
            break
    return list(dedup.values())


def candidate_from_plan_row(row: dict[str, Any], quote: dict[str, Any]) -> Candidate:
    current_price = float(quote.get("close") or row.get("entry_price") or 0)
    pre_close = float(quote.get("pre_close") or 0)
    pct_change = round((current_price / pre_close - 1) * 100, 2) if pre_close > 0 else float(row.get("pct_change") or 0)
    entry_price = float(row.get("entry_price") or current_price)
    score_total = int(row.get("score") or 0)
    risks = list(row.get("risks") or [])
    if current_price > entry_price * 1.04:
        risks.append("追高：实时价格偏离计划买点超过4%")

    return Candidate(
        code=str(row.get("code") or quote.get("ts_code") or ""),
        name=str(row.get("name") or quote.get("name") or ""),
        sector=str(row.get("sector") or "未分类"),
        price=current_price,
        pct_change=pct_change,
        volume_ratio=float(row.get("volume_ratio") or 0),
        turnover_rate=float(row.get("turnover_rate") or 0),
        amount=float(quote.get("amount") or row.get("amount") or 0),
        # Keep the original playbook confidence and let the risk gate name the
        # actual blocker, such as chasing after price moves too far from plan.
        status="high_certainty_candidate" if score_total >= 85 else "watch_candidate",
        score=ScoreBreakdown(
            technical=30,
            funds=30,
            sentiment=20,
            news=max(0, score_total - 80),
            total=score_total,
        ),
        reasons=list(row.get("reasons") or []),
        risks=risks,
        next_validation=str(row.get("next_validation") or ""),
        source="playbook intraday recheck + Tushare rt_k",
        data_mode="live",
        timestamp=str(quote.get("fetched_at") or ""),
    )


def _result_row(
    plan_row: dict[str, Any],
    candidate: Candidate,
    quote: dict[str, Any],
    decision: Any,
) -> dict[str, Any]:
    return {
        "code": candidate.code,
        "name": candidate.name,
        "sector": candidate.sector,
        "current_price": candidate.price,
        "plan_entry_price": plan_row.get("entry_price"),
        "pct_change": candidate.pct_change,
        "amount": candidate.amount,
        "score": candidate.score.total,
        "actionable": bool(decision.should_buy),
        "decision": decision.reason,
        "shares": decision.shares,
        "stop_price": decision.stop_price,
        "target_price": decision.target_price,
        "position_value": decision.position_value,
        "risks": candidate.risks,
        "quote_source": quote.get("source"),
        "fetched_at": quote.get("fetched_at"),
    }


def _pretty(payload: dict[str, Any]) -> str:
    market = payload["market_context"]
    lines = [
        "KD 2万盘中复查",
        (
            f"情绪：涨停{market['limit_up_count']}，跌停{market['limit_down_count']}，"
            f"炸板率{market['failed_board_rate']}%，市场={market['market_regime']}"
        ),
        "",
        "可执行：",
        *_pretty_rows(payload["actionable"]),
        "",
        "继续禁止/等待：",
        *_pretty_rows(payload["blocked"][:8], blocked=True),
    ]
    if payload["warnings"]:
        lines.extend(["", "数据警告：", *[f"- {item}" for item in payload["warnings"]]])
    return "\n".join(lines)


def _pretty_rows(rows: list[dict[str, Any]], *, blocked: bool = False) -> list[str]:
    if not rows:
        return ["- 无"]
    result: list[str] = []
    for row in rows:
        if blocked:
            current_price = row.get("current_price")
            price_text = f"{float(current_price):.2f}" if current_price is not None else "未知"
            result.append(f"- {row['name']} {row['code']}：{row['decision']}，现价{price_text}")
        else:
            result.append(
                f"- {row['name']} {row['code']}：现价{float(row['current_price']):.2f}，"
                f"{row['shares']}股，止损{row['stop_price']}，目标{row['target_price']}"
            )
    return result


if __name__ == "__main__":
    main()
