"""Position sizing helpers using KD's conservative risk discipline."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from math import floor
from typing import Any


@dataclass(frozen=True)
class PositionSizeResult:
    capital: float
    risk_percent: float
    entry_price: float
    stop_price: float
    max_loss: float
    risk_per_share: float
    shares: int
    position_value: float
    exposure_percent: float
    capped_by_single_stock_rule: bool
    notes: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def calculate_position_size(
    capital: float,
    risk_percent: float,
    entry_price: float,
    stop_price: float,
    max_single_exposure_percent: float = 10,
) -> PositionSizeResult:
    if capital <= 0:
        raise ValueError("capital must be greater than 0")
    if risk_percent <= 0 or risk_percent > 5:
        raise ValueError("risk_percent must be greater than 0 and no more than 5")
    if entry_price <= 0:
        raise ValueError("entry_price must be greater than 0")
    if stop_price <= 0 or stop_price >= entry_price:
        raise ValueError("stop_price must be greater than 0 and lower than entry_price")

    max_loss = capital * risk_percent / 100
    risk_per_share = entry_price - stop_price
    shares_by_loss = floor(max_loss / risk_per_share / 100) * 100
    max_position_value = capital * max_single_exposure_percent / 100
    shares_by_exposure = floor(max_position_value / entry_price / 100) * 100
    shares = max(0, min(shares_by_loss, shares_by_exposure))
    position_value = shares * entry_price
    exposure_percent = position_value / capital * 100
    capped = shares_by_exposure < shares_by_loss

    notes = [
        "默认遵守 KD 保守规则：单股通常不超过 10%，总仓通常不超过 40%，现金缓冲通常不低于 60%。",
        "这里只做风险计算，不构成最终交易决定。",
    ]
    if capped:
        notes.append("结果被单股 10% 暴露上限压低。")
    if shares == 0:
        notes.append("按 100 股一手计算后可买股数为 0，需要降低风险或放弃。")

    return PositionSizeResult(
        capital=capital,
        risk_percent=risk_percent,
        entry_price=entry_price,
        stop_price=stop_price,
        max_loss=round(max_loss, 2),
        risk_per_share=round(risk_per_share, 4),
        shares=shares,
        position_value=round(position_value, 2),
        exposure_percent=round(exposure_percent, 2),
        capped_by_single_stock_rule=capped,
        notes=notes,
    )
