from dataclasses import replace
from decimal import Decimal
import unittest

from backtest_execution import ExitReason, HOLDING_CAPS, SkipReason
from breakout_retest import run_breakout_retest
from test_direct_breakout import CALENDAR, REFERENCE_DAY, SESSIONS, SIGNAL_DAY, base_runs, decimal, fixture


def study(bars, end=None):
    return run_breakout_retest("TEST", bars, start=SIGNAL_DAY, end=end or bars[-1].session, warmup_start=SESSIONS[0].date())


def successful_fixture(**kwargs):
    return fixture(open_fraction=0.025, **kwargs)


def retest_bar(bars, index, close, *, low=None, high=None):
    bar = bars[index]
    return replace(bar, open=close, close=close, low=close if low is None else low, high=close if high is None else high)


class BreakoutRetestTests(unittest.TestCase):
    def test_waits_for_later_touch_and_recovery_then_fills_next_open(self):
        bars, reference, width = successful_fixture(close_fraction=0.20)
        bars.append(replace(bars[-1], session=SESSIONS[82].date()))
        # A prior breakout outside the direct-entry cap is still a valid retest origin.
        for comparison in study(bars)["comparisons"]:
            events = comparison["events"][:5]
            self.assertEqual([item.kind for item in events], [
                "breakout_attempt", "confirmed_breakout", "retest_attempt", "confirmed_recovery", "signal",
            ])
            signal = events[-1]
            self.assertEqual((signal.reference_session, signal.breakout_session, signal.session),
                             (REFERENCE_DAY, SIGNAL_DAY, bars[61].session))
            self.assertEqual(signal.known_at, CALENDAR.session_close(bars[61].session))
            prices = signal.plan.levels
            self.assertAlmostEqual(float(prices.entry_low), reference.resistance.high)
            self.assertAlmostEqual(float(prices.entry_high), reference.resistance.high + 0.10 * width)
            self.assertAlmostEqual(float(prices.target), reference.resistance.high + width)
            self.assertAlmostEqual(float(prices.invalidation), reference.resistance.low)
            self.assertAlmostEqual(float(prices.stop), reference.resistance.low - 0.05 * width)
            runs = base_runs(comparison)
            self.assertEqual(tuple(run["holding_cap"] for run in runs), HOLDING_CAPS)
            for run in runs:
                trade, = run["trades"]
                self.assertEqual((trade["entry"].session, trade["frozen_levels"], trade["holding_sessions"]),
                                 (bars[62].session, prices, run["holding_cap"]))
                self.assertEqual(trade["exit_reason"], ExitReason.TIME)

    def test_unconfirmed_breakout_volume_does_not_originate_a_retest(self):
        bars, _, _ = successful_fixture(breakout_volume=3_749_999)
        events = study(bars, bars[61].session)["comparisons"][1]["events"]
        self.assertEqual(events[0].reason, "insufficient_breakout_volume")
        self.assertTrue(all(item.kind == "breakout_attempt" for item in events))

    def test_touched_band_without_recovery_has_no_signal_then_can_recover(self):
        bars, reference, _ = successful_fixture()
        midpoint = decimal(reference.resistance.center)
        bars[61] = retest_bar(bars, 61, midpoint)
        events = study(bars, bars[62].session)["comparisons"][1]["events"]
        self.assertEqual([item.kind for item in events], [
            "breakout_attempt", "confirmed_breakout", "retest_attempt", "failed_retest", "confirmed_recovery", "signal",
        ])
        self.assertEqual(events[-1].session, bars[62].session)

    def test_close_below_frozen_floor_cancels_recovery(self):
        bars, reference, _ = successful_fixture()
        bars[61] = retest_bar(bars, 61, decimal(reference.resistance.low - 0.2))
        events = study(bars, bars[62].session)["comparisons"][1]["events"]
        self.assertIn("invalidated", [item.kind for item in events])
        self.assertFalse(any(item.plan is not None for item in events))

    def test_extended_recovery_is_not_chased(self):
        bars, reference, width = successful_fixture()
        extended = decimal(reference.resistance.high + width * 0.12)
        bars[61] = retest_bar(bars, 61, extended, low=decimal(reference.resistance.center))
        events = study(bars, bars[61].session)["comparisons"][1]["events"]
        self.assertEqual(events[-1].kind, "extended_recovery")
        self.assertFalse(any(item.plan is not None for item in events))
        later = study(bars, bars[62].session)["comparisons"][1]["events"][-1]
        self.assertEqual((later.kind, later.session), ("signal", bars[62].session))

    def test_day_eight_is_eligible_and_day_nine_is_expired(self):
        bars, reference, width = successful_fixture()
        extended = decimal(reference.resistance.high + width * 0.30)
        for recovery_index, expected in ((68, "signal"), (69, "expired")):
            with self.subTest(recovery_index=recovery_index):
                path = bars.copy()
                for index in range(61, recovery_index):
                    path[index] = retest_bar(path, index, extended)
                events = study(path, path[recovery_index].session)["comparisons"][1]["events"]
                relevant = [item for item in events if item.breakout_session == SIGNAL_DAY]
                self.assertEqual((relevant[-1].kind, relevant[-1].session), (expected, path[68].session))

    def test_insufficient_liquidity_rejects_trade_at_open(self):
        bars, _, _ = successful_fixture(formation_volume=2_001_000, breakout_volume=2_501_250)
        bars[61] = replace(bars[61], volume=Decimal(100_000))
        for comparison in study(bars, bars[62].session)["comparisons"]:
            decision, = base_runs(comparison)[0]["entry_decisions"]
            self.assertEqual(decision.skip_reason, SkipReason.LOW_LIQUIDITY)
            self.assertLess(decision.average_volume, Decimal(2_000_000))

    def test_gap_up_does_not_create_a_later_entry(self):
        bars, reference, width = successful_fixture()
        bars[62] = retest_bar(bars, 62, decimal(reference.resistance.high + width * 0.20))
        decisions = base_runs(study(bars)["comparisons"][1])[0]["entry_decisions"]
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0].skip_reason, SkipReason.OPEN_ABOVE_CAP)

    def test_missing_session_aborts_frozen_episode(self):
        bars, _, _ = successful_fixture()
        missing_day = bars[61].session
        bars.pop(61)
        events = study(bars, bars[61].session)["comparisons"][1]["events"]
        self.assertEqual((events[-1].kind, events[-1].session), ("missing_session", missing_day))
        self.assertFalse(any(item.plan is not None for item in events))

    def test_future_changes_preserve_past_events_and_frozen_prices(self):
        bars, _, _ = successful_fixture()
        entry_day = bars[62].session
        prefix = study(bars, entry_day)
        bars[63] = replace(bars[63], high=Decimal(150), low=Decimal(80), close=Decimal(90))
        full = study(bars)
        for earlier, later in zip(prefix["comparisons"], full["comparisons"], strict=True):
            self.assertEqual(earlier["events"], [item for item in later["events"] if item.session <= entry_day])
            for before, after in zip(base_runs(earlier), base_runs(later), strict=True):
                self.assertEqual(before["entry_decisions"],
                                 tuple(item for item in after["entry_decisions"] if item.known_at <= CALENDAR.session_close(entry_day)))
                trade, = after["trades"]
                self.assertEqual(trade["frozen_levels"], before["open_position"].levels)
                self.assertEqual(trade["exit_reason"], ExitReason.STOP_FIRST)
                self.assertEqual(trade["exit"].reference_price, trade["frozen_levels"].stop)
