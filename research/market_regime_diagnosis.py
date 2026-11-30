"""Annotate saved support trades with signal-close market and stock regimes."""

from argparse import ArgumentParser
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path

import exchange_calendars as xcals
import numpy as np
import pandas as pd

from research.fetch_expanded_support import CACHE as TRAINING_CACHE
from research.fetch_support_recovery_validation import CACHE as VALIDATION_CACHE, digest, load_tape
from research.report_support_bounce import average, fmt, save_csv


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs" / "market_regime_diagnosis_protocol.md"
ARMS = ("baseline", "support_recovery")
PARTITIONS = (
    ("training", "2016-01-01", "2020-12-31", TRAINING_CACHE, "range-integrity-ledger.json",
     "82156a9bdd1f443708641b619feba237471dfbe6954f64f36da1f456a908c537", "market_manifest_sha256"),
    ("validation", "2021-01-01", "2022-12-31", VALIDATION_CACHE, "support-recovery-validation/ledger.json",
     "d94d7ae5c2a20c2d01fa38696dc5f3604870e7f65305016388abb0b8648cc155", "snapshot_sha256"),
)
MARKET_DIRECTION = ("bullish", "bearish", "sideways")
STOCK_DIRECTION = ("active sideways range", "uptrend", "downtrend")
VOLATILITY = ("normal volatility", "high volatility")
UNKNOWN = "unknown"
FITS = np.arange(20) - 9.5
FITS = 19 * FITS / np.dot(FITS, FITS)
REFERENCE = (60, 5, "opening", "baseline")


def annual_volatility(returns):
    return returns.rolling(20).std() * np.sqrt(252)


def market_features(adjusted):
    neighbors = adjusted.pct_change(fill_method=None)
    constituents = neighbors.count(axis=1)
    daily = neighbors.mean(axis=1).where(constituents >= 50)
    return pd.DataFrame({
        "market_constituents": constituents,
        "market_return_60": (1 + daily).rolling(60).apply(np.prod, raw=True) - 1,
        "market_volatility_20": annual_volatility(daily),
    })


def stock_features(closes, adjusted):
    drift = closes.rolling(20).apply(lambda prices: np.dot(prices, FITS), raw=True)
    return drift, annual_volatility(adjusted.pct_change(fill_method=None))


def direction(value, threshold, rising, falling, flat):
    if not np.isfinite(value):
        return UNKNOWN
    if value >= threshold:
        return rising
    if value <= -threshold:
        return falling
    return flat


def volatility(value, threshold):
    return (VOLATILITY[1] if value >= threshold else VOLATILITY[0]) if np.isfinite(value) else UNKNOWN


def features_for_signal(session, symbol, width, market, drift, stock_volatility):
    market_bar = market.loc[session]
    market_return = market_bar["market_return_60"]
    market_vol = market_bar["market_volatility_20"]
    stock_drift = drift.at[session, symbol] / width if width > 0 else np.nan
    stock_vol = stock_volatility.at[session, symbol]
    return {
        "market_constituents": int(market_bar["market_constituents"]),
        "market_direction": direction(market_return, .03, "bullish", "bearish", "sideways"),
        "market_volatility": volatility(market_vol, .25),
        "stock_direction": direction(stock_drift, .50, "uptrend", "downtrend", "active sideways range"),
        "stock_volatility": volatility(stock_vol, .40),
        **{name: float(value) if np.isfinite(value) else None for name, value in (
            ("market_return_60", market_return), ("market_volatility_20", market_vol),
            ("stock_drift_20_widths", stock_drift), ("stock_volatility_20", stock_vol),
        )},
    }


def prices(spec, cache, sessions):
    closes, adjusted = {}, {}
    for source in spec["securities"]:
        symbol = source["symbol"]
        if symbol == "SPY" or not source.get("bars_csv"):
            continue
        tape = load_tape(cache / source["bars_csv"], source["sha256"])
        dates = pd.to_datetime(tape.index, format="%Y-%m-%d")
        if (not dates.is_unique or not dates.is_monotonic_increasing or not dates.isin(sessions).all()
            or (dates >= pd.Timestamp(source["request_end_exclusive"])).any()):
            raise ValueError(f"{symbol}: tape contains an unexpected session.")
        tape = tape.drop(index=source["invalid_sessions"], errors="ignore")
        tape.index = pd.to_datetime(tape.index, format="%Y-%m-%d")
        close = tape["close"].where(tape["volume"].gt(0) & tape["close"].gt(0) & np.isfinite(tape["close"]))
        adj = tape["adj_close"].where(close.notna() & tape["adj_close"].gt(0) & np.isfinite(tape["adj_close"]))
        closes[symbol], adjusted[symbol] = close, adj
    return (pd.DataFrame(series).reindex(sessions) for series in (closes, adjusted))


