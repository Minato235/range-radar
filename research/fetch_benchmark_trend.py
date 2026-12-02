"""Save the Phase 3.5B benchmark tapes (SPY and NIFTYBEES) from mid-2014 for the 200-session trend filter.

These tapes supply only the market-trend filter. They never enter trade P/L, and nothing after 2020 is requested.
"""

import json
from pathlib import Path

import yfinance as yf

from research.fetch_support_bounce import END, capture


START = "2014-06-01"
CACHE = Path(__file__).resolve().parent / ".cache" / "benchmark_trend_2014_2020"
BENCHMARKS = (
    {"symbol": "SPY", "market": "us", "calendar": "XNYS", "currency": "USD", "drop_unscheduled": False},
    {"symbol": "NIFTYBEES.NS", "market": "in", "calendar": "XBOM", "currency": "INR", "drop_unscheduled": True},
)


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    if (CACHE / "manifest.json").exists():
        raise SystemExit(f"Benchmark snapshot already exists at {CACHE}. Reuse its manifest.")
    yf.set_tz_cache_location(str(CACHE / "provider"))
    yf.config.debug.hide_exceptions = False
    securities = []
    for item in BENCHMARKS:
        entry = capture(item["symbol"], CACHE, START, END, calendar=item["calendar"], currency=item["currency"],
                        drop_unscheduled=item["drop_unscheduled"])
        securities.append({**entry, "market": item["market"], "calendar": item["calendar"]})
        print(f"{item['symbol']}: {entry['valid_sessions']} valid sessions; {len(entry['missing_sessions'])} missing", flush=True)
    manifest = {
        "dataset": "Phase 3.5B benchmark tapes for the 200-session market-trend filter",
        "start": START, "end": "2020-12-31",
        "vendor": {"client": "yfinance", "version": yf.__version__, "request_start_inclusive": START,
                   "request_end_exclusive": END, "interval": "1d", "actions": True, "auto_adjust": False, "repair": False},
        "securities": securities,
    }
    (CACHE / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
