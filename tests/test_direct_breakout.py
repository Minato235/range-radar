from dataclasses import replace
from decimal import Decimal
import unittest

import exchange_calendars as xcals

from backtest_execution import DailyBar, ExitReason, HOLDING_CAPS, SkipReason
from direct_breakout import run_direct_breakout
from range_detection import RangeRules, assess_range
from test_range_detection import cycling_bars


CALENDAR = xcals.get_calendar("XNYS")
SESSIONS = CALENDAR.sessions_in_range("2019-08-01", "2020-04-01")
RANGE_FRAME = cycling_bars(SESSIONS[:60])
REFERENCE_DAY, SIGNAL_DAY, ENTRY_DAY = (label.date() for label in SESSIONS[59:62])


def decimal(value):
    return Decimal(str(value))


def fixture(*, close_fraction=0.07, open_fraction=0.07, breakout_volume=3_750_000, formation_volume=3_000_000):
    frame = RANGE_FRAME.copy()
    frame["Volume"] = formation_volume
    reference = assess_range(RANGE_FRAME, RangeRules()).metrics
    width = reference.resistance.center - reference.support.center
    ceiling = reference.resistance.high
    close = ceiling + width * close_fraction
    opening = ceiling + width * open_fraction
    bars = [DailyBar(label.date(), *map(decimal, row)) for label, row in frame.iterrows()]
    bars.append(DailyBar(SIGNAL_DAY, decimal(close), decimal(ceiling + 3), decimal(close - 0.1), decimal(close), decimal(breakout_volume)))
    for label in SESSIONS[61:82]:
        bars.append(DailyBar(label.date(), decimal(opening), decimal(opening + 0.1), decimal(opening - 0.1), decimal(opening), Decimal(600_000)))
    return bars, reference, width


def study(bars, end=None):
    return run_direct_breakout("TEST", bars, start=SIGNAL_DAY, end=end or bars[-1].session, warmup_start=SESSIONS[0].date())


def base_runs(comparison):
    return [run for run in comparison["runs"] if run["cost_scenario"] == "baseline"]