def collect(partition_spec):
    partition, start, end, cache, ledger_name, expected_hash, manifest_field = partition_spec
    ledger_path = ROOT / "artifacts" / ledger_name
    if digest(ledger_path) != expected_hash:
        raise ValueError(f"{partition}: saved ledger digest changed.")
    with ledger_path.open(encoding="utf-8") as stream:
        ledger = json.load(stream)
    manifest_path = cache / "manifest.json"
    manifest_hash = digest(manifest_path)
    spec = json.loads(manifest_path.read_bytes())
    if manifest_hash != ledger[manifest_field] or (spec["start"], spec["end"]) != (start, end):
        raise ValueError(f"{partition}: saved price snapshot and ledger disagree.")
    sessions = xcals.get_calendar("XNYS").sessions_in_range(spec["warmup_start"], end)
    close, adjusted = prices(spec, cache, sessions)
    market = market_features(adjusted)
    drift, vol = stock_features(close, adjusted)
    cells = defaultdict(list)
    annotations = {}
    for security in ledger["symbols"]:
        symbol = security["symbol"]
        for comparison in security["comparisons"]:
            formation = comparison["formation"]
            for run in comparison["runs"]:
                if run["arm"] not in ARMS:
                    continue
                cell = formation, run["cap"], run["execution"], run["scenario"], run["arm"]
                rows = cells[cell]
                scored = 0
                for trade in run["trades"]:
                    signal = trade["signal_session"]
                    entry, exit = trade["entry"]["session"], trade["exit"]["session"]
                    if not start <= signal < entry <= exit <= end:
                        raise ValueError(f"{symbol}: saved trade crosses a partition boundary.")
                    width = float(trade["range_width_dollars"])
                    key = (symbol, formation, signal)
                    if key not in annotations:
                        annotations[key] = width, features_for_signal(pd.Timestamp(signal), symbol, width, market, drift, vol)
                    elif width != annotations[key][0]:
                        raise ValueError(f"{symbol}: saved trade has inconsistent frozen range width.")
                    unscored = bool(trade["unobserved_sessions"])
                    scored += not unscored
                    rows.append({
                        "symbol": symbol, "signal": signal, "entry": entry, "exit": exit, "year": int(signal[:4]),
                        "scored": not unscored, "net_pnl": Decimal(trade["net_pnl"]),
                        "realized_r": Decimal(trade["realized_r"]), **annotations[key][1],
                    })
                if scored != run["metrics"]["scored_trades"]:
                    raise ValueError(f"{symbol}: ledger scored count differs.")
    if len(cells) != 168:
        raise ValueError(f"{partition}: expected all saved arm/execution/cap/cost combinations.")
    return cells, {"ledger_sha256": expected_hash, "manifest_sha256": manifest_hash}


def study_groups(years):
    yield "overall", "all"
    for year in years:
        yield "year", year
    for axis, tags in (
        ("market_direction", MARKET_DIRECTION), ("market_volatility", VOLATILITY),
        ("stock_direction", STOCK_DIRECTION), ("stock_volatility", VOLATILITY),
    ):
        for tag in (*tags, UNKNOWN):
            yield axis, tag
    for trend in (*MARKET_DIRECTION, UNKNOWN):
        for vol in (*VOLATILITY, UNKNOWN):
            yield "market_cross", f"{trend} / {vol}"


def slice_trades(trades, axis, tag):
    if axis == "overall":
        return trades
    if axis == "market_cross":
        return [row for row in trades if f"{row['market_direction']} / {row['market_volatility']}" == tag]
    return [row for row in trades if row[axis] == tag]


