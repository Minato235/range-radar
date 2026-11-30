import unittest

import numpy as np
import pandas as pd

from research.market_regime_diagnosis import features_for_signal, market_features, stock_features


class MarketRegimeDiagnosisTests(unittest.TestCase):
    def test_signal_close_labels_use_only_the_completed_prefix(self):
        dates = pd.date_range("2020-01-01", periods=90)
        closes = pd.DataFrame({f"S{i}": 100 * 1.001 ** np.arange(90) for i in range(55)}, index=dates)
        prefix = closes.iloc[:75]
        future_shock = closes.copy()
        future_shock.iloc[75:] *= 5

        def label(prices):
            drift, vol = stock_features(prices, prices)
            return features_for_signal(prefix.index[-1], "S0", 2, market_features(prices), drift, vol)

        result = label(prefix)
        self.assertEqual(result, label(future_shock))
        self.assertEqual(result["market_direction"], "bullish")
        self.assertEqual(result["market_volatility"], "normal volatility")
        self.assertEqual(result["stock_direction"], "uptrend")

    def test_missing_bars_do_not_supply_adjacent_returns_or_volatility(self):
        dates = pd.date_range("2020-01-01", periods=80)
        prices = pd.DataFrame({f"S{i}": range(100, 180) for i in range(50)}, index=dates, dtype=float)
        prices.iat[-2, 0] = np.nan
        market = market_features(prices)
        drift, vol = stock_features(prices, prices)
        result = features_for_signal(dates[-1], "S0", 2, market, drift, vol)
        self.assertEqual(result["market_constituents"], 49)
        self.assertEqual(result["market_direction"], "unknown")
        self.assertEqual(result["market_volatility"], "unknown")
        self.assertEqual(result["stock_direction"], "unknown")
        self.assertEqual(result["stock_volatility"], "unknown")
