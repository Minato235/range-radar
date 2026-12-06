"""Point-in-time data eligibility and outcome handling for restricted SIP research."""

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

import numpy as np
import pandas as pd

from backtest_execution import BASIS_POINTS, ExecutionPolicy, ExitReason
from research.audit_alpaca_archive import HALTS, M, PRICE_FIELDS, planned_calendar, session_offsets, valid_minutes


class Eligibility(StrEnum):
    COMPLETE = "complete"
    HALT = "documented_trading_halt"
    INCOMPLETE = "incomplete"
    QUARANTINED = "quarantined"
    UNAVAILABLE = "unavailable"


def classify(missed, halt, symbol_status):
    if symbol_status in (Eligibility.QUARANTINED, Eligibility.UNAVAILABLE):
        return np.full(len(missed), symbol_status.value, dtype=object)
    return np.select([missed > 0, halt > 0], [Eligibility.INCOMPLETE.value, Eligibility.HALT.value],
                     default=Eligibility.COMPLETE.value)


def minute_grid(frame, stop, *, start=None, symbol_status=Eligibility.COMPLETE, splits=None):
    """Include every scheduled minute. Missing timestamps carry null prices."""
    dates, opens, _, durations = planned_calendar(stop)
    keep = dates >= pd.Timestamp(start) if start is not None else np.ones(len(dates), dtype=bool)
    dates, opens, durations = dates[keep], opens[keep], durations[keep]
    if start is not None:
        first = pd.Timestamp(start, tz="America/New_York").tz_convert("UTC")
        frame = frame.loc[frame.index >= first]
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("Provide unique, chronological SIP minutes.")
    session_offsets(frame.index, dates, opens, durations)
    day_ids = np.repeat(np.arange(len(dates)), durations)
    session_start = np.r_[0, np.cumsum(durations[:-1])][:len(dates)]
    offsets = np.arange(len(day_ids)) - session_start[day_ids]
    index = pd.to_datetime(opens.asi8[day_ids] + offsets * M, utc=True)
    valid = frame.iloc[valid_minutes(frame)]
    grid = valid.reindex(index)
    grid.index.name = "started_at"
    grid["session"] = dates.to_numpy()[day_ids]
    grid["offset"] = offsets
    grid["session_duration"] = durations[day_ids]
    grid["observed"] = grid["o"].notna()
    grid["whole_halt"] = False
    grid["halt_boundary"] = False
    for day, intervals in HALTS.items():
        if pd.Timestamp(day) not in dates:
            continue
        for first_halted, first_reopen in intervals:
            halt, reopen = (pd.Timestamp(f"{day} {wall}", tz="America/New_York").tz_convert("UTC")
                            for wall in (first_halted, first_reopen))
            grid.loc[halt:reopen - pd.Timedelta(minutes=1), "whole_halt"] = True
            grid.loc[[halt - pd.Timedelta(minutes=1), reopen], "halt_boundary"] = True
    # The original gap audit recognizes only wholly halted minutes. For execution,
    # both minutes that overlap halt transitions are also blocked.
    grid["unexplained"] = ~grid["observed"] & ~grid["whole_halt"] & ~grid["halt_boundary"]
    grid["eligibility"] = classify(grid["unexplained"], grid["whole_halt"] | grid["halt_boundary"], symbol_status)
    factors = np.ones(len(dates))
    for day, factor in (splits or {}).items():
        if not np.isfinite(factor) or factor <= 0:
            raise ValueError("Invalid split factor.")
        factors[dates < pd.Timestamp(day)] *= factor
    grid["split_basis"] = factors[day_ids]
    return grid