def metrics(trades):
    scored = [row for row in trades if row["scored"]]
    pnls = [row["net_pnl"] for row in scored]
    winners = [pnl for pnl in pnls if pnl > 0]
    loss = -sum(pnl for pnl in pnls if pnl < 0)
    count = len(scored)
    dates = len({row["exit"] for row in scored})
    return {
        "trades": count, "unscored": len(trades) - count,
        "stocks": len({row["symbol"] for row in scored}), "exit_dates": dates,
        "win_rate": Decimal(len(winners)) / count if count else None,
        "mean_r": average([row["realized_r"] for row in scored]), "expectancy": average(pnls),
        "profit_factor": sum(winners) / loss if loss else None, "net_pnl": sum(pnls, Decimal(0)),
        "sparse": count < 30 or dates < 20,
    }


def ranked_contributors(trades):
    dollars = defaultdict(Decimal)
    for trade in trades:
        if trade["scored"]:
            dollars[trade["symbol"]] += trade["net_pnl"]
    positive = {symbol: value for symbol, value in dollars.items() if value > 0}
    return sorted(positive, key=lambda symbol: (-positive[symbol], symbol)), positive


def concentration(trades):
    ranking, positive = ranked_contributors(trades)
    total = sum(positive.values())
    for count in (1, 5):
        removed = ranking[:count]
        yield {
            "remove_top": count, "excluded": ", ".join(removed),
            "share_of_positive_symbol_dollars": sum(positive[name] for name in removed) / total if total else None,
            **metrics([row for row in trades if row["symbol"] not in removed]),
        }


def summarize_partition(partition, cells, years):
    summary, concentrations, trade_rows = [], [], []
    for cell, trades in sorted(cells.items()):
        formation, cap, execution, scenario, arm = cell
        common = {"partition": partition, "formation": formation, "cap": cap,
                  "execution": execution, "scenario": scenario, "arm": arm}
        trade_rows.extend({**common, **row} for row in trades)
        for axis, tag in study_groups(years):
            group = slice_trades(trades, axis, tag)
            labels = {**common, "axis": axis, "group": tag}
            summary.append({**labels, **metrics(group)})
            if scenario == "baseline" and axis != "market_cross":
                concentrations.extend({**labels, **row} for row in concentration(group))
    paired = []
    baseline, recovery = (cells[(*REFERENCE, arm)] for arm in ARMS)
    for axis, tag in study_groups(years):
        if axis == "market_cross":
            continue
        groups = [slice_trades(rows, axis, tag) for rows in (baseline, recovery)]
        ranking, _ = ranked_contributors(groups[1])
        if not ranking:
            continue
        leader = ranking[0]
        for arm, rows in zip(ARMS, groups, strict=True):
            paired.append({
                "partition": partition, "axis": axis, "group": tag, "arm": arm, "excluded": leader,
                **metrics([row for row in rows if row["symbol"] != leader]),
            })
    return summary, concentrations, trade_rows, paired


