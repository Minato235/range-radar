"""Replay the approved baseline and recovery gate on the frozen validation partition."""

from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
from datetime import date
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import ExecutionPolicy, HOLDING_CAPS, run_execution
from research.expanded_support_study import validate_data
from research.fetch_support_recovery_validation import CACHE, END, END_EXCLUSIVE, START, WARMUP, digest
from research.freeze_expanded_universe import ANCHOR, MEMBER_ALIASES, MEMBERSHIP, UNIVERSE
from research.range_integrity_study import MODES, _decision_rows, _trade_records, signal_characteristics
from support_bounce import FORMATION_LOOKBACKS, PRICE_COLUMNS, _formation_ledger, _summarize, _trade_rows, write_study


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs" / "support_recovery_validation_protocol.md"
FROZEN_CODE = {
    "range_detection.py": "a67969e4094a50a8bbb0200b694bb47c5df6eb7bddb13fb31d1a45e35bc7f2d4",
    "trade_setups.py": "34b36c4264983276b926cbc531254aa26b0ceed828859049df4e0771c324c9f3",
    "backtest_execution.py": "bc6ed6afdac8b655c686077be9f0581547206900f3d2f3de559ddf29c0a0c21a",
    "research/range_integrity_study.py": "943e1b42a3cd4396b60d2eb35d1a93df7790de23637c6ff7d2c18a2b4df999d3",
}
ARMS = ("baseline", "support_recovery")


def membership_audit(path, sources, sessions):
    by_ticker, by_cik = defaultdict(list), defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["date_added"][:10] <= END:
                by_ticker[row["symbol"]].append(row)
                if row["cik"]:
                    by_cik[row["cik"]].append(row)
    labels = [str(label.date()) for label in sessions if str(label.date()) >= START]
    audit = {}
    for source in sources:
        symbol = source["symbol"]
        ticker = MEMBER_ALIASES.get(symbol, symbol)
        intervals = by_ticker[ticker]
        anchor_rows = [
            row for row in intervals if row["date_added"][:10] <= ANCHOR < (row["date_removed"][:10] or END_EXCLUSIVE)
        ]
        identity_rows = anchor_rows or (by_ticker[symbol] if symbol == "AMD" else [])
        ciks = {row["cik"] for row in identity_rows if row["cik"]}
        cik = next(iter(ciks)) if len(ciks) == 1 else None
        relevant = by_cik[cik] if cik else []
        eligible = [label for label in labels if label < source["request_end_exclusive"]]
        in_period = [{
            "ticker": row["symbol"], "from": max(START, row["date_added"][:10]),
            "end_exclusive": min(END_EXCLUSIVE, row["date_removed"][:10] or END_EXCLUSIVE, source["request_end_exclusive"]),
        } for row in relevant if (
            max(START, row["date_added"][:10])
            < min(END_EXCLUSIVE, row["date_removed"][:10] or END_EXCLUSIVE, source["request_end_exclusive"])
        )]
        members = [label for label in eligible if any(row["from"] <= label < row["end_exclusive"] for row in in_period)]
        audit[symbol] = {
            "archive_identity": "CIK linked" if cik else "unresolved",
            "validation_member_sessions": len(members) if cik else None,
            "validation_nonmember_sessions": len(eligible) - len(members) if cik else None,
            "validation_membership_intervals": sorted(in_period, key=lambda row: (row["from"], row["ticker"])),
        }
    return audit


