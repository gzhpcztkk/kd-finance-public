"""Conservative daily-bar validation for KD's N-wave setup.

This is a research backtest, not an execution engine.  It deliberately avoids
same-day exits after entry because A-share cash equity is T+1.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class DailyBar:
    trade_date: str
    open: float
    high: float
    low: float
    close: float
    pct_chg: float
    vol: float


@dataclass(frozen=True)
class NWaveConfig:
    lookback_limit_days: int = 5
    required_pullback_days: int = 3
    ma_short_days: int = 5
    ma_trend_days: int = 10
    limit_up_threshold: float = 9.8
    stop_loss_percent: float = 0.05
    reward_risk: float = 2.0
    max_hold_days: int = 5
    round_trip_cost_percent: float = 0.002


@dataclass(frozen=True)
class BacktestTrade:
    code: str
    signal_date: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    gross_return_percent: float
    net_return_percent: float
    exit_reason: str
    holding_days: int


def is_n_wave_pullback_signal(bars: list[DailyBar], index: int, config: NWaveConfig = NWaveConfig()) -> bool:
    """KD's defined N-wave pullback: recent limit-up, three down days, 5/10MA position."""
    required = max(config.ma_trend_days, config.lookback_limit_days)
    if index < required - 1:
        return False
    current = bars[index]
    if current.close <= 0:
        return False
    recent = bars[index - config.lookback_limit_days + 1 : index + 1]
    if not any(bar.pct_chg >= config.limit_up_threshold for bar in recent):
        return False
    pullback = bars[index - config.required_pullback_days + 1 : index + 1]
    if len(pullback) != config.required_pullback_days or not all(bar.pct_chg < 0 for bar in pullback):
        return False
    closes = [bar.close for bar in bars[index - config.ma_trend_days + 1 : index + 1]]
    ma_short = sum(closes[-config.ma_short_days :]) / config.ma_short_days
    ma_trend = sum(closes) / config.ma_trend_days
    return current.close > ma_trend and current.close < ma_short


def backtest_n_wave(code: str, bars: Iterable[DailyBar], config: NWaveConfig = NWaveConfig()) -> list[BacktestTrade]:
    """Backtest a signal without look-ahead and with conservative intraday ambiguity handling."""
    rows = sorted(list(bars), key=lambda row: row.trade_date)
    trades: list[BacktestTrade] = []
    index = config.ma_trend_days - 1
    while index < len(rows) - 1:
        if not is_n_wave_pullback_signal(rows, index, config):
            index += 1
            continue

        signal = rows[index]
        entry_index = index + 1
        entry = rows[entry_index]
        if entry.open <= 0:
            index += 1
            continue
        entry_price = entry.open
        stop_price = entry_price * (1 - config.stop_loss_percent)
        target_price = entry_price * (1 + config.stop_loss_percent * config.reward_risk)
        exit_index = min(entry_index + config.max_hold_days, len(rows) - 1)
        exit_price = rows[exit_index].close
        exit_reason = "time_exit"

        # The entry day cannot be sold under A-share T+1. Subsequent bars use
        # stop-first handling when both stop and target are touched intraday.
        for candidate_index in range(entry_index + 1, min(entry_index + config.max_hold_days, len(rows) - 1) + 1):
            bar = rows[candidate_index]
            if bar.open <= stop_price:
                exit_index, exit_price, exit_reason = candidate_index, bar.open, "gap_stop"
                break
            if bar.low <= stop_price:
                exit_index, exit_price, exit_reason = candidate_index, stop_price, "stop"
                break
            if bar.high >= target_price:
                exit_index, exit_price, exit_reason = candidate_index, target_price, "target"
                break

        gross_return = (exit_price / entry_price - 1) * 100
        net_return = gross_return - config.round_trip_cost_percent * 100
        trades.append(
            BacktestTrade(
                code=code,
                signal_date=signal.trade_date,
                entry_date=entry.trade_date,
                exit_date=rows[exit_index].trade_date,
                entry_price=round(entry_price, 4),
                exit_price=round(exit_price, 4),
                gross_return_percent=round(gross_return, 4),
                net_return_percent=round(net_return, 4),
                exit_reason=exit_reason,
                holding_days=exit_index - entry_index,
            )
        )
        index = exit_index + 1
    return trades


