"""Phase 3.5B: filter approved support-bounce signals by market trend and resistance recency.

The rules were recorded in docs/research.md before the study ran. The no-filter arm must reproduce the
approved ledger's metrics exactly. Filters only remove signals. They never change levels, entries or exits.
"""

from argparse import ArgumentParser
from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import ExecutionPolicy, HOLDING_CAPS, run_execution
from range_detection import RangeRules
from support_bounce import (
    DEFAULT_CALENDAR, FORMATION_LOOKBACKS, TRAINING_END, TRAINING_START, _formation_ledger, _json_value, _read_csv,
    _summarize, _trade_rows, write_study,
)
from trade_setups import SetupRules


TREND_SESSIONS = 200
RECENT_SESSIONS = 15
RULES = {
    "trend": f"Benchmark close above the mean of its last {TREND_SESSIONS} available daily closes on the signal session.",
    "recency": f"Latest confirmed resistance touch fewer than {RECENT_SESSIONS} sessions before the signal session.",
}
ARMS = {"none": (), "trend": ("trend",), "recency": ("recency",), "both": ("trend", "recency")}


def benchmark_trend(path: Path) -> dict[date, bool]:
    """Map each benchmark session to whether its close is above its trailing simple average."""
    frame = pd.read_csv(path, index_col="session", parse_dates=True)
    frame = frame.loc[frame["volume"].gt(0) & frame["close"].gt(0)]
    average = frame["close"].rolling(TREND_SESSIONS, min_periods=TREND_SESSIONS).mean()
    return {day.date(): bool(close > mean) for day, close, mean in zip(frame.index, frame["close"], average) if pd.notna(mean)}


def resistance_age(metrics, lookback: int) -> int:
    # Touch positions are window offsets. The signal session is the last bar of the window.
    return lookback - 1 - max(metrics.resistance.touches)


def passes(signal: dict, filters: tuple[str, ...]) -> bool:
    return all(signal["trend_up"] is True if name == "trend" else signal["resistance_age"] < RECENT_SESSIONS for name in filters)


def comparable(value):
    return json.loads(json.dumps(value, default=_json_value))


def run_study(manifest: Path, benchmarks: Path, approved: Path) -> dict:
    body = manifest.read_bytes()
    spec = json.loads(body)
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end) != (TRAINING_START, TRAINING_END) or warmup >= start:
        raise ValueError("Expected a saved 2016–2020 training snapshot with warm-up.")
    calendar_name = spec.get("calendar", DEFAULT_CALENDAR)
    gate = spec.get("min_average_volume") or RangeRules().min_average_volume
    benchmark = spec.get("benchmark", "SPY")

    bench_spec = json.loads(benchmarks.read_bytes())
    source = next(row for row in bench_spec["securities"] if row["symbol"] == benchmark)
    bench_path = benchmarks.parent / source["bars_csv"]
    if sha256(bench_path.read_bytes()).hexdigest() != source["sha256"] or source["calendar"] != calendar_name:
        raise ValueError(f"{benchmark}: benchmark tape does not match its manifest or calendar.")
    trend = benchmark_trend(bench_path)

    approved_body = approved.read_bytes()
    baseline = {row["symbol"]: row for row in json.loads(approved_body)["symbols"]}
    formation_sessions = xcals.get_calendar(calendar_name).sessions_in_range(warmup, end)
    policy = ExecutionPolicy(
        min_average_volume=Decimal(gate), min_reward_to_risk=Decimal(str(SetupRules().min_reward_to_risk)), strict_time_cap=True,
    )
    results = []
    for security in spec["securities"]:
        symbol = security["symbol"]
        if symbol == benchmark or not security.get("bars_csv"):
            continue
        path = manifest.parent / security["bars_csv"]
        if sha256(path.read_bytes()).hexdigest() != security["sha256"]:
            raise ValueError(f"{symbol}: CSV differs from the saved manifest.")
        bars, _ = _read_csv(path, warmup, end)
        tape = [bar for bar in bars if bar.volume > 0]
        available = {bar.session for bar in tape}
        approved_runs = {(item["formation_lookback"], run["holding_cap"]): run
                         for item in baseline[symbol]["comparisons"] for run in item["runs"]}
        comparisons = []
        for lookback in FORMATION_LOOKBACKS:
            features = {}
            candidates, _ = _formation_ledger(
                symbol, tape, formation_sessions, lookback, start, signal_metrics=features,
                calendar_name=calendar_name, min_average_volume=gate,
            )
            plans = [row.plan for row in candidates if row.plan is not None]
            signals = {plan.observation.session: {
                "session": plan.observation.session, "trend_up": trend.get(plan.observation.session),
                "resistance_age": resistance_age(features[plan.observation.session], lookback),
            } for plan in plans}
            arms = {}
            for arm, filters in ARMS.items():
                kept = [plan for plan in plans if passes(signals[plan.observation.session], filters)]
                runs = []
                for cap in HOLDING_CAPS:
                    report = run_execution(
                        tape, kept, policy=replace(policy, holding_sessions=cap), through=end, calendar_name=calendar_name,
                    ) if kept else None
                    trades = _trade_rows(report, available, calendar_name)
                    metrics = _summarize(report, trades, len(kept), policy)
                    if arm == "none" and comparable(metrics) != approved_runs[lookback, cap]["metrics"]:
                        raise ValueError(f"{symbol}/{lookback}/{cap}: the no-filter arm differs from the approved ledger.")
                    runs.append({
                        "holding_cap": cap, "metrics": metrics, "trades": trades,
                        "entry_decisions": report.decisions if report else (),
                        "pending_plan": report.pending_plan if report else None,
                        "open_position": report.open_position if report else None,
                        "unresolved_exit": report.unresolved_exit if report else None,
                    })
                arms[arm] = runs
            comparisons.append({"formation_lookback": lookback, "signals": list(signals.values()), "arms": arms})
        results.append({"symbol": symbol, "source": security, "comparisons": comparisons})
        print(f"{symbol}: reproduced the approved signals and evaluated {len(ARMS)} arms", flush=True)
    return {
        "status": "exploratory", "rules": RULES, "calendar": calendar_name, "min_average_volume": gate,
        "benchmark": benchmark, "currency": spec.get("currency", "USD"),
        "training_start": start, "training_end": end, "warmup_start": warmup,
        "source_manifest_sha256": sha256(body).hexdigest(), "approved_ledger_sha256": sha256(approved_body).hexdigest(),
        "benchmark_tape_sha256": source["sha256"], "symbols": results,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("manifest", "benchmarks", "approved", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    write_study(run_study(args.manifest, args.benchmarks, args.approved), args.output)


if __name__ == "__main__":
    main()
