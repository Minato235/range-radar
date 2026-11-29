"""Compare the three approved training studies without modifying their ledgers."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

from report_direct_breakout import annotate_trades, index_runs, table, validate_comparison
from report_support_bounce import distribution, fmt, save_csv, summarize


def filled_entries(runs, symbols, formation=None):
    for (symbol, lookback, _, cost), run in runs.items():
        if cost != "baseline" or symbol not in symbols or formation is not None and formation != lookback:
            continue
        for decision in run["entry_decisions"]:
            if decision["skip_reason"] is None:
                signal = decision["plan"]["observation"]["session"]
                yield symbol, signal, decision["scheduled_session"]


def funnels(retest, direct, retest_runs, direct_runs, symbols):
    retest_counts, direct_counts = defaultdict(Counter), defaultdict(Counter)
    for security in retest["symbols"]:
        if security["symbol"] in symbols:
            for result in security["comparisons"]:
                lookback = result["formation_lookback"]
                retest_counts[lookback]["qualifying_ranges"] += result["qualifying_prior_range_sessions"]
                retest_counts[lookback].update(event["kind"] for event in result["events"])
    for security in direct["symbols"]:
        if security["symbol"] in symbols:
            for result in security["comparisons"]:
                direct_counts[result["formation_lookback"]].update(event["status"] for event in result["observations"])

    price_volume_rejects = {
        "close_not_above_resistance", "below_breakout_buffer", "unavailable_volume_baseline", "insufficient_breakout_volume",
    }
    retest_rows, direct_rows = [], []
    for lookback in sorted(retest_counts):
        counts = retest_counts[lookback]
        retest_rows.append({
            "formation": lookback, "qualifying_ranges": counts["qualifying_ranges"], "breakout_attempts": counts["breakout_attempt"],
            "confirmed_breakouts": counts["confirmed_breakout"], "retest_attempts": counts["retest_attempt"],
            "confirmed_recoveries": counts["confirmed_recovery"], "eligible_signals": counts["signal"],
            "distinct_executed_trades": len(set(filled_entries(retest_runs, symbols, lookback))),
            "other_event_counts": {key: counts[key] for key in (
                "failed_retest", "extended_recovery", "invalidated", "expired", "partition_boundary", "missing_session", "plan_rejected",
            )},
        })
        direct_counts_for_range = direct_counts[lookback]
        direct_rows.append({
            "formation": lookback, "qualifying_ranges": counts["qualifying_ranges"],
            "breakout_attempts": direct_counts_for_range.total(),
            "confirmed_breakouts": sum(total for status, total in direct_counts_for_range.items() if status not in price_volume_rejects),
            "eligible_signals": direct_counts_for_range["signal"],
            "distinct_executed_trades": len(set(filled_entries(direct_runs, symbols, lookback))),
            "first_rejection_counts": {status: total for status, total in sorted(direct_counts_for_range.items()) if status != "signal"},
        })
    return retest_rows, direct_rows


def percentage(value):
    return fmt(value * 100, 1) + "%" if value is not None else "—"


def entry_decisions(runs):
    for (symbol, formation, cap, cost), run in runs.items():
        for decision in run["entry_decisions"]:
            levels = decision["plan"]["levels"]
            yield {
                "symbol": symbol, "formation": formation, "holding_cap": cap, "scenario": cost,
                "signal": decision["plan"]["observation"]["session"], "opening_session": decision["scheduled_session"],
                "entry_low": levels["entry_low"], "entry_high": levels["entry_high"],
                "open": decision["opening_price"], "modeled_price": decision["modeled_price"],
                "reward_to_risk": decision["reward_to_risk"], "average_volume": decision["average_volume"],
                "skip_reason": decision["skip_reason"],
            }


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("retest", "direct", "support"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    retest, direct, support = (json.loads(path.read_bytes()) for path in (args.retest, args.direct, args.support))
    for comparison in (retest, direct):
        validate_comparison(comparison, support)
    if retest["source_manifest_sha256"] != direct["source_manifest_sha256"]:
        raise ValueError("The two breakout studies used different source manifests.")

    ledgers = {"Support bounce": support, "Direct breakout": direct, "Breakout retest": retest}
    indexed = {name: index_runs(ledger) for name, ledger in ledgers.items()}
    for name, ledger in ledgers.items():
        annotate_trades(ledger, indexed[name])
    retest_runs, direct_runs = indexed["Breakout retest"], indexed["Direct breakout"]
    symbols = sorted({key[0] for key in retest_runs} - {"SPY"})
    cells = sorted({(key[1], key[2]) for key in retest_runs})
    costs, by_stock, comparison_rows = [], [], []
    for lookback, cap in cells:
        cell = {"formation": lookback, "holding_cap": cap}
        for scenario in retest["cost_scenarios"]:
            runs = [retest_runs[symbol, lookback, cap, scenario] for symbol in symbols]
            costs.append({**cell, "scenario": scenario, **summarize(runs)})
        for symbol in [*symbols, "SPY"]:
            by_stock.append({"symbol": symbol, **cell, **summarize([retest_runs[symbol, lookback, cap, "baseline"]])})
        for strategy, runs in indexed.items():
            comparison_rows.append({
                **cell, "strategy": strategy,
                **summarize([runs[symbol, lookback, cap, "baseline"] for symbol in symbols]),
            })
    baseline = [row for row in costs if row["scenario"] == "baseline"]
    retest_funnel, direct_funnel = funnels(retest, direct, retest_runs, direct_runs, symbols)
    dedup = []
    for name, runs in indexed.items():
        entries = Counter(filled_entries(runs, symbols))
        occurrences = entries.total()
        dedup.append({
            "strategy": name, "distinct_entries": len(entries), "fill_occurrences": occurrences,
            "repeated_occurrences": occurrences - len(entries),
        })

    outputs = {
        "configurations": baseline, "by-stock": by_stock, "cost-sensitivity": costs,
        "strategy-comparison": comparison_rows, "fill-comparison": dedup, "entry-decisions": list(entry_decisions(retest_runs)),
        "funnel": retest_funnel, "direct-breakout-funnel": direct_funnel,
    }
    output = args.retest.parent
    for suffix, rows in outputs.items():
        save_csv(output / f"breakout-retest-{suffix}.csv", rows)

    comparison_index = {(row["formation"], row["holding_cap"], row["strategy"]): row for row in comparison_rows}
    def pair(lookback, cap, strategy):
        row = comparison_index[lookback, cap, strategy]
        return f"{row['fills']} / {fmt(row['net_expectancy'])} / {fmt(row['average_realized_r'])}"

    lines = [
        "# Exploratory breakout retest", "",
        "January 2016 through December 2020. The tables combine trade observations from ten separate symbol streams. "
        "SPY is reported separately in the stock CSV. Net P/L is per modeled share in split-normalized units and excludes cash distributions.", "",
        "## Twelve baseline configurations", "",
        *table(
            ("Formation", "Cap", "Signals", "Fills", "Skipped", "Win %", "Average R", "Net $/trade", "PF", "Avg. hold", "Unresolved"),
            ((r["formation"], r["holding_cap"], r["signals"], r["fills"], r["skips"], percentage(r["win_rate"]),
              fmt(r["average_realized_r"]), fmt(r["net_expectancy"]), fmt(r["profit_factor"]), fmt(r["average_holding_sessions"]),
              r["unresolved_trades"]) for r in baseline),
        ), "", "## Baseline entry skips and exits", "",
        *table(
            ("Formation", "Cap", "Skipped entry reasons", "Exit reasons"),
            ((r["formation"], r["holding_cap"], distribution(r["skipped_by_reason"]), distribution(r["exits_by_reason"])) for r in baseline),
        ), "", "## Retest rejection funnel", "",
        "Qualifying ranges count training sessions with an observed bar and a qualified previous close. While a retest is active, "
        "a new breakout is deferred. A retest attempt counts the first touch that survives the frozen floor. Confirmed recoveries "
        "count the first in-band close per touched episode before the trade plan check. Confirmation counts include the partition cutoff; "
        "those late breakouts cannot start an episode. Executed trades count distinct baseline entries across the six caps for that formation.", "",
        *table(
            ("Formation", "Qualifying ranges", "Breakout attempts", "Confirmed breakouts", "Retest attempts", "Confirmed recoveries",
             "Eligible signals", "Distinct executed trades", "Other event counts"),
            ((*list(r.values())[:-1], distribution(r["other_event_counts"])) for r in retest_funnel),
        ), "", "Failed and extended recoveries in the final column count daily events. An episode may register more than one of them.", "",
        "## Direct breakout rejection funnel", "",
        "Counts are read from the approved direct ledger. Breakout attempts and rejects count the first failed gate by formation. "
        "The qualifying-range denominator uses the shared range reference calculation. Opening skip reasons remain in the direct ledger.", "",
        *table(
            ("Formation", "Qualifying ranges", "Breakout attempts", "Confirmed breakouts", "Eligible signals", "Distinct executed trades", "First rejected gate"),
            ((*list(r.values())[:-1], distribution(r["first_rejection_counts"])) for r in direct_funnel),
        ), "", "## Three-strategy comparison", "",
        "Each strategy column shows fills / net dollars per trade / average realized R under baseline costs.", "",
        *table(("Formation", "Cap", *ledgers), ((lookback, cap, *(pair(lookback, cap, name) for name in ledgers)) for lookback, cap in cells)),
        "", "## Distinct and repeated baseline entries", "",
        "A distinct entry uses symbol, signal session and opening session. A later exit caused by a different holding cap stays tied "
        "to the same entry. The counts describe replication across configurations, and imply no independence between entries.", "",
        *table(("Strategy", "Distinct entries", "Fill occurrences across configurations", "Repeated occurrences"),
               (row.values() for row in dedup)),
        "", "## Cost sensitivity", "",
        "Baseline uses 5 bps slippage and zero commission. The higher-cost runs use 10 bps slippage and then 20 bps slippage plus "
        "5 bps commission per fill. Each scenario reruns the opening and exit decisions. Fewer fills can change the sample being averaged.", "",
        *table(
            ("Formation", "Cap", "Scenario", "Fills", "Average R", "Net $/trade", "PF", "Costs $"),
            ((r["formation"], r["holding_cap"], r["scenario"], r["fills"], fmt(r["average_realized_r"]),
              fmt(r["net_expectancy"]), fmt(r["profit_factor"]), fmt(r["transaction_costs"])) for r in costs),
        ), "", "## Limitations", "",
        "These are in-sample estimates from selected continuing listings. The snapshot lacks a complete point-in-time index membership "
        "and delisting history. Daily bars leave opening auction access, spread, and precise intraday ordering uncertain. "
        "Trade dollars across symbols and caps should be read as summary observations from separate simulations.", "",
    ]
    (output / "breakout-retest-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(baseline)} retest configurations, {len(by_stock)} symbol rows and {len(dedup)} strategy fill summaries.")


if __name__ == "__main__":
    main()
