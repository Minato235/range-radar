"""Compare one completed bullish reversal gate with the approved support-bounce study."""

from argparse import ArgumentParser
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals

from backtest_execution import DailyBar, ExecutionPolicy, run_execution
from research.limit_order_study import entry_plan, load_approved_ledgers
from support_bounce import TRAINING_END, TRAINING_START, _formation_ledger, _read_csv, _summarize, _trade_rows, write_study
from trade_setups import SetupRules


RULE = "Previous bearish candle and current bullish candle closing strictly above the previous high."


def bullish_reversal(previous: DailyBar | None, signal: DailyBar | None) -> bool:
    return (
        previous is not None and signal is not None
        and previous.close < previous.open and signal.close > signal.open and signal.close > previous.high
    )


def confirmed_plans(plans, bars, calendar):
    return [
        plan for plan in plans
        if bullish_reversal(
            bars.get(calendar.previous_session(plan.observation.session).date()), bars.get(plan.observation.session),
        )
    ]


def with_characteristics(trade, features, reference_fraction):
    if not isinstance(trade["signal_session"], str):
        trade = {
            **trade, "signal_session": trade["signal_session"].isoformat(), "entry": asdict(trade["entry"]),
            "frozen_levels": asdict(trade["frozen_levels"]),
        }
    metrics = features[date.fromisoformat(trade["signal_session"])]
    levels = trade["frozen_levels"]
    fill = Decimal(trade["entry"]["price"])
    stop, target = Decimal(levels["stop"]), Decimal(levels["target"])
    lower, upper = Decimal(levels["entry_low"]), Decimal(levels["entry_high"])
    reference = lower + (upper - lower) * reference_fraction
    support_floor = Decimal(str(metrics.support.low))
    width = Decimal(str(metrics.resistance.center)) - Decimal(str(metrics.support.center))
    return {
        **trade, "support_touches": len(metrics.support.touches), "resistance_touches": len(metrics.resistance.touches),
        "range_quality": metrics.quality, "range_width_pct": Decimal(str(metrics.width_pct)),
        "support_floor": support_floor, "support_center": Decimal(str(metrics.support.center)),
        "resistance_ceiling": Decimal(str(metrics.resistance.high)), "resistance_center": Decimal(str(metrics.resistance.center)),
        "range_width_dollars": width, "entry_distance_dollars": fill - support_floor,
        "entry_distance_pct_of_width": 100 * (fill - support_floor) / width,
        "reference_planned_r": (target - reference) / (reference - stop),
        "fill_planned_r": (target - fill) / (fill - stop),
    }


def compare_formation(symbol, tape, by_date, calendar, sessions, approved, start, end):
    lookback = approved["formation_lookback"]
    features = {}
    candidates, _ = _formation_ledger(symbol, tape, sessions, lookback, start, signal_metrics=features)
    replay_plans = [row.plan for row in candidates if row.plan]
    plans = [entry_plan(row["plan"]) for row in approved["candidates"] if row["plan"]]
    if plans != replay_plans or set(features) != {plan.observation.session for plan in plans}:
        raise ValueError(f"{symbol}/{lookback}: signal-time range replay differs from approved plans.")
    confirmed = confirmed_plans(plans, by_date, calendar)
    passing = {plan.observation.session for plan in confirmed}
    available = set(by_date)
    reference_fraction = Decimal(str(SetupRules().entry_band_position_pct)) / 100
    runs = []
    for baseline in approved["runs"]:
        cap = baseline["holding_cap"]
        policy = ExecutionPolicy(holding_sessions=cap, strict_time_cap=True)
        replay = run_execution(tape, confirmed, policy=policy, through=end) if confirmed else None
        trades = _trade_rows(replay, available)
        result = {
            "metrics": _summarize(replay, trades, len(confirmed), policy),
            "entry_decisions": replay.decisions if replay else (),
            "pending_plan": replay.pending_plan if replay else None,
            "open_position": replay.open_position if replay else None,
            "unresolved_exit": replay.unresolved_exit if replay else None,
            "trades": [with_characteristics(trade, features, reference_fraction) for trade in trades],
        }
        runs.append({
            "holding_cap": cap, "reversal": result, "baseline": {
                **baseline,
                "trades": [with_characteristics(trade, features, reference_fraction) for trade in baseline["trades"]],
            },
        })
    return {
        "formation_lookback": lookback, "signals": [
            {"session": plan.observation.session, "confirmed": plan.observation.session in passing,
             "range": features[plan.observation.session], "plan": plan}
            for plan in plans
        ],
        "runs": runs,
    }


def run_study(manifest, approved):
    body = manifest.read_bytes()
    spec = json.loads(body)
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end) != (TRAINING_START, TRAINING_END) or warmup >= start:
        raise ValueError("Expected the saved 2016–2020 training snapshot with warm-up.")
    digest = sha256(body).hexdigest()
    approved_sha, baseline = load_approved_ledgers({"support_bounce": approved}, spec, digest)["support_bounce"]
    calendar = xcals.get_calendar("XNYS")
    sessions = calendar.sessions_in_range(warmup, end)
    results = []
    for security in spec["securities"]:
        symbol = security["symbol"]
        path = manifest.parent / security["bars_csv"]
        if sha256(path.read_bytes()).hexdigest() != security["sha256"]:
            raise ValueError(f"{symbol}: CSV differs from the saved manifest.")
        bars, issues = _read_csv(path, warmup, end)
        if issues:
            raise ValueError(f"{symbol}: invalid cached bars: {issues}")
        tape = [bar for bar in bars if bar.volume > 0]
        by_date = {bar.session: bar for bar in tape}
        results.append({
            "symbol": symbol, "source": security, "comparisons": [
                compare_formation(symbol, tape, by_date, calendar, sessions, formation, start, end)
                for formation in baseline[symbol]["comparisons"]
            ],
        })
        print(f"{symbol}: verified approved signals and evaluated the documented reversal gate", flush=True)
    return {
        "status": "exploratory", "reversal_rule": RULE, "training_start": start, "training_end": end, "warmup_start": warmup,
        "source_manifest_sha256": digest, "approved_support_bounce_sha256": approved_sha, "symbols": results,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("manifest", "approved", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    write_study(run_study(args.manifest, args.approved), args.output)


if __name__ == "__main__":
    main()
