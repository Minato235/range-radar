"""Training-only breakout retests using the existing visual setup rules and execution engine."""

import argparse
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

import pandas as pd

from backtest_execution import LIQUIDITY_SESSIONS, DailyBar, EntryPlan, PatternObservation
from direct_breakout import RULES, Reference, build_study, execute_configurations, qualifying_references, training_bars
from support_bounce import FORMATION_LOOKBACKS, TRAINING_END, _levels, write_study
from trade_setups import _Breakout, _retest, breakout_levels, check_breakout
from range_detection import RangeRules


@dataclass
class _Episode:
    session: date
    reference: Reference
    state: _Breakout
    recovery_recorded: bool = False


@dataclass(frozen=True)
class RetestEvent:
    kind: str
    session: date
    known_at: datetime
    reference_session: date
    breakout_session: date
    resistance_floor: float
    resistance_ceiling: float
    range_width: float
    close: float | None = None
    reason: str | None = None
    relative_volume: float | None = None
    plan: EntryPlan | None = None


def _observe_sessions(symbol, frame, calendar, start, lookback):
    cutoff = calendar.session_offset(TRAINING_END, -29).date()
    previous = None
    active = None
    events = []
    ranges = 0

    def record(kind, label, reference, breakout_day, *, close=None, reason=None, relative_volume=None, plan=None):
        metrics = reference.metrics
        events.append(RetestEvent(
            kind, label.date(), calendar.session_close(label).to_pydatetime(), reference.session, breakout_day,
            metrics.resistance.low, metrics.resistance.high, metrics.resistance.center - metrics.support.center,
            close, reason, relative_volume, plan,
        ))

    for i, ((label, bar), current) in enumerate(zip(frame.iterrows(), qualifying_references(frame, lookback), strict=True)):
        reference, previous = previous, current
        session = label.date()
        if session < start:
            continue
        if pd.isna(bar.Open):
            if active is not None:
                record("missing_session", label, active.reference, active.session)
                active = None
            continue
        ranges += reference is not None
        close, low, high = float(bar.Close), float(bar.Low), float(bar.High)

        if active is None:
            if reference is None or high <= reference.metrics.resistance.high:
                continue
            prior_volume = float(frame["Volume"].iloc[i - LIQUIDITY_SESSIONS:i].mean())
            check = check_breakout(reference.metrics, close, float(bar.Volume), prior_volume, RULES)
            record("breakout_attempt", label, reference, session, close=close,
                   reason=check.rejection, relative_volume=check.relative_volume)
            if check.rejection is None:
                record("confirmed_breakout", label, reference, session, close=close, relative_volume=check.relative_volume)
                if session >= cutoff:
                    record("partition_boundary", label, reference, session, close=close)
                else:
                    active = _Episode(session, reference, _Breakout(reference.metrics, i, "Breakout confirmed."))
            continue

        reference, breakout_day = active.reference, active.session
        state = active.state
        age = i - state.index
        touched_before = state.touched
        setup, _ = _retest(state, low, high, close, age, RULES, RangeRules().watch_below_pct)
        if setup.pattern == "Invalidation":
            record("invalidated", label, reference, breakout_day, close=close, reason=setup.reason)
            active = None
            continue

        if state.touched and not touched_before:
            record("retest_attempt", label, reference, breakout_day, close=close)
        if state.touched:
            band = breakout_levels(reference.metrics, RULES, floor_pct=0, cap_pct=RULES.retest_tolerance_pct)
            if close < band.entry_low:
                record("failed_retest", label, reference, breakout_day, close=close, reason=setup.reason)
            elif close > band.entry_high:
                record("extended_recovery", label, reference, breakout_day, close=close, reason="Recovery close above entry cap.")
            else:
                if not active.recovery_recorded:
                    record("confirmed_recovery", label, reference, breakout_day, close=close)
                    active.recovery_recorded = True
                if setup.status == "Watch":
                    levels = _levels(setup.levels)
                    known_at = calendar.session_close(label).to_pydatetime()
                    plan = EntryPlan(PatternObservation(symbol, "Breakout retest", session, known_at), levels, known_at)
                    record("signal", label, reference, breakout_day, close=close, plan=plan)
                    active = None
                    continue
                record("plan_rejected", label, reference, breakout_day, close=close, reason=setup.reason)

        if age == RULES.retest_window:
            record("expired", label, reference, breakout_day, close=close,
                   reason="no_eligible_recovery" if state.touched else "no_retest_touch")
            active = None

    return ranges, events


def run_breakout_retest(
    symbol: str, bars: Iterable[DailyBar], *, start: date, end: date, warmup_start: date,
) -> dict:
    calendar, tape, available, frame, coverage = training_bars(symbol, bars, start, end, warmup_start)
    comparisons = []
    for lookback in FORMATION_LOOKBACKS:
        ranges, events = _observe_sessions(symbol, frame, calendar, start, lookback)
        plans = [item.plan for item in events if item.plan is not None]
        runs = execute_configurations(tape, plans, available, end)
        comparisons.append({
            "formation_lookback": lookback, "qualifying_prior_range_sessions": ranges, "events": events, "runs": runs,
        })
    return {**coverage, "comparisons": comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    study = build_study(args.manifest, run_symbol=run_breakout_retest, strategy="breakout_retest", breakout_rules={
        "minimum_breakout_distance_pct": RULES.breakout_buffer_pct, "relative_volume_minimum": RULES.breakout_volume_multiple,
        "retest_window_sessions": RULES.retest_window, "entry_floor_pct": 0, "entry_cap_pct": RULES.retest_tolerance_pct,
        "target_width_multiple": RULES.breakout_target_multiple, "stop_buffer_pct": RULES.stop_buffer_pct,
        "minimum_reward_to_risk": RULES.min_reward_to_risk,
    })
    write_study(study, args.output)
    print(f"Wrote exploratory retest evaluations for {len(study['symbols'])} symbols to {args.output}")


if __name__ == "__main__":
    main()
