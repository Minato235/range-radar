"""Summarize Phase 3.4A.3 with the frozen primary decision and secondary tests."""

from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np

from report_direct_breakout import table
from report_expanded_support import block_intervals, block_samples, weights_for_dates
from report_support_bounce import fmt, save_csv, summarize
from report_support_reversal import pct
from research.support_recovery_validation import ARMS, PROTOCOL, digest


PRIMARY = (60, 5, "opening")
SCENARIOS = ("baseline", "higher", "high", "exclude_intraday")


def scored_by_symbol(runs):
    return {symbol: [trade for trade in run["trades"] if not trade["unobserved_sessions"]]
            for symbol, run in runs.items()}


def daily_pair(base, recovery, date_index, weights):
    left_dates, left = block_samples(base, date_index, weights)
    right_dates, right = block_samples(recovery, date_index, weights)
    if left is None or right is None:
        return left_dates, right_dates, 0, block_intervals(None), None
    differences = right - left
    valid = differences[np.isfinite(differences).all(axis=1)]
    if len(valid) < .95 * len(weights):
        return left_dates, right_dates, len(valid), block_intervals(None), None
    r = valid[:, 1]
    p = min(1.0, 2 * (1 + min(np.count_nonzero(r <= 0), np.count_nonzero(r >= 0))) / (1 + len(r)))
    return left_dates, right_dates, len(valid), block_intervals(valid), p


def apply_holm(rows):
    ordered = sorted(rows, key=lambda row: row["mean_r_raw_p"] if row["mean_r_raw_p"] is not None else 1.0)
    running = 0.0
    for index, row in enumerate(ordered):
        raw = row["mean_r_raw_p"]
        if raw is not None:
            running = max(running, min(1.0, raw * (len(ordered) - index)))
            row["mean_r_holm_p"] = running


def difference(a, b):
    return a - b if a is not None and b is not None else None


def positive(value):
    return value is not None and value > 0


def primary_decision(pair, candidate, high, without_leader, coverage):
    if coverage < Decimal(".95"):
        return "Inconclusive. Eligible price coverage was below the 95% minimum."
    if pair["mean_r_low"] is None or candidate["symbols_with_scored_trades"] < 10:
        return "Inconclusive. The primary comparison did not meet the minimum sample requirements."
    if pair["mean_r_high"] < 0:
        return "The primary result contradicts a positive mean-R improvement."
    if pair["mean_r_low"] <= 0:
        return "Inconclusive. The primary paired interval includes zero."
    guards = (
        candidate["average_realized_r"], candidate["net_expectancy"],
        high["average_realized_r"], high["net_expectancy"],
        without_leader["candidate_mean_r"], without_leader["mean_r_difference"],
    )
    if not all(map(positive, guards)):
        return "Acceptance criteria were unmet because at least one cost or contributor check failed."
    return "The candidate met the preregistered generalization criteria."


def coverage_row(record):
    source, coverage, membership = (record[key] for key in ("source", "coverage", "membership"))
    in_validation = [action for action in source.get("actions", ()) if action["session"] >= "2021-01-01"]
    return {
        "symbol": record["symbol"], "cohort": source["cohort"], "sector": source["sector"],
        "archived_removed": source["archived_removed"], "vendor_symbol": source["validation_vendor"],
        "status": coverage["status"], "expected_validation": coverage["expected_validation"],
        "available_validation": coverage["available_validation"], "warmup_available": coverage.get("warmup_available", 0),
        "warmup_source": source.get("warmup_source"), "request_end_exclusive": source["request_end_exclusive"],
        "terminal_evidence": source["terminal_evidence"], "reason": source.get("reason"),
        "missing_validation": len(coverage["missing_validation"]),
        "missing_dates": " ".join(coverage["missing_validation"]),
        "invalid_ohlcv": len(coverage.get("invalid_ohlcv", ())),
        "invalid_adjusted_close": coverage.get("adjusted_close_invalid", 0),
        "unexplained_adjustment_steps": " ".join(coverage.get("unexplained_adjustment_steps", ())),
        "large_close_changes": " ".join(coverage.get("large_close_changes", ())),
        "validation_splits": sum(action["type"] == "Stock Splits" for action in in_validation),
        "validation_distributions": sum(action["type"] != "Stock Splits" for action in in_validation),
        "membership_identity": membership["archive_identity"],
        "membership_sessions": membership["validation_member_sessions"],
        "nonmember_sessions": membership["validation_nonmember_sessions"],
        "membership_intervals": json.dumps(membership["validation_membership_intervals"], sort_keys=True),
        "sha256": source.get("sha256"),
    }