def summarize_backtest(trades: Iterable[BacktestTrade]) -> dict[str, Any]:
    rows = list(trades)
    if not rows:
        return {
            "trades": 0,
            "win_rate_percent": 0.0,
            "average_net_return_percent": 0.0,
            "profit_factor": 0.0,
            "max_drawdown_percent": 0.0,
            "max_consecutive_losses": 0,
            "qualified_for_simulation": False,
            "qualification_reason": "样本为0，不能验证策略",
        }
    returns = [trade.net_return_percent for trade in rows]
    wins = [value for value in returns if value > 0]
    losses = [value for value in returns if value < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = gross_profit / gross_loss if gross_loss else float("inf")
    equity = peak = 100.0
    max_drawdown = 0.0
    consecutive_losses = longest_losses = 0
    for value in returns:
        equity *= 1 + value / 100
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak * 100)
        if value < 0:
            consecutive_losses += 1
            longest_losses = max(longest_losses, consecutive_losses)
        else:
            consecutive_losses = 0
    qualified = len(rows) >= 30 and profit_factor >= 1.2 and sum(returns) > 0 and max_drawdown <= 15
    if len(rows) < 30:
        reason = "样本少于30笔，只能研究观察"
    elif profit_factor < 1.2 or sum(returns) <= 0:
        reason = "期望值不足，禁止升级为模拟主攻"
    elif max_drawdown > 15:
        reason = "最大回撤过大，禁止升级为模拟主攻"
    else:
        reason = "达到基础样本门槛，仍需样本外验证"
    return {
        "trades": len(rows),
        "win_rate_percent": round(len(wins) / len(rows) * 100, 2),
        "average_net_return_percent": round(sum(returns) / len(rows), 4),
        "total_net_return_percent": round(sum(returns), 4),
        "profit_factor": round(profit_factor, 4) if profit_factor != float("inf") else "inf",
        "max_drawdown_percent": round(max_drawdown, 4),
        "max_consecutive_losses": longest_losses,
        "qualified_for_simulation": qualified,
        "qualification_reason": reason,
    }


def walk_forward_validation(trades: Iterable[BacktestTrade]) -> dict[str, Any]:
    """Require both chronological segments to work before a setup is promoted."""
    rows = sorted(list(trades), key=lambda trade: trade.signal_date)
    if len(rows) < 30:
        return {
            "qualified_for_simulation": False,
            "qualification_reason": "总样本少于30笔，不能进行样本外验证",
            "in_sample": summarize_backtest(rows),
            "out_of_sample": summarize_backtest([]),
        }
    split = max(20, int(len(rows) * 0.7))
    split = min(split, len(rows) - 10)
    in_sample = summarize_backtest(rows[:split])
    out_of_sample = summarize_backtest(rows[split:])
    in_profit_factor = in_sample["profit_factor"]
    out_profit_factor = out_of_sample["profit_factor"]
    qualified = (
        in_sample["trades"] >= 20
        and out_of_sample["trades"] >= 10
        and in_sample["average_net_return_percent"] > 0
        and out_of_sample["average_net_return_percent"] > 0
        and (in_profit_factor == "inf" or in_profit_factor >= 1.2)
        and (out_profit_factor == "inf" or out_profit_factor >= 1.1)
        and out_of_sample["max_drawdown_percent"] <= 15
    )
    return {
        "qualified_for_simulation": qualified,
        "qualification_reason": "通过样本内与样本外基础门槛" if qualified else "样本外正期望或回撤门槛未通过，禁止升级",
        "split_signal_date": rows[split].signal_date,
        "in_sample": in_sample,
        "out_of_sample": out_of_sample,
    }
