from datetime import date
from decimal import Decimal
import unittest

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import EntryPlan, Levels, PatternObservation
from range_detection import QualityBreakdown, RangeMetrics, Zone
from research.range_integrity_study import ARMS, classify_signal, signal_characteristics


XNYS = xcals.get_calendar("XNYS")
SESSIONS = XNYS.sessions_in_range("2019-01-02", "2019-04-30")[:60]


def metrics(*, resistance_touches=(8, 22, 40)):
    return RangeMetrics(
        Zone(100, 1, (4, 18, 36, 52)), Zone(110, 1, resistance_touches),
        9.52, 90, 5, .2, 5, 82, QualityBreakdown(36, 20, 11.25, 16),
    )


def frame(*, aggressive=False):
    rows = []
    for index, _ in enumerate(SESSIONS):
        close = 104 + (index % 4) * .1
        opening = close - .25 if index % 2 else close + .25
        rows.append((opening, max(opening, close) + .75, min(opening, close) - .75, close, 3_000_000))
    if aggressive:
        rows[-10:] = [(107.8 - .25 * i, 108.5 - .25 * i, 106.8 - .25 * i, 107.5 - .25 * i, 3_000_000)
                      for i in range(10)]
        rows[-1] = (105, 105.5, 99, 100, 3_000_000)
    else:
        rows[-1] = (100.3, 100.7, 99, 100.5, 3_000_000)
    return pd.DataFrame(rows, index=SESSIONS, columns=("Open", "High", "Low", "Close", "Volume"))


def plan():
    label = SESSIONS[-1]
    known = XNYS.session_close(label).to_pydatetime()
    return EntryPlan(
        PatternObservation("SYN", "Range-bound", label.date(), known),
        Levels(*(Decimal(value) for value in ("99", "101", "109", "98.5", "99"))), known,
    )


class RangeIntegrityStudyTests(unittest.TestCase):
    def test_small_bullish_recovery_does_not_require_previous_high_or_volume_gate(self):
        prices = frame()
        features = signal_characteristics(prices, SESSIONS[-1].date(), metrics())
        self.assertTrue(features["near_support"])
        self.assertTrue(features["small_bullish_recovery"])
        self.assertTrue(features["support_recovery"])
        self.assertLess(prices.iloc[-1].Close, prices.iloc[-2].High)
        self.assertEqual(features["relative_volume"], 1)

    def test_aggressive_decline_is_rejected_by_pressure_and_combined_arms(self):
        features, plans, reasons = classify_signal(plan(), metrics(), frame(aggressive=True), 60)
        self.assertTrue(features["deteriorating"])
        self.assertTrue(features["large_recent_bear"])
        self.assertGreaterEqual(features["drawdown_10_widths"], .5)
        self.assertIsNone(plans["selling_pressure"])
        self.assertEqual(reasons["combined"], "recent_selling_pressure")

    def test_risk_arms_are_fixed_factorial_and_combined_uses_structure_center(self):
        features, plans, reasons = classify_signal(plan(), metrics(), frame(), 60)
        self.assertEqual(len(ARMS), 8)
        self.assertTrue(features["support_recovery"])
        self.assertIsNone(reasons["combined"])
        self.assertEqual(plans["combined"], plans["risk_structure_center"])
        self.assertEqual(plans["risk_formula_floor"].levels.target, Decimal("109"))
        self.assertEqual(plans["risk_formula_center"].levels.target, Decimal("110"))
        self.assertLessEqual(plans["risk_formula_floor"].levels.entry_high, Decimal("100"))
        self.assertLess(plans["risk_structure_floor"].levels.stop, Decimal("99"))


if __name__ == "__main__":
    unittest.main()
