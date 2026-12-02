"""Index membership (S&P 500 and Nifty 500), exchange sessions, and a local daily-bar cache."""

from contextlib import closing
from dataclasses import dataclass, replace
from datetime import timedelta
from io import StringIO
import json
from pathlib import Path
import sqlite3
import time

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import requests
import yfinance as yf


COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
DATA_PROVIDER = "Yahoo Finance (yfinance)"
UNIVERSE_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
NIFTY_500_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
LOCAL_DIR = Path(__file__).resolve().parent / ".range-radar"
DATABASE = LOCAL_DIR / "radar.sqlite3"
BATCH_SIZE = 25
RETRY_AFTER_SECONDS = 900


@dataclass(frozen=True)
class Market:
    key: str
    label: str
    index_name: str
    exchange: str
    timezone: str
    currency: str
    currency_symbol: str
    universe_key: str
    min_average_volume: int
    suffix: str = ""
    # Daily bars of this symbol supply trading sessions after the holiday calendar ends.
    reference_symbol: str | None = None


US = Market("us", "US · S&P 500", "S&P 500", "XNYS", "America/New_York", "USD", "$", "sp500", 2_000_000)
INDIA = Market(
    "in", "India · Nifty 500", "Nifty 500", "XBOM", "Asia/Kolkata", "INR", "₹", "nifty500", 200_000,
    suffix=".NS", reference_symbol="^NSEI",
)
MARKETS = {market.key: market for market in (US, INDIA)}


def market_for(symbol: str) -> Market:
    """Yahoo NSE symbols end in .NS. Everything else belongs to the US market."""
    return INDIA if symbol.endswith(INDIA.suffix) else US


@dataclass(frozen=True)
class Member:
    symbol: str
    name: str


@dataclass(frozen=True)
class BarHistory:
    bars: pd.DataFrame
    status: str
    detail: str
    downloaded_sessions: int = 0
    last_download_at: float | None = None


