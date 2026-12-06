"""Build a separate, offline Stage 1 eligibility audit from verified local data."""

from argparse import ArgumentParser
from collections import defaultdict
from pathlib import Path
import json

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from research.alpaca_archive import ROOT, archive_lock, digest
from research.audit_alpaca_archive import (
    OUTPUT as STAGE_OUTPUT, PRICE_FIELDS, TRAINING_CACHE, VALIDATION_CACHE, frame_from_parts,
)
from research.fetch_expanded_support import write_json
from research.intraday_eligibility import Eligibility, candle_coverage, minute_grid


OUTPUT = Path("artifacts/alpaca-intraday-integrity")
DIAGNOSTICS = Path("artifacts/alpaca-intraday-integrity-diagnostics/bounded-sip.json")
WIDTHS = (15, 60, 240, 390)
WINDOWS = (40, 60)
CAPS = (3, 5, 7, 10, 15, 21)

# Historical reference evidence. SPY record and payable dates follow the
# contemporaneous trust schedule and do not establish a declaration date.
DIVIDEND_CASES = (
    ("WMT", "2022-12-08", "2022-02-17", "2022-12-09", "2023-01-03", .56, 3,
     "https://corporate.walmart.com/news/2022/02/17/walmart-raises-annual-dividend-to-2-24-per-share-marking-49th-consecutive-year-of-dividend-increases"),
    ("SPY", "2016-03-18", None, "2016-03-22", "2016-04-29", 1.04960, 1,
     "https://www.sec.gov/Archives/edgar/data/884394/000119312516435459/d74633d497.htm"),
    ("SPY", "2018-06-15", None, "2018-06-18", "2018-07-31", 1.24557, 1,
     "https://www.sec.gov/Archives/edgar/data/884394/000119312518014271/d469152d497.htm"),
    ("SPY", "2022-12-16", None, "2022-12-19", "2023-01-31", None, 1,
     "https://www.sec.gov/Archives/edgar/data/884394/000119312522021640/d280704d485bpos.htm"),
)


def save_sidecar(path, coverage):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    pq.write_table(pa.Table.from_pandas(coverage.reset_index(), preserve_index=False), temporary, compression="zstd")
    temporary.replace(path)


def audit_prices(symbol, grid, sidecar, width, derived):
    """Check archived adjusted OHLC against raw SIP aggregation and split basis."""
    if width == 390:
        return 0
    source = derived[f"derived/{width}m/{symbol}.parquet"]
    path = ROOT / source["file"]
    if digest(path) != source["sha256"]:
        raise ValueError(f"{symbol} {width}m source does not match the Stage 1 audit digest.")
    saved = pq.read_table(path).to_pandas().set_index("started_at")
    occupied = sidecar.loc[sidecar["observed_minutes"] > 0]
    if not saved.index.equals(occupied.index) or not saved["missing_minutes"].eq(occupied["missing_minutes"]).all():
        raise ValueError(f"{symbol} {width}m derived timestamp or coverage disagreement.")
    clean = grid.loc[grid["observed"]]
    keys = (clean["session"], clean["offset"] // width)
    candles = clean.groupby(list(keys), sort=True).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"),
                                                       c=("c", "last"), split_basis=("split_basis", "first"))
    raw = candles[list(PRICE_FIELDS)].to_numpy()
    adjusted = saved[[f"split_adjusted_{field}" for field in PRICE_FIELDS]].to_numpy()
    if not np.array_equal(saved[list(PRICE_FIELDS)].to_numpy(), raw) or not np.allclose(
        adjusted, raw / candles[["split_basis"]].to_numpy(), rtol=1e-12, atol=0,
    ):
        raise ValueError(f"{symbol} {width}m raw/split-adjusted price reconciliation failed.")
    return len(saved)


