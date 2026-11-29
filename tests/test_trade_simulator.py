from decimal import Decimal
import unittest

from trade_simulator import simulate_trade


class TradeSimulatorTests(unittest.TestCase):
    def test_whole_share_budget_and_both_outcomes(self):
        result = simulate_trade(entry=100, target=108, stop=96, budget=1050)
        self.assertEqual(result.shares, 10)
        self.assertEqual(result.capital_used, 1000)
        self.assertEqual(result.return_pct, 8)
        self.assertEqual(result.risk_pct, 4)
        self.assertEqual(result.risk_per_share, 4)
        self.assertEqual(result.reward_to_risk, 2)
        self.assertEqual((result.target_pnl, result.stop_pnl), (80, -40))

    def test_exact_decimal_budget_floor_and_unaffordable_entry(self):
        result = simulate_trade(entry=0.10, target=0.12, stop=0.09, budget=0.30)
        self.assertEqual(result.shares, 3)
        self.assertEqual(result.capital_used, Decimal("0.30"))
        unaffordable = simulate_trade(entry=100, target=105, stop=90, budget=99.99)
        self.assertEqual((unaffordable.shares, unaffordable.target_pnl, unaffordable.stop_pnl), (0, 0, 0))

    def test_rejects_invalid_prices_or_budget(self):
        for args in (
            (100, 110, 100, 1000), (100, 90, 80, 1000), (100, 110, 95, 0),
            (float("nan"), 110, 95, 1000), (100, float("inf"), 95, 1000), (100, 110, -1, 1000),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                simulate_trade(*args)
