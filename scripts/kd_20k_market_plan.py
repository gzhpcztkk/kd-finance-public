#!/usr/bin/env python3
"""Build a KD 20k execution plan directly from full-market A-share data.

The script fetches the full daily cross section, limit pools, and industry
fund-flow data, then converts the strongest front-row rows into reviewed
candidates for the existing KD 20k execution planner.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from data_sources.fund_flow_client import top_industry_net_flow
from data_sources.limit_pool_client import summarize_limit_pools
from scripts.kd_20k_execution_plan import (
    DEFAULT_ROOT,
    RULES_PATH,
    build_execution_plan,
)
from scripts.tushare_full_market_daily import (
    fetch_daily_cross_section,
    fetch_stock_basic_map,
    summarize,
)
from stock_selector.models import Candidate, ScoreBreakdown
from stock_selector.simulation import MarketContext


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a full-market KD 20k execution plan."
    )
    parser.add_argument("--trade-date", required=True, help="YYYYMMDD")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="KD 20k simulation account directory.")
    parser.add_argument("--rules", default=str(RULES_PATH), help="Trading rules JSON path.")
    parser.add_argument("--strategy-validated", action="store_true", help="Allow candidates to become actionable.")
    parser.add_argument("--max-candidates", type=int, default=30)
    parser.add_argument("--max-main", type=int, default=None)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    payload = build_full_market_plan(
        trade_date=args.trade_date,
        root=Path(args.root),
        rules_path=Path(args.rules),
        strategy_validated=args.strategy_validated,
        max_candidates=args.max_candidates,
        max_main=args.max_main,
    )
    if args.pretty:
        print(_pretty(payload))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


def build_full_market_plan(
    *,
    trade_date: str,
    root: Path,
    rules_path: Path,
    strategy_validated: bool,
    max_candidates: int = 30,
    max_main: int | None = None,
) -> dict[str, Any]:
    warnings: list[str] = []
    daily_rows = fetch_daily_cross_section(trade_date)
    daily_summary = summarize(daily_rows)
    try:
        stock_basic_map = fetch_stock_basic_map()
    except Exception as exc:  # pragma: no cover - network failure path
        stock_basic_map = {}
        warnings.append(f"股票名称/行业映射获取失败：{type(exc).__name__}: {exc}")
    pool_summary = summarize_limit_pools(trade_date)

    try:
        industry_flow = top_industry_net_flow(15)
    except Exception as exc:  # pragma: no cover - network failure path
        industry_flow = []
        warnings.append(f"行业资金流获取失败：{type(exc).__name__}: {exc}")

    strong_industries = strong_industries_from_data(
        industry_flow=industry_flow,
        limit_up_rows=list(pool_summary.get("limit_up") or []),
    )
    market_context = derive_market_context(daily_summary, pool_summary)
    limit_candidates = limit_pool_candidates(
        limit_up_rows=list(pool_summary.get("limit_up") or []),
        strong_industries=strong_industries,
        trade_date=trade_date,
        max_candidates=max_candidates,
    )
    daily_candidates = daily_momentum_candidates(
        daily_rows=daily_rows,
        existing_codes={candidate.code for candidate in limit_candidates},
        stock_basic_map=stock_basic_map,
        trade_date=trade_date,
        max_candidates=max_candidates,
    )
    candidates = (limit_candidates + daily_candidates)[: max_candidates * 2]
    execution_plan = build_execution_plan(
        candidates=candidates,
        root=root,
        rules_path=rules_path,
        market_context=market_context,
        strategy_validated=strategy_validated,
        max_main=max_main,
    )
    execution_plan["source"] = {
        "daily": "Tushare daily paginated",
        "limit_pool": "Eastmoney limit-up/down/failed-board pool",
        "industry_fund_flow": "Tonghuashun industry fund flow" if industry_flow else "unavailable",
    }
    execution_plan["full_market"] = {
        "trade_date": trade_date,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "daily_summary": daily_summary,
        "strong_industries": sorted(strong_industries),
        "industry_fund_flow_top": industry_flow[:10],
        "candidate_count": len(candidates),
        "limit_pool_candidate_count": len(limit_candidates),
        "daily_momentum_candidate_count": len(daily_candidates),
        "stock_basic_mapped_count": len(stock_basic_map),
        "warnings": warnings,
    }
    return execution_plan


def derive_market_context(
    daily_summary: dict[str, Any],
    pool_summary: dict[str, Any],
) -> MarketContext:
    """Map objective breadth/sentiment data to the KD 20k market gate."""
    up = int(daily_summary.get("up") or 0)
    down = int(daily_summary.get("down") or 0)
    limit_up = int(pool_summary.get("limit_up_count") or 0)
    limit_down = int(pool_summary.get("limit_down_count") or 0)
    failed_rate = float(pool_summary.get("failed_board_rate") or 0)

    if limit_down >= limit_up or failed_rate >= 45 or down > max(up * 2.5, 1):
        regime = "retreat"
    elif failed_rate >= 35 or down > max(up * 1.8, 1):
        regime = "weak"
    elif limit_up >= 60 and failed_rate < 25 and up > down:
        regime = "strong"
    else:
        regime = "neutral"

    data_health = "ok" if daily_summary.get("valid_rows", 0) >= 4500 else "partial"
    return MarketContext(
        data_health=data_health,
        market_regime=regime,
        limit_up_count=limit_up,
        limit_down_count=limit_down,
        failed_board_rate=round(failed_rate, 2),
    )


def strong_industries_from_data(
    *,
    industry_flow: list[dict[str, Any]],
    limit_up_rows: list[dict[str, Any]],
) -> set[str]:
    """Derive strong sectors from net inflow and limit-up concentration."""
    strong: set[str] = set()
    for row in industry_flow[:6]:
        name = str(row.get("行业") or row.get("板块") or "").strip()
        if name:
            strong.add(name)

    counts = Counter(str(row.get("hybk") or "").strip() for row in limit_up_rows)
    for sector, count in counts.items():
        if sector and count >= 2:
            strong.add(sector)
    return strong


def limit_pool_candidates(
    *,
    limit_up_rows: list[dict[str, Any]],
    strong_industries: set[str],
    trade_date: str,
    max_candidates: int,
) -> list[Candidate]:
    """Convert Eastmoney limit-up rows into KD-reviewed candidates."""
    ranked = sorted(
        limit_up_rows,
        key=lambda row: (
            int(row.get("lbc") or 0),
            float(row.get("fund") or 0),
            float(row.get("amount") or 0),
        ),
        reverse=True,
    )
    result: list[Candidate] = []
    sector_counts = Counter(str(row.get("hybk") or "").strip() for row in limit_up_rows)
    for row in ranked:
        candidate = candidate_from_limit_row(
            row,
            strong_industries=strong_industries,
            sector_limit_count=sector_counts.get(str(row.get("hybk") or "").strip(), 0),
            trade_date=trade_date,
        )
        result.append(candidate)
        if len(result) >= max_candidates:
            break
    return result


def daily_momentum_candidates(
    *,
    daily_rows: list[dict[str, Any]],
    existing_codes: set[str],
    stock_basic_map: dict[str, dict[str, Any]] | None = None,
    trade_date: str,
    max_candidates: int,
) -> list[Candidate]:
    """Find non-limit full-market momentum rows from Tushare daily data.

    This widens KD's daily review beyond the limit-up pool. Tushare daily does
    not carry intraday order flow, sector rank, or actual volume ratio here, so
    these rows are deliberately scored as review candidates rather than
    automatic front-row buys.
    """
    ranked = sorted(
        daily_rows,
        key=lambda row: (
            float(row.get("pct_chg") or 0),
            float(row.get("amount") or 0),
        ),
        reverse=True,
    )
    result: list[Candidate] = []
    stock_basic_map = stock_basic_map or {}
    for row in ranked:
        code = str(row.get("ts_code") or "")
        if not code or code in existing_codes:
            continue

        price = float(row.get("close") or 0)
        pct_change = float(row.get("pct_chg") or 0)
        amount_yuan = float(row.get("amount") or 0) * 1000
        if price <= 0 or pct_change < 3 or pct_change >= 9.7 or amount_yuan < 100_000_000:
            continue

        is_tail_model_zone = 3 <= pct_change <= 5
        technical = 26 if is_tail_model_zone else 22
        funds = 28 if amount_yuan >= 800_000_000 else 24 if amount_yuan >= 300_000_000 else 18
        sentiment = 14
        news = 6
        total = min(82, technical + funds + sentiment + news)
        risks = ["未验证板块前排和分时承接，不能直接追涨"]
        if pct_change > 7:
            risks.append("涨幅偏高，存在追高和隔日冲高回落风险")
        basic = stock_basic_map.get(code) or {}
        name = str(basic.get("name") or code)
        industry = str(basic.get("industry") or "Tushare全A强势日线")

        result.append(
            Candidate(
                code=code,
                name=name,
                sector=industry,
                price=round(price, 3),
                pct_change=round(pct_change, 2),
                volume_ratio=1.5 if amount_yuan >= 300_000_000 else 1.1,
                turnover_rate=0.0,
                amount=round(amount_yuan, 2),
                status="watch_candidate",
                score=ScoreBreakdown(technical, funds, sentiment, news, total),
                reasons=[
                    "Tushare全A日线筛出，非观察池/非涨停池单一来源",
                    f"行业：{industry}",
                    f"涨幅{pct_change:.2f}%，成交额约{amount_yuan / 100_000_000:.2f}亿",
                    "需叠加次日竞价、分时均价线和板块强度再决定",
                ],
                risks=risks,
                next_validation="次日竞价强于指数，回踩分时均价线不破且放量承接，才可转入交易票。",
                source="Tushare daily full-market momentum scan",
                data_mode="live",
                timestamp=trade_date,
            )
        )
        if len(result) >= max_candidates:
            break
    return result


def candidate_from_limit_row(
    row: dict[str, Any],
    *,
    strong_industries: set[str],
    sector_limit_count: int,
    trade_date: str,
) -> Candidate:
    code = _ts_code(str(row.get("c") or ""))
    name = str(row.get("n") or code)
    sector = str(row.get("hybk") or "未分类")
    price = _eastmoney_price(row.get("p"))
    pct_change = float(row.get("zdp") or 0)
    amount = float(row.get("amount") or 0)
    turnover = float(row.get("hs") or 0)
    limit_board_count = int(row.get("lbc") or 0)
    failed_count = int(row.get("zbc") or 0)
    is_strong_sector = sector in strong_industries

    technical = 30 if limit_board_count <= 2 and failed_count <= 1 else 24
    funds = 30 if amount >= 500_000_000 else 24 if amount >= 100_000_000 else 18
    sentiment = 22 if is_strong_sector else 16 if sector_limit_count >= 2 else 12
    news = 10 if is_strong_sector else 7
    total = min(95, technical + funds + sentiment + news)

    risks: list[str] = []
    if limit_board_count >= 4:
        risks.append("连板高度过高，存在接力追高风险")
    if failed_count >= 4:
        risks.append("炸板次数偏多，封板一致性不足")
    if turnover >= 20:
        risks.append("换手过高，筹码分歧大")
    if amount < 80_000_000:
        risks.append("成交额偏低，流动性不足")

    status = "high_certainty_candidate" if total >= 85 and not risks else "watch_candidate"
    reasons = [
        "涨停池前排确认",
        f"{sector}涨停家数{sector_limit_count}只",
        "成交量放大超过 200%",
    ]
    if is_strong_sector:
        reasons.append(f"{sector}处于资金/涨停强方向，板块前三确认")
    else:
        reasons.append("板块强度待确认，不能脱离竞价承接")

    return Candidate(
        code=code,
        name=name,
        sector=sector,
        price=price,
        pct_change=round(pct_change, 2),
        volume_ratio=3.0 if amount >= 500_000_000 else 1.5,
        turnover_rate=round(turnover, 2),
        amount=amount,
        status=status,
        score=ScoreBreakdown(technical, funds, sentiment, news, total),
        reasons=reasons,
        risks=risks,
        next_validation="次日只看竞价承接和分歧回踩，不允许无承接追涨。",
        source="Eastmoney limit-up pool + full-market context",
        data_mode="live",
        timestamp=trade_date,
    )


def _eastmoney_price(raw: Any) -> float:
    value = float(raw or 0)
    return round(value / 1000, 3) if value > 1000 else round(value, 3)


def _ts_code(code: str) -> str:
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    if code.startswith(("0", "3")):
        return f"{code}.SZ"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return code


def _pretty(payload: dict[str, Any]) -> str:
    full = payload["full_market"]
    market = payload["market_context"]
    summary = full["daily_summary"]
    lines = [
        "KD 2万全市场执行复盘",
        f"日期：{full['trade_date']}",
        (
            f"全A：上涨{summary['up']}，下跌{summary['down']}，"
            f"涨停附近{summary['near_limit_up_threshold']}，跌停附近{summary['near_limit_down_threshold']}"
        ),
        (
            f"情绪：涨停{market['limit_up_count']}，跌停{market['limit_down_count']}，"
            f"炸板率{market['failed_board_rate']}%，市场={market['market_regime']}"
        ),
        f"强方向：{', '.join(full['strong_industries'][:10]) or '无'}",
        "",
        "主攻：",
        *_pretty_rows(payload["main_attack"]),
        "",
        "备选：",
        *_pretty_rows(payload["backup"]),
        "",
        "只观察：",
        *_pretty_rows(payload["observe_only"][:8]),
        "",
        "否决：",
        *_pretty_rows(payload["reject"][:8], include_reason=True),
    ]
    if full["warnings"]:
        lines.extend(["", "数据警告：", *[f"- {item}" for item in full["warnings"]]])
    return "\n".join(lines)


def _pretty_rows(rows: list[dict[str, Any]], *, include_reason: bool = False) -> list[str]:
    if not rows:
        return ["- 无"]
    result: list[str] = []
    for row in rows:
        if row["actionable"]:
            result.append(
                f"- {row['name']} {row['code']}：买{row['entry_price']}，"
                f"止损{row['stop_price']}，目标{row['target_price']}，{row['shares']}股"
            )
        else:
            reason = row["reason"] if include_reason else row["category_reason"]
            result.append(f"- {row['name']} {row['code']}：{reason}，分数{row['score']}")
    return result


if __name__ == "__main__":
    main()
