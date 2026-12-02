"""Summarize the Phase 3.5A India support-bounce study as one-share trade statistics in rupees and R."""

from argparse import ArgumentParser
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals

from report_expanded_support import block_intervals, block_samples, trades_in, weights_for_dates
from report_support_bounce import distribution, fmt, save_csv, summarize


SCENARIOS = (("baseline", "5 bps slippage, no fees"), ("india_fees", "5 bps slippage plus 11 bps fees per fill"))


def load(path):
    ledger = json.loads(path.read_text(encoding="utf-8"))
    for record in ledger["symbols"]:
        actions = {kind: sorted(event["session"] for event in record["source"].get("actions", ()) if event["type"] == kind)
                   for kind in ("Dividends", "Stock Splits")}
        for comparison in record["comparisons"]:
            for run in comparison["runs"]:
                run["symbol"] = record["symbol"]
                for trade in run["trades"]:
                    trade["symbol"] = record["symbol"]
                    first, last = trade["entry"]["session"], trade["exit"]["session"]
                    trade["dividend_crossed"] = any(first < day <= last for day in actions["Dividends"])
                    trade["split_crossed"] = any(first < day <= last for day in actions["Stock Splits"])
    return ledger


def cells(ledger):
    grid = defaultdict(dict)
    for record in ledger["symbols"]:
        for comparison in record["comparisons"]:
            for run in comparison["runs"]:
                grid[comparison["formation_lookback"], run["holding_cap"]][record["symbol"]] = run
    return grid


def pooled(runs_by_symbol, date_index, weights):
    overall = summarize(list(runs_by_symbol.values()))
    per_stock = {symbol: summarize([run]) for symbol, run in runs_by_symbol.items()}
    traded = [row for row in per_stock.values() if row["scored_trades"]]
    exit_dates, samples = block_samples(trades_in(runs_by_symbol.values()), date_index, weights)
    ranked = sorted((symbol for symbol, row in per_stock.items() if (row["net_pnl"] or 0) > 0),
                    key=lambda symbol: (-per_stock[symbol]["net_pnl"], symbol))
    without_top = summarize([run for symbol, run in runs_by_symbol.items() if symbol not in ranked[:1]])
    return per_stock, {
        **overall, "execution": "opening", "stocks_with_scored_trades": len(traded),
        "positive_stocks": sum(row["net_expectancy"] > 0 for row in traded),
        "fill_rate": Decimal(overall["fills"]) / overall["signals"] if overall["signals"] else None,
        "exit_dates": exit_dates, **block_intervals(samples),
        "top_contributor": ranked[0] if ranked else None,
        "realized_r_without_top": without_top["average_realized_r"], "net_expectancy_without_top": without_top["net_expectancy"],
    }


def table(rows, headers, keys):
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---:" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(keys_value(row, key)) for key in keys) + " |")
    return "\n".join(lines)


def keys_value(row, key):
    if callable(key):
        return key(row)
    value = row.get(key)
    return value if isinstance(value, (int, str)) or value is None and key in {"top_contributor"} else fmt(value)


