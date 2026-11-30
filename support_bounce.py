"""Exploratory Phase 3.3A range-bound support bounces on local training data."""

import argparse
from collections import Counter
import csv
from dataclasses import asdict, dataclass, is_dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from typing import Iterable

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import (
    BASIS_POINTS, HOLDING_CAPS, DailyBar, EntryPlan, ExecutionPolicy, ExecutionReport, Levels, PatternObservation, run_execution,
)
from range_detection import RangeMetrics, RangeRules, Zone, assess_range, review_support
from trade_setups import SetupRules, TradeLevels, _range_setup, _retain_broken_reference


BASELINE = "v0.2.5 (e89d0af)"
FORMATION_LOOKBACKS = (40, 60)
TRAINING_START = date(2016, 1, 1)
TRAINING_END = date(2020, 12, 31)
RESISTANCE_PROXIMITY = 0.10
PRICE_COLUMNS = ("Open", "High", "Low", "Close", "Volume")


@dataclass(frozen=True)
class Candidate:
    session: date
    known_at: datetime
    status: str
    reason: str
    quality: int | None = None
    support_state: str | None = None
    detail: str | None = None
    plan: EntryPlan | None = None


@dataclass(frozen=True)
class RangeObservation:
    kind: str
    session: date
    known_at: datetime
    reference_session: date
    price: float
    level: float


DEFAULT_CALENDAR = "XNYS"


def _training_sessions(start: date, end: date, calendar_name: str = DEFAULT_CALENDAR) -> pd.DatetimeIndex:
    if not TRAINING_START <= start <= end <= TRAINING_END:
        raise ValueError("Phase 3.3A accepts only the 2016–2020 training partition.")
    return xcals.get_calendar(calendar_name).sessions_in_range(start, end)


def _levels(levels: TradeLevels) -> Levels:
    return Levels(*(Decimal(str(getattr(levels, key))) for key in (
        "entry_low", "entry_high", "target", "stop", "invalidation",
    )))


def _formation_ledger(
    symbol: str, tape: list[DailyBar], sessions: pd.DatetimeIndex, lookback: int, start: date,
    *, signal_metrics: dict[date, RangeMetrics] | None = None,
    calendar_name: str = DEFAULT_CALENDAR, min_average_volume: int | None = None,
    partition_end: date = TRAINING_END,
) -> tuple[list[Candidate], list[RangeObservation]]:
    if not tape:
        return [], []
    calendar = xcals.get_calendar(calendar_name)
    cutoff = calendar.session_offset(calendar.date_to_session(partition_end, direction="previous"), -29)
    scan_rules = replace(RangeRules(), lookback=lookback)
    if min_average_volume is not None:
        scan_rules = replace(scan_rules, min_average_volume=min_average_volume)
    setup_rules = SetupRules()
    frame = pd.DataFrame(
        [[float(getattr(bar, column.lower())) for column in PRICE_COLUMNS] for bar in tape],
        index=pd.DatetimeIndex([bar.session for bar in tape]), columns=PRICE_COLUMNS,
    ).reindex(sessions)
    available = frame["Open"].notna().tolist()
    candidates: list[Candidate] = []
    observations: list[RangeObservation] = []
    previous: tuple[date, RangeMetrics] | None = None
    broken_support: Zone | None = None
    consecutive = 0

    for i, label in enumerate(sessions):
        session = label.date()
        in_study = session >= start
        known_at = calendar.session_close(label).to_pydatetime()
        if not available[i]:
            consecutive = 0
            previous = None
            if in_study:
                candidates.append(Candidate(session, known_at, "unavailable", "No tradable daily bar."))
            continue
        consecutive += 1
        if consecutive < lookback:
            if in_study:
                candidates.append(Candidate(session, known_at, "warmup", f"Need {lookback} consecutive tradable sessions."))
            continue

        # Legacy pivot confirmation and support review see only this completed window.
        window = frame.iloc[i - lookback + 1:i + 1]
        close = float(window["Close"].iloc[-1])
        assessment = assess_range(window, scan_rules)
        if broken_support is not None:
            retained = review_support(window, broken_support, scan_rules, reference="Prior close range")
            if retained.last_break is None:
                broken_support = None
            else:
                assessment = _retain_broken_reference(assessment, retained)

        if previous is not None:
            prior_session, prior = previous
            ceiling = prior.resistance.high
            width = prior.resistance.center - prior.support.center
            if in_study and ceiling - RESISTANCE_PROXIMITY * width <= close <= ceiling:
                observations.append(RangeObservation("resistance_proximity", session, known_at, prior_session, close, ceiling))
            if close < prior.support.low:
                broken_support = prior.support
                if in_study:
                    observations.append(RangeObservation("support_breakdown", session, known_at, prior_session, close, broken_support.low))
                review = review_support(window, broken_support, scan_rules, reference="Prior close range")
                assessment = _retain_broken_reference(assessment, review)

        metrics = assessment.metrics
        previous = (session, metrics) if (
            metrics is not None and assessment.status != "Reject" and metrics.support.low <= close <= metrics.resistance.high
        ) else None
        if not in_study:
            continue
        setup = _range_setup(assessment, close, setup_rules, scan_rules.watch_below_pct)
        status = setup.status.lower()
        plan = None
        reason = setup.reason
        if setup.status == "Watch" and setup.levels is not None:
            if label >= cutoff:
                partition = "Training" if partition_end == TRAINING_END else "Validation"
                status, reason = "partition_boundary", f"{partition} partition reserves its last 30 sessions from new signals."
            else:
                status = "signal"
                plan = EntryPlan(PatternObservation(symbol, setup.pattern, session, known_at), _levels(setup.levels), known_at)
                if signal_metrics is not None and metrics is not None:
                    signal_metrics[session] = metrics
        candidates.append(Candidate(
            session, known_at, status, reason, metrics.quality if metrics else None,
            setup.support_review.state if setup.support_review else None, setup.confirmation, plan,
        ))

    return candidates, observations


