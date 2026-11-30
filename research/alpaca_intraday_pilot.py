"""Run a bounded Alpaca SIP data audit and summarize local, ignored snapshots."""

from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import shlex
import subprocess
import time

import exchange_calendars as xcals
import pandas as pd
import requests

from research.fetch_expanded_support import write_json


ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "research" / ".cache" / "alpaca_sip_intraday_pilot"
OUTPUT = ROOT / "artifacts" / "alpaca-intraday-pilot" / "audit.json"
ENDPOINT = "https://data.alpaca.markets/v2/stocks/bars"
XNYS = xcals.get_calendar("XNYS")
ET = "America/New_York"
SYMBOLS = ("AAPL", "MSFT", "AMD", "BMY", "SLB")
DAYS = (
    "2016-01-04", "2017-10-27", "2018-02-06", "2019-04-30", "2019-07-03", "2020-03-09",
    "2020-08-28", "2020-08-31", "2020-11-25", "2020-11-27", "2021-11-26", "2022-12-30",
)
NATIVE_DAYS = ("2016-01-04", "2019-07-03", "2020-11-25", "2020-11-27", "2022-12-30")
TIMEFRAMES = {15: "15Min", 60: "1Hour", 240: "4Hour"}
PRICE_FIELDS = ("o", "h", "l", "c")


def credentials():
    commands = (
        (("check-ignore", "-q", "--", ".env"), 0),
        (("ls-files", "--error-unmatch", "--", ".env"), 1),
    )
    if any(subprocess.run(("git", *args), cwd=ROOT, capture_output=True).returncode != code for args, code in commands):
        raise SystemExit("Credential file must be ignored and untracked.")
    history = subprocess.run(("git", "log", "--all", "--format=%h", "--", ".env"), cwd=ROOT, capture_output=True)
    if history.returncode or history.stdout.strip():
        raise SystemExit("Credential file has reachable Git history or history could not be checked.")
    variables = {}
    try:
        for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.strip().removeprefix("export ").partition("=")
            if separator and name.strip().startswith(("APCA_", "ALPACA_")):
                parts = shlex.split(value, comments=True)
                if len(parts) == 1:
                    variables[name.strip()] = parts[0]
    except (OSError, ValueError):
        raise SystemExit("Could not read Alpaca assignments from the ignored credential file.") from None
    key_names = ("APCA_API_KEY_ID", "ALPACA_API_KEY_ID", "ALPACA_API_KEY", "APCA_API_KEY",
                 "ALPACA_KEY_ID", "ALPACA_PAPER_API_KEY")
    secret_names = ("APCA_API_SECRET_KEY", "ALPACA_API_SECRET_KEY", "ALPACA_API_SECRET", "ALPACA_SECRET_KEY",
                    "ALPACA_SECRET", "ALPACA_PAPER_SECRET_KEY", "ALPACA_PAPER_API_SECRET")
    key = next((variables[k] for k in key_names if variables.get(k)), None)
    secret = next((variables[k] for k in secret_names if variables.get(k)), None)
    if not key or not secret:
        raise SystemExit("No recognized Alpaca API key and secret in the ignored credential file.")
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def query(day, symbols=SYMBOLS, timeframe="1Min", adjustment="raw", asof=None):
    if not "2016-01-01" <= day <= "2022-12-31" or not XNYS.is_session(day):
        raise ValueError("Expected a dated exchange session within 2016–2022.")
    label = pd.Timestamp(day, tz=ET)
    start = label if timeframe == "1Day" else label + pd.Timedelta(hours=4)
    stop = label + pd.Timedelta(hours=20) if timeframe != "1Day" else label + pd.Timedelta(days=1)
    return {
        "symbols": ",".join(symbols), "timeframe": timeframe, "feed": "sip", "adjustment": adjustment,
        "asof": asof or day, "limit": 1000, "sort": "asc",
        "start": start.tz_convert("UTC").isoformat(),
        "end": (stop - pd.Timedelta(microseconds=1)).tz_convert("UTC").isoformat(),
    }


