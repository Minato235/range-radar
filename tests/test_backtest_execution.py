from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
import sqlite3
import unittest
import zlib

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import (
    DailyBar, EntryPlan, ExecutionPolicy, ExitReason, Levels, PatternObservation, SkipReason, run_execution,
)
from range_detection import RangeRules
from trade_setups import analyze_setups


XNYS = xcals.get_calendar("XNYS")
SIGNAL_DAY = date(2026, 11, 20)
ENTRY_DAY = date(2026, 11, 23)
LEVELS = Levels(D(98), D(102), D(110), D(94), D(96))
NO_SLIPPAGE = ExecutionPolicy(slippage_bps=D(0))


def plan_for(session=SIGNAL_DAY, levels=LEVELS, *, symbol="TEST"):
    closes = XNYS.session_close(session).to_pydatetime()
    return EntryPlan(PatternObservation(symbol, "Range-bound", session, closes), levels, closes)


def fixture_bars(end="2026-12-04"):
    return [
        DailyBar(label.date(), D(100), D(104), D(98), D(101), D(3_000_000))
        for label in XNYS.sessions_in_range("2026-10-19", end)
    ]


def change_bar(bars, session, **changes):
    return [replace(bar, **changes) if bar.session == session else bar for bar in bars]


class ExecutionAcceptanceTests(unittest.TestCase):
    def test_hona_gap_above_entry_cap_never_fills(self):
        db = Path(__file__).resolve().parents[1] / ".range-radar" / "radar.sqlite3"
        if not db.is_file():
            self.skipTest("The ignored local Yahoo Finance cache is unavailable.")
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            saved_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='saved_scan'"
            ).fetchone()
            row = conn.execute("SELECT payload FROM saved_scan WHERE slot=1").fetchone() if saved_table else None
            saved = json.loads(zlib.decompress(row[0])) if row else None
            record = next((
                item for item in saved["results"] if item["member"]["symbol"] == "HONA"
            ), None) if saved and saved["session"] == "2026-11-27" else None
            if record:
                history = record["history"]
                index, prices = history["sessions"], history["ohlcv"]
            else:
                row = conn.execute("SELECT payload FROM cache WHERE key='bars:HONA'").fetchone()
                if row is None:
                    self.skipTest("HONA is unavailable in the local cache.")
                history = json.loads(row[0])
                index, prices = history["index"], history["data"]
        bars = pd.DataFrame(
            prices, index=pd.DatetimeIndex(index), columns=["Open", "High", "Low", "Close", "Volume"],
        ).loc["2026-09-03":"2026-11-27"]
        if len(bars) != 60:
            self.skipTest("The audited HONA window is incomplete in this cache.")
        setup = analyze_setups(bars, RangeRules(), as_of=pd.Timestamp(SIGNAL_DAY)).current
        self.assertEqual((setup.pattern, setup.status), ("Range-bound", "Watch"))
        legacy = setup.levels
        self.assertAlmostEqual(legacy.entry_high, 153.35, places=2)
        self.assertAlmostEqual(legacy.entry, 149.88, places=2)
        self.assertAlmostEqual(legacy.target, 166.83, places=2)
        self.assertAlmostEqual(legacy.stop, 145.39, places=2)
        levels = Levels(*(D(str(getattr(legacy, key))) for key in ("entry_low", "entry_high", "target", "stop", "invalidation")))
        tape = [DailyBar(label.date(), *(D(str(value)) for value in values)) for label, values in zip(bars.index, bars.to_numpy(), strict=True)]
        result = run_execution(tape, [plan_for(levels=levels, symbol="HONA")])
        self.assertEqual(len(result.decisions), 1)
        decision = result.decisions[0]
        self.assertEqual(decision.scheduled_session, ENTRY_DAY)
        self.assertAlmostEqual(float(decision.opening_price), 157.07, places=2)
        self.assertEqual(decision.skip_reason, SkipReason.OPEN_ABOVE_CAP)
        self.assertEqual(result.trades, ())
        self.assertIsNone(result.open_position)

    def test_valid_open_uses_actual_slipped_fill_and_commission(self):
        policy = ExecutionPolicy(slippage_bps=D(10), commission_bps=D(10), commission_per_fill=D(1), shares=10)
        result = run_execution(fixture_bars(), [plan_for()], policy=policy, through=ENTRY_DAY)
        decision, = result.decisions
        position = result.open_position
        self.assertIsNone(decision.skip_reason)
        self.assertEqual(decision.average_volume, D(3_000_000))
        self.assertEqual(position.entry.price, D("100.10"))
        self.assertEqual(position.entry.commission, D("2.001"))
        self.assertEqual(position.entry.known_at, XNYS.session_open(ENTRY_DAY))
        self.assertEqual(decision.reward_to_risk, D("9.90") / D("6.10"))

    def test_adverse_opening_gap_exits_at_open_with_slippage(self):
        gap_day = date(2026, 11, 24)
        bars = change_bar(fixture_bars(), gap_day, open=D(90), high=D(92), low=D(89), close=D(91))
        policy = ExecutionPolicy(slippage_bps=D(10), commission_per_fill=D(1), shares=10)
        trade, = run_execution(bars, [plan_for()], policy=policy).trades
        self.assertEqual(trade.exit.reason, ExitReason.GAP_STOP)
        self.assertEqual(trade.exit.fill.known_at, XNYS.session_open(gap_day))
        self.assertEqual(trade.exit.fill.price, D("89.91"))
        self.assertEqual(trade.net_pnl, D("-103.90"))

    def test_both_touched_choose_stop_first(self):
        collision = date(2026, 11, 24)
        bars = change_bar(fixture_bars(), collision, high=D(112), low=D(93))
        trade, = run_execution(bars, [plan_for()], policy=NO_SLIPPAGE).trades
        self.assertEqual(trade.exit.reason, ExitReason.STOP_FIRST)
        self.assertEqual(trade.exit.fill.price, LEVELS.stop)
        self.assertEqual(trade.exit.fill.known_at, XNYS.session_close(collision))

    def test_time_exits_count_exchange_sessions_across_thanksgiving(self):
        for count, expected in (
            (3, date(2026, 11, 25)), (5, date(2026, 11, 30)), (7, date(2026, 12, 2)),
        ):
            with self.subTest(count=count):
                trade, = run_execution(
                    fixture_bars(), [plan_for()], policy=replace(NO_SLIPPAGE, holding_sessions=count),
                ).trades
                self.assertEqual(trade.position.entry.session, ENTRY_DAY)
                self.assertEqual(trade.exit.reason, ExitReason.TIME)
                self.assertEqual(trade.exit.fill.session, expected)
                self.assertEqual(trade.exit.fill.known_at, XNYS.session_close(expected))
                self.assertEqual(trade.exit.fill.price, D(101))

    def test_liquidity_recheck_ignores_large_entry_day_volume(self):
        bars = [
            replace(bar, volume=D(2_000_000) if bar.session < ENTRY_DAY else D(100_000_000))
            for bar in fixture_bars()
        ]
        result = run_execution(bars, [plan_for()])
        decision, = result.decisions
        self.assertEqual(decision.average_volume, D(2_000_000))
        self.assertEqual(decision.skip_reason, SkipReason.LOW_LIQUIDITY)
        self.assertEqual(result.trades, ())

    def test_future_candles_cannot_change_opening_decision(self):
        tape = fixture_bars()
        prefix = [bar for bar in tape if bar.session <= ENTRY_DAY]
        later_plan = plan_for(date(2026, 11, 24))
        mutated = change_bar(tape, ENTRY_DAY, high=D(112), low=D(92), close=D(95), volume=D(0))
        early = run_execution(prefix, [plan_for()], policy=NO_SLIPPAGE)
        masked = run_execution(mutated, [plan_for(), later_plan], policy=NO_SLIPPAGE, through=ENTRY_DAY)
        full = run_execution(mutated, [plan_for(), later_plan], policy=NO_SLIPPAGE)
        self.assertEqual(masked.decisions, early.decisions)
        self.assertEqual(full.decisions[0], early.decisions[0])
        self.assertEqual(masked.trades[0].position.entry, early.open_position.entry)
        self.assertEqual(masked.trades[0].exit.reason, ExitReason.STOP_FIRST)

    def test_entry_day_protective_stop_is_active(self):
        bars = change_bar(fixture_bars(), ENTRY_DAY, low=D(93))
        trade, = run_execution(bars, [plan_for()], policy=NO_SLIPPAGE).trades
        self.assertEqual(trade.position.entry.session, ENTRY_DAY)
        self.assertEqual(trade.exit.fill.session, ENTRY_DAY)
        self.assertEqual(trade.exit.reason, ExitReason.STOP)
        self.assertEqual(trade.exit.fill.price, LEVELS.stop)

    def test_new_range_cannot_move_open_trade_levels(self):
        later_session = date(2026, 11, 24)
        recalc = plan_for(later_session, Levels(D(103), D(104), D(118), D(101), D(102)))
        target_session = date(2026, 11, 25)
        bars = change_bar(fixture_bars(), target_session, high=D(111))
        result = run_execution(bars, [plan_for(), recalc], policy=NO_SLIPPAGE)
        self.assertEqual(result.decisions[-1].skip_reason, SkipReason.POSITION_OPEN)
        trade, = result.trades
        self.assertEqual(trade.position.levels, LEVELS)
        self.assertEqual(trade.exit.reason, ExitReason.TARGET)
        self.assertEqual(trade.exit.fill.session, target_session)
        self.assertEqual(trade.exit.fill.price, LEVELS.target)

    def test_reward_to_risk_gate_is_based_on_actual_entry_price(self):
        bars = change_bar(fixture_bars(), ENTRY_DAY, open=D(102))
        decision, = run_execution(bars, [plan_for()], policy=NO_SLIPPAGE).decisions
        self.assertEqual(decision.reward_to_risk, D(1))
        self.assertEqual(decision.skip_reason, SkipReason.REWARD_TO_RISK)

    def test_entry_expires_when_open_is_missing_or_price_is_outside_band(self):
        fixtures = (
            ([bar for bar in fixture_bars() if bar.session != ENTRY_DAY], SkipReason.NO_OPENING_BAR),
            (change_bar(fixture_bars(), ENTRY_DAY, open=D(97), low=D(97)), SkipReason.OPEN_BELOW_FLOOR),
            (change_bar(fixture_bars(), ENTRY_DAY, open=D(103)), SkipReason.OPEN_ABOVE_CAP),
            (change_bar(fixture_bars(), ENTRY_DAY, open=D(102)), SkipReason.SLIPPED_ABOVE_CAP),
        )
        for bars, reason in fixtures:
            with self.subTest(reason=reason):
                result = run_execution(bars, [plan_for()])
                decision, = result.decisions
                self.assertEqual(decision.skip_reason, reason)
                self.assertEqual(result.trades, ())
                self.assertIsNone(result.open_position)

    def test_known_at_and_late_plan(self):
        plan = plan_for()
        early = replace(plan.observation, known_at=plan.known_at - timedelta(minutes=1))
        with self.assertRaisesRegex(ValueError, "before its exchange session close"):
            run_execution(fixture_bars(), [replace(plan, observation=early)])
        late = replace(plan, known_at=XNYS.session_open(ENTRY_DAY).to_pydatetime())
        before_open = run_execution(fixture_bars(), [late], through=SIGNAL_DAY)
        self.assertEqual(before_open.decisions, ())
        self.assertIsNone(before_open.pending_plan)
        decision, = run_execution(fixture_bars(), [late]).decisions
        self.assertEqual(decision.skip_reason, SkipReason.LATE_PLAN)
        self.assertEqual(decision.known_at, late.known_at)

    def test_closing_invalidation_uses_frozen_level_and_next_open(self):
        bars = change_bar(fixture_bars(), ENTRY_DAY, low=D(95), close=D(95))
        bars = change_bar(bars, date(2026, 11, 24), open=D(97), low=D(96))
        trade, = run_execution(bars, [plan_for()], policy=NO_SLIPPAGE).trades
        self.assertEqual(trade.exit.reason, ExitReason.INVALIDATION)
        self.assertEqual(trade.exit.fill.session, date(2026, 11, 24))
        self.assertEqual(trade.exit.fill.price, D(97))

    def test_missing_time_exit_uses_next_observed_open(self):
        bars = [bar for bar in fixture_bars() if bar.session != date(2026, 11, 25)]
        trade, = run_execution(bars, [plan_for()], policy=replace(NO_SLIPPAGE, holding_sessions=3)).trades
        self.assertEqual(trade.exit.reason, ExitReason.TIME)
        self.assertEqual(trade.exit.fill.session, date(2026, 11, 27))
        self.assertEqual(trade.exit.fill.known_at, XNYS.session_open(date(2026, 11, 27)))

    def test_gap_above_target_caps_fill_without_same_bar_ambiguity(self):
        day = date(2026, 11, 24)
        bars = change_bar(fixture_bars(), day, open=D(112), high=D(114), low=D(93))
        trade, = run_execution(bars, [plan_for()]).trades
        self.assertEqual(trade.exit.reason, ExitReason.GAP_TARGET)
        self.assertEqual(trade.exit.fill.price, LEVELS.target)

    def test_rejects_out_of_order_sessions_and_decisions(self):
        with self.assertRaisesRegex(ValueError, "ascending"):
            run_execution(reversed(fixture_bars()), [plan_for()])
        with self.assertRaisesRegex(ValueError, "known_at order"):
            run_execution(fixture_bars(), [plan_for(ENTRY_DAY), plan_for()])
