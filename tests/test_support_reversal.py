from dataclasses import replace
from decimal import Decimal
import unittest

from backtest_execution import run_execution
from range_detection import QualityBreakdown, RangeMetrics, Zone
from research.support_reversal_study import bullish_reversal, confirmed_plans, with_characteristics
from support_bounce import _formation_ledger
from test_backtest_execution import ENTRY_DAY, LEVELS, SIGNAL_DAY, XNYS, change_bar, fixture_bars, plan_for
from test_support_bounce import synthetic_training_bars


def reversal_fixture():
    previous = XNYS.previous_session(SIGNAL_DAY).date()
    tape = change_bar(fixture_bars(), previous, open=Decimal(100), high=Decimal(101), close=Decimal(99))
    tape = change_bar(tape, SIGNAL_DAY, open=Decimal(99), high=Decimal(103), close=Decimal(102))
    return tape, previous


class SupportReversalTests(unittest.TestCase):
    def test_completed_bullish_close_strictly_over_previous_bearish_high(self):
        tape, previous = reversal_fixture()
        by_date = {bar.session: bar for bar in tape}
        prior, signal = by_date[previous], by_date[SIGNAL_DAY]
        self.assertTrue(bullish_reversal(prior, signal))
        self.assertFalse(bullish_reversal(prior, replace(signal, close=prior.high)))
        self.assertFalse(bullish_reversal(prior, replace(signal, open=signal.close)))
        self.assertFalse(bullish_reversal(replace(prior, open=prior.close), signal))
        self.assertFalse(bullish_reversal(replace(prior, open=Decimal(98)), signal))

    def test_missing_previous_exchange_session_cannot_confirm(self):
        tape, previous = reversal_fixture()
        plan = plan_for()
        bars = {bar.session: bar for bar in tape if bar.session != previous}
        self.assertEqual(confirmed_plans([plan], bars, XNYS), [])
        self.assertEqual(confirmed_plans([], {bar.session: bar for bar in tape}, XNYS), [])

    def test_confirmation_preserves_the_original_plan_and_next_open(self):
        tape, _ = reversal_fixture()
        plan = plan_for()
        bars = {bar.session: bar for bar in tape}
        reduced = confirmed_plans([plan], {key: value for key, value in bars.items() if key <= SIGNAL_DAY}, XNYS)
        self.assertEqual(reduced, confirmed_plans([plan], bars, XNYS))
        self.assertIs(reduced[0], plan)
        result = run_execution(tape, reduced)
        self.assertEqual(result.trades[0].position.entry.session, ENTRY_DAY)
        self.assertEqual(result.trades[0].position.levels, LEVELS)

    def test_collecting_features_preserves_legacy_signal_replay(self):
        tape = synthetic_training_bars()
        sessions = XNYS.sessions_in_range(tape[0].session, tape[-1].session)
        features = {}
        captured = _formation_ledger("TEST", tape, sessions, 40, tape[0].session, signal_metrics=features)
        original = _formation_ledger("TEST", tape, sessions, 40, tape[0].session)
        self.assertEqual(captured, original)
        plans = [candidate for candidate in captured[0] if candidate.plan is not None]
        self.assertTrue(plans)
        self.assertEqual(set(features), {candidate.session for candidate in plans})
        for candidate in plans:
            self.assertEqual(features[candidate.session].quality, candidate.quality)

    def test_trade_features_distinguish_support_floor_and_entry_reference(self):
        metrics = RangeMetrics(
            Zone(98, 2, (2, 4, 7)), Zone(118, 1, (8, 12)), 18.5, 99, 4, 0.1, 2, 85,
            QualityBreakdown(40, 16, 15, 14),
        )
        source = {
            "signal_session": SIGNAL_DAY.isoformat(),
            "entry": {"price": "100"},
            "frozen_levels": {"entry_low": "98", "entry_high": "100", "stop": "94", "target": "112"},
            "realized_r": "-1.05",
        }
        result = with_characteristics(source, {SIGNAL_DAY: metrics}, Decimal("0.5"))
        self.assertEqual(result["support_touches"], 3)
        self.assertEqual(result["resistance_touches"], 2)
        self.assertEqual(result["entry_distance_pct_of_width"], Decimal(20))
        self.assertEqual(result["reference_planned_r"], Decimal("2.6"))
        self.assertEqual(result["fill_planned_r"], Decimal(2))
        self.assertEqual(result["realized_r"], "-1.05")