def collect_pages(session, params):
    if params.get("feed") != "sip":
        raise ValueError("The pilot only accepts the explicit SIP feed.")
    merged = {symbol: [] for symbol in params["symbols"].split(",")}
    tokens = set()
    pages = []
    quota = []
    token = None
    lower, upper = (pd.Timestamp(params[key]) for key in ("start", "end"))
    for _ in range(20):
        current = {**params, "page_token": token} if token else params
        for attempt in range(3):
            try:
                response = session.get(ENDPOINT, params=current, timeout=25, allow_redirects=False)
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
            except requests.RequestException:
                if attempt == 2:
                    raise SystemExit("Historical SIP request failed at the transport layer.") from None
            if attempt < 2:
                time.sleep(2 ** attempt)
        if response.status_code != 200:
            raise SystemExit(f"Historical SIP request stopped with HTTP {response.status_code}.")
        body = response.json()
        count = 0
        for symbol, rows in (body.get("bars") or {}).items():
            if symbol not in merged:
                raise ValueError("SIP response included an unexpected symbol.")
            for row in rows:
                timestamp = pd.Timestamp(row["t"])
                if not lower <= timestamp <= upper:
                    raise ValueError("SIP response included a timestamp outside the requested bounds.")
            merged[symbol].extend(rows)
            count += len(rows)
        pages.append(count)
        rate = response.headers.get("X-RateLimit-Limit", "")
        if rate.isdecimal():
            quota.append(int(rate))
        token = body.get("next_page_token")
        if not token:
            return {"bars": merged, "rows_by_page": pages, "reported_rate_limits": sorted(set(quota))}
        if token in tokens:
            raise ValueError("SIP pagination repeated a cursor.")
        tokens.add(token)
    raise ValueError("SIP pagination exceeded the pilot page budget.")


def snapshot(day, params, session):
    key = sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    path = CACHE / f"{day}-{key[:16]}.json"
    if path.exists():
        recorded = json.loads(path.read_bytes())
        if recorded["endpoint"] != ENDPOINT or recorded["query"] != params:
            raise ValueError("Cached SIP query mismatch.")
    else:
        if session is None:
            raise SystemExit(f"Missing offline SIP snapshot for {day} and {params['timeframe']}.")
        recorded = {
            "endpoint": ENDPOINT, "query": params, "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            **collect_pages(session, params),
        }
        write_json(path, recorded)
    return recorded["bars"], {
        "sha256": sha256(path.read_bytes()).hexdigest(), "file": path.name,
        "query": params, "rows_by_page": recorded["rows_by_page"],
        "reported_rate_limits": recorded["reported_rate_limits"],
    }


def parse_rows(rows):
    parsed = [(pd.Timestamp(row["t"]), row) for row in rows]
    if any(a[0] >= b[0] for a, b in zip(parsed, parsed[1:])):
        raise ValueError("Unexpected duplicate or out-of-order SIP bars.")
    return dict(parsed)


def valid(row):
    return (
        row["v"] > 0 and all(0 < row[name] < float("inf") for name in PRICE_FIELDS)
        and row["l"] <= min(row["o"], row["c"]) <= max(row["o"], row["c"]) <= row["h"]
    )


def grid(start, end):
    return pd.date_range(start, end, freq="min", inclusive="left")


def ohlcv(rows):
    return {"o": rows[0]["o"], "h": max(row["h"] for row in rows), "l": min(row["l"] for row in rows),
            "c": rows[-1]["c"], "v": sum(row["v"] for row in rows)}


def core_buckets(bars, opening, closing, width):
    for start in pd.date_range(opening, closing, freq=f"{width}min", inclusive="left"):
        end = min(start + pd.Timedelta(minutes=width), closing)
        expected = grid(start, end)
        observed = [bars[stamp] for stamp in expected if stamp in bars and valid(bars[stamp])]
        yield {
            "start_utc": start.isoformat(), "known_at_utc": end.isoformat(),
            "duration_minutes": len(expected), "observed_minutes": len(observed),
            "complete": len(observed) == len(expected),
            "bar": ohlcv(observed) if observed else None,
        }


