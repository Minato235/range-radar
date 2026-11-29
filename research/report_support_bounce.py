"""Summarize the local exploratory ledger as trade statistics and reproducible CSVs."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from decimal import Decimal as D
import json
from pathlib import Path


def average(values):
    return sum(values) / len(values) if values else None


def by_reason(rows, name):
    counts = Counter()
    for row in rows:
        counts.update(row["metrics"][name])
    return dict(sorted(counts.items()))


def summarize(rows):
    trades = [trade for row in rows for trade in row["trades"] if not trade["unobserved_sessions"]]
    pnl = [D(trade["net_pnl"]) for trade in trades]
    winners = [value for value in pnl if value > 0]
    losers = [value for value in pnl if value < 0]
    result = {
        key: sum(row["metrics"][key] for row in rows)
        for key in ("signals", "fills", "skips", "closed_trades", "scored_trades", "unresolved_trades")
    }
    result.update({
        "win_rate": D(len(winners)) / len(trades) if trades else None,
        "average_winner": average(winners), "average_loser": average(losers),
        "average_realized_r": average([D(trade["realized_r"]) for trade in trades]),
        "net_expectancy": average(pnl),
        "profit_factor": sum(winners) / -sum(losers) if losers else None,
        "average_holding_sessions": average([D(trade["holding_sessions"]) for trade in trades]),
        "gross_pnl": sum((D(trade["gross_pnl"]) for trade in trades), D(0)),
        "net_pnl": sum(pnl, D(0)),
        "dividend_crossings": sum(trade["dividend_crossed"] for trade in trades),
        "split_crossings": sum(trade["split_crossed"] for trade in trades),
        "skipped_by_reason": by_reason(rows, "skipped_by_reason"),
        "exits_by_reason": by_reason(rows, "exits_by_reason"),
    })
    for key in ("commissions_paid", "slippage_cost", "transaction_costs"):
        result[key] = sum((D(row["metrics"][key]) for row in rows), D(0))
    for scenario in ("at_stop", "five_percent_below_stop"):
        buckets = [row["metrics"]["unresolved_sensitivity"][scenario] for row in rows]
        adjustment = sum((D(item["imputed_net_pnl"]) for item in buckets), D(0))
        included = len(trades) + sum(item["imputed_trades"] for item in buckets)
        result[f"net_pnl_{scenario}"] = sum(pnl, D(0)) + adjustment
        result[f"net_expectancy_{scenario}"] = result[f"net_pnl_{scenario}"] / included if included else None
    return result


def save_csv(path, rows):
    if rows:
        with path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                writer.writerow({key: json.dumps(value, sort_keys=True) if isinstance(value, dict) else value for key, value in row.items()})


def examples(rows):
    """Use the first five distinct names per outcome in the legacy 60/5 cell."""
    trades = sorted(
        ((trade["signal_session"], row["symbol"], trade) for row in rows for trade in row["trades"] if not trade["unobserved_sessions"]),
        key=lambda item: item[:2],
    )
    records = []
    for outcome, sign in (("win", 1), ("loss", -1)):
        seen = set()
        for signal, symbol, trade in trades:
            if symbol in seen or sign * D(trade["net_pnl"]) <= 0:
                continue
            seen.add(symbol)
            levels = trade["frozen_levels"]
            records.append({
                "outcome": outcome, "symbol": symbol, "formation": 60, "cap": 5,
                "signal": signal, "entry_low": levels["entry_low"], "entry_high": levels["entry_high"],
                "entry_date": trade["entry"]["session"], "opening_print": trade["entry"]["reference_price"],
                "modeled_fill": trade["entry"]["price"], "target": levels["target"], "stop": levels["stop"],
                "exit_date": trade["exit"]["session"], "exit_price": trade["exit"]["price"],
                "exit_reason": trade["exit_reason"], "held": trade["holding_sessions"], "net_pnl": trade["net_pnl"],
            })
            if len(seen) == 5:
                break
    return records


def fmt(value, digits=2):
    return f"{D(value):,.{digits}f}" if value is not None else "—"


def distribution(counts):
    return ", ".join(f"{reason.replace('_', ' ')} ({count})" for reason, count in counts.items()) or "—"


def comparison_table(rows):
    lines = [
        "| Formation | Cap | Signals | Closed | Skips | Win % | Avg win $ | Avg loss $ | Realized R | Net/trade $ | PF | Avg hold | Unresolved | Costs $ |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        values = [row[key] for key in ("formation", "cap", "signals", "closed_trades", "skips")]
        values.append(fmt(row["win_rate"] * 100, 1) if row["win_rate"] is not None else "—")
        values.extend(fmt(row[key]) for key in (
            "average_winner", "average_loser", "average_realized_r", "net_expectancy", "profit_factor", "average_holding_sessions",
        ))
        values.extend([row["unresolved_trades"], fmt(row["transaction_costs"])])
        lines.append("| " + " | ".join(str(value) for value in values) + " |")
    return "\n".join(lines)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
    output = args.ledger.parent
    groups = defaultdict(list)
    per_symbol = []
    coverage = []
    for name in ledger["symbols"]:
        symbol = name["symbol"]
        source = name["source"]
        groups_by_action = {
            action: sorted(event["session"] for event in source["actions"] if event["type"] == action)
            for action in ("Dividends", "Stock Splits")
        }
        coverage.append({
            "symbol": symbol, "training": name["coverage"]["tradable_bars"],
            "warmup": name["coverage"]["warmup_bars"],
            "missing": len(source["missing_sessions"]), "invalid": len(source["invalid_sessions"]),
            "split_records": len(groups_by_action["Stock Splits"]),
            "dividend_records": len(groups_by_action["Dividends"]), "source_csv_sha256": source["sha256"],
        })
        for comparison in name["comparisons"]:
            formation = comparison["formation_lookback"]
            for run in comparison["runs"]:
                cap = run["holding_cap"]
                for trade in run["trades"]:
                    first, last = trade["entry"]["session"], trade["exit"]["session"]
                    for label, action in (("dividend_crossed", "Dividends"), ("split_crossed", "Stock Splits")):
                        trade[label] = any(first < day <= last for day in groups_by_action[action])
                assert all(trade["holding_sessions"] <= cap for trade in run["trades"])
                assert run["metrics"]["signals"] == run["metrics"]["fills"] + run["metrics"]["skips"] + bool(run["pending_plan"])
                run["symbol"] = symbol
                per_symbol.append({"symbol": symbol, "formation": formation, "cap": cap, **summarize([run])})
                if symbol != "SPY":
                    groups[formation, cap].append(run)

    pooled = [{"formation": key[0], "cap": key[1], **summarize(groups[key])} for key in sorted(groups)]
    sample = examples(groups[60, 5])
    save_csv(output / "support-bounce-configurations.csv", pooled)
    save_csv(output / "support-bounce-by-stock.csv", per_symbol)
    save_csv(output / "support-bounce-example-trades.csv", sample)
    save_csv(output / "support-bounce-data-coverage.csv", coverage)
    lines = [
        "# Exploratory support-bounce backtest",
        "",
        "Training only, January 2016 through December 2020. The ten-stock tables pool trade observations. SPY is reported separately. Each ticker and configuration has its own one-share execution stream.",
        "",
        f"[Full execution ledger]({args.ledger.name}) · [By stock](support-bounce-by-stock.csv) · [Configuration CSV](support-bounce-configurations.csv) · [Data coverage](support-bounce-data-coverage.csv) · [Example trades CSV](support-bounce-example-trades.csv)",
        "",
        "## Ten-stock comparison",
        "",
        comparison_table(pooled),
        "",
        "## SPY as a separate ETF strategy stream",
        "",
        comparison_table([row for row in per_symbol if row["symbol"] == "SPY"]),
        "",
        "## Skip and exit reason counts",
        "",
        "| Formation | Cap | Skipped entry reasons | Exit reasons |",
        "|---:|---:|---|---|",
    ]
    for row in pooled:
        skips = distribution(row["skipped_by_reason"])
        exits = distribution(row["exits_by_reason"])
        lines.append(f"| {row['formation']} | {row['cap']} | {skips} | {exits} |")
    lines.extend([
        "",
        "## Example trades",
        "",
        "Earliest observed win or loss per ticker within the fixed 60-session formation and 5-session cap. Prices use Yahoo's split-normalized share units.",
        "",
        "| Outcome | Symbol | Signal | Modeled fill | Entry band | Target | Stop | Exit | Reason | Net $ |",
        "|---|---|---|---|---|---:|---:|---|---|---:|",
    ])
    for item in sample:
        values = [
            item["outcome"], item["symbol"], item["signal"], item["entry_date"] + " at " + fmt(item["modeled_fill"], 4),
            fmt(item["entry_low"], 4) + "–" + fmt(item["entry_high"], 4), fmt(item["target"], 4), fmt(item["stop"], 4),
            item["exit_date"] + " at " + fmt(item["exit_price"], 4), item["exit_reason"], fmt(item["net_pnl"], 4),
        ]
        lines.append("| " + " | ".join(values) + " |")
    lines.extend([
        "", "## Interpretation",
        "",
        "Net P/L uses price changes with modeled slippage and commission. Cash dividends are outside that P/L. The event counts identify positions spanning an action. Costs count adverse slippage against the modeled order reference plus commissions. The base case uses 5 bps slippage and zero commission.",
        "",
        "Unresolved or unscored positions remain in the ledger. The CSVs also show what happens if they are booked at the frozen stop or 5% below it, with normal costs. These scenarios are hypothetical.",
        "",
        "The symbols were chosen with hindsight. This study is exposed to selection and survivorship bias and lacks point-in-time index membership. It provides descriptive training statistics.",
    ])
    if not any(row["unresolved_trades"] for row in per_symbol):
        lines.extend(["", "All positions had a scored close. The unresolved-trade scenarios leave every configuration unchanged."])
    (output / "support-bounce-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(pooled)} pooled configurations, {len(per_symbol)} symbol configurations and {len(sample)} examples.")


if __name__ == "__main__":
    main()
