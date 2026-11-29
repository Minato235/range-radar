from dataclasses import replace
from datetime import date
from decimal import Decimal as D
import unittest

from backtest_execution import ExecutionPolicy, ExitReason, IntradayLimit, Levels, LimitOrderPolicy, SkipReason, run_execution
from test_backtest_execution import ENTRY_DAY, LEVELS, XNYS, change_bar, fixture_bars, plan_for


RETEST_LEVELS = replace(LEVELS, target=D(116))
RISK_POLICY = ExecutionPolicy(holding_sessions=3, strict_time_cap=True)
NEXT_SESSION = XNYS.next_session(ENTRY_DAY).date()


def sample(*, open="104", high="107", low="100", close="103", volume="3000000"):
    return change_bar(fixture_bars(), ENTRY_DAY, **{
        key: D(value) for key, value in dict(open=open, high=high, low=low, close=close, volume=volume).items()
    })


def run(bars, *, levels=RETEST_LEVELS, execution=RISK_POLICY, mode=IntradayLimit.TRADE_THROUGH, through=None, plans=None):
    return run_execution(
        bars, plans if plans is not None else [plan_for(levels=levels)], policy=execution, through=through,
        limit_order=LimitOrderPolicy(mode),
    )


class LimitExecutionTests(unittest.TestCase):
    def test_resting_trade_through_can_fill_after_open_above_cap(self):
        bars = sample()
        baseline = run_execution(bars, [plan_for(levels=RETEST_LEVELS)], policy=RISK_POLICY)
        decision, = run(bars, through=ENTRY_DAY).decisions
        self.assertEqual(baseline.decisions[0].skip_reason, SkipReason.OPEN_ABOVE_CAP)
        self.assertIsNone(decision.skip_reason)
        self.assertEqual(decision.fill_timing, "intraday")
        self.assertEqual(decision.known_at, XNYS.session_close(ENTRY_DAY))
        self.assertEqual(decision.modeled_price, RETEST_LEVELS.entry_high)
        self.assertEqual(decision.limit_price, RETEST_LEVELS.entry_high)
        self.assertGreater(decision.reference_price, D(100))
        self.assertIn("intraday_queue_and_timing_unobserved", decision.ambiguities)

    def test_order_is_known_even_if_next_session_has_not_been_observed(self):
        plan = plan_for(levels=RETEST_LEVELS)
        result = run(sample(), plans=[plan], through=plan.observation.session)
        self.assertEqual(result.pending_plan, plan)
        self.assertEqual(result.decisions, ())

    def test_limit_respects_exact_risk_ceiling_and_price_band(self):
        report = run(sample(), levels=LEVELS)
        decision, = report.decisions
        self.assertEqual(decision.limit_price, D("100.4"))
        self.assertGreaterEqual(decision.reward_to_risk, D("1.5"))
        strict_band = replace(LEVELS, entry_low=D(101))
        declined, = run(sample(), levels=strict_band).decisions
        self.assertEqual(declined.skip_reason, SkipReason.REWARD_TO_RISK)
        self.assertEqual(declined.known_at, declined.plan.known_at)
        no_room = replace(RETEST_LEVELS, entry_low=D("101.99"))
        self.assertEqual(run(sample(), levels=no_room).decisions[0].skip_reason, SkipReason.LIMIT_NO_PRICE_ROOM)

    def test_exact_limit_touch_and_insufficient_clearance_expire(self):
        for low, reason in (("103", SkipReason.LIMIT_UNTOUCHED), ("102", SkipReason.LIMIT_NO_CLEARANCE),
                            ("101.99", SkipReason.LIMIT_NO_CLEARANCE)):
            with self.subTest(low=low):
                report = run(sample(low=low))
                decision, = report.decisions
                self.assertEqual(decision.skip_reason, reason)
                self.assertEqual(decision.known_at, XNYS.session_close(ENTRY_DAY))
                self.assertEqual(report.trades, ())
                self.assertIsNone(report.pending_plan)

    def test_exact_open_touch_without_slippage_requires_later_trade_through(self):
        policy = replace(RISK_POLICY, slippage_bps=D(0))
        unchanged = run(sample(open="102", low="102"), execution=policy)
        self.assertEqual(unchanged.decisions[0].skip_reason, SkipReason.LIMIT_NO_CLEARANCE)
        through = run(sample(open="102", low="101.99"), execution=policy)
        self.assertEqual(through.decisions[0].fill_timing, "intraday")

    def test_equal_or_below_stop_and_below_floor_gaps_cancel_at_open(self):
        for opening, reason in (("97", SkipReason.LIMIT_OPEN_BELOW_FLOOR), ("94", SkipReason.LIMIT_OPEN_THROUGH_STOP),
                                ("92", SkipReason.LIMIT_OPEN_THROUGH_STOP)):
            with self.subTest(opening=opening):
                decision, = run(sample(open=opening, low="90")).decisions
                self.assertEqual(decision.skip_reason, reason)
                self.assertEqual(decision.known_at, XNYS.session_open(ENTRY_DAY))

    def test_liquidity_uses_only_preceding_sessions(self):
        bars = [replace(bar, volume=D(2_000_000)) if bar.session < ENTRY_DAY else bar for bar in sample(volume="90000000")]
        decision, = run(bars).decisions
        self.assertEqual(decision.skip_reason, SkipReason.LOW_LIQUIDITY)
        missing_day = XNYS.previous_session(ENTRY_DAY).date()
        decision, = run([bar for bar in sample() if bar.session != missing_day]).decisions
        self.assertEqual(decision.skip_reason, SkipReason.INCOMPLETE_LIQUIDITY)

    def test_entry_bar_stop_is_adverse_and_target_order_is_unobserved(self):
        bars = sample(high="120", low="92")
        report = run(bars)
        decision, = report.decisions
        trade, = report.trades
        self.assertIn("entry_stop_sequence_unobserved", decision.ambiguities)
        self.assertIn("entry_target_sequence_unobserved", decision.ambiguities)
        self.assertEqual(trade.exit.reason, ExitReason.STOP_FIRST)
        self.assertEqual(trade.exit.fill.reference_price, D(94))
        self.assertEqual(trade.exit.fill.known_at, XNYS.session_close(ENTRY_DAY))
        stress, = run(bars, mode=IntradayLimit.STRESS_STOP).trades
        self.assertEqual(stress.exit.fill.reference_price, D(92))
        self.assertLess(stress.net_pnl, trade.net_pnl)
        self.assertEqual(stress.position.levels, trade.position.levels)

    def test_intraday_target_is_suppressed_and_exclusion_is_reported(self):
        bars = sample(high="120", low="100")
        report = run(bars, through=ENTRY_DAY)
        self.assertEqual(report.trades, ())
        self.assertIsNotNone(report.open_position)
        self.assertIn("entry_target_sequence_unobserved", report.decisions[0].ambiguities)
        denied, = run(bars, mode=IntradayLimit.EXCLUDE).decisions
        self.assertEqual(denied.skip_reason, SkipReason.LIMIT_INTRADAY_EXCLUDED)

    def test_opening_decision_does_not_look_at_same_day_range(self):
        high_first = sample(open="100", high="120", low="92", close="101")
        quiet = sample(open="100", high="104", low="98", close="102")
        first = run(high_first, through=ENTRY_DAY)
        second = run(quiet, through=ENTRY_DAY)
        self.assertEqual(first.decisions, second.decisions)
        self.assertEqual(first.decisions[0].fill_timing, "opening")
        self.assertEqual(first.decisions[0].known_at, XNYS.session_open(ENTRY_DAY))
        self.assertEqual(first.trades[0].exit.reason, ExitReason.STOP_FIRST)
        self.assertIsNotNone(second.open_position)

    def test_future_bars_do_not_change_entry_and_commission_stays_separate(self):
        policy = replace(RISK_POLICY, commission_bps=D(5), commission_per_fill=D("0.07"))
        bars = sample()
        prefix = run(bars, execution=policy, through=ENTRY_DAY)
        changed = change_bar(bars, NEXT_SESSION, open=D(90), high=D(93), low=D(85), close=D(91))
        extended = run(changed, execution=policy)
        self.assertEqual(prefix.decisions, extended.decisions)
        trade, = extended.trades
        self.assertEqual(trade.position.entry.price, D(102))
        self.assertEqual(trade.position.entry.commission, D("0.121"))
        self.assertGreater(trade.position.entry.slippage_cost, D(0))
        self.assertEqual(trade.position.levels, RETEST_LEVELS)
        self.assertEqual(trade.exit.reason, ExitReason.GAP_STOP)
        self.assertEqual(trade.exit.fill.price, D("89.955"))

    def test_no_entry_on_missing_open_and_no_overlapping_positions(self):
        omitted = run([bar for bar in sample() if bar.session != ENTRY_DAY])
        self.assertEqual(omitted.decisions[0].skip_reason, SkipReason.NO_OPENING_BAR)
        later = plan_for(ENTRY_DAY, RETEST_LEVELS)
        report = run(sample(), plans=[plan_for(levels=RETEST_LEVELS), later])
        self.assertEqual(report.decisions[-1].skip_reason, SkipReason.POSITION_OPEN)
        self.assertEqual(report.decisions[-1].scheduled_session, NEXT_SESSION)
        self.assertEqual(report.trades[0].exit.fill.session, date(2026, 11, 25))
