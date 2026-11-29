"""Report the training breakout ledger and compare with the approved support-bounce ledger."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import product
import json
from pathlib import Path

from report_support_bounce import average, distribution, fmt, save_csv, summarize


def index_runs(ledger):
    return {
        (security["symbol"], comparison["formation_lookback"], run["holding_cap"], run.get("cost_scenario", "baseline")): run
        for security in ledger["symbols"]
        for comparison in security["comparisons"]
        for run in comparison["runs"]
    }


def validate_comparison(breakout, support):
    for key in ("training_start", "training_end", "warmup_start", "legacy_baseline"):
        if breakout[key] != support[key]:
            raise ValueError(f"Breakout and support ledgers differ on {key}.")
    def digests(ledger):
        return {row["symbol"]: row["source"]["sha256"] for row in ledger["symbols"]}

    if digests(breakout) != digests(support):
        raise ValueError("The two ledgers used different market-data snapshots.")
    costs = breakout["cost_scenarios"]["baseline"]
    if any(costs[key] != value for key, value in support["execution_costs"].items()):
        raise ValueError("Baseline cost assumptions differ.")


def annotate_trades(ledger, runs):
    for security in ledger["symbols"]:
        actions = defaultdict(set)
        for event in security["source"]["actions"]:
            actions[event["type"]].add(event["session"])
        for key, run in runs.items():
            if key[0] != security["symbol"]:
                continue
            for trade in run["trades"]:
                trade["symbol"] = key[0]
                start, end = trade["entry"]["session"], trade["exit"]["session"]
                trade["dividend_crossed"] = any(start < day <= end for day in actions["Dividends"])
                trade["split_crossed"] = any(start < day <= end for day in actions["Stock Splits"])


def concentration(formation, cap, trades, symbols):
    scored = [trade for trade in trades if not trade["unobserved_sessions"]]
    gross_winning_pnl = sum(max(Decimal(0), Decimal(trade["net_pnl"])) for trade in scored)
    for group, keys in (("symbol", symbols), ("exit_year", list(map(str, range(2016, 2021))))):
        for key in keys:
            portion = [Decimal(trade["net_pnl"]) for trade in scored if (
                trade["symbol"] if group == "symbol" else trade["exit"]["session"][:4]
            ) == key]
            winners = sum(pnl for pnl in portion if pnl > 0)
            yield {
                "formation": formation, "cap": cap, "group": group, "name": key,
                "closed_trades": len(portion), "net_pnl": sum(portion) if portion else None,
                "net_expectancy": average(portion), "winning_pnl": winners if portion else None,
                "share_of_winning_pnl": Decimal(winners) / gross_winning_pnl if gross_winning_pnl else None,
            }


def trade_examples(runs):
    """Use distinct trades per side, preferring the 60-session, 5-cap comparison cell."""
    seen = set()
    counts = Counter()
    keys = sorted(runs, key=lambda key: (key[1] != 60, key[2] != 5, key[1], key[2], key[0]))
    for symbol, formation, cap, cost in keys:
        if cost != "baseline" or symbol == "SPY":
            continue
        for trade in runs[symbol, formation, cap, cost]["trades"]:
            pnl = Decimal(trade["net_pnl"])
            identity = (symbol, trade["signal_session"], trade["exit"]["session"], trade["exit"]["price"])
            if not pnl or identity in seen or trade["unobserved_sessions"]:
                continue
            outcome = "win" if pnl > 0 else "loss"
            if counts[outcome] == 5:
                continue
            counts[outcome] += 1
            seen.add(identity)
            levels = trade["frozen_levels"]
            yield {
                "outcome": outcome, "symbol": symbol, "formation": formation, "cap": cap,
                "signal": trade["signal_session"], "entry_low": levels["entry_low"], "entry_high": levels["entry_high"],
                "entry_date": trade["entry"]["session"], "open": trade["entry"]["reference_price"], "fill": trade["entry"]["price"],
                "target": levels["target"], "stop": levels["stop"], "invalidation": levels["invalidation"],
                "exit_date": trade["exit"]["session"], "exit_price": trade["exit"]["price"], "exit_reason": trade["exit_reason"],
                "holding_sessions": trade["holding_sessions"], "net_pnl": pnl, "realized_r": trade["realized_r"],
            }


def table(headers, rows):
    yield "| " + " | ".join(headers) + " |"
    yield "|" + "---|" * len(headers)
    for row in rows:
        yield "| " + " | ".join(str(item) for item in row) + " |"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("breakout", type=Path)
    parser.add_argument("support", type=Path)
    args = parser.parse_args()
    breakout = json.loads(args.breakout.read_bytes())
    support = json.loads(args.support.read_bytes())
    validate_comparison(breakout, support)
    output = args.breakout.parent
    breakout_runs, support_runs = index_runs(breakout), index_runs(support)
    annotate_trades(breakout, breakout_runs)
    annotate_trades(support, support_runs)
    names = sorted({key[0] for key in breakout_runs} - {"SPY"})
    cells = sorted({(key[1], key[2]) for key in breakout_runs})
    scenarios = breakout["cost_scenarios"]

    observations = []
    for security in breakout["symbols"]:
        for comparison in security["comparisons"]:
            counts = Counter(item["status"] for item in comparison["observations"])
            observations.append({
                "symbol": security["symbol"], "formation": comparison["formation_lookback"],
                "observed_attempts": sum(counts.values()), "counts_by_status": dict(counts),
            })
    observation_groups = defaultdict(Counter)
    for row in observations:
        if row["symbol"] != "SPY":
            observation_groups[row["formation"]].update(row["counts_by_status"])

    strengths, costs, by_stock, concentration_rows, comparisons, support_skips = [], [], [], [], [], []
    for formation, cap in cells:
        cell = {"formation": formation, "cap": cap}
        existing = summarize([support_runs[symbol, formation, cap, "baseline"] for symbol in names])
        support_skips.append({**cell, "signals": existing["signals"], "skips": existing["skips"],
                              "fills": existing["fills"], "counts_by_reason": existing["skipped_by_reason"]})
        for scenario in scenarios:
            selected = [breakout_runs[symbol, formation, cap, scenario] for symbol in names]
            summary = summarize(selected)
            costs.append({**cell, "scenario": scenario, **summary})
            if scenario != "baseline":
                continue
            strengths.append({**cell, **summary})
            for symbol in [*names, "SPY"]:
                by_stock.append({"symbol": symbol, **cell, **summarize([breakout_runs[symbol, formation, cap, scenario]])})
            comparisons.append({
                **cell, **{
                    f"{strategy}_{metric}": metrics[metric]
                    for (strategy, metrics), metric in product(
                        (("breakout", summary), ("support", existing)),
                        ("signals", "fills", "win_rate", "net_expectancy", "profit_factor", "average_realized_r"),
                    )
                },
            })
            concentration_rows.extend(concentration(formation, cap, [trade for row in selected for trade in row["trades"]], names))

    examples = list(trade_examples(breakout_runs))
    for suffix, rows in (
        ("configurations", strengths), ("by-stock", by_stock), ("cost-sensitivity", costs),
        ("profit-concentration", concentration_rows), ("support-comparison", comparisons),
        ("support-skips", support_skips), ("observation-counts", observations), ("example-trades", examples),
    ):
        save_csv(output / f"direct-breakout-{suffix}.csv", rows)

    def pct(value):
        return fmt(value * 100, 1) + "%" if value is not None else "—"

    lines = [
        "# Exploratory direct resistance breakout", "",
        "January 2016 through December 2020. Both strategies use identical saved CSVs and baseline costs. "
        "The comparison pools trade observations from ten separate stock simulations. SPY remains a separate strategy stream. "
        "Net dollars are per modeled share in Yahoo's split-normalized units and exclude cash distributions.", "",
        "## Twelve configurations", "",
        *table(
            ("Formation", "Cap", "Signals", "Fills", "Closed", "Skipped", "Win rate", "Avg. R", "Net $/trade", "PF", "Avg. sessions", "Costs $"),
            ((r["formation"], r["cap"], r["signals"], r["fills"], r["closed_trades"], r["skips"], pct(r["win_rate"]),
              fmt(r["average_realized_r"]), fmt(r["net_expectancy"]), fmt(r["profit_factor"]),
              fmt(r["average_holding_sessions"]), fmt(r["transaction_costs"])) for r in strengths),
        ), "", "## Breakout observations before entry", "",
        "Attempts are bars whose high crossed resistance after a qualifying inside close. The table counts "
        "the first failed gate per attempt, before any next-session entry decision.", "",
        *table(("Formation", "Attempts", "Qualification outcome"),
               ((formation, counts.total(), distribution(dict(sorted(counts.items()))))
                for formation, counts in sorted(observation_groups.items()))),
        "", "## Baseline skips and exits", "",
        *table(("Formation", "Cap", "Skipped entry reasons", "Exit reasons", "Unresolved"),
               ((r["formation"], r["cap"], distribution(r["skipped_by_reason"]),
                 distribution(r["exits_by_reason"]), r["unresolved_trades"]) for r in strengths)),
        "", "## Execution cost sensitivity", "",
        "The same signals were resimulated at 10 bps slippage and at 20 bps slippage with 5 bps commission per fill. "
        "Adverse slippage can disqualify opening fills before the trade is placed. Baseline uses 5 bps slippage and zero commissions.", "",
        *table(
            ("Formation", "Cap", "Scenario", "Fills", "Net $/trade", "Avg. R", "PF", "Costs $", "Skipped entry reasons"),
            ((r["formation"], r["cap"], r["scenario"], r["fills"], fmt(r["net_expectancy"]), fmt(r["average_realized_r"]),
              fmt(r["profit_factor"]), fmt(r["transaction_costs"]), distribution(r["skipped_by_reason"])) for r in costs),
        ), "", "## Comparison with the support bounce", "",
        *table(
            ("Formation", "Cap", "Breakout fills", "Support fills", "Breakout net $/trade", "Support net $/trade", "Breakout avg. R", "Support avg. R"),
            ((r["formation"], r["cap"], r["breakout_fills"], r["support_fills"], *(fmt(r[key]) for key in (
                "breakout_net_expectancy", "support_net_expectancy", "breakout_average_realized_r", "support_average_realized_r"))) for r in comparisons),
        ), "", "## Support-bounce skipped entries", "",
        "These counts are read from the existing ledger. An individual signal can recur across holding caps. "
        "A position already open is an overlap constraint. Opening price and modeled fill exclusions enforce the entry band.", "",
        *table(("Formation", "Cap", "Signals", "Skipped", "Reason counts"),
               ((r["formation"], r["cap"], r["signals"], r["skips"], distribution(r["counts_by_reason"])) for r in support_skips)),
        "", "## Stock and exit-year concentration", "",
        "Winning P/L share divides each group's positive net trade P/L by the cell's total positive net trade P/L. "
        "Net P/L separately reflects losses. Rows for all cells are in the CSV. The table below shows the 60-session, 5-cap cell.", "",
        *table(
            ("Group", "Name", "Closed", "Net P/L $", "Winning P/L share"),
            ((r["group"], r["name"], r["closed_trades"], fmt(r["net_pnl"]), pct(r["share_of_winning_pnl"]))
             for r in concentration_rows if (r["formation"], r["cap"]) == (60, 5)),
        ), "", "## Example trades", "",
        "Up to five distinct examples per outcome, preferring the 60-session, 5-cap cell before using other configurations.", "",
        *table(
            ("Outcome", "Symbol", "Formation/cap", "Signal", "Entry band", "Fill", "Target", "Stop", "Exit", "Reason", "Net $"),
            ((r["outcome"], r["symbol"], f"{r['formation']}/{r['cap']}", r["signal"],
              fmt(r["entry_low"], 4) + "–" + fmt(r["entry_high"], 4), r["entry_date"] + " at " + fmt(r["fill"], 4),
              fmt(r["target"], 4), fmt(r["stop"], 4), r["exit_date"] + " at " + fmt(r["exit_price"], 4),
              r["exit_reason"], fmt(r["net_pnl"], 4)) for r in examples),
        ), "", "## Study limits", "",
        "The sample comprises selected continuing names with incomplete point-in-time S&P 500 membership. Symbols and holding caps "
        "are dependent observations. Higher modeled costs can change which trades are accepted. OHLC supplies an opening print and "
        "daily extremes, with no auction queue or intrabar path. These are training statistics only.", "",
    ]
    (output / "direct-breakout-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(strengths)} baseline configurations, {len(costs)} cost configurations, {len(by_stock)} symbol rows and {len(examples)} examples.")


if __name__ == "__main__":
    main()
