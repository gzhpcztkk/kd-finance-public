"""Explainable KD/OpenClaw stock scoring rules."""

from __future__ import annotations

from stock_selector.models import Candidate, MarketRow, ScoreBreakdown


def score_row(row: MarketRow) -> Candidate:
    reasons: list[str] = []
    risks: list[str] = []

    technical = 0
    funds = 0
    sentiment = 0
    news = 10

    if row.first_launch and row.days_from_low <= 12:
        technical += 25
        reasons.append("底部或低位首次启动")
    elif row.days_from_low <= 20:
        technical += 16
        reasons.append("仍处于相对早期结构")
    else:
        risks.append("启动时间偏久，需防追高")

    if row.breakout_confirmed:
        technical += 18
        reasons.append("价格突破有结构确认")
    else:
        risks.append("突破确认不足")

    if row.pullback_shrink:
        technical += 15
        reasons.append("回调缩量")

    if row.low_volume_cluster:
        technical += 12
        reasons.append("出现地量群")

    if row.rise_from_low_pct > 35:
        technical -= 20
        risks.append("低位以来涨幅过大，不符合不追高规则")
    elif row.rise_from_low_pct <= 18:
        technical += 10
        reasons.append("未明显脱离低位")

    if row.volume_ratio >= 3:
        funds += 30
        reasons.append("成交量放大超过 200%")
    elif row.volume_ratio >= 2:
        funds += 24
        reasons.append("成交量放大达到硬标准")
    elif row.volume_ratio >= 1.3:
        funds += 12
        risks.append("量能温和，需继续确认")
    else:
        funds -= 10
        risks.append("量能不足")

    if row.turnover_rate >= 3 and row.amount >= 500_000_000:
        funds += 14
        reasons.append("换手和成交额支持活跃度")
    elif row.amount < 200_000_000:
        funds -= 8
        risks.append("成交额偏低，流动性不足")

    if row.sector_rank == 1:
        sentiment += 28
        reasons.append("板块排名第一，符合龙头优先")
    elif row.sector_rank <= 3:
        sentiment += 18
        reasons.append("板块前三，具备领涨属性")
    else:
        sentiment -= 18
        risks.append("板块排名靠后，可能是跟风")

    if row.data_mode != "live":
        news -= 8
        risks.append("非实时数据，只能作为功能验证或盘后参考")

    technical = _clamp(technical, 0, 30)
    funds = _clamp(funds, 0, 30)
    sentiment = _clamp(sentiment, 0, 20)
    news = _clamp(news, 0, 20)
    total = technical + funds + sentiment + news

    if total >= 85:
        status = "high_certainty_candidate"
        next_validation = "盘中复核板块强度、分时承接、量能持续性和结构止损位。"
    elif total >= 70:
        status = "watch_candidate"
        next_validation = "等待突破后承接确认，避免情绪追高。"
    elif total >= 55:
        status = "needs_verification"
        next_validation = "只观察，不因单一信号行动。"
    else:
        status = "reject"
        next_validation = "放弃或等待重新进入低位放量结构。"

    return Candidate(
        code=row.code,
        name=row.name,
        sector=row.sector,
        price=row.price,
        pct_change=row.pct_change,
        volume_ratio=row.volume_ratio,
        turnover_rate=row.turnover_rate,
        amount=row.amount,
        status=status,
        score=ScoreBreakdown(
            technical=technical,
            funds=funds,
            sentiment=sentiment,
            news=news,
            total=total,
        ),
        reasons=reasons,
        risks=risks,
        next_validation=next_validation,
        source=row.source,
        data_mode=row.data_mode,
        timestamp=row.timestamp,
    )


def rank_candidates(rows: list[MarketRow]) -> list[Candidate]:
    candidates = [score_row(row) for row in rows]
    return sorted(
        candidates,
        key=lambda item: (item.score.total, item.volume_ratio, item.pct_change),
        reverse=True,
    )


def _clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, value))