def _summarize(report: ExecutionReport | None, trades: list[dict], signals: int, policy: ExecutionPolicy) -> dict:
    scored = [row for row in trades if not row["unobserved_sessions"]]
    net = [row["net_pnl"] for row in scored]
    gross = sum((row["gross_pnl"] for row in scored), Decimal(0))
    winners = [value for value in net if value > 0]
    losers = [value for value in net if value < 0]
    gains = sum(winners, Decimal(0))
    losses = -sum(losers, Decimal(0))
    fills = sum(decision.skip_reason is None for decision in report.decisions) if report else 0
    realized_r = [row["realized_r"] for row in scored]
    unresolved_positions = [item for item in (report.open_position, report.unresolved_exit.position if report.unresolved_exit else None) if item] if report else []
    actual_fills = [row[key] for row in trades for key in ("entry", "exit")] + [item.entry for item in unresolved_positions]
    uncertain = [(row["entry"], row["frozen_levels"]) for row in trades if row["unobserved_sessions"]]
    uncertain.extend((position.entry, position.levels) for position in unresolved_positions)
    commissions = sum((item.commission for item in actual_fills), Decimal(0))
    slippage = sum((item.slippage_cost for item in actual_fills), Decimal(0))
    sensitivity = {}
    for name, gap_factor in (("at_stop", Decimal(1)), ("five_percent_below_stop", Decimal("0.95"))):
        adjustments = []
        for entry, levels in uncertain:
            price = levels.stop * gap_factor * (1 - policy.slippage_bps / BASIS_POINTS)
            fee = policy.commission_per_fill + price * entry.shares * policy.commission_bps / BASIS_POINTS
            adjustments.append((price - entry.price) * entry.shares - entry.commission - fee)
        combined = net + adjustments
        sensitivity[name] = {
            "imputed_trades": len(adjustments), "imputed_net_pnl": sum(adjustments, Decimal(0)),
            "net_pnl": sum(combined) if combined else None,
            "net_expectancy": sum(combined) / len(combined) if combined else None,
        }
    return {
        "signals": signals, "fills": fills,
        "skips": sum(decision.skip_reason is not None for decision in report.decisions) if report else 0,
        "closed_trades": len(trades), "scored_trades": len(scored), "unscored_trades": len(trades) - len(scored),
        "gross_pnl": gross if scored else None, "net_pnl": sum(net) if scored else None,
        "win_rate": Decimal(sum(value > 0 for value in net)) / len(scored) if scored else None,
        "winning_trades": len(winners), "losing_trades": len(losers),
        "average_winner": gains / len(winners) if winners else None,
        "average_loser": -losses / len(losers) if losers else None,
        "average_realized_r": sum(realized_r) / len(scored) if scored else None,
        "net_expectancy": sum(net) / len(scored) if scored else None,
        "profit_factor": gains / losses if losses else None,
        "average_holding_sessions": Decimal(sum(row["holding_sessions"] for row in scored)) / len(scored) if scored else None,
        "signal_to_fill_rate": Decimal(fills) / signals if signals else None,
        "skipped_by_reason": dict(Counter(decision.skip_reason for decision in report.decisions if decision.skip_reason is not None)) if report else {},
        "exits_by_reason": dict(Counter(row["exit_reason"] for row in trades)),
        "unresolved_trades": len(uncertain),
        "commissions_paid": commissions, "slippage_cost": slippage, "transaction_costs": commissions + slippage,
        "unresolved_sensitivity": sensitivity,
    }


