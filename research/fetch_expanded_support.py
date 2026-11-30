"""Fill only missing Phase 3.4A tapes in a separate, resumable research cache."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import time

import yfinance as yf
from yfinance.exceptions import YFPricesMissingError, YFRateLimitError, YFTzMissingError

from research.fetch_support_bounce import CACHE as ORIGINAL, END, START, capture
from research.freeze_expanded_universe import UNIVERSE


CACHE = ORIGINAL.parent / "yahoo_expanded_support_2016_2020"
# Bound the requested tape to the original security when the listing terminated.
TERMINAL = {
    "BRCM": "2016-02-01", "STJ": "2017-01-05", "SE": "2017-02-27",
    "BCR": "2017-12-29", "SNI": "2018-03-06", "SCG": "2019-01-02", "NFX": "2019-02-13",
    "DD": "2017-09-01", "DOW": "2017-09-01", "CELG": "2019-11-21", "LVLT": "2017-10-13",
    "MON": "2018-06-07", "PX": "2018-10-31", "RTN": "2020-04-03", "UTX": "2020-04-03",
}
VENDOR_ALIASES = {"UTX": "RTX"}
IDENTITY_REVIEW = {
    "DD": {
        "use": False,
        "reason": "Returned history does not reconcile to the original E.I. du Pont security under a consistent price factor.",
        "sources": [
            "https://www.sec.gov/Archives/edgar/data/1666700/000119312516618361/d125888d424b3.htm",
            "https://www.sec.gov/Archives/edgar/data/30554/000003055417000004/dd-12312016x10k.htm",
        ],
    },
    "UTX": {
        "use": True,
        "reason": "The RTX tape agrees with two contemporaneous UTX quotes under the same adjustment factor. Bound it before the 2020 separation.",
        "sources": [
            "https://www.sec.gov/Archives/edgar/data/1114446/000111444618003290/tc4423210i_0fwp.htm",
            "https://www.sec.gov/Archives/edgar/data/101829/000120677421000675/rtx_courtesy-pdf.pdf",
        ],
    },
}


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def fetch_tape(row):
    symbol = row["symbol"]
    vendor = VENDOR_ALIASES.get(symbol, row["vendor_symbol"])
    end = TERMINAL.get(symbol, END)
    recorded = CACHE / f"{symbol}.json"
    if recorded.exists():
        entry = json.loads(recorded.read_bytes())
        if entry.get("bars_csv"):
            path = CACHE / entry["bars_csv"]
            if sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                raise ValueError(f"{symbol}: saved tape checksum changed.")
            return entry
        if not entry.get("retryable"):
            return entry
    for attempt in range(2):
        try:
            entry = capture(symbol, CACHE, START, end, vendor_symbol=vendor)
            entry["download_status"] = "saved"
            break
        except (YFPricesMissingError, YFTzMissingError) as error:
            entry = {"download_status": "unavailable", "reason": f"{type(error).__name__}: {error}"}
            break
        except (YFRateLimitError, OSError, ValueError, RuntimeError) as error:
            entry = {"download_status": "unavailable", "retryable": not isinstance(error, ValueError),
                     "reason": f"{type(error).__name__}: {error}"}
            if entry["retryable"] and attempt == 0:
                time.sleep(3)
                continue
            break
    entry.update({
        "symbol": symbol, "vendor_symbol": vendor, "request_end_exclusive": end,
        "attempted_at_utc": datetime.now(timezone.utc).isoformat(),
    })
    write_json(recorded, entry)
    print(f"{symbol}: {entry.get('valid_sessions', entry.get('reason'))}", flush=True)
    return entry


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    universe = json.loads(UNIVERSE.read_bytes())
    original = json.loads((ORIGINAL / "manifest.json").read_bytes())
    reuse = {row["symbol"]: row for row in original["securities"]}
    entries = [{**row, **reuse[row["symbol"]], "download_status": "reused",
                "request_end_exclusive": END, "bars_csv": os.path.relpath(ORIGINAL / reuse[row["symbol"]]["bars_csv"], CACHE)}
               for row in universe["securities"] if row["symbol"] in reuse]
    entries.append({**reuse["SPY"], "name": "SPDR S&P 500 ETF Trust", "sector": "Benchmark", "cohort": "benchmark",
                    "vendor_symbol": "SPY", "download_status": "reused", "request_end_exclusive": END,
                    "bars_csv": os.path.relpath(ORIGINAL / reuse["SPY"]["bars_csv"], CACHE)})
    yf.set_tz_cache_location(str(CACHE / "provider"))
    yf.config.debug.hide_exceptions = False
    missing = [row for row in universe["securities"] if row["symbol"] not in reuse]
    with ThreadPoolExecutor(max_workers=3) as pool:
        entries.extend({**row, **result} for row, result in zip(missing, pool.map(fetch_tape, missing), strict=True))
    for entry in entries:
        if review := IDENTITY_REVIEW.get(entry["symbol"]):
            entry["identity_review"] = review
            if not review["use"] and entry.get("bars_csv"):
                entry["quarantined_csv"] = entry.pop("bars_csv")
                entry["download_status"] = "quarantined"
                entry["reason"] = review["reason"]
    manifest = {key: original[key] for key in ("start", "end", "warmup_start", "vendor")}
    manifest.update({
        "dataset": "Phase 3.4A frozen IVV-anchor and archived-removal US equity sample",
        "universe_sha256": sha256(UNIVERSE.read_bytes()).hexdigest(),
        "securities": sorted(entries, key=lambda row: row["symbol"]),
    })
    write_json(CACHE / "manifest.json", manifest)


if __name__ == "__main__":
    main()
