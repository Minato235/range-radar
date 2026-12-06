"""Audit an immutable SIP archive and derive session-open-anchored research bars."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from research.alpaca_archive import (
    ACTION_ENDPOINT, BAR_SCHEMA, ROOT, SCHEDULE, START, STOP, BasicClient, Part, archive_lock, digest, verify_parts,
)
from research.alpaca_intraday_pilot import ET, XNYS, credentials
from research.fetch_expanded_support import CACHE as TRAINING_CACHE, write_json
from research.fetch_support_recovery_validation import CACHE as VALIDATION_CACHE
from research.report_support_bounce import save_csv


OUTPUT = Path("artifacts/alpaca-intraday-archive")
M = 60_000_000_000
PRICE_FIELDS = ("o", "h", "l", "c")
# Only entirely halted minutes are attributed to an event. Boundary minutes
# can contain a pre-halt or reopening trade.
HALTS = {
    "2020-03-09": (("09:35", "09:49"),),
    "2020-03-12": (("09:36", "09:50"),),
    "2020-03-16": (("09:31", "09:45"),),
    "2020-03-18": (("12:57", "13:11"),),
}
MIN_COVERAGE = .995
SYNC_STOCKS = 8
SYNC_MINUTES = 5


def frame_from_parts(parts):
    shards = []
    for manifest in parts:
        directory = Part(**manifest["part"]).directory(ROOT)
        verify_parts(manifest, directory)
        for page in manifest["pages"]:
            table = pq.read_table(directory / page["file"])
            if table.num_rows != page["archived_rows"]:
                raise ValueError("Page contents do not match the manifest row count.")
            shards.append(table.replace_schema_metadata(None))
    table = pa.concat_tables(shards) if shards else pa.Table.from_pylist([], schema=BAR_SCHEMA)
    frame = table.to_pandas().set_index("t")
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("Archive has duplicate or unordered timestamps across shards.")
    return frame


def actions_snapshot(tickers, year, client):
    params = {"symbols": ",".join(tickers), "start": f"{year}-01-01", "end": f"{year}-12-31", "limit": 1000}
    namespace = ROOT / "actions"
    namespace.mkdir(parents=True, exist_ok=True)
    tag = "-".join(tickers)
    path = namespace / f"{year}-{tag}.json"
    if path.exists():
        stored = json.loads(path.read_bytes())
        if stored["query"] != params:
            raise ValueError("Corporate-action query differs from its checkpoint.")
        return stored["records"], {"file": path.name, "sha256": digest(path), "bytes": path.stat().st_size}
    if client is None:
        raise RuntimeError(f"Missing corporate-action snapshot for {year}.")
    records, tokens = [], set()
    token = None
    while True:
        body = client.get(ACTION_ENDPOINT, {**params, "page_token": token} if token else params)
        for kind, rows in (body.get("corporate_actions") or {}).items():
            for row in rows:
                # Request windows use process date. Keep only events dated
                # inside the archived period or records without an event date.
                effective = row.get("ex_date") or row.get("effective_date") or row.get("process_date")
                if isinstance(effective, str) and START <= effective < STOP:
                    records.append({"kind": kind, "event_date": effective, "record": row})
        token = body.get("next_page_token")
        if not token:
            break
        if token in tokens:
            raise ValueError("Corporate-action pagination repeated a cursor.")
        tokens.add(token)
    write_json(path, {"query": params, "records": records})
    return records, {"file": path.name, "sha256": digest(path), "bytes": path.stat().st_size}


def get_actions(securities, client):
    tickers = sorted({ticker for security in securities if not security["quarantine"] for _, ticker in security["aliases"]})
    by_ticker = defaultdict(list)
    files = []
    for year in range(2016, 2023):
        for first in range(0, len(tickers), 18):
            records, metadata = actions_snapshot(tickers[first:first + 18], year, client)
            files.append(metadata)
            for row in records:
                ticker = row["record"].get("symbol")
                if ticker in tickers:
                    by_ticker[ticker].append(row)
    return by_ticker, files


def splits_and_dividends(security, actions):
    splits, dividends = {}, {}
    aliases = security["aliases"]
    for index, (start, ticker) in enumerate(aliases):
        stop = aliases[index + 1][0] if index + 1 < len(aliases) else security["stop"]
        for row in actions[ticker]:
            day, kind, record = (row[key] for key in ("event_date", "kind", "record"))
            if not start <= day < stop:
                continue
            if kind in ("forward_splits", "reverse_splits"):
                ratio = float(record["new_rate"]) / float(record["old_rate"])
                if not np.isfinite(ratio) or ratio <= 0 or (day in splits and splits[day] != ratio):
                    raise ValueError("Conflicting or invalid split factors.")
                splits[day] = ratio
            elif kind == "cash_dividends":
                dividends[record["id"]] = {"day": day, "cash_rate_as_reported": record["rate"]}
    return dict(sorted(splits.items())), sorted(dividends.values(), key=lambda row: row["day"])


def approved_action_reference():
    prior = defaultdict(lambda: {"splits": {}, "dividend_dates": set()})
    for file in (TRAINING_CACHE / "manifest.json", VALIDATION_CACHE / "manifest.json"):
        for row in json.loads(file.read_bytes())["securities"]:
            for event in row.get("actions", ()):
                if not START <= event["session"] < STOP:
                    continue
                if event["type"] == "Stock Splits":
                    prior[row["symbol"]]["splits"][event["session"]] = event["value"]
                elif event["type"] == "Dividends":
                    prior[row["symbol"]]["dividend_dates"].add(event["session"])
    return prior


def planned_calendar(stop):
    labels = pd.DatetimeIndex([day for day in SCHEDULE if day < stop])
    opens = pd.DatetimeIndex([XNYS.session_open(day) for day in labels])
    closes = pd.DatetimeIndex([XNYS.session_close(day) for day in labels])
    mins = (closes.asi8 - opens.asi8) // M
    return labels, opens, closes, mins


def valid_minutes(frame):
    prices = frame[list(PRICE_FIELDS)].to_numpy()
    return (
        np.isfinite(prices).all(axis=1) & (prices > 0).all(axis=1)
        & (frame["v"].to_numpy() > 0) & (frame["n"].to_numpy() > 0)
        & (prices[:, 2] <= np.minimum(prices[:, 0], prices[:, 3]))
        & (prices[:, 1] >= np.maximum(prices[:, 0], prices[:, 3]))
    )


def session_offsets(index, labels, opens, mins):
    days = labels.get_indexer(index.tz_localize(None).normalize())
    if (days < 0).any():
        raise ValueError("Archived core minutes occur outside scheduled sessions.")
    relative = index.asi8 - opens.asi8[days]
    offsets = relative // M
    if ((relative % M != 0) | (offsets < 0) | (offsets >= mins[days])).any():
        raise ValueError("Archived core timestamp is outside the exact session minute grid.")
    return days, offsets


def gap_runs(offsets, minutes):
    present = np.zeros(minutes, dtype=bool)
    present[offsets] = True
    missing = np.flatnonzero(~present)
    if not len(missing):
        return []
    return np.split(missing, np.flatnonzero(np.diff(missing) != 1) + 1)


def group_bars(clean, day_ids, offsets, opens, durations, factors, width):
    if clean.empty:
        return pd.DataFrame()
    keys = day_ids * 1440 + offsets // width * width
    grouped = clean.groupby(keys, sort=True)
    result = grouped.agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"),
                         core_volume=("v", "sum"), observed_minutes=("v", "count"))
    idx, ordinal = result.index.to_numpy() // 1440, result.index.to_numpy() % 1440
    actual = np.minimum(width, durations[idx] - ordinal)
    result["started_at"] = pd.to_datetime(opens.asi8[idx] + ordinal * M, utc=True)
    result["completed_at"] = pd.to_datetime(opens.asi8[idx] + (ordinal + actual) * M, utc=True)
    result["session"] = result["started_at"].dt.tz_convert(ET).dt.strftime("%Y-%m-%d")
    result["duration_minutes"] = actual
    result["partial_duration"] = actual < width
    result["missing_minutes"] = actual - result["observed_minutes"]
    result["complete"] = result["missing_minutes"] == 0
    result["split_factor_to_2022_basis"] = factors[idx]
    for col in PRICE_FIELDS:
        result[f"split_adjusted_{col}"] = result[col] / factors[idx]
    if int(result["core_volume"].sum()) != int(clean["v"].sum()):
        raise ValueError("Resampling failed to conserve observed volume.")
    return result.reset_index(drop=True)


def save_derived(symbol, width, frame):
    directory = ROOT / "derived" / f"{width}m"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{symbol}.parquet"
    temporary = path.with_suffix(".tmp")
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), temporary, compression="zstd")
    temporary.replace(path)
    return {"file": str(path.relative_to(ROOT)), "sha256": digest(path), "rows": len(frame), "bytes": path.stat().st_size}


def minute_labels(day, open_at, run):
    def wall(offset):
        return (open_at + pd.Timedelta(minutes=int(offset))).tz_convert(ET).strftime("%H:%M")

    if day not in HALTS:
        return [{"first_et": wall(run[0]), "last_et": wall(run[-1]), "minutes": len(run),
                 "start_offset": int(run[0]), "classification": "unexplained"}]
    minutes = []
    for offset in run:
        label = wall(offset)
        known = any(start <= label < end for start, end in HALTS[day])
        minutes.append((int(offset), label, "documented_market_halt" if known else "unexplained"))
    segments = []
    for offset, label, status in minutes:
        if segments and segments[-1]["classification"] == status:
            segments[-1]["last_et"] = label
            segments[-1]["minutes"] += 1
        else:
            segments.append({"first_et": label, "last_et": label, "minutes": 1,
                             "start_offset": offset, "classification": status})
    return segments


def audit_stock(security, parts, actions, reference, detect_synchronized):
    symbol = security["symbol"]
    if security["quarantine"]:
        return {"symbol": symbol, "status": "quarantined", "reason": security["quarantine"]}, [], [], [], []
    minute = frame_from_parts([part for part in parts if part["part"]["timeframe"] == "1Min"])
    daily = frame_from_parts([part for part in parts if part["part"]["timeframe"] == "1Day"])
    dates, opens, closes, durations = planned_calendar(security["stop"])
    days, offsets = session_offsets(minute.index, dates, opens, durations)
    valid = valid_minutes(minute)
    validframe = minute.iloc[valid]
    split, dividends = splits_and_dividends(security, actions)
    reference_splits = reference["splits"]
    mismatched_splits = {
        day: {"alpaca": split.get(day), "approved_yahoo": reference_splits.get(day)}
        for day in set(split) | set(reference_splits)
        if day < security["stop"] and split.get(day) != reference_splits.get(day)
    }
    reference_dividends = {day for day in reference["dividend_dates"] if day < security["stop"]}
    dividend_dates = {row["day"] for row in dividends}
    factors = np.ones(len(dates))
    for day, ratio in split.items():
        factors[dates < pd.Timestamp(day)] *= ratio
    model = {width: group_bars(validframe, days[valid], offsets[valid], opens, durations, factors, width)
             for width in (15, 60, 240) if len(validframe)}
    daily_volume = daily["v"].copy()
    daily_volume.index = daily_volume.index.tz_convert(ET).tz_localize(None).normalize()
    if not daily_volume.index.is_unique or not daily_volume.index.isin(dates).all():
        raise ValueError("Unexpected vendor daily session labels.")
    coverage = []
    missing = []
    sync = []
    first = np.searchsorted(days, np.arange(len(dates) + 1))
    split_checks = {}
    for index, timestamp in enumerate(dates):
        day = str(timestamp.date())
        raw = slice(first[index], first[index + 1])
        rows = minute.iloc[raw]
        gaps = [row for run in gap_runs(offsets[raw], int(durations[index]))
                for row in minute_labels(day, opens[index], run)]
        counts = Counter()
        for gap in gaps:
            counts[gap["classification"]] += gap["minutes"]
            missing.append({"symbol": symbol, "session": day, **gap})
            if detect_synchronized and gap["classification"] == "unexplained":
                sync.extend((day, offset) for offset in range(gap["start_offset"], gap["start_offset"] + gap["minutes"]))
        coverage.append({
            "symbol": symbol, "year": day[:4], "session": day, "open_utc": opens[index].isoformat(),
            "close_utc": closes[index].isoformat(), "early_close": bool(durations[index] < 390),
            "expected_minutes": int(durations[index]), "observed_minutes": len(rows),
            "invalid_minutes": int((~valid[raw]).sum()), "known_halt_minutes": counts["documented_market_halt"],
            "unexplained_minutes": counts["unexplained"], "core_minute_volume": int(rows["v"].sum()) if len(rows) else None,
            "vendor_daily_volume": int(daily_volume[timestamp]) if timestamp in daily_volume else None,
            "split_factor_to_2022_basis": float(factors[index]),
        })
        if day in split and len(rows) and index and first[index] > first[index - 1]:
            before = minute.iloc[first[index] - 1]["c"]
            split_checks[day] = float(rows.iloc[0]["o"] * split[day] / before - 1)
    total = len(minute)
    status = "available" if total else "unavailable"
    report = {
        "symbol": symbol, "status": status, "minute_rows": total, "vendor_daily_rows": len(daily),
        "splits": split, "split_mismatches_with_yahoo": dict(sorted(mismatched_splits.items())),
        "split_boundary_returns": split_checks, "cash_dividend_count": len(dividends), "cash_dividends": dividends,
        "dividend_dates_alpaca_only": sorted(dividend_dates - reference_dividends),
        "dividend_dates_yahoo_only": sorted(reference_dividends - dividend_dates),
        "aliases": security["aliases"], "stop_exclusive": security["stop"],
        "close_boundary_rows": sum(page["close_boundary_rows"] for part in parts for page in part["pages"]),
    }
    derived = [save_derived(symbol, width, frame) for width, frame in model.items()]
    return report, coverage, missing, sync, derived


def aggregate_coverage(items):
    groups = defaultdict(Counter)
    for row in items:
        for key in ((row["symbol"], row["year"]), (row["symbol"], "all")):
            groups[key].update({name: row[name] for name in (
                "expected_minutes", "observed_minutes", "invalid_minutes", "known_halt_minutes", "unexplained_minutes",
            )})
            groups[key]["sessions"] += 1
            groups[key]["complete_sessions"] += row["expected_minutes"] == row["observed_minutes"] and not row["invalid_minutes"]
            groups[key]["empty_sessions"] += not row["observed_minutes"]
            groups[key]["missing_vendor_daily_sessions"] += row["vendor_daily_volume"] is None
    return [{"symbol": symbol, "year": year, **counts,
             "coverage": (counts["observed_minutes"] - counts["invalid_minutes"]) / counts["expected_minutes"]}
            for (symbol, year), counts in sorted(groups.items())]


def stage_gate(years, reports, sync):
    problems = []
    for row in years:
        if row["year"] == "all":
            continue
        eligible = row["expected_minutes"] - row["known_halt_minutes"]
        if (row["observed_minutes"] - row["invalid_minutes"]) / eligible < MIN_COVERAGE:
            problems.append(f"{row['symbol']} {row['year']}: coverage below {MIN_COVERAGE:.1%} after documented halts.")
        if row["empty_sessions"] or row["invalid_minutes"] or row["missing_vendor_daily_sessions"]:
            problems.append(f"{row['symbol']} {row['year']}: empty session, invalid minute, or absent daily reference.")
    for row in reports:
        if row["split_mismatches_with_yahoo"]:
            problems.append(f"{row['symbol']}: unreconciled archived split event.")
        if any(abs(value) > .35 for value in row["split_boundary_returns"].values()):
            problems.append(f"{row['symbol']}: discontinuity at a documented split after applying its factor.")
    warned = defaultdict(list)
    for (day, offset), count in sorted(sync.items()):
        if count >= SYNC_STOCKS:
            warned[day].append(offset)
    for day, offsets in warned.items():
        runs = np.split(offsets, np.flatnonzero(np.diff(offsets) != 1) + 1)
        if any(len(run) >= SYNC_MINUTES for run in runs):
            problems.append(f"{day}: at least {SYNC_MINUTES} consecutive unexplained slots absent across "
                            f"at least {SYNC_STOCKS} original symbol streams.")
    return problems


def audit(stage, offline, output):
    began = time.monotonic()
    path = ROOT / f"stage-{stage}-manifest.json"
    manifest = json.loads(path.read_bytes())
    if (manifest["start"], manifest["end_exclusive"], manifest["feed"], manifest["adjustment"]) != (START, STOP, "sip", "raw"):
        raise ValueError("Unexpected archive manifest partition or price mode.")
    actions, action_files = get_actions(manifest["securities"], None if offline else BasicClient(credentials()))
    references = approved_action_reference()
    by_symbol = defaultdict(list)
    for part in manifest["parts"]:
        by_symbol[part["part"]["symbol"]].append(part)
    reports, coverage, missing, derived = [], [], [], []
    synchronized = Counter()
    for security in manifest["securities"]:
        symbol = security["symbol"]
        stock, sessions, gaps, sync, bars = audit_stock(security, by_symbol[symbol], actions, references[symbol], stage == 1)
        reports.append(stock)
        coverage.extend(sessions)
        missing.extend(gaps)
        synchronized.update(sync)
        derived.extend(bars)
        print(f"Audited {symbol}: {stock['status']}, {stock.get('minute_rows', 0):,} minutes.", flush=True)
    totals = aggregate_coverage(coverage)
    reasons = stage_gate(totals, reports, synchronized) if stage == 1 else []
    closures = [{"date": str(stamp.date()), "classification": "exchange_closed"}
                for stamp in pd.date_range(START, "2022-12-31", freq="B") if str(stamp.date()) not in SCHEDULE]
    output.mkdir(parents=True, exist_ok=True)
    for name, rows in (("symbol-year", totals), ("sessions", coverage), ("missing", missing), ("closures", closures)):
        save_csv(output / f"stage-{stage}-{name}.csv", rows)
    pages = [page for part in manifest["parts"] for page in part["pages"]]
    result = {
        "stage": stage, "passed": not reasons if stage == 1 else None, "material_issues": reasons,
        "manifest_sha256": digest(path), "warmup_first_session": manifest["warmup_sessions"][0],
        "warmup_last_session": manifest["warmup_sessions"][-1],
        "archived_bytes": sum(page["bytes"] for page in pages), "archive_pages": len(pages),
        "derived_bytes": sum(row["bytes"] for row in derived), "securities": reports,
        "actions": action_files, "derived": derived,
    }
    write_json(ROOT / f"stage-{stage}-audit.json", result)
    write_json(output / f"stage-{stage}-audit.json", result)
    print(f"Stage {stage} audit finished in {time.monotonic() - began:.1f}s.", flush=True)
    if reasons:
        print("Stage 1 held. " + " ".join(reasons), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=int, required=True, choices=(1, 2))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    with archive_lock():
        audit(args.stage, args.offline, args.output)


if __name__ == "__main__":
    main()
