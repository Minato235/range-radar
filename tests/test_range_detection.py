import unittest
from dataclasses import replace

import numpy as np
import pandas as pd

from range_detection import RangeRules, _zones, assess_range


def cycling_bars(index=None):
    if index is None:
        index = pd.bdate_range("2026-01-05", periods=60)
    days = np.arange(len(index)) - (len(index) - 1)
    close = 100 - 5 * np.cos(days * 2 * np.pi / 12)
    return pd.DataFrame({
        "Open": close + 0.2, "High": close + 0.6, "Low": close - 0.6,
        "Close": close, "Volume": 3_000_000,
    }, index=index)


class RangeDetectionTests(unittest.TestCase):
    def test_repeating_range_is_watch_near_support(self):
        result = assess_range(cycling_bars())
        metrics = result.metrics
        self.assertEqual(result.status, "Watch")
        self.assertAlmostEqual(metrics.support.center, 94.4)
        self.assertAlmostEqual(metrics.resistance.center, 105.6)
        self.assertAlmostEqual(metrics.width_pct, 11.2)
        self.assertEqual(len(metrics.support.touches), 4)
        self.assertEqual(len(metrics.resistance.touches), 5)
        self.assertEqual(metrics.alternations, 8)
        self.assertAlmostEqual(metrics.position_pct, 100 * 0.6 / 11.2)
        self.assertEqual(metrics.containment_pct, 100)
        self.assertGreaterEqual(metrics.quality, 90)

    def test_price_too_high_inside_range_is_wait(self):
        bars = cycling_bars()
        bars.iloc[-1, :4] = [102, 103, 101, 102]
        self.assertEqual(assess_range(bars).status, "Wait")

    def test_extended_price_is_wait_do_not_chase(self):
        bars = cycling_bars()
        bars.iloc[-1, :4] = [110, 111, 109, 110]
        result = assess_range(bars)
        self.assertEqual(result.status, "Wait")
        self.assertIn("chasing", result.reason)
        self.assertGreater(result.metrics.position_pct, 100)

    def test_close_below_support_is_reject(self):
        bars = cycling_bars()
        bars.iloc[-1, :4] = [90, 91, 89, 90]
        result = assess_range(bars)
        self.assertEqual(result.status, "Reject")
        self.assertIn("below the support", result.reason)

    def test_volume_gate_is_strict_and_uses_last_twenty(self):
        bars = cycling_bars()
        bars.iloc[-20:, -1] = 2_000_000
        self.assertEqual(assess_range(bars).status, "Reject")
        rules = replace(RangeRules(), min_average_volume=1_999_999)
        self.assertEqual(assess_range(bars, rules).status, "Watch")

    def test_monotonic_prices_are_rejected(self):
        bars = cycling_bars()
        bars[["Open", "High", "Low", "Close"]] = np.arange(60)[:, None] + [95, 96, 94, 95]
        self.assertEqual(assess_range(bars).status, "Reject")

    def test_configurable_width_and_alternation_gates(self):
        rules = replace(RangeRules(), max_width_pct=8, min_alternations=12)
        result = assess_range(cycling_bars(), rules)
        self.assertEqual(result.status, "Reject")
        self.assertIn("side changes", result.reason)
        self.assertIn("width outside", result.reason)

    def test_touch_spacing_and_pivot_confirmation(self):
        series = np.array([1, 2, 5, 2, 1, 5, 2, 1, 7])
        zones = _zones(series, radius=1, tolerance=0.2, gap=4)
        self.assertEqual([(z.center, z.touches) for z in zones], [(5.0, (2,))])

    def test_insufficient_history_is_rejected(self):
        self.assertEqual(assess_range(cycling_bars().tail(59)).status, "Reject")
