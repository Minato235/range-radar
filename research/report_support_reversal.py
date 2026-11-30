"""Report the fixed support-reversal comparison and descriptive trade subgroups."""

from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path

from report_direct_breakout import annotate_trades, table
from report_support_bounce import average, fmt, save_csv, summarize


ARMS = ("baseline", "reversal")
BINS = {
    "support_touches": (("2", 3), ("3", 4), ("4+", None)),
    "resistance_touches": (("2", 3), ("3", 4), ("4+", None)),
    "range_quality": (("65–74", 75), ("75–84", 85), ("85–100", None)),
    "range_width_pct": (("<8%", 8), ("8–<15%", 15), ("15%+", None)),
    "entry_distance_pct_of_width": (("<5%", 5), ("5–<10%", 10), ("10%+", None)),
    "fill_planned_r": (("<2R", 2), ("2–<3R", 3), ("3R+", None)),
}
FEATURES = (*BINS, "reference_planned_r", "realized_r")


def bucket(trade, feature):
    value = Decimal(trade[feature])
    return next(label for label, upper in BINS[feature] if upper is None or value < upper)


def outcome(trade):
    value = Decimal(trade["net_pnl"])
    return "win" if value > 0 else "loss" if value < 0 else "breakeven"


def subgroup_rows(trades, cell):
    positives = sum(Decimal(trade["net_pnl"]) for trade in trades if outcome(trade) == "win")
    negatives = -sum(Decimal(trade["net_pnl"]) for trade in trades if outcome(trade) == "loss")
    categories = {feature: [label for label, _ in bounds] for feature, bounds in BINS.items()}
    categories["outcome"] = ["win", "loss", "breakeven"]
    for feature, labels in categories.items():
        for label in labels:
            selected = [trade for trade in trades if (outcome(trade) if feature == "outcome" else bucket(trade, feature)) == label]
            winning_symbols = Counter()
            counts = Counter(outcome(trade) for trade in selected)
            for trade in selected:
                if outcome(trade) == "win":
                    winning_symbols[trade["symbol"]] += Decimal(trade["net_pnl"])
            winning = sum(winning_symbols.values())
            losing = -sum(Decimal(trade["net_pnl"]) for trade in selected if outcome(trade) == "loss")
            leader = min(winning_symbols, key=lambda symbol: (-winning_symbols[symbol], symbol), default=None)
            yield {
                **cell, "feature": feature, "subgroup": label, "trades": len(selected),
                "wins": counts["win"], "losses": counts["loss"], "breakeven": counts["breakeven"],
                "win_rate": Decimal(counts["win"]) / len(selected) if selected else None,
                "net_pnl": winning - losing if selected else None,
                "net_expectancy": Decimal(winning - losing) / len(selected) if selected else None,
                "winning_pnl": winning, "absolute_losing_pnl": losing,
                "share_of_configuration_winning_pnl": Decimal(winning) / positives if positives else None,
                "share_of_configuration_losing_pnl": Decimal(losing) / negatives if negatives else None,
                "top_winning_symbol": leader,
                "top_symbol_share_of_subgroup_winning_pnl": winning_symbols[leader] / winning if leader else None,
                **{f"mean_{name}": average([Decimal(trade[name]) for trade in selected]) for name in FEATURES},
            }


def pct(value):
    return fmt(value * 100, 1) + "%" if value is not None else "—"


