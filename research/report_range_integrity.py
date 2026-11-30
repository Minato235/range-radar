"""Report the preregistered Phase 3.4A.2 range-integrity experiments."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np

from report_direct_breakout import table
from report_expanded_support import block_intervals, block_samples, weights_for_dates
from report_support_bounce import average, distribution, fmt, save_csv, summarize
from report_support_reversal import pct
from research.range_integrity_study import ARMS, STOP_REASONS


PRIMARY_SCENARIO = "baseline"


def scored(run):
    return [trade for trade in run["trades"] if not trade["unobserved_sessions"]]


def protective_frequency(trades):
    return Decimal(sum(trade["exit_reason"] in STOP_REASONS for trade in trades)) / len(trades) if trades else None


def enriched_summary(runs):
    result = summarize(runs)
    trades = [trade for run in runs for trade in scored(run)]
    result["protective_stop_frequency"] = protective_frequency(trades)
    result["risk_budget_100_expectancy"] = (
        result["average_realized_r"] * 100 if result["average_realized_r"] is not None else None
    )
    result["input_signals"] = sum(run["input_signals"] for run in runs)
    filter_counts = Counter()
    for run in runs:
        filter_counts.update(run["filter_rejections"])
    result["filter_rejections"] = dict(sorted(filter_counts.items()))
    return result


def grouped_trade_stats(trades, decisions):
    pnl = [Decimal(trade["net_pnl"]) for trade in trades]
    winners = [value for value in pnl if value > 0]
    losers = [value for value in pnl if value < 0]
    mean_r = average([Decimal(trade["realized_r"]) for trade in trades])
    return {
        "signals": len(decisions), "fills": sum(row["skip_reason"] is None for row in decisions),
        "skips": sum(row["skip_reason"] is not None for row in decisions), "scored_trades": len(trades),
        "win_rate": Decimal(len(winners)) / len(trades) if trades else None,
        "net_pnl": sum(pnl, Decimal(0)), "net_expectancy": average(pnl), "average_realized_r": mean_r,
        "risk_budget_100_expectancy": mean_r * 100 if mean_r is not None else None,
        "profit_factor": sum(winners) / -sum(losers) if losers else None,
        "protective_stop_frequency": protective_frequency(trades),
    }


def holm(rows, fields):
    tests = [(row[field], row, field) for row in rows for field in fields if row[field] is not None]
    tests.sort(key=lambda item: item[0])
    adjusted = 0.0
    total = len(tests)
    for rank, (value, row, field) in enumerate(tests):
        adjusted = max(adjusted, min(1.0, value * (total - rank)))
        row[field.replace("raw", "holm")] = adjusted


def p_value(draws, column):
    if draws is None:
        return None
    values = draws[:, column]
    values = values[np.isfinite(values)]
    if not len(values):
        return None
    return min(1.0, 2 * min((np.sum(values <= 0) + 1) / (len(values) + 1),
                            (np.sum(values >= 0) + 1) / (len(values) + 1)))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    output = args.ledger.parent
    sources = {row["symbol"]: row["source"] for row in ledger["symbols"]}
    symbols = sorted(sources)
    indexed = {
        (record["symbol"], comparison["formation"], run["arm"], run["cap"], run["scenario"], run["execution"]): run
        for record in ledger["symbols"] for comparison in record["comparisons"] for run in comparison["runs"]
    }
    dimensions = sorted({key[1:] for key in indexed})
    dates = xcals.get_calendar("XNYS").sessions_in_range(ledger["training_start"], ledger["training_end"])
    date_index = {stamp.date().isoformat(): i for i, stamp in enumerate(dates)}
    weights = weights_for_dates(len(date_index))
    configurations, stocks, sectors, years, concentration, trades_out, rejection_rows = ([] for _ in range(7))
    samples = {}
    for formation, arm, cap, scenario, execution in dimensions:
        cell = {"formation": formation, "arm": arm, "cap": cap, "scenario": scenario, "execution": execution}
        runs_by_symbol = {symbol: indexed[symbol, formation, arm, cap, scenario, execution] for symbol in symbols if (
            symbol, formation, arm, cap, scenario, execution
        ) in indexed}
        runs = list(runs_by_symbol.values())
        summary = enriched_summary(runs)
        trades = [trade for run in runs for trade in scored(run)]
        exit_dates, draws = block_samples(trades, date_index, weights) if scenario == PRIMARY_SCENARIO else (None, None)
        if scenario == PRIMARY_SCENARIO:
            samples[formation, arm, cap, execution] = draws
        configurations.append({
            **cell, **summary, "distinct_exit_dates": exit_dates, **block_intervals(draws),
            "intraday_fills": sum(row["fill_timing"] == "intraday" for run in runs for row in run["decisions"]),
            "ambiguous_entries": sum(bool(row["ambiguities"]) for run in runs for row in run["decisions"]),
        })
        rejection_rows.append({
            **cell, "input_signals": summary["input_signals"], "accepted_signals": summary["signals"],
            "filter_rejections": summary["filter_rejections"], "execution_rejections": summary["skipped_by_reason"],
        })
        if scenario != PRIMARY_SCENARIO:
            continue
        per_stock = {}
        for symbol, run in runs_by_symbol.items():
            row = {"symbol": symbol, "sector": sources[symbol]["sector"], **cell, **enriched_summary([run])}
            stocks.append(row)
            per_stock[symbol] = row
            for trade in scored(run):
                trades_out.append({
                    **cell, "symbol": symbol, "sector": sources[symbol]["sector"],
                    "signal": trade["signal_session"], "entry": trade["entry"]["session"],
                    "exit": trade["exit"]["session"], "exit_reason": trade["exit_reason"],
                    "net_pnl": trade["net_pnl"], "realized_r": trade["realized_r"],
                    "protective_stop": trade["exit_reason"] in STOP_REASONS,
                    "entry_low": trade["frozen_levels"]["entry_low"], "entry_high": trade["frozen_levels"]["entry_high"],
                    "stop": trade["frozen_levels"]["stop"], "target": trade["frozen_levels"]["target"],
                })
        for sector in sorted({sources[symbol]["sector"] for symbol in runs_by_symbol}):
            group = [run for symbol, run in runs_by_symbol.items() if sources[symbol]["sector"] == sector]
            sectors.append({"sector": sector, **cell, **enriched_summary(group)})
        for year in map(str, range(2016, 2021)):
            group_trades = [trade for trade in trades if trade["signal_session"].startswith(year)]
            group_decisions = [row for run in runs for row in run["decisions"] if row["signal"].startswith(year)]
            years.append({"signal_year": year, **cell, **grouped_trade_stats(group_trades, group_decisions)})
        ranked = sorted(
            (symbol for symbol, row in per_stock.items() if (row["net_pnl"] or 0) > 0),
            key=lambda symbol: (-per_stock[symbol]["net_pnl"], symbol),
        )
        positive_net = sum(per_stock[symbol]["net_pnl"] for symbol in ranked)
        for size in (0, 1, 5):
            removed = ranked[:size]
            retained = [run for symbol, run in runs_by_symbol.items() if symbol not in removed]
            concentration.append({
                **cell, "exclude_top": size, "excluded": ", ".join(removed),
                "share_of_positive_symbol_net": (
                    sum(per_stock[symbol]["net_pnl"] for symbol in removed) / positive_net if positive_net else None
                ), **enriched_summary(retained),
            })

    paired = []
    for formation in (40, 60):
        for cap in (3, 5, 7, 10, 15, 21):
            for execution in ("opening", "limit"):
                baseline = next(row for row in configurations if (
                    row["formation"], row["arm"], row["cap"], row["scenario"], row["execution"]
                ) == (formation, "baseline", cap, PRIMARY_SCENARIO, execution))
                baseline_draws = samples[formation, "baseline", cap, execution]
                for arm in ARMS[1:]:
                    candidate = next(row for row in configurations if (
                        row["formation"], row["arm"], row["cap"], row["scenario"], row["execution"]
                    ) == (formation, arm, cap, PRIMARY_SCENARIO, execution))
                    candidate_draws = samples[formation, arm, cap, execution]
                    delta = candidate_draws - baseline_draws if candidate_draws is not None and baseline_draws is not None else None
                    limits = block_intervals(delta)
                    paired.append({
                        "formation": formation, "cap": cap, "execution": execution, "arm": arm,
                        "net_expectancy_difference": (
                            candidate["net_expectancy"] - baseline["net_expectancy"]
                            if candidate["net_expectancy"] is not None and baseline["net_expectancy"] is not None else None
                        ),
                        "mean_r_difference": (
                            candidate["average_realized_r"] - baseline["average_realized_r"]
                            if candidate["average_realized_r"] is not None and baseline["average_realized_r"] is not None else None
                        ),
                        **limits, "expectancy_raw_p": p_value(delta, 0), "mean_r_raw_p": p_value(delta, 1),
                        "expectancy_holm_p": None, "mean_r_holm_p": None,
                    })
    holm(paired, ("expectancy_raw_p", "mean_r_raw_p"))

    primary_runs = {
        key: run for key, run in indexed.items() if key[4] == PRIMARY_SCENARIO
    }
    distinct = []
    identities = {}
    occurrences = {}
    for arm in ARMS:
        for execution in ("opening", "limit"):
            entries = set()
            count = 0
            for key, run in primary_runs.items():
                symbol, _, selected_arm, _, _, selected_execution = key
                if (selected_arm, selected_execution) != (arm, execution):
                    continue
                filled = {(symbol, row["signal"], row["scheduled_session"]) for row in run["decisions"] if row["skip_reason"] is None}
                entries.update(filled)
                count += len(filled)
            identities[arm, execution], occurrences[arm, execution] = entries, count
    for key, entries in identities.items():
        baseline = identities["baseline", key[1]]
        distinct.append({
            "arm": key[0], "execution": key[1], "distinct_entries": len(entries),
            "repeated_fill_occurrences": occurrences[key] - len(entries),
            "new_vs_baseline": len(entries - baseline), "displaced_vs_baseline": len(baseline - entries),
        })

    signal_rows = []
    for record in ledger["symbols"]:
        for comparison in record["comparisons"]:
            for signal in comparison["signals"]:
                signal_rows.append({
                    "symbol": record["symbol"], "sector": record["source"]["sector"],
                    "formation": comparison["formation"], "session": signal["session"],
                    **signal["features"], **{f"accepted_{arm}": signal["accepted"][arm] for arm in ARMS},
                    **{f"rejection_{arm}": signal["rejections"][arm] for arm in ARMS},
                })

    for suffix, rows in (
        ("configurations", configurations), ("by-stock", stocks), ("by-sector", sectors), ("by-year", years),
        ("concentration", concentration), ("paired-uncertainty", paired), ("distinct", distinct),
        ("rejections", rejection_rows), ("signals", signal_rows), ("trades", trades_out),
    ):
        save_csv(output / f"range-integrity-{suffix}.csv", rows)

    focus = [row for row in configurations if (
        row["formation"], row["cap"], row["scenario"]
    ) == (60, 5, PRIMARY_SCENARIO)]
    costs = [row for row in configurations if (row["formation"], row["cap"]) == (60, 5)]
    exclusions = [row for row in concentration if (
        row["formation"], row["cap"], row["execution"], row["exclude_top"]
    ) == (60, 5, "opening", 1)]
    meaningful_expectancy = [
        row for row in paired if row["expectancy_holm_p"] is not None and row["expectancy_holm_p"] < .05
    ]
    meaningful_r = [row for row in paired if row["mean_r_holm_p"] is not None and row["mean_r_holm_p"] < .05]
    configuration_index = {
        (row["formation"], row["cap"], row["scenario"], row["execution"], row["arm"]): row
        for row in configurations
    }
    concentration_index = {
        (row["formation"], row["cap"], row["execution"], row["arm"], row["exclude_top"]): row
        for row in concentration if row["scenario"] == PRIMARY_SCENARIO
    }
    recovery = configuration_index[60, 5, "baseline", "opening", "support_recovery"]
    recovery_high = configuration_index[60, 5, "high", "opening", "support_recovery"]
    recovery_without_leader = concentration_index[60, 5, "opening", "support_recovery", 1]
    structure = configuration_index[60, 5, "baseline", "opening", "risk_structure_center"]
    structure_high = configuration_index[60, 5, "high", "opening", "risk_structure_center"]
    pressure = configuration_index[60, 5, "baseline", "opening", "selling_pressure"]
    deterioration = [row for row in signal_rows if row["deteriorating"]]
    recoveries = [row for row in signal_rows if row["support_recovery"]]
    bmy = [row for row in signal_rows if row["symbol"] == "BMY" and row["session"] in {"2018-02-05", "2018-02-06"}]
    slb = next(row for row in signal_rows if row["symbol"] == "SLB" and row["session"] == "2019-04-30")
    recovery_primary = [row for row in configurations if row["arm"] == "support_recovery" and row["scenario"] == "baseline"]
    recovery_high_primary = [row for row in configurations if row["arm"] == "support_recovery" and row["scenario"] == "high"]
    recovery_exclusions = [
        row for row in concentration if row["arm"] == "support_recovery" and row["scenario"] == "baseline"
        and row["exclude_top"] == 1
    ]
    lines = [
        "# Exploratory Phase 3.4A.2 range-integrity study", "",
        "The eight arms and all thresholds were frozen before replay. The study consumes the approved Phase 3.4A signals and exact saved "
        "2016–2020 training tapes. It does not access validation or holdout results and does not modify the approved baseline or scanner.", "",
        "## Findings", "",
        f"The approved inventory contains {len(signal_rows):,} signal occurrences across the two formations and "
        f"{len({(row['symbol'], row['session']) for row in signal_rows}):,} distinct symbol-dates. The fixed deterioration rule marked "
        f"{len(deterioration):,} occurrences, including {sum(row['range_quality'] >= 85 for row in deterioration):,} with quality at least 85. "
        f"The recovery shape marked {len(recoveries):,} occurrences, or "
        f"{len({(row['symbol'], row['session']) for row in recoveries}):,} distinct symbol-dates.", "",
        f"At the 60-session/five-session opening reference, support recovery retained {recovery['scored_trades']} trades and improved "
        f"one-share expectancy from ${fmt(configuration_index[60, 5, 'baseline', 'opening', 'baseline']['net_expectancy'])} to "
        f"${fmt(recovery['net_expectancy'])}. It remained ${fmt(recovery_high['net_expectancy'])} under the high-cost scenario and "
        f"${fmt(recovery_without_leader['net_expectancy'])} after excluding {recovery_without_leader['excluded']}. Across all 24 primary "
        f"cells it was positive in {sum(row['net_expectancy'] > 0 for row in recovery_primary)}/24 at baseline costs, "
        f"{sum(row['net_expectancy'] > 0 for row in recovery_high_primary)}/24 at high costs and "
        f"{sum(row['net_expectancy'] > 0 for row in recovery_exclusions)}/24 after removing the largest positive contributor. "
        "Those comparisons are descriptive: the paired 95% intervals include zero and no Holm-adjusted test is significant.", "",
        f"The structure-stop/center-target arm produced ${fmt(structure['net_expectancy'])} per trade in the same reference cell, but "
        f"fell to ${fmt(structure_high['net_expectancy'])} under high costs. The selling-pressure arm produced "
        f"${fmt(pressure['net_expectancy'])}, worse than baseline. The combined arm had only "
        f"{configuration_index[60, 5, 'baseline', 'opening', 'combined']['scored_trades']} opening trades in that cell, below the "
        "minimum sample for an interval. No tested improvement is statistically meaningful after costs, conservative execution, "
        "contributor exclusion and multiplicity adjustment, although the recovery shape merits a prospectively frozen validation test.", "",
        f"The pressure rule rejected SLB on April 30 (drawdown {fmt(slb['drawdown_10_widths'])} widths, bearish body "
        f"{fmt(slb['max_bear_body_3_to_atr'])} ATR, resistance age {slb['resistance_touch_age']}), matching the trader's avoidance. "
        f"It also rejected all {len(bmy)} approved BMY reference occurrences, despite the trader accepting that range. This false-positive "
        "case shows that the fixed pressure conjunction does not reliably distinguish an intact range from deterioration. The March SLB "
        "dates were not approved baseline signals and therefore were charted diagnostically but not admitted retrospectively.", "",
        "## Primary 60-session, five-session comparison", "",
        "The fixed-risk column is mean net realized R times a hypothetical $100 initial risk per filled trade. It is a normalization, not a portfolio simulation.", "",
        *table(("Arm", "Execution", "Accepted signals", "Fills", "Trades", "Win %", "Mean R", "$100-risk expectancy", "Net $/trade", "PF", "Stop %"),
               ((r["arm"], r["execution"], r["signals"], r["fills"], r["scored_trades"], pct(r["win_rate"]),
                 fmt(r["average_realized_r"]), fmt(r["risk_budget_100_expectancy"]), fmt(r["net_expectancy"]),
                 fmt(r["profit_factor"]), pct(r["protective_stop_frequency"])) for r in focus)),
        "", "## Costs and conservative execution", "",
        *table(("Arm", "Execution", "Scenario", "Trades", "Net $/trade", "Mean R", "PF", "Costs $"),
               ((r["arm"], r["execution"], r["scenario"], r["scored_trades"], fmt(r["net_expectancy"]),
                 fmt(r["average_realized_r"]), fmt(r["profit_factor"]), fmt(r["transaction_costs"])) for r in costs)),
        "", "The `exclude_intraday` rows remove every OHLC-inferred intraday limit fill. Opening fills remain eligible. "
        "Higher and high scenarios preserve the approved friction assumptions.", "",
        "## Paired uncertainty and multiple comparisons", "",
        f"There are {len(paired) * 2} paired tests across expectancy and mean R. Joint 42-session circular date blocks preserve repeated "
        f"and overlapping trade timing within each cell. Holm adjustment is applied across the full family. "
        f"{len(meaningful_expectancy)} expectancy and {len(meaningful_r)} mean-R comparisons have an adjusted p-value below 0.05; "
        "this is exploratory, not confirmatory.", "",
        *table(("Formation", "Cap", "Execution", "Arm", "Net difference", "95% interval", "Holm p", "Mean-R difference", "95% interval", "Holm p"),
               ((r["formation"], r["cap"], r["execution"], r["arm"], fmt(r["net_expectancy_difference"]),
                 f"{fmt(r['expectancy_low'], 3)} to {fmt(r['expectancy_high'], 3)}", fmt(r["expectancy_holm_p"], 3),
                 fmt(r["mean_r_difference"]), f"{fmt(r['mean_r_low'], 3)} to {fmt(r['mean_r_high'], 3)}",
                 fmt(r["mean_r_holm_p"], 3)) for r in paired if (r["formation"], r["cap"]) == (60, 5))),
        "", "## Contributor exclusion", "",
        "Rows remove the largest positive symbol contributor within each arm's 60/5 opening-only cell.", "",
        *table(("Arm", "Excluded", "Trades", "Net $/trade", "Mean R", "PF"),
               ((r["arm"], r["excluded"] or "—", r["scored_trades"], fmt(r["net_expectancy"]),
                 fmt(r["average_realized_r"]), fmt(r["profit_factor"])) for r in exclusions)),
        "", "## Files and limitations", "",
        "The stock, sector, year, rejection, concentration, signal, trade, distinct-entry and paired-uncertainty CSVs contain the full results. "
        "The signal inventory also records relative volume without using it as a gate. Offline Plotly reference charts are generated separately.", "",
        "Daily OHLC cannot prove limit queue priority, exact wick execution, spread, or intraday order. Missing historical names leave survivorship bias. "
        "Signals, trades and positions recur across related configurations, so configurations are never pooled as independent samples. The data were "
        "already examined; every finding remains exploratory even after block resampling and multiplicity adjustment.", "",
    ]
    (output / "range-integrity-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(configurations)} configurations, {len(paired)} paired comparisons and {len(trades_out)} trade rows.")


if __name__ == "__main__":
    main()
