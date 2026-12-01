#!/usr/bin/env python3
"""KD 20k account execution checker.

This tool converts reviewed candidates into explicit simulated-trading
decisions: buy/reject, shares, entry, structural stop, and 2R target.
It never touches a real brokerage account.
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

from stock_selector.models import Candidate, ScoreBreakdown
from stock_selector.simulation import (
    MarketContext,
    SimBroker,
    evaluate_kd_20k_buy,
)


DEFAULT_ROOT = ROOT_DIR / "data" / "sim" / "kd-20k"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate KD's 20k weekly-goal simulated account candidates."
    )
    parser.add_argument("--candidates", required=True, help="JSON file with candidate list.")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="Simulation account directory.")
    parser.add_argument("--execute", action="store_true", help="Write simulated orders if buy rules pass.")
    parser.add_argument("--strategy-validated", action="store_true", help="Allow simulated entries.")
    parser.add_argument("--data-health", default="ok", choices=["ok", "degraded", "partial", "missing"])
    parser.add_argument("--market-regime", default="neutral", choices=["strong", "neutral", "weak", "retreat", "unknown"])
    parser.add_argument("--limit-up-count", type=int, required=True)
    parser.add_argument("--limit-down-count", type=int, required=True)
    parser.add_argument("--failed-board-rate", type=float, required=True)
    args = parser.parse_args()

    broker = SimBroker(Path(args.root), strategy="kd-20k")
    account = broker.load_account()
    market_context = MarketContext(
        data_health=args.data_health,
        market_regime=args.market_regime,
        limit_up_count=args.limit_up_count,
        limit_down_count=args.limit_down_count,
        failed_board_rate=args.failed_board_rate,
    )
    candidates = [_candidate_from_dict(item) for item in _load_list(Path(args.candidates))]
    decisions = []
    for candidate in candidates:
        decision = evaluate_kd_20k_buy(
            account,
            candidate,
            market_context,
            strategy_validated=args.strategy_validated,
        )
        decisions.append(
            {
                "code": candidate.code,
                "name": candidate.name,
                "status": "BUY" if decision.should_buy else "REJECT",
                "reason": decision.reason,
                "entry_price": candidate.price,
                "shares": decision.shares,
                "position_value": decision.position_value,
                "stop_price": decision.stop_price,
                "target_price": decision.target_price,
                "planned_reward_risk": 2.0 if decision.should_buy else 0.0,
                "score": candidate.score.total,
                "risks": candidate.risks,
            }
        )

    execution: dict[str, Any] | None = None
    if args.execute:
        execution = broker.apply_candidates(
            candidates,
            market_context,
            strategy_validated=args.strategy_validated,
        )

    payload = {
        "mode": "simulation_only",
        "executed": args.execute,
        "strategy": "kd-20k",
        "account_before": account.to_dict(),
        "market_context": {
            "data_health": market_context.data_health,
            "market_regime": market_context.market_regime,
            "limit_up_count": market_context.limit_up_count,
            "limit_down_count": market_context.limit_down_count,
            "failed_board_rate": market_context.failed_board_rate,
        },
        "decisions": decisions,
        "execution": execution,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _load_list(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("candidates", [])
    if not isinstance(payload, list):
        raise ValueError("Candidate JSON must be a list or an object with candidates.")
    return [item for item in payload if isinstance(item, dict)]


def _candidate_from_dict(item: dict[str, Any]) -> Candidate:
    score = item.get("score") or {}
    if isinstance(score, int | float):
        score = {"technical": 30, "funds": 30, "sentiment": 20, "news": int(score) - 80, "total": int(score)}
    total = int(score.get("total", item.get("score_total", 0)) or 0)
    return Candidate(
        code=str(item["code"]),
        name=str(item.get("name") or item["code"]),
        sector=str(item.get("sector") or "未分类"),
        price=float(item["price"]),
        pct_change=float(item.get("pct_change", 0)),
        volume_ratio=float(item.get("volume_ratio", 0)),
        turnover_rate=float(item.get("turnover_rate", 0)),
        amount=float(item.get("amount", 0)),
        status=str(item.get("status") or "needs_verification"),
        score=ScoreBreakdown(
            technical=int(score.get("technical", 0) or 0),
            funds=int(score.get("funds", 0) or 0),
            sentiment=int(score.get("sentiment", 0) or 0),
            news=int(score.get("news", max(0, total - 80)) or 0),
            total=total,
        ),
        reasons=list(item.get("reasons") or []),
        risks=list(item.get("risks") or []),
        next_validation=str(item.get("next_validation") or ""),
        source=str(item.get("source") or "manual_review"),
        data_mode=str(item.get("data_mode") or "live"),
        timestamp=str(item.get("timestamp") or ""),
    )


if __name__ == "__main__":
    main()