def gap_ranges(expected, bars):
    missing = [stamp for stamp in expected if stamp not in bars]
    groups = []
    for stamp in missing:
        if groups and stamp - groups[-1][-1] == pd.Timedelta(minutes=1):
            groups[-1].append(stamp)
        else:
            groups.append([stamp])
    return [{"first_et": group[0].tz_convert(ET).strftime("%H:%M"),
             "last_et": group[-1].tz_convert(ET).strftime("%H:%M"), "minutes": len(group)} for group in groups]


def minute_audit(day, symbol, bars):
    opening, closing = XNYS.session_open(day), XNYS.session_close(day)
    expected = grid(opening, closing)
    core = [bars[stamp] for stamp in expected if stamp in bars]
    observed_volume = sum(row["v"] for row in core if valid(row))
    derived = {}
    for width, name in TIMEFRAMES.items():
        parents = list(core_buckets(bars, opening, closing, width))
        if sum(row["bar"]["v"] for row in parents if row["bar"]) != observed_volume:
            raise ValueError("Volume did not reconcile when resampling.")
        derived[name] = [{key: value for key, value in row.items() if key != "bar"} for row in parents]
    return {
        "day": day, "symbol": symbol, "open_utc": opening.isoformat(), "close_utc": closing.isoformat(),
        "expected": len(expected), "observed_core": len(core), "invalid_core": sum(not valid(row) for row in core),
        "rows_before_open": sum(stamp < opening for stamp in bars), "rows_at_close": int(closing in bars),
        "rows_after_close": sum(stamp > closing for stamp in bars),
        "missing_runs": gap_ranges(expected, bars), "derived": derived,
    }


def match_fields(left, right):
    return {field: abs(Decimal(str(left[field])) - Decimal(str(right[field]))) <= Decimal("0.00000001")
            for field in (*PRICE_FIELDS, "v")}


def compare_native(day, symbol, bars, native, width):
    opening, closing = XNYS.session_open(day), XNYS.session_close(day)
    overlaps = []
    for start, row in native.items():
        end = start + pd.Timedelta(minutes=width)
        if start >= closing or end <= opening:
            continue
        if not opening <= start < end <= closing:
            overlaps.append({"start_et": start.tz_convert(ET).strftime("%H:%M"), "crosses_core_edge": True, "matches": None})
            continue
        children = [bars[stamp] for stamp in grid(start, end) if stamp in bars and valid(bars[stamp])]
        overlaps.append({"start_et": start.tz_convert(ET).strftime("%H:%M"), "crosses_core_edge": False,
                         "matches": match_fields(ohlcv(children), row) if len(children) == width else None})
    return {"day": day, "symbol": symbol, "timeframe": TIMEFRAMES[width], "native_bars_overlapping_core": overlaps}


def daily_audit(day, symbol, minutes, daily):
    opening, closing = XNYS.session_open(day), XNYS.session_close(day)
    core = [minutes[stamp] for stamp in grid(opening, closing) if stamp in minutes and valid(minutes[stamp])]
    if len(daily) != 1 or not core:
        raise ValueError("Daily parity requires exactly one daily bar and core observations.")
    day_bar = next(iter(daily.values()))
    core_bar = ohlcv(core)
    at_close = minutes.get(closing)
    return {
        "day": day, "symbol": symbol, "core_vs_daily": match_fields(core_bar, day_bar),
        "core_volume_shortfall_pct": 100 * (1 - core_bar["v"] / day_bar["v"]),
        "core_plus_close_minute_vs_daily": match_fields(ohlcv([*core, at_close]), day_bar) if at_close else None,
    }