def _trade_rows(report: ExecutionReport | None, available: set[date], calendar_name: str = DEFAULT_CALENDAR) -> list[dict]:
    if report is None:
        return []
    calendar = xcals.get_calendar(calendar_name)
    rows = []
    for trade in report.trades:
        position, closing = trade.position, trade.exit
        entry = position.entry
        held = calendar.sessions_in_range(entry.session, closing.fill.session)
        initial_risk = (entry.price - position.levels.stop) * entry.shares
        rows.append({
            "signal_session": position.decision.plan.observation.session,
            "signal_known_at": position.decision.plan.observation.known_at,
            "entry": entry, "exit": closing.fill, "holding_sessions": len(held),
            "exit_reason": closing.reason, "frozen_levels": position.levels,
            "planned_time_exit_session": position.time_exit_session,
            "gross_pnl": trade.gross_pnl, "net_pnl": trade.net_pnl, "realized_r": trade.net_pnl / initial_risk,
            "unobserved_sessions": [label.date() for label in held if label.date() not in available],
        })
    return rows


def run_support_bounce(
    symbol: str, bars: Iterable[DailyBar], *, start: date, end: date,
    policy: ExecutionPolicy = ExecutionPolicy(), warmup_start: date | None = None,
    calendar_name: str = DEFAULT_CALENDAR, min_average_volume: int | None = None,
) -> dict:
    """Compare one symbol using only supplied training dates and fixed legacy thresholds.

    The calendar and the share-volume gate are market settings recorded in the manifest.
    The defaults are the original XNYS calendar and the RangeRules volume threshold.
    """
    sessions = _training_sessions(start, end, calendar_name)
    tape_start = warmup_start or start
    if tape_start > start:
        raise ValueError("Warm-up must start on or before the study start.")
    formation_sessions = xcals.get_calendar(calendar_name).sessions_in_range(tape_start, end)
    expected_input = {label.date() for label in formation_sessions}
    expected = {label.date() for label in sessions}
    selected = [bar for bar in bars if tape_start <= bar.session <= end]
    dates = [bar.session for bar in selected]
    if dates != sorted(set(dates)) or any(session not in expected_input for session in dates):
        raise ValueError(f"{symbol}: bars must have unique, ascending {calendar_name} session dates.")
    # A zero-volume placeholder does not establish that an opening print exists.
    tape = [bar for bar in selected if bar.volume > 0]
    available = {bar.session for bar in tape}
    training_bars = len(available & expected)
    absent = sorted(expected - available)
    # The execution policy cannot loosen the gate. Only the market setting changes it.
    volume_gate = RangeRules().min_average_volume if min_average_volume is None else min_average_volume
    policy = replace(
        policy, min_average_volume=Decimal(volume_gate),
        min_reward_to_risk=Decimal(str(SetupRules().min_reward_to_risk)), strict_time_cap=True,
    )
    comparisons = []
    for lookback in FORMATION_LOOKBACKS:
        candidates, observations = _formation_ledger(
            symbol, tape, formation_sessions, lookback, start, calendar_name=calendar_name, min_average_volume=volume_gate,
        ) if training_bars else ([], [])
        plans = [candidate.plan for candidate in candidates if candidate.plan is not None]
        runs = []
        for cap in HOLDING_CAPS:
            run = run_execution(
                tape, plans, policy=replace(policy, holding_sessions=cap), through=end, calendar_name=calendar_name,
            ) if plans else None
            trades = _trade_rows(run, available, calendar_name)
            runs.append({
                "holding_cap": cap, "metrics": _summarize(run, trades, len(plans), policy), "trades": trades,
                "entry_decisions": run.decisions if run else (),
                "pending_plan": run.pending_plan if run else None,
                "open_position": run.open_position if run else None,
                "unresolved_exit": run.unresolved_exit if run else None,
            })
        formation_windows = sum(candidate.status not in {"warmup", "unavailable"} for candidate in candidates)
        comparisons.append({
            "formation_lookback": lookback, "complete_formation_windows": formation_windows,
            "candidates": candidates, "observations": observations, "runs": runs,
        })
    coverage_status = "no_training_bars" if not training_bars else "insufficient_contiguous_history" if not any(
        comparison["complete_formation_windows"] for comparison in comparisons
    ) else "partial_calendar_coverage" if absent else "complete_calendar_coverage"
    return {
        "symbol": symbol, "coverage": {
            "status": coverage_status, "calendar_sessions": len(sessions), "tradable_bars": training_bars,
            "warmup_bars": len(available - expected), "unavailable_sessions": absent,
            "zero_volume_sessions": [bar.session for bar in selected if not bar.volume and bar.session >= start],
            "training_tape_sha256": sha256(json.dumps(tape, default=_json_value).encode()).hexdigest() if tape else None,
        },
        "comparisons": comparisons,
    }