def gap_audit(gaps, sessions):
    unexplained = gaps[gaps["classification"].eq("unexplained")].copy()
    counts = unexplained.groupby("minutes").size().rename("runs").reset_index()
    counts["missing_minutes"] = counts["minutes"] * counts["runs"]
    bands = pd.cut(unexplained["minutes"], [0, 1, 4, 14, 59, 119, 390],
                   labels=["1", "2–4", "5–14", "15–59", "60–119", "120–390"])
    distribution = unexplained.assign(duration_band=bands).groupby("duration_band", observed=False)["minutes"].agg(
        runs="count", missing_minutes="sum").reset_index()
    unexplained["year"] = unexplained["session"].str[:4]
    grouped = unexplained.groupby(["symbol", "year"]).agg(runs=("minutes", "size"),
        affected_sessions=("session", "nunique"), missing_minutes=("minutes", "sum"), longest=("minutes", "max"))
    common = []
    for day, events in unexplained.groupby("session"):
        at = defaultdict(set)
        for event in events.itertuples():
            for minute in range(event.start_offset, event.start_offset + event.minutes):
                at[minute].add(event.symbol)
        previous = None
        for minute, symbols in sorted(at.items()):
            if len(symbols) < 2:
                continue
            signature = ",".join(sorted(symbols))
            if previous is not None and previous["symbols"] == signature and previous["last_offset"] + 1 == minute:
                previous["last_offset"] = minute
                previous["minutes"] += 1
            else:
                previous = {"session": day, "first_offset": minute, "last_offset": minute, "minutes": 1,
                            "streams": len(symbols), "symbols": signature}
                common.append(previous)
    focus = sessions.merge(unexplained.loc[unexplained["minutes"] >= 15,
                            ["symbol", "session", "first_et", "last_et", "minutes"]], on=["symbol", "session"])
    return counts, distribution, grouped, pd.DataFrame(common), focus


def verify_gap_log(grid, gaps):
    """Reject gap reports that disagree with any timestamp in the raw tape."""
    missing = np.zeros(len(grid), dtype=bool)
    positions = grid["offset"].eq(0).to_numpy().nonzero()[0]
    sessions = grid.loc[grid["offset"].eq(0), "session"].dt.strftime("%Y-%m-%d")
    day_start = dict(zip(sessions, positions, strict=True))
    whole_halt = grid["whole_halt"].to_numpy()
    for event in gaps.itertuples():
        first = day_start[event.session] + event.start_offset
        window = slice(first, first + event.minutes)
        if event.start_offset + event.minutes > grid["session_duration"].iat[first] or missing[window].any():
            raise ValueError("Overlapping or out-of-session gaps in the saved Stage 1 audit.")
        if not (whole_halt[window] == (event.classification == "documented_market_halt")).all():
            raise ValueError("Saved Stage 1 halt classification disagrees with the documented halt calendar.")
        missing[window] = True
    if not np.array_equal(missing, ~grid["observed"].to_numpy()):
        raise ValueError("Saved Stage 1 gap intervals disagree with raw SIP minute timestamps.")


def measure_opportunities(panels, opens):
    session_ok = {symbol: group[390].set_index("session")["eligibility"].eq(Eligibility.COMPLETE)
                  for symbol, group in panels.items()}
    rows, paths = [], []
    for symbol, group in panels.items():
        stock = session_ok[symbol]
        paired = stock & session_ok["SPY"].reindex(stock.index, fill_value=False)
        for length in WINDOWS:
            prior_stock = stock.shift(fill_value=False).rolling(length).sum().eq(length)
            prior_pair = paired.shift(fill_value=False).rolling(length).sum().eq(length)
            open_eligible = (prior_pair & opens[symbol] & opens["SPY"].reindex(stock.index, fill_value=False))
            for width, candles in group.items():
                measure = candles[["session"]].copy()
                complete = candles["eligibility"].eq(Eligibility.COMPLETE)
                full = (~candles["partial_duration"]) | (width == 390)
                context = panels["SPY"][width]["eligibility"].reindex(candles.index).eq(Eligibility.COMPLETE)
                measure["slots"] = 1
                measure["nominal_or_daily_slots"] = full
                measure["complete"] = complete
                measure["complete_nominal_or_daily"] = complete & full
                measure["stock_prior_complete"] = complete & full & candles["session"].map(prior_stock)
                measure["stock_and_spy_prior_and_current_complete"] = complete & context & full & candles["session"].map(prior_pair)
                totals = measure.groupby(measure["session"].dt.year).sum(numeric_only=True)
                for year, result in totals.iterrows():
                    rows.append({"symbol": symbol, "year": int(year), "minutes": width,
                                 "prior_sessions": length, **result.to_dict()})
            for cap in CAPS:
                future_size = stock.iloc[::-1].rolling(cap).count().iloc[::-1]
                future_ok = stock.iloc[::-1].rolling(cap).sum().iloc[::-1].eq(cap)
                measurable = future_size.eq(cap)
                opportunities = pd.DataFrame({"eligible_openings": open_eligible,
                    "later_interruption_full_cap": open_eligible & measurable & ~future_ok,
                    "archive_right_censored": open_eligible & ~measurable})
                for year, result in opportunities.groupby(stock.index.year).sum().iterrows():
                    paths.append({"symbol": symbol, "year": int(year), "prior_sessions": length,
                                  "holding_cap": cap, **result.to_dict()})
    return pd.DataFrame(rows), pd.DataFrame(paths)


