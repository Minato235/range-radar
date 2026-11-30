"""Run the preregistered Phase 3.4A.2 range-integrity experiments."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np
import pandas as pd

from backtest_execution import EntryPlan, ExecutionPolicy, HOLDING_CAPS, IntradayLimit, Levels, LimitOrderPolicy, run_execution
from research.freeze_expanded_universe import UNIVERSE
from research.limit_order_study import entry_plan
from research.support_reversal_study import with_characteristics
from support_bounce import (
    FORMATION_LOOKBACKS, PRICE_COLUMNS, TRAINING_END, TRAINING_START, _formation_ledger, _json_value, _read_csv,
    _summarize, _trade_rows, write_study,
)
from trade_setups import SetupRules


PREREGISTRATION = Path(__file__).resolve().parents[1] / "docs" / "range_integrity_preregistration.md"
ARMS = (
    "baseline", "selling_pressure", "support_recovery", "risk_formula_floor", "risk_structure_floor",
    "risk_formula_center", "risk_structure_center", "combined",
)
MODES = (
    ("baseline", "opening", Decimal(5), Decimal(0), None),
    ("baseline", "limit", Decimal(5), Decimal(0), LimitOrderPolicy()),
    ("higher", "opening", Decimal(10), Decimal(0), None),
    ("higher", "limit", Decimal(10), Decimal(0), LimitOrderPolicy()),
    ("high", "opening", Decimal(20), Decimal(5), None),
    ("high", "limit", Decimal(20), Decimal(5), LimitOrderPolicy()),
    ("exclude_intraday", "limit", Decimal(5), Decimal(0), LimitOrderPolicy(IntradayLimit.EXCLUDE)),
)
STOP_REASONS = {"protective_stop", "gap_through_stop", "ambiguous_bar_stop_first"}


def _plain(value):
    return json.loads(json.dumps(value, default=_json_value, allow_nan=False))


def _decision_rows(report):
    return [{
        "signal": item.plan.observation.session,
        "scheduled_session": item.scheduled_session,
        "known_at": item.known_at,
        "skip_reason": item.skip_reason,
        "fill_timing": getattr(item, "fill_timing", "opening") if item.skip_reason is None else None,
        "ambiguities": getattr(item, "ambiguities", ()),
        "modeled_price": item.modeled_price,
        "opening_price": item.opening_price,
        "limit_price": getattr(item, "limit_price", None),
    } for item in report.decisions] if report else []


def _true_range(frame):
    previous = frame["Close"].shift(1)
    return pd.concat((
        frame["High"] - frame["Low"], (frame["High"] - previous).abs(), (frame["Low"] - previous).abs(),
    ), axis=1).max(axis=1)


def signal_characteristics(frame, signal, metrics):
    """Calculate only completed-candle and earlier context for one approved signal."""
    position = frame.index.get_loc(pd.Timestamp(signal))
    if not isinstance(position, (int, np.integer)) or position < 21:
        raise ValueError(f"Insufficient candle context at {signal}.")
    bar = frame.iloc[position]
    previous = frame.iloc[position - 20:position]
    recent = frame.iloc[position - 9:position + 1]
    last_three = frame.iloc[position - 2:position + 1]
    atr14 = float(_true_range(frame.iloc[position - 15:position]).iloc[1:].mean())
    median_body = float((previous["Close"] - previous["Open"]).abs().median())
    median_volume = float(previous["Volume"].median())
    width = metrics.resistance.center - metrics.support.center
    bearish = (last_three["Open"] - last_three["Close"]).clip(lower=0)
    max_bear = float(bearish.max())
    body = abs(float(bar.Close - bar.Open))
    candle_range = float(bar.High - bar.Low)
    lower_wick = float(min(bar.Open, bar.Close) - bar.Low)
    upper_wick = float(bar.High - max(bar.Open, bar.Close))
    close_location = float((bar.Close - bar.Low) / candle_range) if candle_range else 0.5
    drawdown = max(0.0, float(recent.Close.max() - bar.Close)) / width
    net_decline = max(0.0, float(frame.iloc[position - 5].Close - bar.Close)) / width
    body_ratio = max_bear / median_body if median_body > 0 else float("inf") if max_bear else 0.0
    atr_ratio = max_bear / atr14 if atr14 > 0 else float("inf") if max_bear else 0.0
    # Touch positions are relative to the formation window. The caller inserts
    # the exact formation-specific age after calculating the candle features.
    large_bear = body_ratio >= 1.50 and atr_ratio >= 0.75
    small_bull = (
        bar.Close > bar.Open and body <= median_body and body <= 0.75 * atr14 and close_location >= 0.55
    )
    hammer = lower_wick >= 2 * body and lower_wick >= 0.50 * candle_range and close_location >= 0.55
    near_support = bar.Low <= metrics.support.high and bar.Close <= metrics.support.center + 0.10 * width
    return {
        "open": float(bar.Open), "high": float(bar.High), "low": float(bar.Low), "close": float(bar.Close),
        "body": body, "lower_wick": lower_wick, "upper_wick": upper_wick, "close_location": close_location,
        "atr14_prior": atr14, "median_body_20_prior": median_body,
        "drawdown_10_widths": drawdown, "net_decline_5_widths": net_decline,
        "max_bear_body_3": max_bear, "max_bear_body_3_to_median_body": body_ratio,
        "max_bear_body_3_to_atr": atr_ratio, "large_recent_bear": large_bear,
        "near_support": bool(near_support), "small_bullish_recovery": bool(small_bull),
        "hammer_rejection": bool(hammer), "support_recovery": bool(near_support and (small_bull or hammer)),
        "relative_volume": float(bar.Volume / median_volume) if median_volume > 0 else None,
        "resistance_touch_age": None,
        "range_width": width, "support_low": metrics.support.low, "support_center": metrics.support.center,
        "support_high": metrics.support.high, "resistance_low": metrics.resistance.low,
        "resistance_center": metrics.resistance.center, "resistance_high": metrics.resistance.high,
        "range_quality": metrics.quality,
    }


def _risk_plan(plan, metrics, frame, formation, stop_kind, target_kind):
    signal = pd.Timestamp(plan.observation.session)
    position = frame.index.get_loc(signal)
    window = frame.iloc[position - formation + 1:position + 1]
    width = Decimal(str(metrics.resistance.center - metrics.support.center))
    support_floor = Decimal(str(metrics.support.low))
    entry_high = min(plan.levels.entry_high, support_floor + Decimal("0.10") * width)
    if stop_kind == "formula":
        stop = plan.levels.stop
    else:
        atr = Decimal(str(signal_characteristics(frame, plan.observation.session, metrics)["atr14_prior"]))
        pivot_low = min(Decimal(str(window.iloc[index]["Low"])) for index in metrics.support.touches)
        stop = min(support_floor, pivot_low) - Decimal("0.25") * atr
    target = plan.levels.target if target_kind == "floor" else Decimal(str(metrics.resistance.center))
    try:
        levels = Levels(support_floor, entry_high, target, stop, support_floor)
    except ValueError:
        return None, "invalid_risk_level_order"
    reference = (levels.entry_low + levels.entry_high) / 2
    ratio = (levels.target - reference) / (reference - levels.stop)
    if ratio < Decimal("1.5"):
        return None, "reference_reward_to_risk_below_1_5"
    return EntryPlan(plan.observation, levels, plan.known_at), None


def classify_signal(plan, metrics, frame, formation):
    features = signal_characteristics(frame, plan.observation.session, metrics)
    features["resistance_touch_age"] = formation - 1 - max(metrics.resistance.touches)
    features["stale_resistance"] = features["resistance_touch_age"] >= 15
    features["deteriorating"] = features["drawdown_10_widths"] >= 0.50 and (
        features["large_recent_bear"] or features["stale_resistance"]
    )
    plans = {"baseline": plan}
    reasons = {"baseline": None}
    plans["selling_pressure"] = None if features["deteriorating"] else plan
    reasons["selling_pressure"] = "recent_selling_pressure" if features["deteriorating"] else None
    plans["support_recovery"] = plan if features["support_recovery"] else None
    reasons["support_recovery"] = None if features["support_recovery"] else "no_preregistered_support_recovery"
    for stop in ("formula", "structure"):
        for target in ("floor", "center"):
            arm = f"risk_{stop}_{target}"
            plans[arm], reasons[arm] = _risk_plan(plan, metrics, frame, formation, stop, target)
    if features["deteriorating"]:
        plans["combined"], reasons["combined"] = None, "recent_selling_pressure"
    elif not features["support_recovery"]:
        plans["combined"], reasons["combined"] = None, "no_preregistered_support_recovery"
    else:
        plans["combined"] = plans["risk_structure_center"]
        reasons["combined"] = reasons["risk_structure_center"]
    return features, plans, reasons


def _trade_records(raw_trades, metrics_by_signal, source):
    trades = []
    reference = Decimal(str(SetupRules().entry_band_position_pct)) / 100
    dividends = {event["session"] for event in source["actions"] if event["type"] == "Dividends"}
    splits = {event["session"] for event in source["actions"] if event["type"] == "Stock Splits"}
    for trade in raw_trades:
        enriched = with_characteristics(trade, metrics_by_signal, reference)
        start = enriched["entry"]["session"]
        end = enriched["exit"]["session"] if isinstance(enriched["exit"], dict) else enriched["exit"].session
        start_label = start.isoformat() if isinstance(start, date) else start
        end_label = end.isoformat() if isinstance(end, date) else end
        enriched["dividend_crossed"] = any(start_label < day <= end_label for day in dividends)
        enriched["split_crossed"] = any(start_label < day <= end_label for day in splits)
        enriched["protective_stop"] = str(enriched["exit_reason"]) in STOP_REASONS
        trades.append(enriched)
    return trades


def _verify_approved(run, metrics, decisions, trades, symbol, formation):
    for name, actual, expected in (
        ("metrics", metrics, run["metrics"]), ("decisions", decisions, run["decisions"]), ("trades", trades, run["trades"]),
    ):
        if _plain(actual) != expected:
            raise ValueError(f"{symbol}/{formation}/{run['cap']}/{run['scenario']}/{run['execution']}: {name} differs from approved baseline.")


def analyze_symbol(task):
    source, approved, directory, start, end, warmup = task
    symbol = source["symbol"]
    if not source.get("bars_csv"):
        return {"symbol": symbol, "source": source, "coverage": approved["coverage"], "comparisons": []}
    path = directory / source["bars_csv"]
    if sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"{symbol}: source CSV digest changed.")
    bars, issues = _read_csv(path, warmup, end)
    if issues:
        raise ValueError(f"{symbol}: cached bars are malformed: {issues}")
    invalid = set(source["invalid_sessions"])
    bars = [bar for bar in bars if bar.volume > 0 and bar.session.isoformat() not in invalid]
    available = {bar.session for bar in bars}
    calendar = xcals.get_calendar("XNYS")
    sessions = calendar.sessions_in_range(warmup, end)
    frame = pd.DataFrame(
        [[float(getattr(bar, column.lower())) for column in PRICE_COLUMNS] for bar in bars],
        index=pd.DatetimeIndex([bar.session for bar in bars]), columns=PRICE_COLUMNS,
    ).reindex(sessions)
    comparisons = []
    approved_by_formation = {row["formation"]: row for row in approved["comparisons"]}
    for formation in FORMATION_LOOKBACKS:
        original = approved_by_formation[formation]
        metrics_by_signal = {}
        candidates, _ = _formation_ledger(symbol, bars, sessions, formation, start, signal_metrics=metrics_by_signal)
        replay = [row.plan for row in candidates if row.plan]
        approved_plans = [entry_plan(raw) for raw in original["signals"]]
        if replay != approved_plans or set(metrics_by_signal) != {plan.observation.session for plan in replay}:
            raise ValueError(f"{symbol}/{formation}: approved support-bounce plans did not reproduce.")
        plans_by_arm = {arm: [] for arm in ARMS}
        signal_rows = []
        for plan in approved_plans:
            features, arm_plans, reasons = classify_signal(
                plan, metrics_by_signal[plan.observation.session], frame, formation,
            )
            for arm, selected in arm_plans.items():
                if selected is not None:
                    plans_by_arm[arm].append(selected)
            signal_rows.append({
                "session": plan.observation.session, "known_at": plan.known_at, "features": features,
                "accepted": {arm: arm_plans[arm] is not None for arm in ARMS}, "rejections": reasons,
                "levels": {arm: arm_plans[arm].levels if arm_plans[arm] else None for arm in ARMS},
            })
        approved_runs = {(run["cap"], run["scenario"], run["execution"]): run for run in original["runs"]}
        runs = []
        for arm in ARMS:
            plans = plans_by_arm[arm]
            filter_rejections = Counter(
                row["rejections"][arm] for row in signal_rows if row["rejections"][arm] is not None
            )
            for cap in HOLDING_CAPS:
                for scenario, execution, slip, commission, limit in MODES:
                    policy = ExecutionPolicy(
                        holding_sessions=cap, strict_time_cap=True, slippage_bps=slip, commission_bps=commission,
                    )
                    report = run_execution(bars, plans, policy=policy, through=end, limit_order=limit) if plans else None
                    raw_trades = _trade_rows(report, available) if report else []
                    metrics = _summarize(report, raw_trades, len(plans), policy)
                    trades = _trade_records(raw_trades, metrics_by_signal, source)
                    decisions = _decision_rows(report)
                    if arm == "baseline":
                        _verify_approved(
                            approved_runs[cap, scenario, execution], metrics, decisions,
                            [{key: value for key, value in trade.items() if key not in {"dividend_crossed", "split_crossed", "protective_stop"}}
                             for trade in trades], symbol, formation,
                        )
                    runs.append({
                        "arm": arm, "cap": cap, "scenario": scenario, "execution": execution,
                        "input_signals": len(approved_plans), "filter_rejections": dict(filter_rejections),
                        "metrics": metrics, "decisions": decisions, "trades": trades,
                        "pending_signal": report.pending_plan.observation.session if report and report.pending_plan else None,
                        "open_position": bool(report and report.open_position),
                        "unresolved_exit": bool(report and report.unresolved_exit),
                    })
        comparisons.append({"formation": formation, "signals": signal_rows, "runs": runs})
    print(f"{symbol}: reproduced approved plans and ran {len(ARMS)} fixed arms", flush=True)
    return {"symbol": symbol, "source": source, "coverage": approved["coverage"], "comparisons": comparisons}


def run_study(manifest, approved_path, workers):
    manifest_body = manifest.read_bytes()
    spec = json.loads(manifest_body)
    approved_body = approved_path.read_bytes()
    approved = json.loads(approved_body)
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end, warmup) != (TRAINING_START, TRAINING_END, date(2015, 8, 1)):
        raise ValueError("Only the frozen Phase 3.4A training partition is accepted.")
    universe_digest = sha256(UNIVERSE.read_bytes()).hexdigest()
    manifest_digest = sha256(manifest_body).hexdigest()
    if spec["universe_sha256"] != universe_digest or approved["selection_sha256"] != universe_digest:
        raise ValueError("Frozen universe digest mismatch.")
    if approved["market_manifest_sha256"] != manifest_digest:
        raise ValueError("Approved ledger does not reference this market manifest.")
    approved_symbols = {row["symbol"]: row for row in approved["symbols"]}
    sources = {row["symbol"]: row for row in spec["securities"]}
    if set(approved_symbols) != set(sources):
        raise ValueError("Approved ledger and manifest symbol inventories differ.")
    for symbol, source in sources.items():
        if approved_symbols[symbol]["source"] != source:
            raise ValueError(f"{symbol}: approved source metadata differs from manifest.")
    tasks = [
        (source, approved_symbols[symbol], manifest.parent, start, end, warmup)
        for symbol, source in sources.items() if symbol != "SPY"
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(analyze_symbol, tasks))
    return {
        "status": "exploratory", "phase": "3.4A.2", "training_start": start, "training_end": end,
        "warmup_start": warmup, "selection_sha256": universe_digest, "market_manifest_sha256": manifest_digest,
        "approved_expanded_ledger_sha256": sha256(approved_body).hexdigest(),
        "preregistration_sha256": sha256(PREREGISTRATION.read_bytes()).hexdigest(),
        "arms": ARMS, "symbols": results,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--approved", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    write_study(run_study(args.manifest, args.approved, args.workers), args.output)


if __name__ == "__main__":
    main()