def evaluate(ledger):
    grouped = {}
    for record in ledger["symbols"]:
        for comparison in record["comparisons"]:
            for run in comparison["runs"]:
                key = (comparison["formation"], run["cap"], run["execution"], run["scenario"], run["arm"])
                grouped.setdefault(key, {})[record["symbol"]] = run
    configurations, trades = {}, {}
    for cell, runs in sorted(grouped.items()):
        formation, cap, execution, scenario, arm = cell
        trades[cell] = scored_by_symbol(runs)
        stats = summarize(list(runs.values()))
        configurations[cell] = {
            "formation": formation, "cap": cap, "execution": execution, "scenario": scenario, "arm": arm,
            **stats, "symbols_with_scored_trades": sum(bool(rows) for rows in trades[cell].values()),
            "intraday_fills": sum(decision["fill_timing"] == "intraday"
                                  for run in runs.values() for decision in run["decisions"]),
        }
    dates = xcals.get_calendar("XNYS").sessions_in_range(ledger["validation_start"], ledger["validation_end"])
    date_index = {stamp.date().isoformat(): i for i, stamp in enumerate(dates)}
    weights = weights_for_dates(len(dates), draws=10_000, seed=340403)
    pairs, concentration, stock_rows = [], [], []
    for cell in sorted({key[:4] for key in grouped}):
        formation, cap, execution, scenario = cell
        labels = {"formation": formation, "cap": cap, "execution": execution, "scenario": scenario}
        left, right = [trades[cell + (arm,)] for arm in ARMS]
        base, candidate = [configurations[cell + (arm,)] for arm in ARMS]
        all_base, all_candidate = ([trade for rows in arm.values() for trade in rows] for arm in (left, right))
        result = daily_pair(all_base, all_candidate, date_index, weights)
        left_dates, right_dates, draws, limits, p = result
        pairs.append({
            **labels, "comparison": "primary" if cell == (*PRIMARY, "baseline") else
            "secondary" if scenario == "baseline" else "sensitivity",
            "baseline_trades": len(all_base), "candidate_trades": len(all_candidate),
            "baseline_exit_dates": left_dates, "candidate_exit_dates": right_dates, "valid_paired_draws": draws,
            "mean_r_difference": difference(candidate["average_realized_r"], base["average_realized_r"]),
            "expectancy_difference": difference(candidate["net_expectancy"], base["net_expectancy"]),
            **limits, "mean_r_raw_p": p if scenario == "baseline" else None, "mean_r_holm_p": None,
        })
        if scenario != "baseline":
            continue
        candidate_r = {symbol: sum(Decimal(row["realized_r"]) for row in rows) for symbol, rows in right.items()}
        ranked = sorted((symbol for symbol in candidate_r if candidate_r[symbol] > 0),
                        key=lambda symbol: (-candidate_r[symbol], symbol))
        candidate_net = {symbol: sum(Decimal(row["net_pnl"]) for row in rows) for symbol, rows in right.items()}
        positive_dollars = sum(max(0, net) for net in candidate_net.values())
        positive_r = sum(candidate_r[symbol] for symbol in ranked)
        for count in (0, 1, 5):
            removed = set(ranked[:count])
            base_left, candidate_left = [
                summarize([run for symbol, run in grouped[cell + (arm,)].items() if symbol not in removed])
                for arm in ARMS
            ]
            concentration.append({
                **labels, "exclude_top": count, "excluded": ", ".join(ranked[:count]),
                "share_of_positive_symbol_r": sum(candidate_r[symbol] for symbol in removed) / positive_r if positive_r else None,
                "share_of_positive_symbol_dollars": (
                    sum(max(0, candidate_net[symbol]) for symbol in removed) / positive_dollars if positive_dollars else None
                ),
                "baseline_trades": base_left["scored_trades"], "candidate_trades": candidate_left["scored_trades"],
                "candidate_mean_r": candidate_left["average_realized_r"],
                "mean_r_difference": difference(candidate_left["average_realized_r"], base_left["average_realized_r"]),
                "candidate_expectancy": candidate_left["net_expectancy"],
                "expectancy_difference": difference(candidate_left["net_expectancy"], base_left["net_expectancy"]),
            })
        for arm in ARMS:
            for symbol, run in grouped[cell + (arm,)].items():
                rows = trades[cell + (arm,)][symbol]
                stock_rows.append({
                    **labels, "arm": arm, "symbol": symbol, **summarize([run]),
                    "total_realized_r": sum(Decimal(trade["realized_r"]) for trade in rows),
                })
    apply_holm([row for row in pairs if row["comparison"] == "secondary"])
    return configurations, pairs, concentration, stock_rows