def _read_csv(path: Path, start: date, end: date) -> tuple[list[DailyBar], list[dict]]:
    bars = []
    issues = []
    with path.open(newline="", encoding="utf-8-sig") as source:
        rows = csv.DictReader(source)
        missing = {"session", *(column.lower() for column in PRICE_COLUMNS)} - set(rows.fieldnames or ())
        if missing:
            raise ValueError(f"{path.name}: missing columns {', '.join(sorted(missing))}.")
        for row in rows:
            try:
                session = date.fromisoformat(row["session"])
            except (ValueError, TypeError) as error:
                issues.append({"line": rows.line_num, "reason": str(error)})
                continue
            # Out-of-partition prices are never parsed or passed to the strategy.
            if not start <= session <= end:
                continue
            try:
                bars.append(DailyBar(session, *(Decimal(row[column.lower()]) for column in PRICE_COLUMNS)))
            except (ValueError, ArithmeticError, TypeError) as error:
                issues.append({"session": session, "line": rows.line_num, "reason": str(error)})
    return bars, issues


def build_study(manifest: Path, policy: ExecutionPolicy = ExecutionPolicy()) -> dict:
    spec = json.loads(manifest.read_text(encoding="utf-8"))
    start, end = date.fromisoformat(spec["start"]), date.fromisoformat(spec["end"])
    # Older manifests predate these fields and use the original NYSE settings.
    calendar_name = spec.get("calendar", DEFAULT_CALENDAR)
    min_average_volume = spec.get("min_average_volume")
    _training_sessions(start, end, calendar_name)
    warmup_start = date.fromisoformat(spec.get("warmup_start", spec["start"]))
    if warmup_start > start:
        raise ValueError("Warm-up must start on or before the study start.")
    symbols = []
    seen: set[str] = set()
    for security in spec["securities"]:
        symbol = security["symbol"]
        if symbol in seen:
            raise ValueError(f"{symbol}: duplicate security in the manifest.")
        seen.add(symbol)
        path = security.get("bars_csv")
        issues = []
        bars = []
        if path:
            try:
                csv_path = manifest.parent / path
                if security.get("sha256") and sha256(csv_path.read_bytes()).hexdigest() != security["sha256"]:
                    raise ValueError(f"{symbol}: CSV checksum differs from the source manifest.")
                bars, issues = _read_csv(csv_path, warmup_start, end)
            except OSError as error:
                issues = [{"reason": error.strerror or str(error)}]
        result = run_support_bounce(
            symbol, bars, start=start, end=end, policy=policy, warmup_start=warmup_start,
            calendar_name=calendar_name, min_average_volume=min_average_volume,
        )
        result["source"] = security
        result["coverage"]["input_issues"] = issues
        symbols.append(result)
    market = {}
    if "calendar" in spec or min_average_volume is not None:
        market = {"calendar": calendar_name, "min_average_volume": min_average_volume,
                  "currency": spec.get("currency"), "benchmark": spec.get("benchmark")}
    return {
        **market,
        "status": "exploratory", "dataset": spec["dataset"], "legacy_baseline": BASELINE,
        "training_start": start, "training_end": end, "warmup_start": warmup_start, "vendor": spec.get("vendor"),
        "formation_rules": asdict(RangeRules()), "range_plan_rules": asdict(SetupRules()),
        "resistance_proximity_width_fraction": RESISTANCE_PROXIMITY,
        "execution_costs": {key: getattr(policy, key) for key in ("slippage_bps", "commission_bps", "commission_per_fill", "shares")},
        "symbols": symbols, "references": spec.get("references", []),
    }


def _json_value(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Unsupported ledger value {type(value).__name__}.")


def write_study(report: dict, path: Path) -> None:
    path.write_text(json.dumps(report, default=_json_value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--slippage-bps", type=Decimal, default=Decimal(5))
    parser.add_argument("--commission-bps", type=Decimal, default=Decimal(0))
    parser.add_argument("--commission-per-fill", type=Decimal, default=Decimal(0))
    parser.add_argument("--shares", type=int, default=1)
    args = parser.parse_args()
    policy = ExecutionPolicy(
        slippage_bps=args.slippage_bps, commission_bps=args.commission_bps,
        commission_per_fill=args.commission_per_fill, shares=args.shares,
    )
    study = build_study(args.manifest, policy)
    write_study(study, args.output)
    for entry in study["symbols"]:
        coverage = entry["coverage"]
        print(f"{entry['symbol']} · {coverage['status']} · {coverage['tradable_bars']} training bars")


if __name__ == "__main__":
    main()