def report(path, summaries, concentrations, paired):
    from report_direct_breakout import table
    from report_support_reversal import pct

    def reference(row):
        return (row["formation"], row["cap"], row["execution"], row["scenario"]) == REFERENCE

    def display(row):
        return (row["arm"], row["trades"], row["exit_dates"], row["stocks"], pct(row["win_rate"]),
                fmt(row["mean_r"], 3), fmt(row["expectancy"], 3), fmt(row["profit_factor"]),
                "sparse" if row["sparse"] else "—")

    metrics_headers = ("Arm", "Trades", "Exit dates", "Stocks", "Win rate", "Mean net R",
                       "Net $/trade", "Profit factor", "Sample")
    lines = [
        "# Phase 3.4A.4 market regime diagnosis", "",
        "Both arms use saved trades. Market and stock labels use information through the signal close. Market direction and "
        "volatility are separate axes, as are stock direction and volatility. The 2021–2022 comparisons are exploratory reuse.", "",
        "The main tables show the 60-session formation and five-session cap. Opening-only fills at base costs are the reference. "
        "A cell is sparse below 30 scored trades or 20 distinct exit dates. A dash in a metric denotes an undefined value.", "",
        "## Findings", "",
        "The candidate's mean net R was higher than the baseline's in every training year and in 2021. In 2022 both arms lost "
        "money, with the candidate averaging −0.722R versus −0.666R for the baseline. Candidate annual counts ranged from "
        "four to 13, leaving the year-by-year comparisons sparse.", "",
        "The candidate's training results in sideways markets and stocks in short-term downtrends came from 18 and 15 "
        "trades, respectively. The exploratory 2021–2022 results showed mean net R near zero for sideways markets and "
        "−0.904R for downtrending stocks. The candidate also went from +1.575R in bearish training markets on three trades "
        "to −0.930R on five bearish validation trades. High-volatility samples were too small to interpret.", "",
        "At high costs, candidate opening-only dollar expectancy fell to $0.072 in training and $0.116 in 2021–2022. "
        "Candidate mean net R in 2021–2022 fell to −0.305R. Excluding GS alone moved candidate validation dollar expectancy "
        "to −$0.592. The sample provides no consistent regime advantage for the candidate.", "",
    ]
    for partition, *_ in PARTITIONS:
        lines.extend([f"## {partition.capitalize()}", ""])
        rows = [row for row in summaries if row["partition"] == partition and reference(row)]
        for title, axis in (
            ("Year by year", "year"), ("Market direction", "market_direction"), ("Market volatility", "market_volatility"),
            ("Stock direction", "stock_direction"), ("Stock volatility", "stock_volatility"),
        ):
            group_rows = sorted((row for row in rows if row["axis"] == axis), key=lambda row: (row["group"], row["arm"]))
            lines.extend([f"### {title}", "", *table(("Group", *metrics_headers),
                         ((r["group"], *display(r)) for r in group_rows)), ""])
        costs = [row for row in summaries if row["partition"] == partition and row["axis"] == "overall"
                 and (row["formation"], row["cap"]) == REFERENCE[:2]]
        lines.extend(["### Transaction costs and execution", "",
                      "Base costs use 5 bps of slippage. The higher case uses 10 bps and the high case uses 20 bps with "
                      "5 bps commission per fill. The intraday exclusion uses base costs.", "",
                      *table(("Execution", "Scenario", *metrics_headers),
                      ((row["execution"], row["scenario"], *display(row)) for row in costs)), ""])
        lines.extend(["### Profit concentration", "",
                      *table(("Top removed", "Symbols removed", "Share of positive symbol dollars", *metrics_headers),
                             ((row["remove_top"], row["excluded"] or "—", pct(row["share_of_positive_symbol_dollars"]),
                               *display(row)) for row in concentrations if row["partition"] == partition
                              and reference(row) and row["axis"] == "overall")),
                      "", "The next rows exclude the candidate's largest positive dollar contributor from both arms.", "",
                      *table(("Symbol removed", *metrics_headers),
                             ((row["excluded"], *display(row)) for row in paired if row["partition"] == partition
                              and row["axis"] == "overall")), ""])
    lines.extend([
        "## Interpretation limits", "",
        "These are descriptive trade-level comparisons. Trades cluster by date and stock, and recur across holding caps and "
        "formation windows. The regime mix and fill population can differ across arms. The equal-weight market proxy reflects "
        "coverage and the frozen large-cap-biased sample. The stock direction categories describe recent trend among setups "
        "that already qualified as ranges. Daily bars limit certainty about resting-limit fills. Neither period supplies "
        "fresh evidence for a regime-based entry rule.", "",
        "[All year, regime and cost cells](summary.csv) · [Contributor exclusions](concentration.csv) · "
        "[Same-symbol exclusions](same-symbol-exclusions.csv) · [Annotated trades](trades.csv) · [Input digests](inputs.json)", "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol_hash = digest(PROTOCOL)
    summaries, concentrations, trades, paired = [], [], [], []
    provenance = {"protocol_sha256": protocol_hash}
    for spec in PARTITIONS:
        partition, start, end, *_ = spec
        cells, provenance[partition] = collect(spec)
        years = range(int(start[:4]), int(end[:4]) + 1)
        subgroups, exclusions, records, shared = summarize_partition(partition, cells, years)
        summaries.extend(subgroups)
        concentrations.extend(exclusions)
        trades.extend(records)
        paired.extend(shared)
    args.output.mkdir(parents=True, exist_ok=True)
    for suffix, rows in (("summary", summaries), ("concentration", concentrations),
                         ("trades", trades), ("same-symbol-exclusions", paired)):
        save_csv(args.output / f"{suffix}.csv", rows)
    (args.output / "inputs.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    report(args.output / "report.md", summaries, concentrations, paired)
    print(f"Wrote {len(summaries):,} summary cells and {len(trades):,} saved trade occurrences across both periods.")


if __name__ == "__main__":
    main()