def interval(row, metric):
    if row[f"{metric}_low"] is None:
        return "Unavailable"
    return f"{fmt(row[f'{metric}_low'], 3)} to {fmt(row[f'{metric}_high'], 3)}"


def report(ledger, output):
    coverage = [coverage_row(row) for row in ledger["symbols"]]
    configurations, pairs, concentration, stocks = evaluate(ledger)
    if not configurations:
        raise ValueError("Validation ledger contains no usable prices.")
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in (
        ("coverage", coverage), ("configurations", list(configurations.values())),
        ("paired", pairs), ("concentration", concentration), ("by-stock", stocks),
    ):
        save_csv(output / f"{name}.csv", rows)
    base = configurations[(*PRIMARY, "baseline", "baseline")]
    candidate = configurations[(*PRIMARY, "baseline", "support_recovery")]
    high = configurations[(*PRIMARY, "high", "support_recovery")]
    pair = next(row for row in pairs if row["comparison"] == "primary")
    excluded = [row for row in concentration if (
        row["formation"], row["cap"], row["execution"]
    ) == PRIMARY]
    expected = sum(row["expected_validation"] for row in coverage)
    available = sum(row["available_validation"] for row in coverage)
    fraction = Decimal(available) / expected
    decision = primary_decision(pair, candidate, high, excluded[1], fraction)
    statuses = Counter(row["status"] for row in coverage)
    warmups = Counter(row["warmup_source"] for row in coverage if row["warmup_source"])
    secondaries = [row for row in pairs if row["comparison"] == "secondary"]
    focus = [row for row in configurations.values() if (row["formation"], row["cap"]) == PRIMARY[:2]]
    missing = [row for row in coverage if row["missing_validation"]]
    unlinked = [row["symbol"] for row in coverage if row["membership_identity"] == "unresolved"]
    nonmembers = [row["symbol"] for row in coverage if row["nonmember_sessions"]]
    inference = (
        f"The primary test used {pair['valid_paired_draws']:,} valid paired draws with p={fmt(pair['mean_r_raw_p'], 3)}."
        if pair["mean_r_raw_p"] is not None else
        "The protocol requires 30 scored trades and 20 distinct exit dates in each arm for an interval. "
        "The sample requirements withheld the primary interval and p-value."
    )
    testable = sum(row["mean_r_low"] is not None for row in secondaries)
    secondary_result = (
        f"{sum(row['mean_r_holm_p'] is not None and row['mean_r_holm_p'] < .05 for row in secondaries)} "
        "have a Holm-adjusted mean-R p-value below 0.05."
        if testable else "The minimum sample requirements withheld all secondary p-values."
    )
    lines = [
        "# Phase 3.4A.3 independent support-recovery validation", "",
        f"**{decision}**", "",
        "The 2021–2022 primary comparison uses the 60-session formation, five-session cap, opening-only execution "
        "and base costs. Both arms retain the approved entry and exit levels. The candidate requires the frozen recovery candle.", "",
        *table(("Arm", "Signals", "Fills", "Scored trades", "Stocks", "Win rate", "Mean net R", "Net $/trade", "Profit factor"),
               ((label, r["signals"], r["fills"], r["scored_trades"], r["symbols_with_scored_trades"], pct(r["win_rate"]),
                 fmt(r["average_realized_r"], 3), fmt(r["net_expectancy"], 3), fmt(r["profit_factor"]))
                for label, r in (("Baseline", base), ("Support recovery", candidate)))),
        "", f"Mean-R difference {fmt(pair['mean_r_difference'], 3)} with paired 95% interval {interval(pair, 'mean_r')}. "
        f"One-share expectancy difference ${fmt(pair['expectancy_difference'], 3)} with paired 95% interval {interval(pair, 'expectancy')}. "
        f"The arms have {pair['baseline_exit_dates']} and {pair['candidate_exit_dates']} distinct exit dates. "
        f"{inference}", "",
        "## Costs and execution", "",
        "Each row replays the arm at the indicated cost or fill assumption. Base costs are 5 bps slippage, higher costs "
        "are 10 bps, and high costs are 20 bps plus 5 bps commission per fill. Excluding intraday limits uses base costs. "
        "Daily bars do not establish order queue position or an intraday price path.", "",
        *table(("Arm", "Execution", "Scenario", "Scored trades", "Intraday fills", "Win rate", "Mean R", "Net $/trade", "PF"),
               ((r["arm"], r["execution"], r["scenario"], r["scored_trades"], r["intraday_fills"], pct(r["win_rate"]),
                 fmt(r["average_realized_r"], 3), fmt(r["net_expectancy"], 3), fmt(r["profit_factor"])) for r in focus)),
        "", "## Contributor concentration", "",
        "Contributor exclusions remove the same symbols from both arms. Ranking uses total positive candidate R "
        "in the primary cell.", "",
        *table(("Top removed", "Symbols", "Candidate positive R share", "Candidate positive $ share",
                "Candidate trades", "Candidate mean R", "R lift", "Candidate net $/trade"),
               ((r["exclude_top"], r["excluded"] or "—", pct(r["share_of_positive_symbol_r"]),
                 pct(r["share_of_positive_symbol_dollars"]), r["candidate_trades"], fmt(r["candidate_mean_r"], 3),
                 fmt(r["mean_r_difference"], 3), fmt(r["candidate_expectancy"], 3)) for r in excluded)),
        "", "## Secondary comparisons", "",
        f"{testable}/{len(secondaries)} secondary cells meet the per-cell interval minimum. {secondary_result} "
        "The primary decision uses only the designated cell. "
        "Shared 42-session blocks retain cross-symbol and serial dependence within each comparison. "
        "Related cells can reuse the same trades, and their observations are never pooled.", "",
        "## Data and scope", "",
        f"The frozen 100-name inventory had {available:,}/{expected:,} valid eligible symbol-sessions ({pct(fraction)}). "
        f"Coverage counts by status are {dict(sorted(statuses.items()))}. Warm-up sources are {dict(sorted(warmups.items()))}. "
        f"Original-listing gaps affected {', '.join(row['symbol'] for row in missing) or 'no symbols'}. "
        f"Historical membership linked by CIK was unresolved for {', '.join(unlinked) or 'no symbols'}. "
        f"Linked names with out-of-index eligible dates were {', '.join(nonmembers) or 'none'}.", "",
        f"The audit retained {sum(row['validation_splits'] for row in coverage)} validation split records and "
        f"{sum(row['validation_distributions'] for row in coverage)} distributions. "
        f"It flagged {sum(bool(row['unexplained_adjustment_steps']) for row in coverage)} symbols with unexplained "
        f"adjusted-close ratio steps and {sum(bool(row['large_close_changes']) for row in coverage)} with close moves above 40%. "
        "Split-normalized vendor quotes and price P/L follow the approved modeling convention. Cash payouts and merger proceeds "
        "are outside trade P/L. The pinned community archive may omit events and membership is an audit field. The 2015 large-cap "
        "anchor, retrospective 2016–2020 removal cohort and missing original-listing tapes limit generalization.", "",
        "The SEC filings document the original security terminations. "
        "[Old Frontier share cancellation](https://www.sec.gov/Archives/edgar/data/20520/000114036121015250/brhc10023633_1512b.htm) · "
        "[Cimarex merger](https://www.sec.gov/Archives/edgar/data/1168054/000110465921122062/tm2129003d1_8k.htm)", "",
        "[Configurations](configurations.csv) · [Paired intervals](paired.csv) · [Contributors](concentration.csv) · "
        "[By stock](by-stock.csv) · [Coverage and membership](coverage.csv)", "",
    ]
    (output / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print(decision)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    if (ledger["phase"] != "3.4A.3" or ledger["protocol_sha256"] != digest(PROTOCOL)
        or (ledger["validation_start"], ledger["validation_end"]) != ("2021-01-01", "2022-12-31")):
        raise ValueError("Ledger does not match the frozen validation protocol.")
    report(ledger, args.output)


if __name__ == "__main__":
    main()