def dividend_audit(daily, symbols):
    references = {}
    for namespace in (TRAINING_CACHE, VALIDATION_CACHE):
        for row in json.loads((namespace / "manifest.json").read_bytes())["securities"]:
            if row["symbol"] not in {case[0] for case in DIVIDEND_CASES} or not row.get("bars_csv"):
                continue
            path = namespace / row["bars_csv"]
            if digest(path) != row["sha256"]:
                raise ValueError(f"{path.name}: approved daily tape checksum mismatch.")
            references[row["symbol"]] = pd.read_csv(path, dtype={"session": str}).set_index("session")
    findings = []
    for symbol, ex, declared, record, payable, cash, basis, source in DIVIDEND_CASES:
        tape = references[symbol]
        raw = daily[symbol]
        event = raw.index.get_loc(ex)
        previous = raw.index[event - 1]
        event_amounts = [d["cash_rate_as_reported"] for d in symbols[symbol]["cash_dividends"] if d["day"] == ex]
        result = {"symbol": symbol, "ex_dividend_date": ex, "declaration_date": declared, "record_date": record,
            "payable_date": payable, "cash_rate_historical_basis": cash, "alpaca_rates": event_amounts,
            "rule_or_issuer_source": source, "raw_previous_close": float(raw.at[previous, "c"]),
            "raw_ex_date_close": float(raw.at[ex, "c"]), "cash_applied_to_strategy": False}
        if ex in tape.index and previous in tape.index:
            reference = tape.loc[[previous, ex]]
            factor = reference["adj_close"] / reference["close"]
            difference = reference["close"] * basis - raw.loc[reference.index, "c"]
            result.update({"yahoo_cash_rate_as_saved": float(reference.at[ex, "dividends"]),
                "yahoo_price_scale_to_raw": basis,
                "yahoo_minus_alpaca_raw_close_by_date": {day: float(delta) for day, delta in difference.items()},
                "yahoo_cash_factor_ratio": float(factor.iloc[1] / factor.iloc[0]),
                "cash_factor_ratio_expected": 1 / (1 - cash / raw.at[previous, "c"])})
        findings.append(result)
    return findings