def candle_coverage(grid, width, symbol_status=Eligibility.COMPLETE):
    """Produce the frequency's complete schedule, including empty buckets."""
    keys = (grid["session"], grid["offset"] // width)
    rows = grid.assign(started_at=grid.index).groupby(list(keys), sort=True)
    coverage = rows.agg(started_at=("started_at", "first"), duration_minutes=("offset", "size"),
                        observed_minutes=("observed", "sum"), unexplained_minutes=("unexplained", "sum"),
                        documented_halt_minutes=("whole_halt", "sum"), halt_boundary_minutes=("halt_boundary", "sum"))
    coverage.index.names = ["session", "bucket"]
    coverage = coverage.reset_index().set_index("started_at")
    coverage["completed_at"] = coverage.index + pd.to_timedelta(coverage["duration_minutes"], unit="min")
    coverage["partial_duration"] = coverage["duration_minutes"] < width
    coverage["missing_minutes"] = coverage["duration_minutes"] - coverage["observed_minutes"]
    coverage["eligibility"] = classify(coverage["unexplained_minutes"],
                                       coverage["documented_halt_minutes"] + coverage["halt_boundary_minutes"],
                                       symbol_status)
    return coverage


def eligible_history(candles, *, as_of, required_count, allow_partial=False):
    """Test the last scheduled, completed slots. Supply the full coverage grid."""
    if required_count <= 0 or not candles.index.is_unique or not candles.index.is_monotonic_increasing:
        raise ValueError("A positive history and chronological, unique candle grid are required.")
    rows = candles.loc[candles["completed_at"] <= as_of].tail(required_count)
    return (len(rows) == required_count and rows["eligibility"].eq(Eligibility.COMPLETE).all()
            and (allow_partial or not rows["partial_duration"].any()))


def eligible_open(grid, *, information_available_at, opens_at):
    """A signal known at an opening may use that opening, never its earlier candle."""
    return (information_available_at <= opens_at and opens_at in grid.index
            and grid.at[opens_at, "eligibility"] == Eligibility.COMPLETE)


@dataclass(frozen=True)
class RecordedLong:
    trade_id: str
    filled_at: pd.Timestamp
    entry: Decimal
    stop: Decimal
    target: Decimal
    entry_cost_per_share: Decimal = Decimal(0)

    def __post_init__(self):
        if not 0 < self.stop < self.entry < self.target or self.entry_cost_per_share < 0:
            raise ValueError("Expected positive stop < entry < target and nonnegative costs.")


@dataclass(frozen=True)
class Outcome:
    position: RecordedLong
    status: str
    reason: str
    known_at: pd.Timestamp
    exit_price_entry_basis: Decimal | None = None
    net_r: Decimal | None = None
    first_unexplained_at: pd.Timestamp | None = None
    sensitivity_r: dict[str, Decimal] | None = None

    def position_open_at(self, at):
        return self.position.filled_at <= at and (self.status == "unresolved" or at < self.known_at)


def summarize_ledger(outcomes):
    """Keep unresolved entries in the denominator of each sensitivity scenario."""
    outcomes = tuple(outcomes)
    if len({row.position.trade_id for row in outcomes}) != len(outcomes):
        raise ValueError("Each recorded entry must appear once in the outcome ledger.")
    realized = [row.net_r for row in outcomes if row.net_r is not None]
    unresolved = [row.sensitivity_r for row in outcomes if row.net_r is None]
    scenarios = ("total_loss_floor_r", "stop_or_adverse_reopen_stress_r", "target_scenario_r")
    return {"entries": len(outcomes), "resolved": len(realized), "unresolved": len(unresolved),
            "mean_resolved_net_r": sum(realized) / len(realized) if realized else None,
            "mean_net_r_by_scenario": {
                key: (sum(realized) + sum(row[key] for row in unresolved)) / len(outcomes) for key in scenarios
            } if outcomes else {}}


def assess_long_path(position, grid, *, cap_close, policy=ExecutionPolicy()):
    """Assess an already recorded opening fill on its subsequent minute path.

    The supplied grid includes all scheduled slots up to the data boundary.
    An unresolved ledger row continues to represent an open position for exposure
    control. A caller must not reuse the symbol as if the position were closed.
    """
    start = position.filled_at
    if start >= cap_close or start not in grid.index or cap_close != cap_close.floor("min"):
        raise ValueError("The recorded opening fill must precede its cap and be on the minute grid.")
    if grid.at[start, "eligibility"] != Eligibility.COMPLETE:
        raise ValueError("A recorded opening fill requires observable opening data.")
    risk = position.entry - position.stop
    entry_basis = Decimal(str(grid.at[start, "split_basis"]))

    def price(row, field):
        return Decimal(str(getattr(row, field))) * entry_basis / Decimal(str(row.split_basis))

    def net(reference, target=False):
        fill = reference if target else reference * (1 - policy.slippage_bps / BASIS_POINTS)
        cost = policy.commission_per_fill / policy.shares + fill * policy.commission_bps / BASIS_POINTS
        return fill, (fill - position.entry - position.entry_cost_per_share - cost) / risk

    def unresolved(reason, known, gap=None, first_reliable=None):
        stress = min(position.stop, first_reliable) if first_reliable is not None else position.stop
        return Outcome(position, "unresolved", reason, known, first_unexplained_at=gap, sensitivity_r={
            "total_loss_floor_r": net(Decimal(0))[1], "stop_or_adverse_reopen_stress_r": net(stress)[1],
            "target_scenario_r": net(position.target, target=True)[1],
        })

    reopening = False
    gap = None
    last_close = start
    for row in grid.loc[(grid.index >= start) & (grid.index < cap_close)].itertuples():
        last_close = row.Index + pd.Timedelta(minutes=1)
        if row.eligibility == Eligibility.HALT:
            reopening = True
            continue
        if row.eligibility != Eligibility.COMPLETE:
            if gap is None:
                gap = row.Index
            continue
        opening = price(row, "o")
        if gap is not None:
            return unresolved("unobserved_execution_path", last_close, gap, opening)
        if row.Index > start and opening <= position.stop:
            reason, reference, known = ExitReason.GAP_STOP, opening, row.Index
        elif not reopening and opening > position.target and row.Index > start:
            reason, reference, known = ExitReason.GAP_TARGET, position.target, row.Index
        elif price(row, "l") <= position.stop:
            reason, reference, known = ExitReason.STOP, position.stop, last_close
        elif not reopening and price(row, "h") > position.target:
            reason, reference, known = ExitReason.TARGET, position.target, last_close
        elif last_close == cap_close:
            reason, reference, known = ExitReason.TIME, price(row, "c"), last_close
        else:
            reopening = False
            continue
        fill, result = net(reference, reason in (ExitReason.TARGET, ExitReason.GAP_TARGET))
        return Outcome(position, "resolved", reason.value, known, fill, result)
    if gap is not None:
        return unresolved("unobserved_execution_path", last_close, gap)
    reason = "documented_halt_at_cap" if last_close == cap_close else "archive_boundary_before_cap"
    return unresolved(reason, last_close)
