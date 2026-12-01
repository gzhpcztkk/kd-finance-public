"""Shared models for the stock selector."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class MarketRow:
    code: str
    name: str
    sector: str
    price: float
    pct_change: float
    volume_ratio: float
    turnover_rate: float
    amount: float
    days_from_low: int
    rise_from_low_pct: float
    pullback_shrink: bool
    low_volume_cluster: bool
    first_launch: bool
    sector_rank: int
    breakout_confirmed: bool
    source: str
    data_mode: str
    timestamp: str


@dataclass(frozen=True)
class ScoreBreakdown:
    technical: int
    funds: int
    sentiment: int
    news: int
    total: int


@dataclass(frozen=True)
class Candidate:
    code: str
    name: str
    sector: str
    price: float
    pct_change: float
    volume_ratio: float
    turnover_rate: float
    amount: float
    status: str
    score: ScoreBreakdown
    reasons: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    next_validation: str = ""
    source: str = ""
    data_mode: str = ""
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScanResult:
    generated_at: str
    data_mode: str
    source: str
    summary: dict[str, Any]
    candidates: list[Candidate]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "data_mode": self.data_mode,
            "source": self.source,
            "summary": self.summary,
            "candidates": [candidate.to_dict() for candidate in self.candidates],
            "warnings": self.warnings,
        }