def report(output, diagnostics):
    stage_path = ROOT / "stage-1-manifest.json"
    original = json.loads((ROOT / "stage-1-audit.json").read_bytes())
    stage = json.loads(stage_path.read_bytes())
    if original["manifest_sha256"] != digest(stage_path) or stage["end_exclusive"] != "2023-01-01":
        raise ValueError("The archive differs from the bounded and audited Stage 1 snapshot.")
    if any(output.resolve().is_relative_to(path.resolve()) for path in (ROOT, STAGE_OUTPUT)):
        raise ValueError("Use a separate output directory to preserve Stage 1 data and reports.")
    output.mkdir(parents=True, exist_ok=True)
    symbols = {row["symbol"]: row for row in original["securities"]}
    for action in original["actions"]:
        if digest(ROOT / "actions" / action["file"]) != action["sha256"]:
            raise ValueError("A corporate-action file no longer matches the Stage 1 audit.")
    sessions = pd.read_csv(STAGE_OUTPUT / "stage-1-sessions.csv")
    gaps = pd.read_csv(STAGE_OUTPUT / "stage-1-missing.csv")
    derived = {row["file"]: row for row in original["derived"]}
    partitions = defaultdict(list)
    for part in stage["parts"]:
        partitions[part["part"]["symbol"], part["part"]["timeframe"]].append(part)
    panels, opens, daily, files = {}, {}, {}, []
    adjusted = 0
    source_status = {"available": Eligibility.COMPLETE, "quarantined": Eligibility.QUARANTINED,
                     "unavailable": Eligibility.UNAVAILABLE}
    for symbol, findings in symbols.items():
        frame = frame_from_parts(partitions[symbol, "1Min"])
        status = source_status[findings["status"]]
        grid = minute_grid(frame, stage["end_exclusive"], symbol_status=status, splits=findings.get("splits"))
        verify_gap_log(grid, gaps[gaps["symbol"].eq(symbol)])
        daily[symbol] = frame_from_parts(partitions[symbol, "1Day"])
        daily[symbol].index = daily[symbol].index.tz_convert("America/New_York").strftime("%Y-%m-%d")
        opens[symbol] = grid.loc[grid["offset"].eq(0)].set_index("session")["eligibility"].eq(Eligibility.COMPLETE)
        panels[symbol] = {}
        for width in WIDTHS:
            sidecar = candle_coverage(grid, width, status)
            if status == Eligibility.COMPLETE:
                adjusted += audit_prices(symbol, grid, sidecar, width, derived)
            panels[symbol][width] = sidecar
            path = output / "eligibility" / f"{width}m" / f"{symbol}.parquet"
            save_sidecar(path, sidecar)
            files.append({"file": str(path.relative_to(output)), "sha256": digest(path), "rows": len(sidecar)})
        print(f"Verified prices and eligibility for {symbol}.", flush=True)
    observed = pd.concat([rows[390].assign(symbol=symbol) for symbol, rows in panels.items()], ignore_index=True)
    observed["session"] = observed["session"].dt.strftime("%Y-%m-%d")
    check = sessions.merge(observed, on=["symbol", "session"], validate="one_to_one")
    if len(check) != len(observed) or len(check) != len(sessions) or not check["observed_minutes_x"].eq(
        check["observed_minutes_y"]
    ).all() or int(observed["missing_minutes"].sum()) != int(gaps["minutes"].sum()):
        raise ValueError("Saved Stage 1 gap tables disagree with verified archive coverage.")
    exact, bands, by_name, sync, extended = gap_audit(gaps, sessions)
    usable, paths = measure_opportunities(panels, opens)
    counts = pd.DataFrame([{"symbol": symbol, "minutes": width, **{
        status: int(coverage["eligibility"].eq(status).sum()) for status in Eligibility},
        "complete_partial_duration": int((coverage["partial_duration"] & coverage["eligibility"].eq(Eligibility.COMPLETE)).sum())}
        for symbol, group in panels.items() for width, coverage in group.items()])
    for name, table in (("gap-durations", exact), ("gap-bands", bands), ("gaps-by-symbol-year", by_name.reset_index()),
                        ("synchronized-gaps", sync), ("extended-gaps", extended), ("usable-opportunities", usable),
                        ("potential-path-coverage", paths), ("eligibility-counts", counts)):
        path = output / f"{name}.csv"
        temporary = path.with_suffix(".tmp")
        table.to_csv(temporary, index=False)
        temporary.replace(path)
        files.append({"file": path.name, "sha256": digest(path), "rows": len(table)})
    write_json(output / "integrity.json", {"stage_1_gate_passed": original["passed"],
        "stage_1_issues": original["material_issues"], "stage_1_manifest_sha256": digest(stage_path),
        "stage_1_audit_sha256": digest(ROOT / "stage-1-audit.json"), "diagnostics_sha256": digest(diagnostics),
        "bounded_sip_diagnostics": json.loads(diagnostics.read_bytes()), "adjusted_bars_verified": adjusted,
        "dividends": dividend_audit(daily, symbols), "files": files})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--diagnostics", type=Path, default=DIAGNOSTICS)
    args = parser.parse_args()
    with archive_lock():
        report(args.output, args.diagnostics)


if __name__ == "__main__":
    main()
