"""Summarize Phase 3.5B and apply the decision test recorded before the study ran."""

from argparse import ArgumentParser
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals

from report_expanded_support import block_intervals, block_samples, trades_in, weights_for_dates
from report_support_bounce import fmt, save_csv, summarize


ARMS = {"none": "No filter", "trend": "Market uptrend", "recency": "Recent resistance", "both": "Both filters"}
MARKETS = {"us": "US ten stocks", "india": "India Nifty 50"}
REFERENCE = (60, 5)
REQUIRED_CELLS = 10


def load(path):
    ledger = json.loads(path.read_text(encoding="utf-8"))
    for record in ledger["symbols"]:
        for comparison in record["comparisons"]:
            for runs in comparison["arms"].values():
                for run in runs:
                    run["symbol"] = record["symbol"]
                    for trade in run["trades"]:
                        # Corporate-action crossings are reported by the source studies, not here.
                        trade.update(symbol=record["symbol"], dividend_crossed=False, split_crossed=False)
    return ledger


def market_rows(market, ledger):
    sessions = xcals.get_calendar(ledger["calendar"]).sessions_in_range(ledger["training_start"], ledger["training_end"])
    date_index = {stamp.date().isoformat(): i for i, stamp in enumerate(sessions)}
    weights = weights_for_dates(len(date_index))
    grid = defaultdict(list)
    signals = defaultdict(lambda: {"signals": 0, "trend_up": 0, "recent": 0, "both": 0})
    for record in ledger["symbols"]:
        for comparison in record["comparisons"]:
            formation = comparison["formation_lookback"]
            for signal in comparison["signals"]:
                count = signals[formation]
                count["signals"] += 1
                count["trend_up"] += signal["trend_up"] is True
                count["recent"] += signal["resistance_age"] < 15
                count["both"] += signal["trend_up"] is True and signal["resistance_age"] < 15
            for arm, runs in comparison["arms"].items():
                for run in runs:
                    grid[arm, formation, run["holding_cap"]].append(run)
    rows = []
    for (arm, formation, cap), runs in sorted(grid.items(), key=lambda item: (list(ARMS).index(item[0][0]), item[0][1:])):
        overall = summarize(runs)
        per_stock = [summarize([run]) for run in runs]
        traded = [row for row in per_stock if row["scored_trades"]]
        _, samples = block_samples(trades_in(runs), date_index, weights)
        rows.append({
            "market": market, "arm": arm, "formation": formation, "cap": cap, **overall, "execution": "opening",
            "stocks_with_scored_trades": len(traded), "positive_stocks": sum(row["net_expectancy"] > 0 for row in traded),
            "fill_rate": Decimal(overall["fills"]) / overall["signals"] if overall["signals"] else None, **block_intervals(samples),
        })
    return rows, signals


def decision(rows):
    """Apply the recorded test to each filter arm."""
    index = {(row["market"], row["arm"], row["formation"], row["cap"]): row["average_realized_r"] for row in rows}
    cells = sorted({(row["formation"], row["cap"]) for row in rows})
    verdicts = []
    for arm in ("trend", "recency", "both"):
        wins = {}
        for market in MARKETS:
            wins[market] = sum(
                index[market, arm, *cell] is not None and index[market, "none", *cell] is not None
                and index[market, arm, *cell] > index[market, "none", *cell] for cell in cells
            )
        reference = {market: index[market, arm, *REFERENCE] for market in MARKETS}
        passed = all(wins[market] >= REQUIRED_CELLS for market in MARKETS) and all(
            value is not None and value > 0 for value in reference.values()
        )
        verdicts.append({"arm": arm, **{f"{market}_cells_improved": wins[market] for market in MARKETS},
                         **{f"{market}_reference_r": reference[market] for market in MARKETS}, "passed": passed})
    return verdicts


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("us", type=Path)
    parser.add_argument("india", type=Path)
    args = parser.parse_args()
    output = args.us.parent
    ledgers = {"us": load(args.us), "india": load(args.india)}
    rows, signal_counts = [], {}
    for market, ledger in ledgers.items():
        market_result, signal_counts[market] = market_rows(market, ledger)
        rows.extend(market_result)
    verdicts = decision(rows)
    save_csv(output / "trend-filter-configurations.csv", rows)
    save_csv(output / "trend-filter-decision.csv", verdicts)

    def r(value):
        return "—" if value is None else fmt(value) + "R"

    lines = [
        "# Market trend and resistance recency filters",
        "",
        "Training only, January 2016 through December 2020. The study removes support-bounce signals that fail a filter and replays the "
        "rest with the approved rules and baseline costs (5 bps slippage, no fees). The no-filter arm reproduced the approved ledgers "
        "exactly. The rules and the decision test were recorded before the run.",
        "",
        f"- **Market uptrend:** {ledgers['us']['rules']['trend']} SPY for the US, NIFTYBEES for India.",
        f"- **Recent resistance:** {ledgers['us']['rules']['recency']}",
        "",
        "[Configurations](trend-filter-configurations.csv) · [Decision](trend-filter-decision.csv) · "
        "[US ledger](trend-filter-us-ledger.json) · [India ledger](trend-filter-india-ledger.json)",
        "",
        "## Decision",
        "",
        f"A filter passes only if it beats the no-filter mean R in at least {REQUIRED_CELLS} of 12 cells in both markets and its "
        "60-session, five-session cell has positive mean R in both markets.",
        "",
        "| Filter | US cells improved | India cells improved | US 60/5 R | India 60/5 R | Result |",
        "|---|---:|---:|---:|---:|---|",
        *(f"| {ARMS[row['arm']]} | {row['us_cells_improved']} / 12 | {row['india_cells_improved']} / 12 | {r(row['us_reference_r'])} | "
          f"{r(row['india_reference_r'])} | {'Passed' if row['passed'] else 'No improvement'} |" for row in verdicts),
        "",
        "## Signals passing each filter",
        "",
        "| Market | Formation | Signals | Market uptrend | Recent resistance | Both |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for market, counts in signal_counts.items():
        for formation, count in sorted(counts.items()):
            lines.append(f"| {MARKETS[market]} | {formation} | {count['signals']} | {count['trend_up']} | {count['recent']} | {count['both']} |")
    for market in MARKETS:
        lines.extend([
            "", f"## {MARKETS[market]}", "",
            "| Filter | Formation | Cap | Signals | Fills | Win % | Realized R | 95% R interval | Stocks positive / traded |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for row in (row for row in rows if row["market"] == market):
            win = fmt(row["win_rate"] * 100, 1) if row["win_rate"] is not None else "—"
            band = "—" if row["mean_r_low"] is None else f"{fmt(row['mean_r_low'])} to {fmt(row['mean_r_high'])}"
            lines.append(f"| {ARMS[row['arm']]} | {row['formation']} | {row['cap']} | {row['signals']} | {row['fills']} | {win} | "
                         f"{fmt(row['average_realized_r'])} | {band} | {row['positive_stocks']} / {row['stocks_with_scored_trades']} |")
    lines.extend([
        "", "## Interpretation", "",
        "Intervals resample 42-session blocks of exit dates and need at least 30 scored trades over 20 exit dates. A filter that leaves "
        "fewer trades has no interval. Three filter arms in two markets are compared without a multiple-testing adjustment, so a pass "
        "would still need confirmation on held-out data.",
    ])
    (output / "trend-filter-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(rows)} configurations. Decision: " + ", ".join(f"{row['arm']}={'pass' if row['passed'] else 'no'}" for row in verdicts))


if __name__ == "__main__":
    main()