def run_report(ledger, output):
    indexed = {
        (security["symbol"], comparison["formation_lookback"], result["holding_cap"], arm): result[arm]
        for security in ledger["symbols"]
        for comparison in security["comparisons"]
        for result in comparison["runs"]
        for arm in ARMS
    }
    signals = {
        (security["symbol"], comparison["formation_lookback"], signal["session"]): signal["confirmed"]
        for security in ledger["symbols"]
        for comparison in security["comparisons"]
        for signal in comparison["signals"]
    }
    annotate_trades(ledger, indexed)
    symbols = sorted({key[0] for key in indexed})
    equities = [symbol for symbol in symbols if symbol != "SPY"]
    cells = sorted({(key[1], key[2]) for key in indexed})
    comparison_rows, stock_rows, groups, trade_rows = [], [], [], []
    for formation, cap in cells:
        for arm in ARMS:
            cell = {"formation": formation, "cap": cap, "arm": arm}
            runs = [indexed[symbol, formation, cap, arm] for symbol in equities]
            summary = summarize(runs)
            comparison_rows.append({**cell, **summary, "fill_rate": Decimal(summary["fills"]) / summary["signals"] if summary["signals"] else None})
            trades = [trade for run in runs for trade in run["trades"] if not trade["unobserved_sessions"]]
            groups.extend(subgroup_rows(trades, cell))
            for symbol in symbols:
                run = indexed[symbol, formation, cap, arm]
                stock_rows.append({"symbol": symbol, **cell, **summarize([run])})
                for trade in run["trades"]:
                    trade_rows.append({
                        "symbol": symbol, **cell, "signal": trade["signal_session"],
                        "reversal_confirmed": signals[symbol, formation, trade["signal_session"]],
                        "entry_date": trade["entry"]["session"], "modeled_fill": trade["entry"]["price"],
                        "stop": trade["frozen_levels"]["stop"], "target": trade["frozen_levels"]["target"],
                        "exit_date": trade["exit"]["session"], "exit_reason": trade["exit_reason"],
                        "net_pnl": trade["net_pnl"], "outcome": outcome(trade), "scored": not trade["unobserved_sessions"],
                        **{name: trade[name] for name in (*FEATURES, "support_floor", "support_center", "resistance_ceiling",
                                                        "resistance_center", "range_width_dollars", "entry_distance_dollars")},
                    })
    for suffix, records in (
        ("configurations", comparison_rows), ("by-stock", stock_rows), ("subgroups", groups), ("trades", trade_rows),
    ):
        save_csv(output / f"support-reversal-{suffix}.csv", records)

    index = {(r["formation"], r["cap"], r["arm"]): r for r in comparison_rows}
    reference_decisions = [
        (formation, symbol, decision)
        for (symbol, formation, cap, arm), run in indexed.items()
        if symbol in equities and cap == 5 and arm == "reversal"
        for decision in run["entry_decisions"]
    ]

    def performance(row):
        return " / ".join((
            str(row["signals"]), str(row["fills"]), pct(row["win_rate"]), fmt(row["net_expectancy"]),
            fmt(row["average_realized_r"]), fmt(row["profit_factor"]),
        ))

    lines = [
        "# Exploratory support and resistance research", "",
        "Saved 2016–2020 training data. The reversal arm adds one completed-candle gate to approved support-bounce plans. "
        "It keeps the next-session opening-only model and the frozen trade levels. The tables summarize ten independently run stocks. "
        "The by-stock CSV lists SPY separately. Net dollar figures use one split-normalized share.", "",
        "## Twelve matched configurations", "",
        "Each result shows signals / fills / win rate / net dollars per trade / mean realized R / profit factor.", "",
        *table(("Formation", "Cap", "Approved baseline", "Reversal confirmation"),
               ((formation, cap, *(performance(index[formation, cap, arm]) for arm in ARMS)) for formation, cap in cells)),
        "", "Removing earlier signals can change which eligible plans have a free position slot at the next open.", "",
        "## Confirmed signal decisions at the 5-session cap", "",
        *table(
            ("Formation", "Symbol", "Signal", "Next session", "Opening price", "Entry band", "Outcome"),
            ((formation, symbol, order["plan"]["observation"]["session"], order["scheduled_session"],
              fmt(order["opening_price"], 4),
              "–".join(fmt(order["plan"]["levels"][key], 4) for key in ("entry_low", "entry_high")),
              order["skip_reason"].replace("_", " ") if order["skip_reason"] else "filled")
             for formation, symbol, order in sorted(reference_decisions, key=lambda row: (row[0], row[1], row[2]["scheduled_session"]))),
        ), "",
        "## Winning and losing trade characteristics", "",
        "The original 60-session formation and 5-session cap is a reference cell. The subgroup CSV contains each of the twelve cells. "
        "Shares refer to positive or absolute negative net trade dollars within the same configuration.", "",
        *table(
            ("Arm", "Outcome", "n", "Support touches", "Resistance touches", "Quality", "Width %", "Entry distance % of width",
             "Reference planned R", "Fill planned R", "Realized R", "Net $/trade", "Winning P/L share", "Losing P/L share"),
            ((r["arm"], r["subgroup"], r["trades"],
              *(fmt(r[f"mean_{feature}"]) for feature in ("support_touches", "resistance_touches", "range_quality", "range_width_pct",
                                                         "entry_distance_pct_of_width", "reference_planned_r", "fill_planned_r", "realized_r")),
              fmt(r["net_expectancy"]), pct(r["share_of_configuration_winning_pnl"]), pct(r["share_of_configuration_losing_pnl"]))
             for r in groups if (r["formation"], r["cap"], r["feature"]) == (60, 5, "outcome")),
        ),
        "", "## Touch, quality, width, proximity and planned-risk subgroups", "",
        "These descriptive bins were fixed before evaluation. The table shows the original 60-session, 5-cap baseline. "
        "The CSV contains both arms and every formation and cap. Top-symbol share uses that subgroup's positive net trade dollars.", "",
        *table(
            ("Feature", "Subgroup", "n", "Wins", "Losses", "Net $/trade", "Winning P/L share", "Losing P/L share", "Top winning symbol / share"),
            ((r["feature"].replace("_", " "), r["subgroup"], r["trades"], r["wins"], r["losses"], fmt(r["net_expectancy"]),
              pct(r["share_of_configuration_winning_pnl"]), pct(r["share_of_configuration_losing_pnl"]),
              f"{r['top_winning_symbol']} / {pct(r['top_symbol_share_of_subgroup_winning_pnl'])}" if r["top_winning_symbol"] else "—")
             for r in groups if (r["formation"], r["cap"], r["arm"]) == (60, 5, "baseline") and r["feature"] in BINS),
        ),
        "", "## Limits", "",
        "The same entry can recur across lookbacks and caps. Descriptive subgroups overlap across features. "
        "A support-touch count, width, or higher planned R can correlate with volatility or a particular stock. "
        "Selected continuing stocks, short trade counts, and incomplete point-in-time membership limit these training results.", "",
    ]
    (output / "support-reversal-report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {len(comparison_rows)} configuration-arm rows, {len(groups)} subgroup rows and {len(trade_rows)} trade occurrences.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    run_report(json.loads(args.ledger.read_bytes()), args.ledger.parent)


if __name__ == "__main__":
    main()
