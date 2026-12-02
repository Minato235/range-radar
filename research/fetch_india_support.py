"""Save the Phase 3.5A India training tapes: the end-2015 Nifty 50 plus a Nifty ETF benchmark.

The universe is NSE's own Nifty 50 constituent file as archived on March 10, 2016, before the
March 2016 rebalance took effect. It is downloaded once, checked against its recorded digest and
frozen before any price is requested. Securities without Yahoo history stay in the manifest as
unavailable, with no replacement.
"""

import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import requests
import yfinance as yf

from research.fetch_support_bounce import END, START, capture


UNIVERSE = Path(__file__).with_name("india_nifty50_2015.csv")
UNIVERSE_URL = "https://web.archive.org/web/20160310050302id_/https://www.nseindia.com/content/indices/ind_nifty50list.csv"
UNIVERSE_SHA256 = "9a96dcedf1298ec49784075537dccf4a1e9c407803447382b02f9f20d0b86231"
CACHE = Path(__file__).resolve().parent / ".cache" / "yahoo_india_support_2016_2020"
CALENDAR = "XBOM"
CURRENCY = "INR"
# The India scanner's default. The original 2,000,000-share gate would exclude most NSE stocks.
MIN_AVERAGE_VOLUME = 200_000
BENCHMARK = "NIFTYBEES.NS"


def frozen_universe():
    if not UNIVERSE.exists():
        response = requests.get(UNIVERSE_URL, headers={"User-Agent": "RangeRadar/0.1 (local research)"}, timeout=60)
        response.raise_for_status()
        UNIVERSE.write_bytes(response.content)
    body = UNIVERSE.read_bytes()
    if sha256(body).hexdigest() != UNIVERSE_SHA256:
        raise ValueError(f"{UNIVERSE.name} does not match the archived NSE file digest.")
    rows = list(csv.DictReader(body.decode("utf-8-sig").splitlines()))
    if len(rows) != 50:
        raise ValueError(f"Expected 50 Nifty 50 constituents, found {len(rows)}.")
    return rows


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    if (CACHE / "manifest.json").exists():
        raise SystemExit(f"Research snapshot already exists at {CACHE}. Reuse its manifest.")
    universe = frozen_universe()
    yf.set_tz_cache_location(str(CACHE / "provider"))
    yf.config.debug.hide_exceptions = False
    securities = []
    members = [{"symbol": row["Symbol"].strip() + ".NS", "name": row["Company Name"].strip(), "sector": row["Industry"].strip(),
                "isin": row["ISIN Code"].strip(), "cohort": "nifty50_2015"} for row in universe]
    members.append({"symbol": BENCHMARK, "name": "Nippon India ETF Nifty 50 BeES", "sector": "Benchmark", "cohort": "benchmark"})
    for member in members:
        symbol = member["symbol"]
        try:
            entry = capture(symbol, CACHE, calendar=CALENDAR, currency=CURRENCY, drop_unscheduled=True)
        except Exception as error:  # yfinance raises client-specific HTTP errors for delisted symbols.
            # A name missing from Yahoo stays in the frozen sample as unavailable.
            securities.append({**member, "bars_csv": None, "download_status": "unavailable", "reason": str(error),
                               "attempted_at_utc": datetime.now(timezone.utc).isoformat()})
            print(f"{symbol}: unavailable ({error})", flush=True)
            continue
        securities.append({**member, **entry, "download_status": "downloaded"})
        removed = len(entry["unscheduled_sessions_removed"])
        print(f"{symbol}: {entry['valid_sessions']} valid sessions; {entry['warmup_valid_sessions']} warm-up; "
              f"{len(entry['missing_sessions'])} missing; {removed} unscheduled removed", flush=True)
    manifest = {
        "dataset": "Phase 3.5A Nifty 50 (archived end-2015 constituents) India support-bounce study",
        "start": "2016-01-01", "end": "2020-12-31", "warmup_start": START,
        "calendar": CALENDAR, "currency": CURRENCY, "min_average_volume": MIN_AVERAGE_VOLUME, "benchmark": BENCHMARK,
        "universe": {"source": UNIVERSE_URL, "sha256": UNIVERSE_SHA256, "members": len(universe)},
        "vendor": {"client": "yfinance", "version": yf.__version__, "request_start_inclusive": START,
                   "request_end_exclusive": END, "interval": "1d", "actions": True, "auto_adjust": False, "repair": False},
        "securities": securities,
    }
    (CACHE / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
