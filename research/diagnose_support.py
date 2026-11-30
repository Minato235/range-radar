"""Read-only diagnosis of the approved expanded support-bounce training runs."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np
import pandas as pd

from range_detection import RangeRules, assess_range
from report_direct_breakout import annotate_trades, table
from report_expanded_support import block_intervals, block_samples, weights_for_dates
from report_support_bounce import average, distribution, fmt, save_csv, summarize
from report_support_reversal import pct
from support_bounce import PRICE_COLUMNS, TRAINING_END, TRAINING_START, _read_csv
from support_trade_review import sample_review, write_review


COHORTS = ("original", "remaining")
STOP_REASONS = {"protective_stop", "gap_through_stop", "ambiguous_bar_stop_first"}


def load_inputs(ledger, manifest):
    body = manifest.read_bytes()
    if sha256(body).hexdigest() != ledger["market_manifest_sha256"]:
        raise ValueError("The prices manifest does not match the approved expanded ledger.")
    spec = json.loads(body)
    start, end, warmup = (date.fromisoformat(spec[key]) for key in ("start", "end", "warmup_start"))
    if (start, end) != (TRAINING_START, TRAINING_END):
        raise ValueError("Only the approved training partition is accepted.")
    calendar = xcals.get_calendar("XNYS")
    sessions = calendar.sessions_in_range(warmup, end)
    frames = {}
    spy_adjusted = None
    for item in spec["securities"]:
        if not item.get("bars_csv"):
            continue
        path = manifest.parent / item["bars_csv"]
        if sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"{item['symbol']}: price tape hash changed.")
        bars, issues = _read_csv(path, warmup, end)
        if issues:
            raise ValueError(f"{item['symbol']}: {issues}")
        invalid = set(item["invalid_sessions"])
        rows = [bar for bar in bars if bar.volume > 0 and bar.session.isoformat() not in invalid]
        frames[item["symbol"]] = pd.DataFrame(
            [[float(getattr(bar, column.lower())) for column in PRICE_COLUMNS] for bar in rows],
            index=pd.DatetimeIndex([bar.session for bar in rows]), columns=PRICE_COLUMNS,
        ).reindex(sessions)
        if item["symbol"] == "SPY":
            spy_adjusted = pd.read_csv(path, index_col="session", parse_dates=True)["adj_close"].reindex(sessions)
    return frames, spy_adjusted, calendar


def fit_range(frame, signal, lookback):
    end = frame.index.get_loc(signal) + 1
    window = frame.iloc[max(0, end - lookback):end]
    if len(window) != lookback or not window.notna().all().all():
        raise ValueError(f"Incomplete formation window at {signal.date()}.")
    rules = replace(RangeRules(), lookback=lookback)
    selected = assess_range(window, rules).metrics
    if selected is None:
        raise ValueError(f"Approved trade has no range at {signal.date()}.")
    prior = frame.iloc[max(0, end - 5 - lookback):end - 5]
    earlier = assess_range(prior, rules) if len(prior) == lookback and prior.notna().all().all() else None
    status = "no_qualified_prior_fit"
    if earlier and earlier.metrics and earlier.status != "Reject":
        overlap = all(a.low <= b.high and b.low <= a.high for a, b in (
            (selected.support, earlier.metrics.support), (selected.resistance, earlier.metrics.resistance),
        ))
        status = "both_zones_overlap" if overlap else "a_zone_shifted"
    marks = sorted(set(selected.support.touches) | set(selected.resistance.touches))
    width = selected.resistance.center - selected.support.center
    recent_slope = float(np.polyfit(np.arange(15), window["Close"].iloc[-15:], 1)[0]) * 14 / width
    context = {
        "touch_span_sessions": marks[-1] - marks[0] + 1,
        "last_resistance_touch_age": len(window) - 1 - max(selected.resistance.touches),
        "last_support_touch_age": len(window) - 1 - max(selected.support.touches),
        "containment_pct": selected.containment_pct, "trend_ratio": selected.trend_ratio,
        "alternations": selected.alternations, "recent_slope_in_widths": recent_slope, "five_session_stability": status,
    }
    return window, selected, context


def path_diagnostics(trade, frame, calendar, metrics):
    entry, exit = trade["entry"], trade["exit"]
    sold_at_open = datetime.fromisoformat(exit["known_at"]) == calendar.session_open(exit["session"])
    intraday_entry = datetime.fromisoformat(entry["known_at"]) == calendar.session_close(entry["session"])
    path = frame.loc[entry["session"]:exit["session"]]
    envelope = path.iloc[:-1] if sold_at_open else path
    finished = path if trade["exit_reason"] == "time_exit" and not sold_at_open else path.iloc[:-1]
    fill, sold = float(entry["price"]), float(exit["price"])
    levels = trade["frozen_levels"]
    risk = fill - float(levels["stop"])
    opening_exit = [float(path.iloc[-1]["Open"])] if sold_at_open else []
    observed_high = max([*envelope["High"].dropna(), *opening_exit])
    observed_low = min([*envelope["Low"].dropna(), *opening_exit])
    high, low = max(fill, sold, observed_high), min(fill, sold, observed_low)
    return {
        "favorable_envelope_r": (high - fill) / risk, "adverse_envelope_r": (fill - low) / risk,
        "favorable_envelope_pct": 100 * (high - fill) / fill, "adverse_envelope_pct": 100 * (fill - low) / fill,
        "no_resistance_reach_in_envelope": observed_high < metrics.resistance.low,
        "possible_support_low_breach": observed_low < metrics.support.low,
        "held_close_below_support": bool(finished["Close"].lt(metrics.support.low).any()),
        "held_close_below_invalidation": bool(finished["Close"].lt(float(levels["invalidation"])).any()),
        "intraday_entry": intraday_entry,
        "intraday_exit": not sold_at_open and trade["exit_reason"] != "time_exit",
    }


def enrich_trade(trade, symbol, source, lookback, frame, calendar, ranges, market, returns, peers):
    signal = trade["signal_session"]
    key = symbol, lookback, signal
    label = pd.Timestamp(signal)
    if key not in ranges:
        ranges[key] = fit_range(frame, label, lookback)
    _, selected, context = ranges[key]
    if (selected.quality != trade["range_quality"] or len(selected.support.touches) != trade["support_touches"]
        or len(selected.resistance.touches) != trade["resistance_touches"]
        or abs(selected.support.low - float(trade["support_floor"])) > 1e-8
        or abs(selected.resistance.high - float(trade["resistance_ceiling"])) > 1e-8):
        raise ValueError(f"{symbol} {signal}: signal-time range does not match the approved trade.")
    cohort = "original" if source["cohort"] == "original" else "remaining"
    peer_returns = returns.loc[label, [peer for peer in peers[source["sector"]] if peer != symbol]].dropna()
    return {
        **trade, **context, **path_diagnostics(trade, frame, calendar, selected),
        "symbol": symbol, "sector": source["sector"], "cohort": cohort,
        "outcome": "win" if Decimal(trade["net_pnl"]) > 0 else "loss" if Decimal(trade["net_pnl"]) < 0 else "breakeven",
        "spy_20_session_return": float(market.loc[label]) if pd.notna(market.loc[label]) else None,
        "sector_20_session_median": float(peer_returns.median()) if len(peer_returns) >= 3 else None,
        "sector_peer_count": len(peer_returns),
    }


def describe(trades):
    continuous = (
        "support_touches", "resistance_touches", "range_quality", "range_width_pct", "entry_distance_pct_of_width",
        "touch_span_sessions", "last_resistance_touch_age", "containment_pct", "trend_ratio", "alternations",
        "recent_slope_in_widths", "reference_planned_r", "fill_planned_r", "realized_r",
        "favorable_envelope_r", "adverse_envelope_r", "favorable_envelope_pct", "adverse_envelope_pct",
        "spy_20_session_return", "sector_20_session_median",
    )
    flags = (
        "no_resistance_reach_in_envelope", "possible_support_low_breach", "held_close_below_support",
        "held_close_below_invalidation", "intraday_entry", "intraday_exit",
    )
    return {
        "sample": len(trades), "net_expectancy": average([Decimal(trade["net_pnl"]) for trade in trades]),
        "exit_reasons": dict(sorted(Counter(trade["exit_reason"] for trade in trades).items())),
        **{key: sum(bool(trade[key]) for trade in trades) for key in flags},
        "resistance_age_at_least_15": sum(trade["last_resistance_touch_age"] >= 15 for trade in trades),
        "stable_five_sessions": sum(trade["five_session_stability"] == "both_zones_overlap" for trade in trades),
        "no_qualified_prior_fit": sum(trade["five_session_stability"] == "no_qualified_prior_fit" for trade in trades),
        **{f"mean_{key}": average([float(trade[key]) for trade in trades if trade[key] is not None]) for key in continuous},
        "median_favorable_r": float(np.median([trade["favorable_envelope_r"] for trade in trades])) if trades else None,
        "median_adverse_r": float(np.median([trade["adverse_envelope_r"] for trade in trades])) if trades else None,
    }


def attribution(trades, cell):
    for field in ("sector", "signal_year", "spy_regime", "sector_regime"):
        buckets = defaultdict(list)
        for trade in trades:
            buckets[trade[field]].append(trade)
        for key, rows in sorted(buckets.items()):
            yield {**cell, "dimension": field, "bucket": key, "wins": sum(row["outcome"] == "win" for row in rows),
                   "losses": sum(row["outcome"] == "loss" for row in rows), **describe(rows)}


def display_cell(row):
    return " / ".join((str(row["scored_trades"]), fmt(row["net_expectancy"]),
                       fmt(row["average_realized_r"]), fmt(row["profit_factor"])))


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("ledger", "manifest", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    frames, spy, calendar = load_inputs(ledger, args.manifest)
    sources = {item["symbol"]: item["source"] for item in ledger["symbols"] if item["symbol"] != "SPY"}
    indexed = {
        (record["symbol"], comparison["formation"], run["cap"], run["scenario"], run["execution"]): run
        for record in ledger["symbols"] if record["symbol"] in sources
        for comparison in record["comparisons"] for run in comparison["runs"]
    }
    annotate_trades({"symbols": [record for record in ledger["symbols"] if "actions" in record["source"]]}, indexed)
    dates = calendar.sessions_in_range(ledger["training_start"], ledger["training_end"])
    date_index = {stamp.date().isoformat(): i for i, stamp in enumerate(dates)}
    weights = weights_for_dates(len(dates))
    peers = defaultdict(list)
    for symbol in sources:
        if symbol in frames:
            peers[sources[symbol]["sector"]].append(symbol)
    returns = pd.DataFrame({symbol: frame["Close"].pct_change(20, fill_method=None) for symbol, frame in frames.items()})
    market = spy.pct_change(20, fill_method=None)
    sample = []
    ranges, trade_contexts = {}, {}
    rows, trade_rows, outcomes, attribution_rows = [], [], [], []
    for formation, cap, scenario, execution in sorted({key[1:] for key in indexed}):
        enriched = defaultdict(list)
        for cohort in ("all", *COHORTS):
            symbols = [symbol for symbol, source in sources.items() if cohort == "all" or
                       (source["cohort"] == "original") == (cohort == "original")]
            runs = [indexed[symbol, formation, cap, scenario, execution] for symbol in symbols]
            stats = summarize(runs)
            dates, draws = block_samples([trade for run in runs for trade in run["trades"] if not trade["unobserved_sessions"]],
                                         date_index, weights) if scenario == "baseline" else (None, None)
            rows.append({
                "formation": formation, "cap": cap, "scenario": scenario, "execution": execution, "cohort": cohort,
                "frozen_symbols": len(symbols), "symbols_with_scored_trades": sum(bool(run["metrics"]["scored_trades"]) for run in runs),
                **stats, "distinct_exit_dates": dates, **block_intervals(draws),
            })
        if scenario != "baseline":
            continue
        for symbol, source in sources.items():
            for trade in indexed[symbol, formation, cap, scenario, execution]["trades"]:
                if trade["unobserved_sessions"]:
                    continue
                key = (symbol, formation, trade["signal_session"], trade["entry"]["known_at"], trade["entry"]["price"],
                       trade["exit"]["session"], trade["exit"]["price"], trade["exit_reason"])
                if key not in trade_contexts:
                    trade_contexts[key] = enrich_trade(
                        trade, symbol, source, formation, frames[symbol], calendar, ranges, market, returns, peers,
                    )
                enriched[trade_contexts[key]["cohort"]].append(trade_contexts[key])
        cell = {"formation": formation, "cap": cap, "execution": execution}
        for cohort, subset in enriched.items():
            for trade in subset:
                for field, metric in (("spy_regime", "spy_20_session_return"), ("sector_regime", "sector_20_session_median")):
                    value = trade[metric]
                    trade[field] = "unknown" if value is None else "down" if value < 0 else "nonnegative"
                trade["signal_year"] = trade["signal_session"][:4]
                trade_rows.append({**cell, "entry_date": trade["entry"]["session"], "entry_price": trade["entry"]["price"],
                                   "exit_date": trade["exit"]["session"], "exit_price": trade["exit"]["price"],
                                   **{k: v for k, v in trade.items() if k not in {"entry", "exit", "frozen_levels", "unobserved_sessions"}}})
            for outcome in ("win", "loss", "breakeven"):
                members = [trade for trade in subset if trade["outcome"] == outcome]
                outcomes.append({**cell, "cohort": cohort, "outcome": outcome, **describe(members)})
            attribution_rows.extend(attribution(subset, {**cell, "cohort": cohort}))
        if (formation, cap) == (60, 5):
            combined = [trade for subset in enriched.values() for trade in subset]
            for outcome in ("win", "loss", "breakeven"):
                outcomes.append({**cell, "cohort": "all", "outcome": outcome,
                                 **describe([trade for trade in combined if trade["outcome"] == outcome])})
            if execution == "opening":
                sample = sample_review(combined)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, records in (
        ("configurations", rows), ("trade-paths", trade_rows), ("outcomes", outcomes), ("conditions", attribution_rows),
        ("sample", [{"case": i, "symbol": row["symbol"], "cohort": row["cohort"], "outcome": row["outcome"],
                     "signal": row["signal_session"], "entry": row["entry"]["session"], "exit": row["exit"]["session"]}
                    for i, row in enumerate(sample, 1)]),
    ):
        save_csv(args.output / f"support-diagnosis-{name}.csv", records)
    write_review(args.output / "support-trade-review.html", sample, frames, ranges)
    write_report(args.output / "support-diagnosis.md", rows, outcomes, attribution_rows, trade_rows, sample)
    print(f"Wrote diagnosis of {len(rows)} cohort configurations, {len(trade_rows)} trade occurrences and {len(sample)} charts.")


def write_report(path, rows, outcomes, attribution_rows, trade_rows, sample):
    primary = {(row["formation"], row["cap"], row["execution"], row["cohort"]): row for row in rows if row["scenario"] == "baseline"}
    cells = sorted({key[:3] for key in primary})
    focus = [row for row in outcomes if (row["formation"], row["cap"]) == (60, 5) and row["outcome"] != "breakeven"]
    reference = [row for row in rows if (row["formation"], row["cap"]) == (60, 5)]
    by_outcome = {(row["execution"], row["cohort"], row["outcome"]): row for row in focus}
    original_open = primary[60, 5, "opening", "original"]
    remaining_open = primary[60, 5, "opening", "remaining"]
    original_limit = primary[60, 5, "limit", "original"]
    remaining_limit = primary[60, 5, "limit", "remaining"]
    names = defaultdict(list)
    for trade in trade_rows:
        if (trade["formation"], trade["cap"], trade["execution"], trade["cohort"]) == (60, 5, "opening", "original"):
            names[trade["symbol"]].append(Decimal(trade["net_pnl"]))
    leader = max(names, key=lambda symbol: sum(names[symbol]))
    leader_net = sum(names[leader])
    original_without_leader = (original_open["net_pnl"] - leader_net) / (original_open["scored_trades"] - len(names[leader]))
    rest_losses = by_outcome["opening", "remaining", "loss"]
    rest_winners = by_outcome["opening", "remaining", "win"]
    rest_2018 = next(row for row in attribution_rows if (
        row["formation"], row["cap"], row["execution"], row["cohort"], row["dimension"], row["bucket"],
    ) == (60, 5, "opening", "remaining", "signal_year", "2018"))
    examples = {(row["symbol"], row["signal_session"]): (i, row) for i, row in enumerate(sample, 1)}
    sample_note = []
    if ("BMY", "2018-02-06") in examples and ("SLB", "2019-04-30") in examples:
        bmy, _ = examples["BMY", "2018-02-06"]
        slb, weak = examples["SLB", "2019-04-30"]
        sample_note = [
            f"The sample includes [BMY](support-trade-review.html#case-{bmy}) with repeated swings between the bands "
            f"and a subsequent target exit, and [SLB](support-trade-review.html#case-{slb}) with a score of {weak['range_quality']}, "
            f"a {weak['last_resistance_touch_age']}-session-old resistance touch and a recent fitted decline "
            f"of {fmt(abs(weak['recent_slope_in_widths']))} range widths. SLB qualified during that decline and stopped out "
            "on the entry day. The checker can identify recognizable ranges and also qualify a fast return toward support after the range behavior has weakened.",
            "",
        ]
    lines = [
        "# Exploratory support and resistance diagnosis", "",
        "Read-only analysis of the approved 2016–2020 expanded study. The original ten equities are a subset of the expanded sample. "
        "The remaining cohort contains 90 frozen names, including 17 without an admissible tape. SPY provides market context.", "",
        "## Diagnosis", "",
        f"At 60 sessions and a five-session cap, the original cohort had {original_open['scored_trades']} opening-only trades at "
        f"${fmt(original_open['net_expectancy'])} per trade. The remaining cohort had {remaining_open['scored_trades']} trades at "
        f"${fmt(remaining_open['net_expectancy'])}. The limit comparison showed the same cohort gap, "
        f"${fmt(original_limit['net_expectancy'])} versus ${fmt(remaining_limit['net_expectancy'])}. "
        f"{leader} supplied ${fmt(leader_net)} of the original cohort's ${fmt(original_open['net_pnl'])} opening-only net P/L. "
        f"Excluding it leaves ${fmt(original_without_leader, 3)} per trade. The remaining cohort's 2018 signals averaged "
        f"${fmt(rest_2018['net_expectancy'])} across {rest_2018['sample']} trades. These are sample and time-concentration effects.", "",
        f"In the remaining opening-only cohort, losers averaged quality {fmt(rest_losses['mean_range_quality'])}, versus "
        f"{fmt(rest_winners['mean_range_quality'])} for winners. Mean touch spans were "
        f"{fmt(rest_losses['mean_touch_span_sessions'], 1)} and {fmt(rest_winners['mean_touch_span_sessions'], 1)} sessions. "
        "Similar scores and range lifetimes gave little separation between outcomes. The stock score uses full-window containment, "
        "whole-window drift and earlier pivot alternations. It has no resistance-touch recency gate and no recent-slope gate.", "",
        *sample_note,
        "## Twenty-four primary configurations", "",
        "Cells show scored trades / net dollars per trade / mean realized R / profit factor. Dollar expectancy uses one split-normalized share. "
        "The 95% intervals jointly resample 42-session blocks by exit date. The CSV contains the original and remaining cohorts' "
        "intervals where sample size permits, and all existing cost sensitivities.", "",
        *table(
            ("Formation", "Cap", "Execution", "All stocks", "Original ten", "Remaining", "All-stock expectancy interval $"),
            ((formation, cap, mode, *(display_cell(primary[formation, cap, mode, cohort]) for cohort in ("all", *COHORTS)),
              f"{fmt(primary[formation, cap, mode, 'all']['expectancy_low'], 3)} to "
              f"{fmt(primary[formation, cap, mode, 'all']['expectancy_high'], 3)}") for formation, cap, mode in cells),
        ), "", "## Transaction costs and fill sensitivity at 60 sessions and a five-session cap", "",
        "Baseline uses 5 bps slippage and zero commissions. Higher uses 10 bps and zero commissions. High uses 20 bps and 5 bps commission per fill. "
        "The exclusion sensitivity drops OHLC-inferred intraday limit fills at baseline costs. The configuration CSV carries the matching rows for every cap.", "",
        *table(("Execution", "Cohort", "Scenario", "Trades", "Net $/trade", "Mean R", "Profit factor", "Friction $"),
               ((r["execution"], r["cohort"], r["scenario"], r["scored_trades"], fmt(r["net_expectancy"]),
                 fmt(r["average_realized_r"]), fmt(r["profit_factor"]), fmt(r["transaction_costs"])) for r in reference)),
        "", "## Year and sector contribution at 60 sessions and a five-session cap", "",
        "The signal-date regimes are 20-session returns. The sector statistic is the median of available peer-stock returns, excluding the traded name. "
        "The conditions CSV also lists attributed results by sector and signal year.", "",
        *table(("Execution", "Cohort", "Dimension", "Regime or year", "Trades", "Win count", "Net $/trade"),
               ((r["execution"], r["cohort"], r["dimension"], r["bucket"], r["sample"], r["wins"], fmt(r["net_expectancy"]))
                for r in attribution_rows if (r["formation"], r["cap"]) == (60, 5) and r["dimension"] != "sector")),
        "", "## Winners and losers at 60 sessions and a five-session cap", "",
        "A reach to resistance uses the frozen lower edge of the resistance zone. A daily range below it shows no observed reach. "
        "A daily high above it may precede an intraday entry or follow an exit. Completed close breaches count closes that occur while held. "
        "A stop wick can end the trade before its day's close. An exit at the open excludes that day's later prices.", "",
        *table(("Execution", "Cohort", "Outcome", "Trades", "Exit counts", "No resistance reach", "Support floor traded below", "Held close below support",
                "Held close below invalidation", "Median favorable R", "Median adverse R"),
               ((r["execution"], r["cohort"], r["outcome"], r["sample"], distribution(r["exit_reasons"]),
                 r["no_resistance_reach_in_envelope"], r["possible_support_low_breach"], r["held_close_below_support"],
                 r["held_close_below_invalidation"], fmt(r["median_favorable_r"]), fmt(r["median_adverse_r"])) for r in focus)),
        "", "## Shape and planned versus realized risk", "",
        "Touch span is the inclusive distance from first to last confirmed pivot touch. Stability means both zone bands overlap a separately "
        "qualified fit from five sessions earlier. Stop and target remain those frozen at signal time. "
        "Excursions are OHLC envelopes and can include prices outside the actual holding interval.", "",
        *table(("Execution", "Cohort", "Outcome", "n", "Support / resistance touches", "Quality", "Width %", "Entry distance % of width",
                "Mean touch span", "Stale resistance n", "Stable five sessions n", "Fill planned R", "Realized R"),
               ((r["execution"], r["cohort"], r["outcome"], r["sample"],
                 f"{fmt(r['mean_support_touches'])} / {fmt(r['mean_resistance_touches'])}", fmt(r["mean_range_quality"]),
                 fmt(r["mean_range_width_pct"]), fmt(r["mean_entry_distance_pct_of_width"]), fmt(r["mean_touch_span_sessions"]),
                 r["resistance_age_at_least_15"], r["stable_five_sessions"], fmt(r["mean_fill_planned_r"]), fmt(r["mean_realized_r"]))
                for r in focus)),
        "", "## Visual sample", "",
        f"The [{len(sample)} offline Plotly charts](support-trade-review.html) show the reproducible opening-only sample. "
        "Frozen signal-time bands and pivots are shown on the formation side. The tinted side shows subsequent trading through the modeled exit.",
        "", "## Source limits", "",
        f"The {len(trade_rows):,} trade occurrences include repeated entries across configurations. "
        "The ten-name cohort was selected earlier and is concentrated. The remaining cohort excludes unavailable price tapes. "
        "Market and sector regimes and differences in chart shape are descriptive. This study uses training outcomes only.", "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
