"""Run the frozen Phase 3.4A universe with the existing support-bounce and execution rules."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np
import pandas as pd

from backtest_execution import HOLDING_CAPS, ExecutionPolicy, IntradayLimit, LimitOrderPolicy, run_execution
from research.freeze_expanded_universe import UNIVERSE
from research.support_reversal_study import with_characteristics
from support_bounce import FORMATION_LOOKBACKS, TRAINING_END, TRAINING_START, _formation_ledger, _read_csv, _summarize, _trade_rows, write_study
from trade_setups import SetupRules


MODES = (
    ("baseline", "opening", 5, 0, None),
    ("baseline", "limit", 5, 0, LimitOrderPolicy()),
    ("higher", "opening", 10, 0, None),
    ("higher", "limit", 10, 0, LimitOrderPolicy()),
    ("high", "opening", 20, 5, None),
    ("high", "limit", 20, 5, LimitOrderPolicy()),
    ("exclude_intraday", "limit", 5, 0, LimitOrderPolicy(IntradayLimit.EXCLUDE)),
)


def validate_data(source, path, expected, start, end, warmup):
    if path is None:
        return [], {
            "status": "unavailable", "reason": source.get("reason", "No validated market-data file."),
            "expected_training": sum(label.date() >= start for label in expected), "available_training": 0,
            "missing_training": [label.date() for label in expected if label.date() >= start],
        }, None
    if sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"{source['symbol']}: source CSV does not match the cache digest.")
    end = min(end, date.fromisoformat(source["request_end_exclusive"]) - timedelta(days=1))
    tape, issues = _read_csv(path, warmup, end)
    if any("session" not in issue for issue in issues):
        raise ValueError(f"{source['symbol']}: source has malformed date labels.")
    market = pd.read_csv(path, index_col="session", parse_dates=True).loc[:end.isoformat()].copy()
    if not market.index.is_monotonic_increasing or not market.index.is_unique or len(market.index.difference(expected)):
        raise ValueError(f"{source['symbol']}: unexpected or duplicate session dates.")
    if any(not np.isfinite(action["value"]) or action["value"] < 0 for action in source["actions"]):
        raise ValueError(f"{source['symbol']}: invalid corporate-action record.")
    eligible = [bar for bar in tape if bar.volume > 0 and bar.session.isoformat() not in source["invalid_sessions"]]
    good_index = pd.DatetimeIndex([bar.session for bar in eligible])
    missing = expected.difference(good_index)
    analysis = market.reindex(expected)
    volume = analysis["volume"].where(analysis.index.isin(good_index))
    adv = volume.rolling(20, min_periods=20).mean().loc[start.isoformat():]
    positive_adjustment = analysis["adj_close"].gt(0) & np.isfinite(analysis["adj_close"])
    ratio = analysis["adj_close"].where(positive_adjustment) / analysis["close"]
    actions = {key: set() for key in ("Dividends", "Stock Splits", "Capital Gains")}
    for action in source["actions"]:
        actions[action["type"]].add(pd.Timestamp(action["session"]))
    cash_days = actions["Dividends"] | actions["Capital Gains"]
    step = ratio.pct_change(fill_method=None).abs()
    unusual = analysis["close"].pct_change(fill_method=None).abs().gt(0.40)
    expected_training = sum(label.date() >= start for label in expected)
    available_training = sum(label.date() >= start for label in good_index)
    coverage = {
        "status": ("unavailable" if not available_training else "complete" if not len(missing) else "partial"),
        "expected_training": expected_training, "available_training": available_training,
        "warmup_available": len(good_index) - available_training,
        "missing_training": [label.date() for label in missing if label.date() >= start],
        "invalid_ohlcv": source["invalid_sessions"], "parse_issues": issues,
        "liquidity_windows": int(adv.notna().sum()), "liquidity_above_minimum": int(adv.gt(2_000_000).sum()),
        "minimum_20_day_adv": float(adv.min()) if adv.notna().any() else None,
        "adjusted_close_invalid": int((~positive_adjustment & analysis["close"].notna()).sum()),
        "split_records": len(actions["Stock Splits"]), "dividend_records": len(actions["Dividends"]),
        "unexplained_adjustment_steps": [
            day.date() for day in analysis.index[step.gt(0.005)] if day not in cash_days
        ],
        "large_close_changes": [day.date() for day in analysis.index[unusual]],
    }
    benchmark = None
    if source["symbol"] == "SPY":
        closes = analysis["adj_close"].dropna()
        dates = [date(year, 12, 31) for year in range(2015, 2021)]
        marks = [float(closes.loc[:value.isoformat()].iloc[-1]) for value in dates]
        benchmark = {
            "adjusted_close_2015_12_31": marks[0], "adjusted_close_2020_12_31": marks[-1],
            "training_total_return": marks[-1] / marks[0] - 1,
            "annual_total_return": {str(dates[i].year): marks[i] / marks[i - 1] - 1 for i in range(1, len(marks))},
        }
    return eligible, coverage, benchmark


def analyze_symbol(task):
    source, directory, start, end, warmup = task
    calendar = xcals.get_calendar("XNYS")
    sessions = calendar.sessions_in_range(warmup, end)
    tape_end = min(end, date.fromisoformat(source["request_end_exclusive"]) - timedelta(days=1))
    expected = sessions[sessions.date <= tape_end]
    path = directory / source["bars_csv"] if source.get("bars_csv") else None
    bars, coverage, benchmark = validate_data(source, path, expected, start, end, warmup)
    available = {bar.session for bar in bars}
    symbol = source["symbol"]
    reference_fraction = Decimal(str(SetupRules().entry_band_position_pct)) / 100
    comparisons = []
    for formation in FORMATION_LOOKBACKS:
        features = {}
        candidates, _ = _formation_ledger(symbol, bars, sessions, formation, start, signal_metrics=features)
        plans = [row.plan for row in candidates if row.plan is not None]
        runs = []
        for cap in HOLDING_CAPS:
            for scenario, mode, slip, commission, limit in MODES:
                policy = ExecutionPolicy(
                    holding_sessions=cap, strict_time_cap=True, slippage_bps=Decimal(slip), commission_bps=Decimal(commission),
                )
                report = run_execution(bars, plans, policy=policy, through=end, limit_order=limit) if plans else None
                trades = _trade_rows(report, available)
                metrics = _summarize(report, trades, len(plans), policy)
                decisions = [{
                    "signal": item.plan.observation.session, "scheduled_session": item.scheduled_session,
                    "known_at": item.known_at, "skip_reason": item.skip_reason,
                    "fill_timing": getattr(item, "fill_timing", "opening") if item.skip_reason is None else None,
                    "ambiguities": getattr(item, "ambiguities", ()), "modeled_price": item.modeled_price,
                    "opening_price": item.opening_price, "limit_price": getattr(item, "limit_price", None),
                } for item in report.decisions] if report else []
                if len(plans) != len(decisions) + bool(report and report.pending_plan):
                    raise ValueError(f"{symbol}/{formation}/{cap}: signal counts do not reconcile.")
                runs.append({
                    "cap": cap, "scenario": scenario, "execution": mode, "metrics": metrics,
                    "decisions": decisions, "pending_signal": report.pending_plan.observation.session if report and report.pending_plan else None,
                    "unresolved_exit": report.unresolved_exit if report else None, "open_position": report.open_position if report else None,
                    "trades": [with_characteristics(trade, features, reference_fraction) for trade in trades],
                })
        comparisons.append({"formation": formation, "signals": plans, "runs": runs})
    print(f"{symbol}: {coverage['status']}, {coverage['available_training']} usable training bars", flush=True)
    return {"symbol": symbol, "source": source, "coverage": coverage, "spy_benchmark": benchmark, "comparisons": comparisons}


def run_study(manifest, workers):
    body = manifest.read_bytes()
    spec = json.loads(body)
    universe_hash = sha256(UNIVERSE.read_bytes()).hexdigest()
    if spec["universe_sha256"] != universe_hash:
        raise ValueError("The price manifest does not match the frozen universe file.")
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end, warmup) != (TRAINING_START, TRAINING_END, date(2015, 8, 1)):
        raise ValueError("The study only accepts the saved training partition and its specified warm-up.")
    names = {row["symbol"] for row in json.loads(UNIVERSE.read_bytes())["securities"]} | {"SPY"}
    if len(spec["securities"]) != len(names) or set(row["symbol"] for row in spec["securities"]) != names:
        raise ValueError("A frozen symbol is missing or duplicated in the data manifest.")
    tasks = [(source, manifest.parent, start, end, warmup) for source in spec["securities"]]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(analyze_symbol, tasks))
    return {
        "status": "exploratory", "training_start": start, "training_end": end, "warmup_start": warmup,
        "selection_sha256": universe_hash, "market_manifest_sha256": sha256(body).hexdigest(),
        "symbols": results,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    write_study(run_study(args.manifest, args.workers), args.output)


if __name__ == "__main__":
    main()
