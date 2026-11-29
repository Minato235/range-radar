"""Training-only daily direct resistance breakouts on a saved local snapshot."""

import argparse
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from typing import Iterable

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import (
    HOLDING_CAPS, LIQUIDITY_SESSIONS, DailyBar, EntryPlan, ExecutionPolicy, PatternObservation, run_execution,
)
from range_detection import RangeMetrics, RangeRules, Zone, assess_range, review_support
from support_bounce import (
    BASELINE, FORMATION_LOOKBACKS, PRICE_COLUMNS, TRAINING_END, TRAINING_START,
    _levels, _read_csv, _summarize, _trade_rows, write_study,
)
from trade_setups import SetupRules, _retain_broken_reference, breakout_levels, check_breakout


RULES = SetupRules()
ENTRY_CAP_PCT = 10.0
COST_POLICIES = {
    "baseline": ExecutionPolicy(),
    "10bps_slippage": ExecutionPolicy(slippage_bps=Decimal(10)),
    "20bps_slippage_5bps_commission": ExecutionPolicy(slippage_bps=Decimal(20), commission_bps=Decimal(5)),
}


@dataclass(frozen=True)
class Reference:
    session: date
    metrics: RangeMetrics
    close: float


@dataclass(frozen=True)
class BreakoutObservation:
    session: date
    known_at: datetime
    reference_session: date
    previous_close: float
    resistance_low: float
    resistance_ceiling: float
    range_width: float
    range_quality: int
    close: float
    high: float
    volume: float
    prior_volume_average: float
    relative_volume: float | None
    minimum_close: float
    status: str
    plan: EntryPlan | None = None


def _observe(
    symbol: str, session: date, known_at: datetime, reference: Reference,
    high: float, close: float, volume: float, prior_volume: float, cutoff: date,
) -> BreakoutObservation:
    metrics = reference.metrics
    check = check_breakout(metrics, close, volume, prior_volume, RULES)
    prices = breakout_levels(metrics, RULES, floor_pct=RULES.breakout_buffer_pct, cap_pct=ENTRY_CAP_PCT)
    plan = None
    status = check.rejection
    if status is None:
        if close > prices.entry_high:
            status = "extended_breakout_close"
        elif session >= cutoff:
            status = "partition_boundary"
        else:
            try:
                levels = _levels(prices)
            except ValueError:
                status = "invalid_trade_levels"
            else:
                status = "signal"
                plan = EntryPlan(PatternObservation(symbol, "Direct resistance breakout", session, known_at), levels, known_at)
    band = metrics.resistance
    return BreakoutObservation(
        session, known_at, reference.session, reference.close, band.low, band.high,
        band.center - metrics.support.center, metrics.quality, close, high, volume, prior_volume,
        check.relative_volume, check.minimum_close, status, plan,
    )


def qualifying_references(frame, lookback):
    """Yield each completed session's qualified inside-close range, if one exists."""
    rules = replace(RangeRules(), lookback=lookback)
    previous: Reference | None = None
    broken_support: Zone | None = None
    consecutive = 0
    for i, (label, bar) in enumerate(frame.iterrows()):
        if pd.isna(bar.Open):
            previous = None
            consecutive = 0
            yield None
            continue
        session = label.date()
        close = float(bar.Close)
        consecutive += 1
        if consecutive < lookback:
            yield None
            continue
        window = frame.iloc[i - lookback + 1:i + 1]
        assessment = assess_range(window, rules)
        if broken_support is not None:
            retained = review_support(window, broken_support, rules, reference="Prior close range")
            if retained.last_break is None:
                broken_support = None
            else:
                assessment = _retain_broken_reference(assessment, retained)
        if previous is not None and close < previous.metrics.support.low:
            broken_support = previous.metrics.support
            review = review_support(window, broken_support, rules, reference="Prior close range")
            assessment = _retain_broken_reference(assessment, review)
        metrics = assessment.metrics
        previous = (
            Reference(session, metrics, close)
            if metrics is not None and assessment.status != "Reject" and metrics.support.low <= close <= metrics.resistance.high
            else None
        )
        yield previous


def _observe_sessions(symbol, frame, calendar, start, lookback):
    cutoff = calendar.session_offset(TRAINING_END, -29).date()
    previous = None
    observations = []
    for i, ((label, bar), current) in enumerate(zip(frame.iterrows(), qualifying_references(frame, lookback), strict=True)):
        session = label.date()
        if previous is not None and session >= start and bar.High > previous.metrics.resistance.high:
            baseline = float(frame["Volume"].iloc[i - LIQUIDITY_SESSIONS:i].mean())
            observations.append(_observe(
                symbol, session, calendar.session_close(label).to_pydatetime(), previous,
                float(bar.High), float(bar.Close), float(bar.Volume), baseline, cutoff,
            ))
        previous = current
    return observations