def open_store(path: Path = DATABASE) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS watchlist (
            symbol TEXT PRIMARY KEY, name TEXT NOT NULL
        );
    """)
    return db


def _get(db: sqlite3.Connection, key: str) -> tuple[str, float] | None:
    return db.execute("SELECT payload, updated FROM cache WHERE key = ?", (key,)).fetchone()


def _put(db: sqlite3.Connection, key: str, value: str) -> float:
    updated = time.time()
    db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (key, value, updated))
    return updated


def _fetch_members(market: Market) -> dict[str, str]:
    headers = {"User-Agent": "RangeRadar/0.1 (local research)"}
    if market is INDIA:
        response = requests.get(NIFTY_500_URL, headers=headers, timeout=12)
        response.raise_for_status()
        frame = pd.read_csv(StringIO(response.text))
        # NSE symbols such as M&M and BAJAJ-AUTO are used unchanged with Yahoo's .NS suffix.
        return {
            str(symbol).strip() + market.suffix: str(name).strip()
            for symbol, name in frame[["Symbol", "Company Name"]].itertuples(index=False, name=None)
        }
    response = requests.get(UNIVERSE_URL, headers=headers, timeout=12)
    response.raise_for_status()
    frame = pd.read_html(StringIO(response.text), attrs={"id": "constituents"})[0]
    return {
        str(row.Symbol).strip().replace(".", "-"): str(row.Security).strip()
        for row in frame[["Symbol", "Security"]].itertuples(index=False)
    }


def load_universe(db: sqlite3.Connection, market: Market = US) -> tuple[list[Member], str | None]:
    cached = _get(db, market.universe_key)
    if cached and time.time() - cached[1] < 86400:
        return [Member(*item) for item in json.loads(cached[0])], None
    try:
        members = _fetch_members(market)
        if not 490 <= len(members) <= 520:
            raise ValueError(f"Unexpected {market.index_name} membership count ({len(members)}).")
    except (requests.RequestException, ValueError, KeyError, IndexError) as error:
        if cached:
            age = pd.Timestamp(cached[1], unit="s", tz="UTC").tz_convert(market.timezone)
            note = f"{market.index_name} membership refresh failed. Using the snapshot from {age:%b %d, %Y %H:%M %Z}."
            return [Member(*item) for item in json.loads(cached[0])], note
        raise RuntimeError(f"Could not load {market.index_name} membership: {error}") from error
    with db:
        _put(db, market.universe_key, json.dumps(sorted(members.items())))
    return [Member(symbol, members[symbol]) for symbol in sorted(members)], None


def cached_universe(db: sqlite3.Connection, market: Market | None = None) -> list[Member]:
    """Return known symbols without refreshing membership or requesting price bars. None returns every market."""
    members = []
    for item in (market,) if market else MARKETS.values():
        entry = _get(db, item.universe_key)
        if entry:
            members.extend(Member(*row) for row in json.loads(entry[0]))
    return members


def _reference_sessions(market: Market, calendar, after: pd.Timestamp, now: pd.Timestamp) -> pd.DatetimeIndex:
    """Sessions after the holiday calendar ends, taken from the dates the reference index traded."""
    key = f"sessions:{market.reference_symbol}"
    local_date = now.tz_convert(market.timezone).normalize().tz_localize(None)
    with closing(open_store()) as db:
        cached = _get(db, key)
        dates = set(json.loads(cached[0])) if cached else set()
        if not cached or time.time() - cached[1] > RETRY_AFTER_SECONDS:
            try:
                yf.set_tz_cache_location(str(LOCAL_DIR / "yfinance"))
                raw = yf.download(
                    market.reference_symbol, start=(after + timedelta(days=1)).strftime("%Y-%m-%d"),
                    end=(local_date + timedelta(days=1)).strftime("%Y-%m-%d"), interval="1d",
                    auto_adjust=False, progress=False, timeout=8, multi_level_index=False,
                )
                dates |= {day.date().isoformat() for day in clean_bars(raw if raw is not None else pd.DataFrame()).index}
            except Exception:
                # Keep the dates already known. The scan reports any resulting gaps as coverage.
                pass
            with db:
                _put(db, key, json.dumps(sorted(dates)))
    close = calendar.close_times[-1][1]
    sessions = sorted(pd.Timestamp(day) for day in dates if pd.Timestamp(day) > after)
    return pd.DatetimeIndex([
        day for day in sessions
        if pd.Timestamp.combine(day.date(), close).tz_localize(market.timezone) <= now
    ])


def completed_sessions(count: int, now: pd.Timestamp | None = None, market: Market | None = None) -> pd.DatetimeIndex:
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    market = market or US
    calendar = xcals.get_calendar(market.exchange)
    local_date = now.tz_convert(market.timezone).normalize().tz_localize(None)
    # A year of sessions is usually 252, so leave enough space for holidays.
    start = local_date - timedelta(days=count * 2 + 14)
    last = calendar.last_session.tz_localize(None) if calendar.last_session.tz else calendar.last_session
    sessions = calendar.sessions_in_range(start, min(local_date, last)) if start <= last else pd.DatetimeIndex([])
    while len(sessions) and calendar.session_close(sessions[-1]) > now:
        sessions = sessions[:-1]
    sessions = sessions.tz_localize(None) if sessions.tz else sessions
    if local_date > last and market.reference_symbol:
        sessions = sessions.append(_reference_sessions(market, calendar, last, now))
    return sessions[-count:]


def clean_bars(raw: pd.DataFrame) -> pd.DataFrame:
    if raw.empty or not set(COLUMNS).issubset(raw.columns):
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([]))
    bars = raw[COLUMNS].apply(pd.to_numeric, errors="coerce")
    # Daily yfinance labels are session dates. Remove the timezone without shifting the date.
    bars.index = pd.DatetimeIndex(pd.to_datetime(bars.index)).tz_localize(None).normalize()
    valid = (
        np.isfinite(bars).all(axis=1)
        & (bars[["Open", "High", "Low", "Close"]] > 0).all(axis=1)
        & (bars["Volume"] >= 0)
        & (bars["Low"] <= bars[["Open", "Close"]].min(axis=1))
        & (bars["High"] >= bars[["Open", "Close"]].max(axis=1))
    )
    bars = bars.loc[valid & bars.index.notna()]
    return bars.loc[~bars.index.duplicated(keep="last")].sort_index()


def check_history(bars: pd.DataFrame, expected: pd.DatetimeIndex) -> BarHistory:
    window = bars.loc[bars.index.intersection(expected)]
    missing = len(expected) - len(window)
    if bars.empty or window.empty:
        last = "" if bars.empty else f" Last cached bar: {bars.index[-1]:%Y-%m-%d}."
        return BarHistory(window, "Missing", f"No valid bars in the requested window.{last}")
    if expected[-1] not in window.index:
        return BarHistory(window, "Stale", f"Latest bar {window.index[-1]:%Y-%m-%d}, expected {expected[-1]:%Y-%m-%d}. Missing {missing} session(s).")
    if missing:
        return BarHistory(window, "Incomplete", f"Missing or invalid bars for {missing} of {len(expected)} sessions.")
    return BarHistory(window, "Complete", "")


def _cached_bars(db: sqlite3.Connection, symbol: str) -> tuple[pd.DataFrame, float | None]:
    entry = _get(db, f"bars:{symbol}")
    if entry:
        payload, updated = entry
        data = json.loads(payload)
        bars = pd.DataFrame(data["data"], index=pd.to_datetime(data["index"]), columns=COLUMNS)
        return clean_bars(bars), updated
    return clean_bars(pd.DataFrame()), None


def cached_history(db: sqlite3.Connection, symbol: str, expected: pd.DatetimeIndex) -> BarHistory:
    bars, updated = _cached_bars(db, symbol)
    return replace(check_history(bars, expected), last_download_at=updated)


def latest_cached_download(db: sqlite3.Connection, market: Market | None = None) -> float | None:
    query = "SELECT max(updated) FROM cache WHERE key LIKE 'bars:%'"
    if market is INDIA:
        query += " AND key LIKE 'bars:%.NS'"
    elif market is not None:
        query += " AND key NOT LIKE 'bars:%.NS'"
    return db.execute(query).fetchone()[0]


def load_histories(db, symbols, expected, refresh=False, progress=lambda *_: None):
    """Yield normalized histories in batches, reusing complete cached windows."""
    yf.set_tz_cache_location(str(LOCAL_DIR / "yfinance"))
    first, last = (date.strftime("%Y-%m-%d") for date in (expected[0], expected[-1]))
    failed_batches = 0
    for offset in range(0, len(symbols), BATCH_SIZE):
        batch = symbols[offset:offset + BATCH_SIZE]
        frames = {}
        timestamps = {}
        for symbol in batch:
            frames[symbol], timestamps[symbol] = _cached_bars(db, symbol)
        downloaded = {}
        pending = {}
        for symbol, bars in frames.items():
            missing = expected.difference(bars.index)
            if not refresh and missing.empty:
                continue
            start = first if refresh else missing[0].strftime("%Y-%m-%d")
            attempt = _get(db, f"attempt:{symbol}")
            recently_requested = False
            if attempt and time.time() - attempt[1] < RETRY_AFTER_SECONDS:
                attempted_start, attempted_last = json.loads(attempt[0])
                recently_requested = attempted_start <= start and attempted_last == last
            if refresh or not recently_requested:
                pending[symbol] = start
        if pending and failed_batches < 3:
            start = min(pending.values())
            try:
                raw = yf.download(
                    list(pending), start=start, end=(expected[-1] + timedelta(days=1)).strftime("%Y-%m-%d"),
                    interval="1d", group_by="ticker", auto_adjust=False, progress=False,
                    threads=5, timeout=8, multi_level_index=True,
                )
            except Exception:
                # Provider failures still allow cached bars and coverage diagnostics to render.
                raw = None
            received = False
            with db:
                for symbol, attempt_start in pending.items():
                    _put(db, f"attempt:{symbol}", json.dumps([attempt_start, last]))
                    data = pd.DataFrame()
                    if raw is not None and not raw.empty:
                        if isinstance(raw.columns, pd.MultiIndex) and symbol in raw.columns.get_level_values(0):
                            data = raw[symbol]
                        elif not isinstance(raw.columns, pd.MultiIndex) and len(pending) == 1:
                            data = raw
                    data = clean_bars(data)
                    data = data.loc[data.index.intersection(expected)]
                    if data.empty:
                        continue
                    received = True
                    downloaded[symbol] = len(data)
                    old = frames[symbol]
                    if not old.empty:
                        data = pd.concat([old.loc[~old.index.isin(data.index)], data]).sort_index()
                    frames[symbol] = data
                    timestamps[symbol] = _put(
                        db, f"bars:{symbol}", data.to_json(orient="split", date_format="iso", double_precision=10),
                    )
            failed_batches = 0 if received else failed_batches + 1
        for symbol, bars in frames.items():
            yield symbol, replace(
                check_history(bars, expected),
                downloaded_sessions=downloaded.get(symbol, 0),
                last_download_at=timestamps[symbol],
            )
        progress(min(offset + len(batch), len(symbols)), len(symbols))


def read_watchlist() -> list[Member]:
    with closing(open_store()) as db:
        return [Member(*row) for row in db.execute("SELECT symbol, name FROM watchlist ORDER BY symbol")]


def set_watched(member: Member, watched: bool) -> None:
    with closing(open_store()) as db, db:
        if watched:
            db.execute("INSERT OR REPLACE INTO watchlist VALUES (?, ?)", (member.symbol, member.name))
        else:
            db.execute("DELETE FROM watchlist WHERE symbol = ?", (member.symbol,))
