"""Paper trading for KD's stock selector.

This module only simulates trades. It never touches real accounts.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from stock_selector.models import Candidate
from stock_selector.risk import calculate_position_size

DEFAULT_CAPITAL = 100_000.0
SMALL_ACCOUNT_CAPITAL = 50_000.0
KD_20K_CAPITAL = 20_000.0
SINGLE_STOCK_EXPOSURE_LIMIT = 10.0
TOTAL_EXPOSURE_LIMIT = 40.0
SMALL_333_MAX_PRICE = 15.0
SMALL_333_TOTAL_EXPOSURE = 20_000.0
SMALL_333_MAX_LOTS_PER_STOCK = 3


@dataclass
class SimPosition:
    code: str
    name: str
    sector: str
    shares: int
    avg_price: float
    stop_price: float
    opened_at: str
    last_price: float | None = None

    @property
    def market_value(self) -> float:
        return round(self.shares * (self.last_price or self.avg_price), 2)

    @property
    def unrealized_pnl(self) -> float:
        return round(((self.last_price or self.avg_price) - self.avg_price) * self.shares, 2)


@dataclass
class SimAccount:
    cash: float = DEFAULT_CAPITAL
    positions: list[SimPosition] = field(default_factory=list)
    last_mark_time: str | None = None

    @property
    def equity(self) -> float:
        return round(self.cash + sum(position.market_value for position in self.positions), 2)

    @property
    def exposure(self) -> float:
        return round(sum(position.market_value for position in self.positions), 2)

    @property
    def exposure_percent(self) -> float:
        if self.equity <= 0:
            return 0.0
        return round(self.exposure / self.equity * 100, 2)

    def has_position(self, code: str) -> bool:
        return any(position.code == code for position in self.positions)

    def to_dict(self) -> dict[str, Any]:
        return {
            "cash": round(self.cash, 2),
            "equity": self.equity,
            "exposure": self.exposure,
            "exposure_percent": self.exposure_percent,
            "last_mark_time": self.last_mark_time,
            "unrealized_pnl": round(sum(position.unrealized_pnl for position in self.positions), 2),
            "positions": [asdict(position) for position in self.positions],
        }

    def has_stale_marks(self, now: datetime | None = None) -> bool:
        """Existing positions must be marked recently before adding risk."""
        if not self.positions:
            return False
        if not self.last_mark_time:
            return True
        try:
            marked_at = datetime.fromisoformat(self.last_mark_time)
        except ValueError:
            return True
        return (now or datetime.now()) - marked_at > timedelta(days=1)


@dataclass(frozen=True)
class MarketContext:
    """Minimum verified market state required for simulated new entries."""

    data_health: str
    market_regime: str
    limit_up_count: int
    limit_down_count: int
    failed_board_rate: float

    def rejection_reason(self) -> str | None:
        if self.data_health != "ok":
            return "市场数据健康度不足，禁止自动模拟买入"
        if self.market_regime in {"retreat", "weak", "unknown"}:
            return "市场处于退潮/弱势，按纪律不新开仓"
        if self.limit_down_count >= self.limit_up_count:
            return "跌停家数不低于涨停家数，短线情绪未修复"
        if self.failed_board_rate >= 35:
            return "炸板率过高，禁止新增隔夜风险"
        return None


@dataclass(frozen=True)
class AutoBuyDecision:
    should_buy: bool
    reason: str
    shares: int = 0
    stop_price: float = 0.0
    position_value: float = 0.0
    target_price: float = 0.0


def evaluate_auto_buy(
    account: SimAccount,
    candidate: Candidate,
    market_context: MarketContext | None = None,
    strategy_validated: bool = False,
) -> AutoBuyDecision:
    if not strategy_validated:
        return AutoBuyDecision(False, "策略尚未通过样本外验证，禁止自动模拟买入")
    if market_context is None:
        return AutoBuyDecision(False, "缺少已验证市场状态，禁止自动模拟买入")
    market_rejection = market_context.rejection_reason()
    if market_rejection:
        return AutoBuyDecision(False, market_rejection)
    if account.has_stale_marks():
        return AutoBuyDecision(False, "现有模拟持仓估值过期，先完成盯市再增加风险")
    if candidate.data_mode != "live":
        return AutoBuyDecision(False, "非实时数据不允许自动模拟买入")
    if candidate.status != "high_certainty_candidate" or candidate.score.total < 85:
        return AutoBuyDecision(False, "未达到高确定性候选标准")
    if account.has_position(candidate.code):
        return AutoBuyDecision(False, "模拟盘已持有该股票")
    if any("追高" in risk or "非实时" in risk for risk in candidate.risks):
        return AutoBuyDecision(False, "风险标签包含追高或非实时")
    if not any("成交量放大" in reason for reason in candidate.reasons):
        return AutoBuyDecision(False, "未满足成交量放大硬标准")
    if not any("板块排名第一" in reason or "板块前三" in reason for reason in candidate.reasons):
        return AutoBuyDecision(False, "未确认板块前排地位")
    if candidate.price <= 0:
        return AutoBuyDecision(False, "价格无效")

    max_position_value = account.equity * SINGLE_STOCK_EXPOSURE_LIMIT / 100
    remaining_total_value = account.equity * TOTAL_EXPOSURE_LIMIT / 100 - account.exposure
    allowed_value = min(max_position_value, remaining_total_value, account.cash)
    shares = int(allowed_value / candidate.price / 100) * 100
    if shares <= 0:
        return AutoBuyDecision(False, "现金或仓位额度不足")

    position_value = round(shares * candidate.price, 2)
    stop_price = round(candidate.price * 0.95, 2)
    target_price = round(candidate.price + 2 * (candidate.price - stop_price), 2)
    return AutoBuyDecision(True, "符合模拟盘自动买入条件", shares, stop_price, position_value, target_price)


def evaluate_kd_20k_buy(
    account: SimAccount,
    candidate: Candidate,
    market_context: MarketContext | None = None,
    strategy_validated: bool = False,
) -> AutoBuyDecision:
    """Evaluate KD's current 20k weekly-goal account.

    This strategy keeps the weekly +10% objective subordinate to risk control:
    no forced trades, no stale data, no weak-regime entries, and position size
    is capped by both planned loss and single-stock exposure.
    """
    if not strategy_validated:
        return AutoBuyDecision(False, "策略尚未通过样本外验证，禁止自动模拟买入")
    if market_context is None:
        return AutoBuyDecision(False, "缺少已验证市场状态，禁止自动模拟买入")
    market_rejection = market_context.rejection_reason()
    if market_rejection:
        return AutoBuyDecision(False, market_rejection)
    if account.has_stale_marks():
        return AutoBuyDecision(False, "现有模拟持仓估值过期，先完成盯市再增加风险")
    if candidate.data_mode != "live":
        return AutoBuyDecision(False, "非实时数据不允许自动模拟买入")
    if candidate.status != "high_certainty_candidate" or candidate.score.total < 85:
        return AutoBuyDecision(False, "未达到高确定性候选标准")
    if account.has_position(candidate.code):
        return AutoBuyDecision(False, "模拟盘已持有该股票")
    if any("追高" in risk or "非实时" in risk or "结构破坏" in risk for risk in candidate.risks):
        return AutoBuyDecision(False, "风险标签包含追高、非实时或结构破坏")
    if candidate.price <= 0:
        return AutoBuyDecision(False, "价格无效")

    stop_price = round(candidate.price * 0.95, 2)
    sizing = calculate_position_size(
        capital=account.equity,
        risk_percent=0.5,
        entry_price=candidate.price,
        stop_price=stop_price,
        max_single_exposure_percent=10,
    )
    shares = sizing.shares
    if shares <= 0:
        return AutoBuyDecision(False, "2万账户按风险和一手限制无法买入")
    if shares * candidate.price > account.cash:
        return AutoBuyDecision(False, "现金不足")

    position_value = round(shares * candidate.price, 2)
    target_price = round(candidate.price + 2 * (candidate.price - stop_price), 2)
    return AutoBuyDecision(
        True,
        f"符合KD 2万账户：计划亏损≤{sizing.max_loss}元，单股暴露≤10%，默认目标按2R执行",
        shares,
        stop_price,
        position_value,
        target_price,
    )


class SimBroker:
    def __init__(self, root: Path | str = Path("data/sim"), strategy: str = "conservative") -> None:
        self.root = Path(root)
        self.strategy = strategy
        self.account_path = self.root / "account.json"
        self.orders_path = self.root / "orders.json"
        self.notifications_path = self.root / "notifications.json"

    def load_account(self) -> SimAccount:
        if not self.account_path.exists():
            if self.strategy == "333-small":
                starting_cash = SMALL_ACCOUNT_CAPITAL
            elif self.strategy == "kd-20k":
                starting_cash = KD_20K_CAPITAL
            else:
                starting_cash = DEFAULT_CAPITAL
            return SimAccount(cash=starting_cash)
        payload = json.loads(self.account_path.read_text(encoding="utf-8"))
        positions = [
            SimPosition(
                code=str(item.get("code") or item.get("ts_code") or ""),
                name=str(item.get("name") or "未知"),
                sector=str(item.get("sector") or "未分类"),
                shares=int(item["shares"]),
                avg_price=float(item["avg_price"]),
                stop_price=float(item.get("stop_price") or item.get("stop_loss") or item.get("structure_stop") or 0),
                opened_at=str(item.get("opened_at") or item.get("entry_time") or ""),
                last_price=float(item.get("last_price") or item.get("avg_price") or 0),
            )
            for item in payload.get("positions", [])
            if item.get("code") or item.get("ts_code")
        ]
        return SimAccount(
            cash=float(payload.get("cash", DEFAULT_CAPITAL)),
            positions=positions,
            last_mark_time=payload.get("last_mark_time"),
        )

    def mark_to_market(self, prices: dict[str, float], marked_at: str | None = None) -> dict[str, Any]:
        """Refresh simulated positions from verified quotes before new risk is added."""
        account = self.load_account()
        updated: list[str] = []
        for position in account.positions:
            price = prices.get(position.code)
            if price is not None and price > 0:
                position.last_price = round(price, 4)
                updated.append(position.code)
        if updated:
            account.last_mark_time = marked_at or datetime.now().isoformat(timespec="seconds")
            self._write_state(account, [], [])
        return {"strategy": self.strategy, "updated": updated, "account": account.to_dict()}

    def apply_candidates(
        self,
        candidates: list[Candidate],
        market_context: MarketContext | None = None,
        strategy_validated: bool = False,
    ) -> dict[str, Any]:
        account = self.load_account()
        orders: list[dict[str, Any]] = []
        notifications: list[dict[str, Any]] = []

        for candidate in candidates:
            if self.strategy == "333-small":
                decision = evaluate_small_333_buy(account, candidate, market_context, strategy_validated)
            elif self.strategy == "kd-20k":
                decision = evaluate_kd_20k_buy(account, candidate, market_context, strategy_validated)
            else:
                decision = evaluate_auto_buy(account, candidate, market_context, strategy_validated)
            if not decision.should_buy:
                continue

            now = datetime.now().isoformat(timespec="seconds")
            position = _merge_or_create_position(account, candidate, decision, now)
            account.cash = round(account.cash - decision.position_value, 2)
            order = {
                "time": now,
                "side": "BUY",
                "mode": "SIMULATED",
                "strategy": self.strategy,
                "code": candidate.code,
                "name": candidate.name,
                "shares": decision.shares,
                "price": candidate.price,
                "position_value": decision.position_value,
                "stop_price": decision.stop_price,
                "target_price": decision.target_price,
                "reason": decision.reason,
            }
            notification = {
                "time": now,
                "level": "info",
                "strategy": self.strategy,
                "title": f"模拟盘自动买入 ({self.strategy})",
                "message": (
                    f"模拟买入 {candidate.name} {candidate.code} "
                    f"{decision.shares} 股，价格 {candidate.price}，"
                    f"结构止损 {decision.stop_price}，2R目标 {decision.target_price}"
                ),
            }
            orders.append(order)
            notifications.append(notification)

        self._write_state(account, orders, notifications)
        return {
            "strategy": self.strategy,
            "account": account.to_dict(),
            "orders": orders,
            "notifications": notifications,
        }

    def payload(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "account": self.load_account().to_dict(),
            "orders": self._read_list(self.orders_path),
            "notifications": self._read_list(self.notifications_path),
        }

    def _write_state(
        self,
        account: SimAccount,
        new_orders: list[dict[str, Any]],
        new_notifications: list[dict[str, Any]],
    ) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        existing_orders = self._read_list(self.orders_path)
        existing_notifications = self._read_list(self.notifications_path)
        self.account_path.write_text(
            json.dumps(account.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.orders_path.write_text(
            json.dumps(existing_orders + new_orders, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.notifications_path.write_text(
            json.dumps(existing_notifications + new_notifications, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _read_list(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            return []
        return payload


def evaluate_small_333_buy(
    account: SimAccount,
    candidate: Candidate,
    market_context: MarketContext | None = None,
    strategy_validated: bool = False,
) -> AutoBuyDecision:
    if not strategy_validated:
        return AutoBuyDecision(False, "策略尚未通过样本外验证，禁止自动模拟买入")
    if market_context is None:
        return AutoBuyDecision(False, "缺少已验证市场状态，禁止自动模拟买入")
    market_rejection = market_context.rejection_reason()
    if market_rejection:
        return AutoBuyDecision(False, market_rejection)
    if candidate.data_mode != "live":
        return AutoBuyDecision(False, "非实时数据不允许自动模拟买入")
    if candidate.status != "high_certainty_candidate" or candidate.score.total < 85:
        return AutoBuyDecision(False, "未达到高确定性候选标准")
    if candidate.price <= 0:
        return AutoBuyDecision(False, "价格无效")
    if candidate.price > SMALL_333_MAX_PRICE:
        return AutoBuyDecision(False, "小资金333不买15元以上股票")
    if any("追高" in risk or "非实时" in risk for risk in candidate.risks):
        return AutoBuyDecision(False, "风险标签包含追高或非实时")

    existing = _find_position(account, candidate.code)
    existing_lots = int(existing.shares / 100) if existing else 0
    if existing_lots >= SMALL_333_MAX_LOTS_PER_STOCK:
        return AutoBuyDecision(False, "该股已完成333三笔")

    next_value = candidate.price * 100
    if account.exposure + next_value > SMALL_333_TOTAL_EXPOSURE:
        return AutoBuyDecision(False, "小资金333总仓超过20000")
    if account.cash < next_value:
        return AutoBuyDecision(False, "现金不足")
    if existing and candidate.price <= existing.avg_price:
        return AutoBuyDecision(False, "333只在盈利确认后加仓")

    stop_price = round(candidate.price * 0.95, 2)
    target_price = round(candidate.price + 2 * (candidate.price - stop_price), 2)
    return AutoBuyDecision(
        True,
        f"符合小资金333第{existing_lots + 1}笔",
        100,
        stop_price,
        round(next_value, 2),
        target_price,
    )


class SimPortfolio:
    def __init__(self, root: Path | str = Path("data/sim")) -> None:
        self.root = Path(root)
        self.brokers = {
            "333-small": SimBroker(self.root / "333-small", strategy="333-small"),
            "conservative": SimBroker(self.root / "conservative", strategy="conservative"),
            "kd-20k": SimBroker(self.root / "kd-20k", strategy="kd-20k"),
        }

    def apply_candidates(
        self,
        candidates: list[Candidate],
        market_context: MarketContext | None = None,
        strategy_validated: bool = False,
    ) -> dict[str, Any]:
        return {
            "accounts": {
                name: broker.apply_candidates(candidates, market_context, strategy_validated)
                for name, broker in self.brokers.items()
            }
        }

    def payload(self) -> dict[str, Any]:
        return {
            "accounts": {
                name: broker.payload()
                for name, broker in self.brokers.items()
            }
        }

    def mark_to_market(self, prices: dict[str, float], marked_at: str | None = None) -> dict[str, Any]:
        return {
            "accounts": {
                name: broker.mark_to_market(prices, marked_at)
                for name, broker in self.brokers.items()
            }
        }


def _find_position(account: SimAccount, code: str) -> SimPosition | None:
    for position in account.positions:
        if position.code == code:
            return position
    return None


def _merge_or_create_position(
    account: SimAccount,
    candidate: Candidate,
    decision: AutoBuyDecision,
    opened_at: str,
) -> SimPosition:
    existing = _find_position(account, candidate.code)
    if existing is None:
        position = SimPosition(
            code=candidate.code,
            name=candidate.name,
            sector=candidate.sector,
            shares=decision.shares,
            avg_price=candidate.price,
            stop_price=decision.stop_price,
            opened_at=opened_at,
            last_price=candidate.price,
        )
        account.positions.append(position)
        return position

    total_value = existing.avg_price * existing.shares + candidate.price * decision.shares
    existing.shares += decision.shares
    existing.avg_price = round(total_value / existing.shares, 4)
    existing.stop_price = max(existing.stop_price, decision.stop_price)
    return existing
