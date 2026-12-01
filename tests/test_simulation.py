import tempfile
import unittest
from pathlib import Path

from stock_selector.models import Candidate, ScoreBreakdown
from stock_selector.simulation import (
    MarketContext,
    SimAccount,
    SimBroker,
    SimPortfolio,
    evaluate_auto_buy,
    evaluate_kd_20k_buy,
)


def candidate(
    *,
    code="600031.SH",
    price=20.0,
    total=88,
    status="high_certainty_candidate",
    data_mode="live",
    risks=None,
):
    return Candidate(
        code=code,
        name="三一重工",
        sector="工程机械",
        price=price,
        pct_change=2.1,
        volume_ratio=3.2,
        turnover_rate=4.1,
        amount=900_000_000,
        status=status,
        score=ScoreBreakdown(technical=30, funds=30, sentiment=20, news=8, total=total),
        reasons=["成交量放大超过 200%", "板块排名第一，符合龙头优先"],
        risks=list(risks or []),
        next_validation="结构确认后跟踪。",
        source="test",
        data_mode=data_mode,
        timestamp="2026-06-08T10:00:00",
    )


class SimulationTest(unittest.TestCase):
    def market_context(self, **overrides):
        payload = {
            "data_health": "ok",
            "market_regime": "strong",
            "limit_up_count": 80,
            "limit_down_count": 5,
            "failed_board_rate": 20.0,
        }
        payload.update(overrides)
        return MarketContext(**payload)

    def test_auto_buy_rejects_sample_data(self):
        account = SimAccount(cash=100_000)
        decision = evaluate_auto_buy(account, candidate(data_mode="sample"), self.market_context(), True)
        self.assertFalse(decision.should_buy)
        self.assertIn("非实时数据不允许自动模拟买入", decision.reason)

    def test_auto_buy_accepts_live_high_certainty_candidate(self):
        account = SimAccount(cash=100_000)
        decision = evaluate_auto_buy(account, candidate(), self.market_context(), True)
        self.assertTrue(decision.should_buy)
        self.assertEqual(decision.shares, 500)
        self.assertLessEqual(decision.position_value, 10_000)

    def test_broker_records_simulated_buy_and_notification(self):
        with tempfile.TemporaryDirectory() as tempdir:
            broker = SimBroker(Path(tempdir))
            result = broker.apply_candidates([candidate()], self.market_context(), True)
            self.assertEqual(len(result["orders"]), 1)
            self.assertEqual(result["account"]["positions"][0]["code"], "600031.SH")
            self.assertGreater(len(result["notifications"]), 0)

    def test_small_333_broker_buys_first_lot_only(self):
        with tempfile.TemporaryDirectory() as tempdir:
            broker = SimBroker(Path(tempdir), strategy="333-small")
            result = broker.apply_candidates([candidate(price=12.0)], self.market_context(), True)
            self.assertEqual(len(result["orders"]), 1)
            self.assertEqual(result["account"]["positions"][0]["shares"], 100)
            self.assertEqual(result["strategy"], "333-small")

    def test_small_333_rejects_expensive_stock(self):
        with tempfile.TemporaryDirectory() as tempdir:
            broker = SimBroker(Path(tempdir), strategy="333-small")
            result = broker.apply_candidates([candidate(price=20.0)], self.market_context(), True)
            self.assertEqual(len(result["orders"]), 0)
            self.assertEqual(result["account"]["positions"], [])

    def test_portfolio_runs_two_sim_accounts(self):
        with tempfile.TemporaryDirectory() as tempdir:
            portfolio = SimPortfolio(Path(tempdir))
            result = portfolio.apply_candidates([candidate(price=12.0)], self.market_context(), True)
            self.assertIn("333-small", result["accounts"])
            self.assertIn("conservative", result["accounts"])
            self.assertIn("kd-20k", result["accounts"])
            self.assertEqual(result["accounts"]["333-small"]["orders"][0]["shares"], 100)

    def test_kd_20k_account_starts_with_current_goal_capital(self):
        with tempfile.TemporaryDirectory() as tempdir:
            broker = SimBroker(Path(tempdir), strategy="kd-20k")
            account = broker.load_account()
            self.assertEqual(account.cash, 20_000.0)

    def test_kd_20k_sizes_low_price_candidate_by_risk_and_exposure(self):
        account = SimAccount(cash=20_000)
        decision = evaluate_kd_20k_buy(
            account,
            candidate(code="002132.SZ", price=4.3),
            self.market_context(),
            True,
        )
        self.assertTrue(decision.should_buy)
        self.assertEqual(decision.shares, 400)
        self.assertEqual(decision.stop_price, 4.08)
        self.assertEqual(decision.target_price, 4.74)
        self.assertLessEqual(decision.position_value, 2_000)

    def test_kd_20k_uses_preferred_half_percent_trade_risk(self):
        account = SimAccount(cash=20_000)
        decision = evaluate_kd_20k_buy(
            account,
            candidate(code="000021.SZ", price=40.0),
            self.market_context(),
            True,
        )
        self.assertFalse(decision.should_buy)
        self.assertIn("风险和一手限制", decision.reason)

    def test_kd_20k_rejects_weak_market_instead_of_chasing_weekly_target(self):
        decision = evaluate_kd_20k_buy(
            SimAccount(cash=20_000),
            candidate(code="002132.SZ", price=4.3),
            self.market_context(market_regime="weak"),
            True,
        )
        self.assertFalse(decision.should_buy)
        self.assertIn("弱势", decision.reason)

    def test_kd_20k_broker_records_target_price(self):
        with tempfile.TemporaryDirectory() as tempdir:
            broker = SimBroker(Path(tempdir), strategy="kd-20k")
            result = broker.apply_candidates(
                [candidate(code="002132.SZ", price=4.3)],
                self.market_context(),
                True,
            )
            self.assertEqual(len(result["orders"]), 1)
            self.assertEqual(result["orders"][0]["shares"], 400)
            self.assertEqual(result["orders"][0]["target_price"], 4.74)
            self.assertIn("2R目标 4.74", result["notifications"][0]["message"])

    def test_auto_buy_rejects_retreat_even_with_high_score(self):
        decision = evaluate_auto_buy(
            SimAccount(cash=100_000),
            candidate(),
            self.market_context(market_regime="retreat"),
            True,
        )
        self.assertFalse(decision.should_buy)
        self.assertIn("退潮", decision.reason)

    def test_auto_buy_rejects_missing_market_context(self):
        decision = evaluate_auto_buy(SimAccount(cash=100_000), candidate(), strategy_validated=True)
        self.assertFalse(decision.should_buy)
        self.assertIn("市场状态", decision.reason)

    def test_load_account_supports_legacy_ts_code_positions(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            (root / "account.json").write_text(
                '''{
                  "cash": 90000,
                  "positions": [{
                    "ts_code": "300285.SZ", "name": "国瓷材料", "shares": 100,
                    "avg_price": 70, "stop_loss": 66, "entry_time": "2026-07-14 10:00:00"
                  }]
                }''',
                encoding="utf-8",
            )
            account = SimBroker(root).load_account()
            self.assertTrue(account.has_position("300285.SZ"))
            self.assertEqual(account.positions[0].stop_price, 66.0)

    def test_mark_to_market_refreshes_equity_and_mark_time(self):
        with tempfile.TemporaryDirectory() as tempdir:
            broker = SimBroker(Path(tempdir))
            broker.apply_candidates([candidate()], self.market_context(), True)
            result = broker.mark_to_market({"600031.SH": 22.0}, "2026-07-14T10:00:00")
            self.assertEqual(result["updated"], ["600031.SH"])
            self.assertEqual(result["account"]["positions"][0]["last_price"], 22.0)
            self.assertEqual(result["account"]["unrealized_pnl"], 1000.0)

    def test_auto_buy_rejects_unvalidated_strategy(self):
        decision = evaluate_auto_buy(SimAccount(cash=100_000), candidate(), self.market_context())
        self.assertFalse(decision.should_buy)
        self.assertIn("样本外验证", decision.reason)


if __name__ == "__main__":
    unittest.main()
