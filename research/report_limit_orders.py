"""Report matched opening-only and one-session limit execution on the training tape."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path

from report_direct_breakout import annotate_trades, table
from report_support_bounce import average, distribution, fmt, save_csv, summarize


LABELS = {"support_bounce": "Support bounce", "direct_breakout": "Direct breakout", "breakout_retest": "Breakout retest"}
POLICIES = ("opening_only", "resting_limit", "exclude_intraday", "adverse_stop_price")


def index_runs(ledger):
    return {
        (security["symbol"], strategy, comparison["formation"], run["holding_cap"], run["execution"]): run
        for security in ledger["symbols"]
        for strategy, comparisons in security["strategies"].items()
        for comparison in comparisons
        for run in comparison["runs"]
    }


def decisions(indexed, symbols, strategy, formation, cap, mode):
    return {
        (symbol, decision["plan"]["observation"]["session"], decision["scheduled_session"]): decision
        for symbol in symbols
        for decision in indexed[symbol, strategy, formation, cap, mode]["entry_decisions"]
    }


def gained_entry(key, decision, original, trade, strategy, formation, cap):
    symbol, signal, entry = key
    levels = decision["plan"]["levels"]
    return {
        "symbol": symbol, "strategy": strategy, "formation": formation, "cap": cap, "signal": signal, "entry": entry,
        "opening_only_reason": original["skip_reason"] if original else "baseline_pending",
        "opening_price": decision["opening_price"], "limit": decision["limit_price"], "fill": decision["modeled_price"],
        "timing": decision["fill_timing"], "band_low": levels["entry_low"], "band_high": levels["entry_high"],
        "target": levels["target"], "stop": levels["stop"], "reward_to_risk": decision["reward_to_risk"],
        "ambiguities": ", ".join(decision["ambiguities"]),
        "exit": trade["exit"]["session"] if trade else None, "exit_reason": trade["exit_reason"] if trade else None,
        "net_pnl": trade["net_pnl"] if trade else None,
    }


def comparison_rows(indexed, symbols, study_group):
    cells = sorted({(key[2], key[3]) for key in indexed})
    entries, occurrences = defaultdict(set), Counter()
    ambiguous_entries = defaultdict(set)
    details, gained = [], []
    for strategy in LABELS:
        for formation, cap in cells:
            baseline = decisions(indexed, symbols, strategy, formation, cap, "opening_only")
            baseline_fills = {key for key, decision in baseline.items() if decision["skip_reason"] is None}
            for mode in POLICIES:
                selected = [indexed[symbol, strategy, formation, cap, mode] for symbol in symbols]
                orders = decisions(indexed, symbols, strategy, formation, cap, mode)
                fills = {key for key, decision in orders.items() if decision["skip_reason"] is None}
                added = fills - baseline_fills
                daily_low = [
                    Decimal(trade["daily_low_adverse_pct"]) for row in selected for trade in row["trades"]
                    if not trade["unobserved_sessions"]
                ]
                stats = summarize(selected)
                groups = strategy, mode
                entries[groups].update(fills)
                occurrences[groups] += len(fills)
                ambiguous_entries[groups].update(key for key in fills if orders[key].get("ambiguities"))
                details.append({
                    "group": study_group, "strategy": strategy, "formation": formation, "cap": cap, "execution": mode,
                    **stats, "fill_rate": Decimal(stats["fills"]) / stats["signals"] if stats["signals"] else None,
                    "gained_vs_opening": len(added), "displaced_vs_opening": len(baseline_fills - fills),
                    "intraday_fills": sum(orders[key].get("fill_timing") == "intraday" for key in fills),
                    "ambiguity_by_reason": dict(Counter(
                        reason for key in fills for reason in orders[key].get("ambiguities", ())
                    )),
                    "mean_adverse_daily_low_pct": average(daily_low),
                    "max_adverse_daily_low_pct": max(daily_low, default=None),
                })
                if mode == "resting_limit":
                    trades = {
                        (trade["symbol"], trade["signal_session"], trade["entry"]["session"]): trade
                        for row in selected for trade in row["trades"]
                    }
                    gained.extend(
                        gained_entry(key, orders[key], baseline.get(key), trades.get(key), strategy, formation, cap)
                        for key in sorted(added)
                    )

    unique = []
    for strategy in LABELS:
        opening = entries[strategy, "opening_only"]
        for mode in POLICIES:
            fills = entries[strategy, mode]
            unique.append({
                "group": study_group, "strategy": strategy, "execution": mode, "distinct_entries": len(fills),
                "repeated_occurrences": occurrences[strategy, mode] - len(fills),
                "new_distinct_vs_opening": len(fills - opening), "lost_distinct_vs_opening": len(opening - fills),
                "distinct_ambiguous_entries": len(ambiguous_entries[strategy, mode]),
            })
    return details, unique, gained


def pct(number):
    return fmt(number * 100, 1) + "%" if number is not None else "—"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    indexed = index_runs(ledger)
    annotate_trades(ledger, indexed)
    equity_symbols = sorted({key[0] for key in indexed} - {"SPY"})
    summary, distinct, gained = comparison_rows(indexed, equity_symbols, "ten_stocks")
    spy, spy_distinct, spy_gained = comparison_rows(indexed, ["SPY"], "SPY")
    output = args.ledger.parent
    save_csv(output / "limit-order-configurations.csv", summary + spy)
    save_csv(output / "limit-order-distinct-entries.csv", distinct + spy_distinct)
    save_csv(output / "limit-order-gained-opportunities.csv", gained + spy_gained)

    results = {(row["strategy"], row["formation"], row["cap"], row["execution"]): row for row in summary}
    cells = sorted({(row["formation"], row["cap"]) for row in summary})

    def performance(row):
        return " / ".join((str(row["fills"]), pct(row["fill_rate"]), fmt(row["net_expectancy"]),
                           fmt(row["average_realized_r"]), fmt(row["profit_factor"])))

    lines = [
        "# Exploratory alternative entry execution", "",
        "The comparison uses the saved 2016–2020 training tape and the previously approved eligible signals. "
        "Each symbol runs independently. Ten equity streams contribute to the trade statistics, and SPY is listed separately in the CSV.", "",
        "All opening-only entry decisions, fills, exits and metrics matched the approved ledgers. "
        "The largest allowed limit is the lower of the approved cap and the maximum price with 1.5 reward-to-risk. "
        "A conditional order activates only after the next session's opening gap checks and expires at that close.", "",
        "## Distinct baseline and limit entries", "",
        "A distinct entry counts one stock, signal date and entry date across both formations and all caps. "
        "Some entries share market conditions, and the repeats convey configuration coverage only.", "",
        *table(("Strategy", "Execution", "Distinct", "Repeats", "New vs opening", "Lost vs opening", "Distinct ambiguous"),
               ((LABELS[row["strategy"]], row["execution"], row["distinct_entries"], row["repeated_occurrences"],
                 row["new_distinct_vs_opening"], row["lost_distinct_vs_opening"], row["distinct_ambiguous_entries"]) for row in distinct)),
    ]
    for strategy, label in LABELS.items():
        lines.extend([
            "", f"## {label}", "",
            "Each result shows fills / fill rate / net dollars per trade / mean realized R / profit factor. Dollars use one split-normalized share.",
            "", *table(("Formation", "Cap", "Signals", *POLICIES), (
                (formation, cap, results[strategy, formation, cap, "opening_only"]["signals"],
                 *(performance(results[strategy, formation, cap, mode]) for mode in POLICIES))
                for formation, cap in cells
            )),
        ])

    lines.extend([
        "", "## Ambiguity, costs and adverse prices", "",
        "The primary limit accepts a strict trade-through after 5 bps of modeled clearance, with zero commissions. "
        "A resting fill is booked at its limit. The friction column counts the difference from the clearance price for resting entries "
        "and from the modeled price reference for other fills. Commission, when configured, is charged separately.", "",
        "An intraday entry-day stop takes precedence, and the model gives no entry-day target credit because the high may have occurred before entry. "
        "The exclusion scenario removes every OHLC-only intraday fill and replays overlap. The adverse-stop scenario prices an intraday entry-day "
        "stop at the daily low with slippage. The stop level remains fixed. These scenarios describe assumptions about the tape.", "",
        "The daily-low adverse range includes the recorded exit price and the lowest observed daily low from entry through exit. "
        "An opening exit excludes that session's later low. This range can include prices before a resting fill or after a same-day exit.", "",
        "The table shows the 60-session formation and 5-session cap. The CSV covers all configurations.", "",
        *table(("Strategy", "Execution", "Intraday fills", "Ambiguities", "Ambiguous stop-first exits", "Costs $", "Mean adverse range %", "Max adverse range %"),
               ((LABELS[row["strategy"]], row["execution"], row["intraday_fills"], distribution(row["ambiguity_by_reason"]),
                 row["exits_by_reason"].get("ambiguous_bar_stop_first", 0), fmt(row["transaction_costs"]),
                 fmt(row["mean_adverse_daily_low_pct"]), fmt(row["max_adverse_daily_low_pct"]))
                for row in summary if (row["formation"], row["cap"]) == (60, 5))),
        "", "## Previously missed opportunities", "",
        "The opportunities CSV pairs newly modeled fills with their opening-only skip reasons in each configuration. "
        "A new fill can also displace a later entry through the existing one-position rule.", "",
        *table(("Strategy", "Formation", "5-session added", "5-session displaced", "Opening-only reason on added entries"),
               ((LABELS[strategy], formation, results[strategy, formation, 5, "resting_limit"]["gained_vs_opening"],
                 results[strategy, formation, 5, "resting_limit"]["displaced_vs_opening"],
                 distribution(Counter(r["opening_only_reason"] for r in gained if
                                      (r["strategy"], r["formation"], r["cap"]) == (strategy, formation, 5))))
                for strategy in LABELS for formation in (40, 60))),
        "", "## Data limitations", "",
        "Daily OHLC cannot establish entry queue priority, how long a price was available, partial fills, opening "
        "auction access or the order of intraday extremes. The opening gap check models conditional activation. "
        "An unattended order placed before the opening auction could fill at an ineligible gap price. "
        "Execution remains hypothetical, and selected continuing stocks and incomplete point-in-time membership limit inference. "
        "This comparison is exploratory and uses training data only.", "",
    ])
    (output / "limit-order-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(summary)} equity configuration-policy rows, {len(spy)} SPY rows and {len(gained)} gained equity fill occurrences.")


if __name__ == "__main__":
    main()