def analyze_symbol(task):
    source, directory, start, end, warmup = task
    symbol = source["symbol"]
    calendar = xcals.get_calendar("XNYS")
    sessions = calendar.sessions_in_range(warmup, end)
    expected = sessions[sessions < pd.Timestamp(source["request_end_exclusive"])]
    path = directory / source["bars_csv"] if source.get("bars_csv") else None
    bars, raw_coverage, _ = validate_data(source, path, expected, start, end, warmup)
    coverage = {key.replace("_training", "_validation"): value for key, value in raw_coverage.items()}
    if source["status"] == "terminated_before_validation":
        coverage["status"] = source["status"]
    if not bars:
        return {"symbol": symbol, "source": source, "coverage": coverage, "comparisons": []}

    available = {bar.session for bar in bars}
    frame = pd.DataFrame(
        [[float(getattr(bar, name.lower())) for name in PRICE_COLUMNS] for bar in bars],
        index=pd.DatetimeIndex([bar.session for bar in bars]), columns=PRICE_COLUMNS,
    ).reindex(sessions)
    comparisons = []
    for formation in FORMATION_LOOKBACKS:
        signal_metrics = {}
        candidates, _ = _formation_ledger(
            symbol, bars, sessions, formation, start, partition_end=end, signal_metrics=signal_metrics,
        )
        baseline = [item.plan for item in candidates if item.plan is not None]
        recovery = [
            plan for plan in baseline if signal_characteristics(
                frame, plan.observation.session, signal_metrics[plan.observation.session],
            )["support_recovery"]
        ]
        runs = []
        for arm, plans in zip(ARMS, (baseline, recovery), strict=True):
            for cap in HOLDING_CAPS:
                for scenario, execution, slip, commission, limit in MODES:
                    policy = ExecutionPolicy(holding_sessions=cap, strict_time_cap=True, slippage_bps=slip,
                                             commission_bps=commission)
                    report = run_execution(bars, plans, policy=policy, through=end, limit_order=limit) if plans else None
                    raw_trades = _trade_rows(report, available)
                    if report and (len(report.decisions) != len(plans) or report.pending_plan):
                        raise ValueError(f"{symbol}: validation signals did not reconcile.")
                    runs.append({
                        "arm": arm, "cap": cap, "scenario": scenario, "execution": execution,
                        "metrics": _summarize(report, raw_trades, len(plans), policy),
                        "decisions": _decision_rows(report),
                        "trades": _trade_records(raw_trades, signal_metrics, source),
                    })
        comparisons.append({"formation": formation, "baseline_plans": baseline, "recovery_plans": recovery, "runs": runs})
    print(f"{symbol}: {coverage['available_validation']} observed validation sessions", flush=True)
    return {"symbol": symbol, "source": source, "coverage": coverage, "comparisons": comparisons}


def run_study(manifest, workers):
    for path, expected in FROZEN_CODE.items():
        if digest(ROOT / path) != expected:
            raise ValueError(f"Frozen Phase 3.4A.2 source mismatch: {path}")
    spec = json.loads(manifest.read_bytes())
    if (spec["phase"], spec["start"], spec["end"], spec["warmup_start"]) != ("3.4A.3", START, END, WARMUP):
        raise ValueError("This study only accepts its registered validation partition.")
    universe = json.loads(UNIVERSE.read_bytes())
    if spec["universe_sha256"] != digest(UNIVERSE) or (
        len(spec["securities"]) != 100
        or {row["symbol"] for row in spec["securities"]} != {row["symbol"] for row in universe["securities"]}
    ):
        raise ValueError("Validation inventory differs from the frozen universe.")
    archive = manifest.parent / "membership.csv"
    if spec["membership_sha256"] != universe["sources"][MEMBERSHIP] or digest(archive) != spec["membership_sha256"]:
        raise ValueError("Pinned membership archive digest mismatch.")
    start, end, warmup = map(date.fromisoformat, (START, END, WARMUP))
    sources = spec["securities"]
    sessions = xcals.get_calendar("XNYS").sessions_in_range(start, end)
    membership = membership_audit(archive, sources, sessions)
    tasks = [(row, manifest.parent, start, end, warmup) for row in sources]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(analyze_symbol, tasks))
    for row in results:
        row["membership"] = membership[row["symbol"]]
    return {
        "phase": "3.4A.3", "validation_start": start, "validation_end": end, "warmup_start": warmup,
        "protocol_sha256": digest(PROTOCOL), "snapshot_sha256": digest(manifest),
        "formation_adapter_sha256": digest(ROOT / "support_bounce.py"), "frozen_code_sha256": FROZEN_CODE,
        "symbols": results,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=CACHE / "manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    write_study(run_study(args.manifest, args.workers), args.output)


if __name__ == "__main__":
    main()