class DirectBreakoutTests(unittest.TestCase):
    def test_valid_breakout_uses_prior_range_and_prior_20_sessions_at_exact_volume_threshold(self):
        bars, reference, width = fixture()
        for comparison in study(bars)["comparisons"]:
            first = comparison["observations"][0]
            self.assertEqual((first.reference_session, first.session, first.status), (REFERENCE_DAY, SIGNAL_DAY, "signal"))
            self.assertEqual(first.known_at, CALENDAR.session_close(SIGNAL_DAY))
            self.assertEqual(first.relative_volume, 1.25)
            self.assertEqual(first.prior_volume_average, 3_000_000)
            self.assertLessEqual(first.previous_close, first.resistance_ceiling)
            self.assertIsNotNone(first.plan)
            runs = base_runs(comparison)
            self.assertEqual(tuple(row["holding_cap"] for row in runs), HOLDING_CAPS)
            for run in runs:
                trade = run["trades"][0]
                self.assertEqual(trade["entry"].session, ENTRY_DAY)
                self.assertEqual(trade["holding_sessions"], run["holding_cap"])
                self.assertEqual(trade["exit_reason"], ExitReason.TIME)
                self.assertEqual(trade["frozen_levels"], first.plan.levels)
        levels = study(bars)["comparisons"][1]["observations"][0].plan.levels
        self.assertAlmostEqual(float(levels.entry_low), reference.resistance.high + 0.05 * width)
        self.assertAlmostEqual(float(levels.entry_high), reference.resistance.high + 0.10 * width)
        self.assertAlmostEqual(float(levels.target), reference.resistance.high + width)
        self.assertAlmostEqual(float(levels.stop), reference.resistance.low - 0.05 * width)
        self.assertAlmostEqual(float(levels.invalidation), reference.resistance.low)

    def test_wick_equal_close_or_short_buffer_cannot_confirm(self):
        for fraction, reason in (
            (-0.02, "close_not_above_resistance"), (0, "close_not_above_resistance"), (0.049, "below_breakout_buffer"),
        ):
            with self.subTest(fraction=fraction):
                bars, _, _ = fixture(close_fraction=fraction)
                comparison = study(bars, end=SIGNAL_DAY)["comparisons"][1]
                self.assertEqual(comparison["observations"][0].status, reason)
                self.assertIsNone(comparison["observations"][0].plan)

    def test_breakout_close_can_equal_either_entry_band_boundary(self):
        for fraction in (0.05, 0.10):
            with self.subTest(fraction=fraction):
                bars, _, _ = fixture(close_fraction=fraction)
                for comparison in study(bars, end=SIGNAL_DAY)["comparisons"]:
                    self.assertEqual(comparison["observations"][0].status, "signal")

    def test_missing_qualified_prior_range_cannot_confirm(self):
        bars, _, _ = fixture(formation_volume=2_000_000)
        self.assertEqual(study(bars, end=SIGNAL_DAY)["comparisons"][1]["observations"], [])
        bars, _, _ = fixture()
        bars = [bar for bar in bars if bar.session != REFERENCE_DAY]
        self.assertEqual(study(bars, end=SIGNAL_DAY)["comparisons"][1]["observations"], [])

    def test_previous_close_outside_retained_range_cannot_anchor_breakout(self):
        bars, _, _ = fixture()
        prior = dict(open=Decimal(105), high=Decimal("108.3"), low=Decimal(104), close=Decimal(108))
        frame = RANGE_FRAME.copy()
        frame.iloc[-1, :4] = [float(value) for value in prior.values()]
        assessment = assess_range(frame, RangeRules())
        self.assertEqual(assessment.status, "Wait")
        self.assertGreater(108, assessment.metrics.resistance.high)
        bars[59] = replace(bars[59], **prior)
        self.assertEqual(study(bars, end=SIGNAL_DAY)["comparisons"][1]["observations"], [])

    def test_insufficient_volume_and_extended_breakout_close_are_rejected(self):
        for options, reason in (
            (dict(breakout_volume=3_749_999), "insufficient_breakout_volume"),
            (dict(close_fraction=0.101), "extended_breakout_close"),
        ):
            with self.subTest(options=options):
                bars, _, _ = fixture(**options)
                comparison = study(bars, end=SIGNAL_DAY)["comparisons"][1]
                self.assertEqual(comparison["observations"][0].status, reason)
                run = base_runs(comparison)[0]
                self.assertEqual(run["metrics"]["signals"], 0)
                self.assertIsNone(run["metrics"]["profit_factor"])

    def test_gap_up_and_open_below_floor_expire_the_plan(self):
        for fraction, reason in ((0.11, SkipReason.OPEN_ABOVE_CAP), (0.049, SkipReason.OPEN_BELOW_FLOOR)):
            with self.subTest(open_fraction=fraction):
                bars, _, _ = fixture(open_fraction=fraction)
                run = base_runs(study(bars)["comparisons"][1])[0]
                decision = run["entry_decisions"][0]
                self.assertEqual((decision.scheduled_session, decision.skip_reason), (ENTRY_DAY, reason))
                self.assertEqual(run["trades"], [])

    def test_future_changes_leave_earlier_observations_and_opening_decisions_unchanged(self):
        bars, _, _ = fixture()
        prefix = study(bars, end=ENTRY_DAY)
        original = bars[62]
        revised = DailyBar(original.session, original.open, Decimal(150), Decimal(75), Decimal(85), Decimal(40_000_000))
        full = study(bars[:62] + [revised] + bars[63:])
        for earlier, later in zip(prefix["comparisons"], full["comparisons"], strict=True):
            self.assertEqual(earlier["observations"], [row for row in later["observations"] if row.session <= ENTRY_DAY])
            for previous, future in zip(base_runs(earlier), base_runs(later), strict=True):
                self.assertEqual(previous["entry_decisions"], tuple(row for row in future["entry_decisions"] if row.scheduled_session <= ENTRY_DAY))
                frozen = previous["open_position"].levels
                trade = future["trades"][0]
                self.assertEqual(trade["frozen_levels"], frozen)
                self.assertEqual(trade["exit_reason"], ExitReason.STOP_FIRST)
                self.assertEqual(trade["exit"].reference_price, frozen.stop)

    def test_close_below_invalidation_schedules_next_open_exit_above_stop(self):
        bars, _, _ = fixture()
        prefix = study(bars, end=ENTRY_DAY)
        position = base_runs(prefix["comparisons"][1])[0]["open_position"]
        price = (position.levels.stop + position.levels.invalidation) / 2
        bars[61] = replace(bars[61], low=price, close=price)
        report = base_runs(study(bars)["comparisons"][1])[0]
        trade, = report["trades"]
        self.assertEqual(trade["exit_reason"], ExitReason.INVALIDATION)
        self.assertEqual(trade["exit"].session, bars[62].session)
        self.assertEqual(trade["frozen_levels"], position.levels)

    def test_cost_sensitivity_can_push_same_open_outside_cap(self):
        bars, _, _ = fixture(open_fraction=0.093)
        runs = study(bars, end=ENTRY_DAY)["comparisons"][1]["runs"][:3]
        self.assertIsNone(runs[0]["entry_decisions"][0].skip_reason)
        self.assertEqual(runs[1]["entry_decisions"][0].skip_reason, SkipReason.SLIPPED_ABOVE_CAP)
        self.assertEqual(runs[2]["entry_decisions"][0].skip_reason, SkipReason.SLIPPED_ABOVE_CAP)
