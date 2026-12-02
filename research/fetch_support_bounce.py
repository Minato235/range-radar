"""Save only the approved Yahoo Finance training tapes in the ignored research cache."""

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals
import yfinance as yf


TICKERS = ("AAPL", "AMZN", "NVDA", "MSFT", "JPM", "KO", "XOM", "WMT", "INTC", "AMD", "SPY")
START = "2015-08-01"
END = "2021-01-01"
CACHE = Path(__file__).resolve().parent / ".cache" / "yahoo_support_bounce_2016_2020"


def capture(symbol, directory, start=START, end=END, *, vendor_symbol=None, calendar="XNYS", currency="USD", drop_unscheduled=False):
    """Save one tape. With drop_unscheduled, dates outside the calendar (such as NSE Muhurat evening sessions) are recorded and removed."""
    expected = xcals.get_calendar(calendar).sessions_in_range(start, date.fromisoformat(end) - timedelta(days=1))
    ticker = yf.Ticker(vendor_symbol or symbol)
    bars = ticker.history(start=start, end=end, interval="1d", actions=True, auto_adjust=False, repair=False, keepna=True, timeout=20)
    if bars.empty:
        raise RuntimeError(f"No bars returned for {symbol}.")
    bars.index = bars.index.tz_localize(None).normalize()
    unscheduled = bars.index.difference(expected)
    if drop_unscheduled and bars.index.is_unique:
        bars = bars.loc[~bars.index.isin(unscheduled)]
    if not bars.index.is_unique or not bars.index.is_monotonic_increasing or len(bars.index.difference(expected)):
        raise ValueError(f"{symbol}: unexpected Yahoo session labels.")
    prices = bars[["Open", "High", "Low", "Close"]]
    valid = (
        prices.notna().all(axis=1) & prices.gt(0).all(axis=1) & prices.lt(float("inf")).all(axis=1)
        & bars["Low"].le(prices[["Open", "Close"]].min(axis=1))
        & bars["High"].ge(prices[["Open", "Close"]].max(axis=1))
        & bars["Volume"].gt(0) & bars["Volume"].lt(float("inf"))
    )
    filename = f"{symbol}.csv"
    path = directory / filename
    bars.rename(columns=lambda name: name.lower().replace(" ", "_")).to_csv(path, index_label="session")
    actions = []
    for column in ("Stock Splits", "Dividends", "Capital Gains"):
        if column in bars:
            for session, amount in bars[column].dropna().items():
                if amount:
                    actions.append({"session": str(session.date()), "type": column, "value": float(amount)})
    metadata = ticker.history_metadata
    entry = {
        "symbol": symbol, "bars_csv": filename,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "Yahoo Finance via yfinance",
        "currency": metadata.get("currency"), "exchange": metadata.get("fullExchangeName"),
        "exchange_timezone": metadata.get("exchangeTimezoneName"),
        "sha256": sha256(path.read_bytes()).hexdigest(),
        "observed_sessions": len(bars), "valid_sessions": int(valid.sum()),
        "warmup_valid_sessions": int(valid.loc[:"2015-12-31"].sum()),
        "missing_sessions": [str(value.date()) for value in expected.difference(bars.index)],
        "invalid_sessions": [str(value.date()) for value in bars.index[~valid]],
        "actions": sorted(actions, key=lambda action: (action["session"], action["type"])),
    }
    if drop_unscheduled:
        entry["unscheduled_sessions_removed"] = [str(value.date()) for value in unscheduled]
    if entry["currency"] != currency:
        raise ValueError(f"{symbol}: expected {currency} history.")
    return entry


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    if (CACHE / "manifest.json").exists():
        raise SystemExit(f"Research snapshot already exists at {CACHE}. Reuse its manifest.")
    yf.set_tz_cache_location(str(CACHE / "provider"))
    yf.config.debug.hide_exceptions = False
    securities = []
    for symbol in TICKERS:
        entry = capture(symbol, CACHE)
        securities.append(entry)
        print(f"{symbol}: {entry['valid_sessions']} valid sessions; {entry['warmup_valid_sessions']} warm-up; {len(entry['actions'])} actions", flush=True)
    manifest = {
        "dataset": "Yahoo Finance selected-name exploratory support-bounce study",
        "start": "2016-01-01", "end": "2020-12-31", "warmup_start": START,
        "vendor": {"client": "yfinance", "version": yf.__version__, "request_start_inclusive": START,
                   "request_end_exclusive": END, "interval": "1d", "actions": True, "auto_adjust": False, "repair": False},
        "securities": securities,
    }
    (CACHE / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
