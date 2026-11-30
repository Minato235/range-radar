"""Summarize the expanded support study as trade statistics, with no capital model."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np

from report_direct_breakout import annotate_trades, table
from report_support_bounce import average, distribution, fmt, save_csv, summarize
from report_support_reversal import pct, subgroup_rows


BLOCK = 42
DRAWS = 2_000
SEED = 3401


def weights_for_dates(size, block=BLOCK, draws=DRAWS, seed=SEED):
    count = (size + block - 1) // block
    starts = np.random.default_rng(seed).integers(size, size=(draws, count, 1))
    dates = ((starts + np.arange(block)) % size).reshape(draws, -1)[:, :size]
    return np.asarray([np.bincount(draw, minlength=size) for draw in dates], dtype=float)


def block_samples(trades, date_index, weights):
    distinct_dates = len({trade["exit"]["session"] for trade in trades})
    if len(trades) < 30 or distinct_dates < 20:
        return distinct_dates, None
    daily = np.zeros((len(date_index), 3))
    for trade in trades:
        daily[date_index[trade["exit"]["session"]]] += (1, float(trade["net_pnl"]), float(trade["realized_r"]))
    totals = weights @ daily
    samples = np.full((len(totals), 2), np.nan)
    valid = totals[:, 0] > 0
    samples[valid] = totals[valid, 1:] / totals[valid, :1]
    return distinct_dates, samples


def block_intervals(samples):
    valid = samples[np.isfinite(samples).all(axis=1)] if samples is not None else []
    if not len(valid):
        return dict.fromkeys(("expectancy_low", "expectancy_high", "mean_r_low", "mean_r_high"))
    limits = np.percentile(valid, [2.5, 97.5], axis=0)
    return {"expectancy_low": limits[0, 0], "expectancy_high": limits[1, 0],
            "mean_r_low": limits[0, 1], "mean_r_high": limits[1, 1]}


def signal_keys(runs):
    return {
        (symbol, decision["signal"], decision["scheduled_session"])
        for symbol, run in runs.items()
        for decision in run["decisions"] if decision["skip_reason"] is None
    }


def trades_in(runs):
    return [trade for run in runs for trade in run["trades"] if not trade["unobserved_sessions"]]


def year_rows(runs, cell):
    for year in map(str, range(2016, 2021)):
        trades = [trade for trade in trades_in(runs.values()) if trade["signal_session"].startswith(year)]
        signals = [item for run in runs.values() for item in run["decisions"] if item["signal"].startswith(year)]
        net = [Decimal(trade["net_pnl"]) for trade in trades]
        won = [value for value in net if value > 0]
        lost = [value for value in net if value < 0]
        yield {
            **cell, "signal_year": year, "decisions": len(signals), "fills": sum(row["skip_reason"] is None for row in signals),
            "skips": sum(row["skip_reason"] is not None for row in signals), "scored_trades": len(trades),
            "win_rate": Decimal(len(won)) / len(trades) if trades else None, "net_expectancy": average(net),
            "average_realized_r": average([Decimal(trade["realized_r"]) for trade in trades]),
            "profit_factor": sum(won) / -sum(lost) if lost else None,
        }


def concentration_rows(runs, per_stock, cell):
    ranked = sorted(
        (symbol for symbol in runs if (per_stock[symbol]["net_pnl"] or 0) > 0),
        key=lambda symbol: (-per_stock[symbol]["net_pnl"], symbol),
    )
    positive_net = sum(per_stock[symbol]["net_pnl"] for symbol in ranked)
    for size in (0, 1, 5):
        removed = ranked[:size]
        called = summarize([run for symbol, run in runs.items() if symbol not in removed])
        yield {
            **cell, "exclude_top": size, "excluded": ", ".join(removed),
            "share_of_positive_symbol_net": sum(per_stock[symbol]["net_pnl"] for symbol in removed) / positive_net if positive_net else None,
            **called,
        }


def coverage_rows(metadata):
    for symbol, record in sorted(metadata.items()):
        source, coverage = record["source"], record["coverage"]
        yield {
            "symbol": symbol, "vendor_symbol": source["vendor_symbol"], "sector": source["sector"],
            "cohort": source["cohort"], "archived_removal": source.get("archived_removed"),
            "request_end_exclusive": source["request_end_exclusive"], "download": source["download_status"],
            "coverage_status": coverage["status"], "expected_training": coverage["expected_training"],
            "available_training": coverage["available_training"], "missing_training_sessions": len(coverage["missing_training"]),
            "warmup_bars": coverage.get("warmup_available"), "reason": coverage.get("reason", source.get("reason")),
            "minimum_20_day_adv": coverage.get("minimum_20_day_adv"), "liquidity_windows": coverage.get("liquidity_windows"),
            "liquidity_above_minimum": coverage.get("liquidity_above_minimum"),
            "bad_ohlcv": len(coverage.get("invalid_ohlcv", ())), "split_records": coverage.get("split_records"),
            "dividend_records": coverage.get("dividend_records"), "invalid_adjusted_close": coverage.get("adjusted_close_invalid"),
            "unexplained_adjustment_steps": ", ".join(coverage.get("unexplained_adjustment_steps", ())),
            "daily_close_moves_over_40_pct": ", ".join(coverage.get("large_close_changes", ())),
            "sha256": source.get("sha256"),
        }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    metadata = {record["symbol"]: record for record in ledger["symbols"]}
    equities = [symbol for symbol in metadata if symbol != "SPY"]
    indexed = {
        (record["symbol"], comparison["formation"], run["cap"], run["scenario"], run["execution"]): run
        for record in ledger["symbols"] for comparison in record["comparisons"] for run in comparison["runs"]
    }
    annotate_trades({"symbols": [row for row in ledger["symbols"] if "actions" in row["source"]]}, indexed)
    dimensions = sorted({key[1:] for key in indexed})
    iso_dates = (stamp.date().isoformat() for stamp in xcals.get_calendar("XNYS").sessions_in_range(
        ledger["training_start"], ledger["training_end"],
    ))
    date_index = {label: i for i, label in enumerate(iso_dates)}
    weights = weights_for_dates(len(date_index))
    table_rows, stocks, sectors, years, subgroups, concentration, cohorts, trade_rows, spy_rows = ([] for _ in range(9))
    entry_sets, occurrences = defaultdict(set), Counter()
    samples_by_cell = {}
    for formation, cap, scenario, execution in dimensions:
        cell = {"formation": formation, "cap": cap, "scenario": scenario, "execution": execution}
        by_symbol = {symbol: indexed[symbol, formation, cap, scenario, execution] for symbol in equities}
        all_rows = list(by_symbol.values())
        overall = summarize(all_rows)
        scored = trades_in(all_rows)
        per_stock = {symbol: summarize([run]) for symbol, run in by_symbol.items()}
        traded = [row for row in per_stock.values() if row["scored_trades"]]
        positive = sum(row["net_expectancy"] > 0 for row in traded)
        identities = signal_keys(by_symbol)
        identity_key = scenario, execution
        entry_sets[identity_key].update(identities)
        occurrences[identity_key] += len(identities)
        exit_dates, samples = block_samples(scored, date_index, weights) if scenario == "baseline" else (None, None)
        if scenario == "baseline":
            samples_by_cell[formation, cap, execution] = samples
        table_rows.append({
            **cell, **overall, "distinct_entries_in_configuration": len(identities),
            "stocks_with_scored_trades": len(traded), "positive_stocks": positive,
            "positive_pct_of_traded": Decimal(positive) / len(traded) if traded else None,
            "positive_pct_of_frozen_universe": Decimal(positive) / len(equities),
            "fill_rate": Decimal(overall["fills"]) / overall["signals"] if overall["signals"] else None,
            "intraday_fills": sum(order["fill_timing"] == "intraday" for run in all_rows for order in run["decisions"]),
            "ambiguous_entries": sum(bool(order["ambiguities"]) for run in all_rows for order in run["decisions"]),
            "exit_dates": exit_dates, **block_intervals(samples),
        })
        spy_rows.append({**cell, **summarize([indexed["SPY", formation, cap, scenario, execution]])})
        if scenario != "baseline":
            continue
        for symbol, row in per_stock.items():
            stocks.append({"symbol": symbol, "sector": metadata[symbol]["source"]["sector"], **cell, **row})
        for sector in sorted({metadata[symbol]["source"]["sector"] for symbol in equities}):
            group = [run for symbol, run in by_symbol.items() if metadata[symbol]["source"]["sector"] == sector]
            sectors.append({"sector": sector, **cell, "frozen_symbols": len(group), **summarize(group)})
        for label in ("original", "anchor", "removal", "any_archived_removal"):
            group = [run for symbol, run in by_symbol.items() if (
                bool(metadata[symbol]["source"].get("archived_removed")) if label == "any_archived_removal"
                else metadata[symbol]["source"]["cohort"] == label
            )]
            cohorts.append({"cohort": label, **cell, "frozen_symbols": len(group), **summarize(group)})
        years.extend(year_rows(by_symbol, cell))
        subgroups.extend(subgroup_rows(scored, cell))
        concentration.extend(concentration_rows(by_symbol, per_stock, cell))
        for trade in scored:
            trade_rows.append({
                **cell, "symbol": trade["symbol"], "sector": metadata[trade["symbol"]]["source"]["sector"],
                "signal": trade["signal_session"], "entry": trade["entry"]["session"], "fill": trade["entry"]["price"],
                "exit": trade["exit"]["session"], "exit_price": trade["exit"]["price"], "exit_reason": trade["exit_reason"],
                **{name: trade[name] for name in (
                    "net_pnl", "gross_pnl", "realized_r", "holding_sessions", "support_touches", "resistance_touches",
                    "range_quality", "range_width_pct", "entry_distance_dollars", "entry_distance_pct_of_width", "fill_planned_r",
                )},
            })

    coverage = list(coverage_rows(metadata))
    baseline = [row for row in table_rows if row["scenario"] == "baseline"]
    baseline_index = {(row["formation"], row["cap"], row["execution"]): row for row in baseline}
    paired = []
    for formation, cap in sorted({key[:2] for key in baseline_index}):
        limit_key, opening_key = (formation, cap, "limit"), (formation, cap, "opening")
        limit, opening = baseline_index[limit_key], baseline_index[opening_key]
        limit_draws, opening_draws = samples_by_cell[limit_key], samples_by_cell[opening_key]
        deltas = limit_draws - opening_draws if limit_draws is not None and opening_draws is not None else None
        paired.append({
            "formation": formation, "cap": cap,
            "expectancy_difference": limit["net_expectancy"] - opening["net_expectancy"]
            if limit["net_expectancy"] is not None and opening["net_expectancy"] is not None else None,
            "mean_r_difference": limit["average_realized_r"] - opening["average_realized_r"]
            if limit["average_realized_r"] is not None and opening["average_realized_r"] is not None else None,
            **block_intervals(deltas),
        })
    distinct = [{
        "scenario": key[0], "execution": key[1], "distinct_entries": len(entries),
        "repeated_fill_occurrences": occurrences[key] - len(entries),
        "new_vs_baseline_opening": len(entries - entry_sets["baseline", "opening"]),
        "displaced_vs_baseline_opening": len(entry_sets["baseline", "opening"] - entries),
    } for key, entries in sorted(entry_sets.items())]
    output = args.ledger.parent
    for suffix, rows in (
        ("configurations", table_rows), ("coverage", coverage), ("by-stock", stocks), ("by-sector", sectors), ("by-year", years),
        ("concentration", concentration), ("subgroups", subgroups), ("cohorts", cohorts), ("trades", trade_rows),
        ("distinct", distinct), ("spy-configurations", spy_rows), ("paired-uncertainty", paired),
    ):
        save_csv(output / f"expanded-support-{suffix}.csv", rows)

    focus = [row for row in table_rows if (row["formation"], row["cap"]) == (60, 5)]
    unavailable = [row for row in coverage if row["coverage_status"] == "unavailable"]
    partial = [row for row in coverage if row["coverage_status"] == "partial" or row["request_end_exclusive"] != "2021-01-01"
               and row["coverage_status"] != "unavailable"]
    spy = metadata["SPY"]["spy_benchmark"]
    lines = [
        "# Exploratory expanded support-bounce training study", "",
        "January 2016–December 2020. These are per-trade statistics across independent symbol streams. "
        "Quote units are Yahoo split-normalized shares, with cash distributions excluded from stock trade P/L. "
        "SPY is a separate total-return benchmark and a separate strategy stream.", "",
        "## Twenty-four baseline configurations", "",
        *table(("Formation", "Cap", "Execution", "Signals", "Distinct fills", "Skips", "Win %", "Mean R", "Net $/trade",
                "PF", "Stocks positive / traded", "Net expectancy 95% interval"),
               ((r["formation"], r["cap"], r["execution"], r["signals"], r["distinct_entries_in_configuration"], r["skips"],
                 pct(r["win_rate"]), fmt(r["average_realized_r"]), fmt(r["net_expectancy"]), fmt(r["profit_factor"]),
                 f"{r['positive_stocks']} / {r['stocks_with_scored_trades']}",
                 f"{fmt(r['expectancy_low'])} to {fmt(r['expectancy_high'])}" if r["expectancy_low"] is not None else "—")
                for r in baseline)),
        "", "Study parameters were fixed before testing. The percentile intervals resample joint 42-session exit-date blocks "
        "and are exploratory. Positions and market conditions overlap across configurations.", "",
        "## Paired limit-minus-opening uncertainty", "",
        "Each difference uses the same resampled trading dates for both policies and allows the policies to fill different signals.", "",
        *table(("Formation", "Cap", "Net expectancy difference $", "95% interval $", "Mean R difference", "95% interval R"),
               ((r["formation"], r["cap"], fmt(r["expectancy_difference"]),
                 f"{fmt(r['expectancy_low'], 3)} to {fmt(r['expectancy_high'], 3)}",
                 fmt(r["mean_r_difference"]), f"{fmt(r['mean_r_low'])} to {fmt(r['mean_r_high'])}") for r in paired)),
        "",
        "## Distinct entries across configurations", "",
        *table(("Scenario", "Execution", "Distinct", "Repeated fills", "New vs opening", "Displaced vs opening"),
               (tuple(r.values()) for r in distinct)),
        "", "## Cost and fill sensitivities", "",
        "The table shows the 60-session formation and 5-session cap. The configuration CSV includes every scenario and cap. "
        "Costs count modeled adverse friction and commissions. Higher friction can change entry eligibility.", "",
        *table(("Scenario", "Execution", "Fills", "Intraday", "Costs $", "PF", "Net $/trade", "Mean R"),
               ((r["scenario"], r["execution"], r["fills"], r["intraday_fills"], fmt(r["transaction_costs"]),
                 fmt(r["profit_factor"]), fmt(r["net_expectancy"]), fmt(r["average_realized_r"])) for r in focus)),
        "", "## Profit concentration", "",
        "Symbols are ranked by total net trade dollars, and their trades are removed in the stress rows. "
        "Net results remain trade statistics. This table uses the 60-session formation and 5-session cap.", "",
        *table(("Execution", "Remove top", "Removed", "Share of positive symbol net", "Scored trades", "Net $/trade", "Mean R"),
               ((r["execution"], r["exclude_top"], r["excluded"] or "—", pct(r["share_of_positive_symbol_net"]),
                 r["scored_trades"], fmt(r["net_expectancy"]), fmt(r["average_realized_r"]))
                for r in concentration if (r["formation"], r["cap"]) == (60, 5))),
        "", "## Coverage and benchmark", "",
        f"{len(equities)} frozen equities. {len(unavailable)} were unavailable and {len(partial)} had a terminal cutoff or partial coverage.",
        "", *table(("Symbol", "Cohort", "Available / expected training", "End of request (exclusive)", "Status"),
                   ((r["symbol"], r["cohort"], f"{r['available_training']} / {r['expected_training']}", r["request_end_exclusive"],
                     (r["reason"] or r["coverage_status"]).replace("\n", " ")) for r in unavailable + partial)),
        "", f"SPY adjusted-close buy-and-hold total return from December 31, 2015 through December 31, 2020 was "
        f"{pct(Decimal(str(spy['training_total_return'])))}. Annual total returns follow.", "",
        *table(("Year", "SPY total return"), ((year, pct(Decimal(str(value)))) for year, value in spy["annual_total_return"].items())),
        "", "The stock, sector, and signal-year CSVs show the full breakdown. The subgroup CSV covers touch counts, range quality, "
        "width, entry distance, and planned versus realized R. The coverage CSV records the adjustment checks and liquidity windows.", "",
        "The archived benchmark-holdings anchor favors larger names. A retrospective removal cohort helps identify data gaps, and "
        "Yahoo coverage losses leave material survivorship bias. Membership is not an investability filter during replay. "
        "Daily OHLC does not establish limit queue access or intraday price ordering. These results do not establish an out-of-sample edge.", "",
    ]
    (output / "expanded-support-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(baseline)} baseline configurations, {len(stocks)} stock rows and {len(subgroups)} subgroup rows.")


if __name__ == "__main__":
    main()
