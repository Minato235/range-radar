"""Replay approved training plans under opening-only and conditional one-session limits."""

from argparse import ArgumentParser
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals

from backtest_execution import EntryPlan, ExecutionPolicy, IntradayLimit, Levels, LimitOrderPolicy, PatternObservation, run_execution
from support_bounce import TRAINING_END, TRAINING_START, _json_value, _read_csv, _summarize, _trade_rows, write_study


STRATEGIES = {"support_bounce": "candidates", "direct_breakout": "observations", "breakout_retest": "events"}
MODES = {
    "opening_only": None,
    "resting_limit": LimitOrderPolicy(),
    "exclude_intraday": LimitOrderPolicy(IntradayLimit.EXCLUDE),
    "adverse_stop_price": LimitOrderPolicy(IntradayLimit.STRESS_STOP),
}


def entry_plan(raw):
    observation = raw["observation"]
    return EntryPlan(
        PatternObservation(
            observation["symbol"], observation["pattern"],
            date.fromisoformat(observation["session"]), datetime.fromisoformat(observation["known_at"]),
        ),
        Levels(**{name: Decimal(price) for name, price in raw["levels"].items()}),
        datetime.fromisoformat(raw["known_at"]),
    )


def load_approved_ledgers(paths, spec, manifest_digest):
    ledgers = {}
    expected_digests = {row["symbol"]: row["sha256"] for row in spec["securities"]}
    default = ExecutionPolicy()
    for name, path in paths.items():
        source = path.read_bytes()
        ledger = json.loads(source)
        if (ledger["training_start"], ledger["training_end"], ledger["warmup_start"]) != (
            spec["start"], spec["end"], spec["warmup_start"],
        ):
            raise ValueError(f"{name}: training interval differs from the saved snapshot.")
        if ledger.get("source_manifest_sha256", manifest_digest) != manifest_digest:
            raise ValueError(f"{name}: manifest differs from the approved ledger.")
        symbols = {row["symbol"]: row for row in ledger["symbols"]}
        if {symbol: row["source"]["sha256"] for symbol, row in symbols.items()} != expected_digests:
            raise ValueError(f"{name}: source hashes differ from the approved ledger.")
        costs = ledger["execution_costs"] if name == "support_bounce" else ledger["cost_scenarios"]["baseline"]
        for key in ("slippage_bps", "commission_bps", "commission_per_fill", "shares"):
            if Decimal(costs[key]) != getattr(default, key):
                raise ValueError(f"{name}: approved baseline cost assumptions differ.")
        ledgers[name] = (sha256(source).hexdigest(), symbols)
    return ledgers


def _adverse_envelope(trade, tape, calendar):
    """Measure the adverse daily range on the observed holding dates."""
    entry, exit = trade["entry"], trade["exit"]
    # A known opening exit cannot use that session's later low.
    before_intraday = exit.known_at == calendar.session_open(exit.session)
    observed = [
        tape[label.date()].low
        for label in calendar.sessions_in_range(entry.session, exit.session)
        if label.date() in tape and (not before_intraday or label.date() < exit.session)
    ]
    return max(Decimal(0), (entry.price - min([exit.price, *observed])) / entry.price * 100)


def run_comparison(bars, available, by_date, source, strategy, calendar, end):
    lookback = source["formation_lookback"]
    plans = [entry_plan(row["plan"]) for row in source[STRATEGIES[strategy]] if row["plan"] is not None]
    runs = []
    for approved in source["runs"]:
        if approved.get("cost_scenario", "baseline") != "baseline":
            continue
        cap = approved["holding_cap"]
        policy = ExecutionPolicy(holding_sessions=cap, strict_time_cap=True)
        if len(plans) != approved["metrics"]["signals"]:
            raise ValueError(f"{strategy} {lookback}/{cap}: eligible plan count differs.")
        for mode, limit in MODES.items():
            report = run_execution(bars, plans, policy=policy, through=end, limit_order=limit) if plans else None
            trades = _trade_rows(report, available)
            outcome = {
                "metrics": _summarize(report, trades, len(plans), policy),
                "entry_decisions": report.decisions if report else (),
                "pending_plan": report.pending_plan if report else None,
                "open_position": report.open_position if report else None,
                "unresolved_exit": report.unresolved_exit if report else None,
                "trades": trades,
            }
            if mode == "opening_only" and json.loads(json.dumps(outcome, default=_json_value)) != {
                key: approved[key] for key in outcome
            }:
                raise ValueError(f"{strategy} {lookback}/{cap}: opening-only replay differs from approved ledger.")
            for trade in trades:
                trade["daily_low_adverse_pct"] = _adverse_envelope(trade, by_date, calendar)
            runs.append({"holding_cap": cap, "execution": mode, **outcome})
    return {"formation": lookback, "runs": runs}


def run_study(manifest, ledger_paths):
    body = manifest.read_bytes()
    spec = json.loads(body)
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end) != (TRAINING_START, TRAINING_END) or warmup >= start:
        raise ValueError("Expected the saved 2016–2020 training snapshot with warm-up.")
    digest = sha256(body).hexdigest()
    ledgers = load_approved_ledgers(ledger_paths, spec, digest)
    calendar = xcals.get_calendar("XNYS")
    results = []
    for security in spec["securities"]:
        name = security["symbol"]
        path = manifest.parent / security["bars_csv"]
        if sha256(path.read_bytes()).hexdigest() != security["sha256"]:
            raise ValueError(f"{name}: CSV differs from the saved manifest.")
        bars, issues = _read_csv(path, warmup, end)
        if issues:
            raise ValueError(f"{name}: invalid cached bars: {issues}")
        bars = [bar for bar in bars if bar.volume > 0]
        by_date = {bar.session: bar for bar in bars}
        available = set(by_date)
        comparisons = {
            strategy: [
                run_comparison(bars, available, by_date, comparison, strategy, calendar, end)
                for comparison in symbols[name]["comparisons"]
            ]
            for strategy, (_, symbols) in ledgers.items()
        }
        results.append({"symbol": name, "source": security, "strategies": comparisons})
        print(f"{name}: verified opening-only decisions and evaluated all entry policies", flush=True)
    return {
        "status": "exploratory", "training_start": start, "training_end": end, "warmup_start": warmup,
        "source_manifest_sha256": digest, "approved_ledger_sha256": {name: data[0] for name, data in ledgers.items()},
        "execution_costs": {"slippage_bps": ExecutionPolicy().slippage_bps, "commission_bps": ExecutionPolicy().commission_bps},
        "symbols": results,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("manifest", *STRATEGIES, "output"):
        parser.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    args = parser.parse_args()
    results = run_study(args.manifest, {name: getattr(args, name) for name in STRATEGIES})
    write_study(results, args.output)


if __name__ == "__main__":
    main()