def training_bars(symbol: str, bars: Iterable[DailyBar], start: date, end: date, warmup_start: date):
    if not warmup_start <= start or not TRAINING_START <= start <= end <= TRAINING_END:
        raise ValueError("Breakout research accepts only the 2016–2020 training partition and earlier warm-up.")
    calendar = xcals.get_calendar("XNYS")
    sessions = calendar.sessions_in_range(warmup_start, end)
    expected = {label.date() for label in sessions}
    selected = [bar for bar in bars if warmup_start <= bar.session <= end]
    dates = [bar.session for bar in selected]
    if dates != sorted(set(dates)) or not set(dates) <= expected:
        raise ValueError(f"{symbol}: bars must have unique, ascending XNYS session dates.")
    tape = [bar for bar in selected if bar.volume > 0]
    available = {bar.session for bar in tape}
    frame = pd.DataFrame(
        [[float(getattr(bar, column.lower())) for column in PRICE_COLUMNS] for bar in tape],
        index=pd.DatetimeIndex([bar.session for bar in tape]), columns=PRICE_COLUMNS,
    ).reindex(sessions)
    coverage = {
        "symbol": symbol, "training_bars": sum(day >= start for day in available),
        "warmup_bars": sum(day < start for day in available),
        "missing_training_sessions": sorted(day for day in expected - available if day >= start),
    }
    return calendar, tape, available, frame, coverage


def execute_configurations(tape, plans, available, end):
    runs = []
    for cap in HOLDING_CAPS:
        for cost, base in COST_POLICIES.items():
            policy = replace(base, holding_sessions=cap, strict_time_cap=True)
            report = run_execution(tape, plans, policy=policy, through=end) if plans else None
            trades = _trade_rows(report, available)
            runs.append({
                "holding_cap": cap, "cost_scenario": cost, "metrics": _summarize(report, trades, len(plans), policy),
                "entry_decisions": report.decisions if report else (), "trades": trades,
                "pending_plan": report.pending_plan if report else None,
                "open_position": report.open_position if report else None,
                "unresolved_exit": report.unresolved_exit if report else None,
            })
    return runs


def run_direct_breakout(
    symbol: str, bars: Iterable[DailyBar], *, start: date, end: date, warmup_start: date,
) -> dict:
    calendar, tape, available, frame, coverage = training_bars(symbol, bars, start, end, warmup_start)
    comparisons = []
    for lookback in FORMATION_LOOKBACKS:
        observations = _observe_sessions(symbol, frame, calendar, start, lookback)
        plans = [item.plan for item in observations if item.plan is not None]
        runs = execute_configurations(tape, plans, available, end)
        comparisons.append({"formation_lookback": lookback, "observations": observations, "runs": runs})
    return {**coverage, "comparisons": comparisons}


def build_study(
    manifest: Path, *, run_symbol=run_direct_breakout, strategy="direct_resistance_breakout", breakout_rules=None,
) -> dict:
    snapshot = manifest.read_bytes()
    spec = json.loads(snapshot)
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end) != (TRAINING_START, TRAINING_END) or warmup >= start:
        raise ValueError("Expected the saved full 2016–2020 training snapshot with earlier warm-up.")
    symbols = []
    for entry in spec["securities"]:
        csv_path = manifest.parent / entry["bars_csv"]
        if sha256(csv_path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"{entry['symbol']}: CSV checksum differs from the source manifest.")
        bars, issues = _read_csv(csv_path, warmup, end)
        if issues:
            raise ValueError(f"{entry['symbol']}: saved snapshot contains invalid rows: {issues}")
        symbol = run_symbol(entry["symbol"], bars, start=start, end=end, warmup_start=warmup)
        symbol["source"] = entry
        symbols.append(symbol)
    return {
        "strategy": strategy, "status": "exploratory", "legacy_baseline": BASELINE,
        "dataset": spec["dataset"], "training_start": start, "training_end": end, "warmup_start": warmup,
        "source_manifest_sha256": sha256(snapshot).hexdigest(), "vendor": spec["vendor"],
        "formation_rules": asdict(RangeRules()), "breakout_rules": breakout_rules if breakout_rules is not None else {
            "minimum_breakout_and_entry_floor_pct": RULES.breakout_buffer_pct,
            "entry_cap_pct": ENTRY_CAP_PCT, "relative_volume_minimum": RULES.breakout_volume_multiple,
            "stop_buffer_pct": RULES.stop_buffer_pct, "target_width_multiple": RULES.breakout_target_multiple,
        },
        "cost_scenarios": {name: asdict(policy) for name, policy in COST_POLICIES.items()}, "symbols": symbols,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    study = build_study(args.manifest)
    write_study(study, args.output)
    print(f"Wrote exploratory evaluations for {len(study['symbols'])} symbols to {args.output}")


if __name__ == "__main__":
    main()