def interval(row, low, high, digits=2):
    return "—" if row[low] is None else f"{fmt(row[low], digits)} to {fmt(row[high], digits)}"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("fees", type=Path)
    parser.add_argument("--us", type=Path, help="Approved US support-bounce ledger for the R comparison.")
    args = parser.parse_args()
    output = args.baseline.parent
    ledgers = {"baseline": load(args.baseline), "india_fees": load(args.fees)}
    base = ledgers["baseline"]
    benchmark = base["benchmark"]
    if base.get("calendar") != "XBOM" or ledgers["india_fees"].get("benchmark") != benchmark:
        raise ValueError("Expected two India ledgers on the XBOM calendar with the same benchmark.")
    sessions = xcals.get_calendar(base["calendar"]).sessions_in_range(base["training_start"], base["training_end"])
    date_index = {stamp.date().isoformat(): i for i, stamp in enumerate(sessions)}
    weights = weights_for_dates(len(date_index))

    configurations, stocks, bench_rows = [], [], []
    for scenario, _ in SCENARIOS:
        for (formation, cap), runs in sorted(cells(ledgers[scenario]).items()):
            equities = {symbol: run for symbol, run in runs.items() if symbol != benchmark}
            per_stock, row = pooled(equities, date_index, weights)
            configurations.append({"formation": formation, "cap": cap, "scenario": scenario, **row})
            bench_rows.append({"formation": formation, "cap": cap, "scenario": scenario, **summarize([runs[benchmark]])})
            if scenario == "baseline":
                stocks.extend({"symbol": symbol, "formation": formation, "cap": cap, **value} for symbol, value in per_stock.items())

    coverage = []
    for record in base["symbols"]:
        source = record["source"]
        coverage.append({
            "symbol": record["symbol"], "name": source.get("name"), "sector": source.get("sector"), "cohort": source.get("cohort"),
            "download": source.get("download_status"), "reason": source.get("reason"), "coverage_status": record["coverage"]["status"],
            "training_bars": record["coverage"]["tradable_bars"], "calendar_sessions": record["coverage"]["calendar_sessions"],
            "unavailable_sessions": len(record["coverage"]["unavailable_sessions"]),
            "unscheduled_sessions_removed": ", ".join(source.get("unscheduled_sessions_removed", ())), "sha256": source.get("sha256"),
        })

    us_rows = []
    if args.us and args.us.is_file():
        us = load(args.us)
        us_cells = cells(us)
        india = {(row["formation"], row["cap"]): row for row in configurations if row["scenario"] == "baseline"}
        for key in sorted(us_cells):
            us_row = summarize([run for symbol, run in us_cells[key].items() if symbol != "SPY"])
            us_rows.append({"formation": key[0], "cap": key[1], "us_scored": us_row["scored_trades"],
                            "us_realized_r": us_row["average_realized_r"], "india_scored": india[key]["scored_trades"],
                            "india_realized_r": india[key]["average_realized_r"]})

    save_csv(output / "india-support-configurations.csv", configurations)
    save_csv(output / "india-support-by-stock.csv", stocks)
    save_csv(output / "india-support-benchmark.csv", bench_rows)
    save_csv(output / "india-support-coverage.csv", coverage)
    if us_rows:
        save_csv(output / "india-support-us-comparison.csv", us_rows)

    equities = [row for row in coverage if row["cohort"] != "benchmark"]
    usable = [row for row in equities if row["training_bars"]]
    unavailable = [row for row in equities if not row["training_bars"]]
    removed = sorted({day for row in coverage for day in row["unscheduled_sessions_removed"].split(", ") if day})
    win = lambda row: fmt(row["win_rate"] * 100, 1) if row["win_rate"] is not None else "—"
    lines = [
        "# India support-bounce study (Nifty 50, end-2015 members)",
        "",
        f"Training only, January 2016 through December 2020, on the XBOM (NSE/BSE) calendar. The frozen sample is the {len(equities)}-member Nifty 50 "
        f"from NSE's constituent file archived on March 10, 2016. {len(usable)} members have Yahoo history and {len(unavailable)} are unavailable "
        f"without replacement: {', '.join(row['symbol'] + ' (' + (row['reason'] or 'no data') + ')' for row in unavailable) or 'none'}. "
        f"{benchmark} is reported separately. Rules, formations and holding caps are unchanged from the US study. The share-volume gate is "
        f"{int(base['min_average_volume']):,} shares, the India scanner default. Prices are one split-normalized share in rupees (₹).",
        "",
        "[Baseline ledger](india-support-ledger.json) · [Fee ledger](india-support-fees-ledger.json) · [Configurations](india-support-configurations.csv) · "
        "[By stock](india-support-by-stock.csv) · [Benchmark](india-support-benchmark.csv) · [Coverage](india-support-coverage.csv)",
    ]
    for scenario, label in SCENARIOS:
        rows = [row for row in configurations if row["scenario"] == scenario]
        lines.extend([
            "", f"## {len(usable)}-stock results · {label}", "",
            table(rows, ["Formation", "Cap", "Signals", "Fills", "Skips", "Win %", "Realized R", "95% R interval", "Net ₹/trade",
                         "95% ₹ interval", "PF", "Stocks positive / traded", "Costs ₹"],
                  ["formation", "cap", "signals", "fills", "skips", win, "average_realized_r",
                   lambda row: interval(row, "mean_r_low", "mean_r_high"), "net_expectancy",
                   lambda row: interval(row, "expectancy_low", "expectancy_high"), "profit_factor",
                   lambda row: f"{row['positive_stocks']} / {row['stocks_with_scored_trades']}", "transaction_costs"]),
        ])
    base_rows = [row for row in configurations if row["scenario"] == "baseline"]
    lines.extend([
        "", "## Concentration · baseline", "",
        "Largest positive contributor in each cell and the result after removing it.", "",
        table(base_rows, ["Formation", "Cap", "Scored trades", "Realized R", "Top contributor", "Realized R without it", "Net ₹/trade without it"],
              ["formation", "cap", "scored_trades", "average_realized_r", lambda row: row["top_contributor"] or "—",
               "realized_r_without_top", "net_expectancy_without_top"]),
        "", f"## {benchmark} as a separate stream · baseline", "",
        table([row for row in bench_rows if row["scenario"] == "baseline"],
              ["Formation", "Cap", "Signals", "Closed", "Win %", "Realized R", "Net ₹/trade"],
              ["formation", "cap", "signals", "closed_trades", win, "average_realized_r", "net_expectancy"]),
    ])
    if us_rows:
        lines.extend([
            "", "## Comparison with the US ten-stock study · baseline", "",
            "Realized R divides net P/L by the original fill-to-stop risk, so it compares across currencies and price levels.", "",
            table(us_rows, ["Formation", "Cap", "US scored", "US realized R", "India scored", "India realized R"],
                  ["formation", "cap", "us_scored", "us_realized_r", "india_scored", "india_realized_r"]),
        ])
    lines.extend([
        "", "## Skip and exit reason counts · baseline", "",
        "| Formation | Cap | Skipped entry reasons | Exit reasons |", "|---:|---:|---|---|",
        *(f"| {row['formation']} | {row['cap']} | {distribution(row['skipped_by_reason'])} | {distribution(row['exits_by_reason'])} |" for row in base_rows),
        "", "## Data notes", "",
        f"Yahoo's dates outside the XBOM calendar were removed before the study: {', '.join(removed) or 'none'}. These are the one-hour Diwali "
        "Muhurat evening sessions. Sessions that XBOM schedules but Yahoo omits stay missing. A missing session restarts the consecutive-session "
        "count, as in the US study.",
        "", "## Interpretation", "",
        "These are exploratory training results. Intervals resample 42-session blocks of exit dates with 2,000 fixed-seed draws, need at least "
        "30 scored trades over 20 exit dates, and have no multiple-testing adjustment. Each stock and configuration has its own one-share stream, "
        "with no shared capital. The fee scenario approximates delivery-trade charges: 0.1% securities transaction tax on each side, stamp duty "
        "on purchases and exchange charges, averaged to 11 bps per fill. Cash dividends are outside price P/L. The sample avoids current-index "
        "hindsight but still lacks names Yahoo no longer serves.",
    ])
    (output / "india-support-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(configurations)} configurations, {len(stocks)} stock rows and {len(coverage)} coverage rows.")


if __name__ == "__main__":
    main()