def run(session):
    calls = []

    def fetch(day, *args, **kwargs):
        raw, meta = snapshot(day, query(day, *args, **kwargs), session)
        calls.append(meta)
        return {symbol: parse_rows(rows) for symbol, rows in raw.items()}

    audits, native, daily_rows = [], [], []
    raw_aapl = {}
    for day in DAYS:
        minutes = fetch(day)
        audits.extend(minute_audit(day, symbol, bars) for symbol, bars in minutes.items())
        if day in ("2020-08-28", "2020-08-31"):
            raw_aapl[day] = minutes["AAPL"]
        if day in NATIVE_DAYS:
            for width, timeframe in TIMEFRAMES.items():
                provider = fetch(day, timeframe=timeframe)
                native.extend(compare_native(day, symbol, minutes[symbol], bars, width) for symbol, bars in provider.items())
            provider = fetch(day, timeframe="1Day")
            daily_rows.extend(daily_audit(day, symbol, minutes[symbol], bars) for symbol, bars in provider.items())

    split = []
    for day, raw in raw_aapl.items():
        adjusted = fetch(day, symbols=("AAPL",), adjustment="split")["AAPL"]
        index = grid(XNYS.session_open(day), XNYS.session_close(day))
        expected = 4 if day < "2020-08-31" else 1
        paired = [stamp for stamp in index if stamp in raw and stamp in adjusted]
        price_errors = [
            max(abs(Decimal(str(raw[stamp][field])) / expected - Decimal(str(adjusted[stamp][field])))
                for field in PRICE_FIELDS)
            for stamp in paired
        ]
        split.append({"day": day, "expected_price_divisor_and_volume_multiplier": expected,
                      "paired_core_minutes": len(paired), "exact_ohlc_matches": sum(error == 0 for error in price_errors),
                      "ohlc_within_half_cent": sum(error <= Decimal(".005") for error in price_errors),
                      "maximum_adjusted_ohlc_deviation": str(max(price_errors)) if price_errors else None,
                      "exact_volume_matches": sum(adjusted[stamp]["v"] == expected * raw[stamp]["v"] for stamp in paired)})

    identity = []
    for day, symbol, asof in (
        ("2022-06-08", "FB", "2022-06-08"), ("2022-06-08", "META", "2022-06-09"),
        ("2022-06-09", "META", "2022-06-09"), ("2021-09-30", "XEC", "2021-09-30"),
        ("2021-10-01", "XEC", "2021-09-30"), ("2017-12-28", "BCR", "2017-12-28"),
        ("2022-12-30", "WBA", "2022-12-30"),
    ):
        bars = fetch(day, symbols=(symbol,), asof=asof)[symbol]
        opening, closing = XNYS.session_open(day), XNYS.session_close(day)
        identity.append({"day": day, "symbol": symbol, "asof": asof, "rows": len(bars),
                         "core_minutes": sum(stamp in bars for stamp in grid(opening, closing))})
        if day == "2022-06-08" and symbol == "FB":
            fb_bars = bars
        if day == "2022-06-08" and symbol == "META":
            identity[-1]["matches_fb_bars"] = bars == fb_bars
    return {"phase": "3.4B.2", "feed": "sip", "pages": sum(len(item["rows_by_page"]) for item in calls),
            "rate_limits": sorted({rate for item in calls for rate in item["reported_rate_limits"]}),
            "minute_audits": audits, "native_comparisons": native, "daily_comparisons": daily_rows,
            "split_checks": split, "identity_checks": identity, "snapshots": calls}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Use the saved local SIP snapshots.")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.offline:
        result = run(None)
    else:
        headers = credentials()
        CACHE.mkdir(parents=True, exist_ok=True)
        with requests.Session() as session:
            session.headers.update(headers)
            result = run(session)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, result)
    totals = Counter()
    for row in result["minute_audits"]:
        totals.update({key: row[key] for key in ("expected", "observed_core", "invalid_core")})
    print(f"Audited {len(result['minute_audits'])} symbol-sessions from {result['pages']} SIP response pages.")
    print(f"Core minutes: {totals['observed_core']}/{totals['expected']}, invalid: {totals['invalid_core']}.")


if __name__ == "__main__":
    main()
