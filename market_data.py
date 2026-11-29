"""S&P 500 membership, exchange sessions, and a local daily-bar cache."""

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
LOCAL_DIR = Path(__file__).resolve().parent / ".range-radar"
DATABASE = LOCAL_DIR / "radar.sqlite3"
BATCH_SIZE = 25
RETRY_AFTER_SECONDS = 900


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


def load_universe(db: sqlite3.Connection) -> tuple[list[Member], str | None]:
    cached = _get(db, "sp500")
    if cached and time.time() - cached[1] < 86400:
        return [Member(*item) for item in json.loads(cached[0])], None
    try:
        response = requests.get(UNIVERSE_URL, headers={"User-Agent": "RangeRadar/0.1 (local research)"}, timeout=12)
        response.raise_for_status()
        frame = pd.read_html(StringIO(response.text), attrs={"id": "constituents"})[0]
        members = {
            str(row.Symbol).strip().replace(".", "-"): str(row.Security).strip()
            for row in frame[["Symbol", "Security"]].itertuples(index=False)
        }
        if not 490 <= len(members) <= 520:
            raise ValueError(f"Unexpected S&P 500 membership count ({len(members)}).")
    except (requests.RequestException, ValueError, KeyError, IndexError) as error:
        if cached:
            age = pd.Timestamp(cached[1], unit="s", tz="UTC").tz_convert("America/New_York")
            note = f"S&P 500 membership refresh failed. Using the snapshot from {age:%b %d, %Y %H:%M %Z}."
            return [Member(*item) for item in json.loads(cached[0])], note
        raise RuntimeError(f"Could not load S&P 500 membership: {error}") from error
    with db:
        _put(db, "sp500", json.dumps(sorted(members.items())))
    return [Member(symbol, members[symbol]) for symbol in sorted(members)], None


def cached_universe(db: sqlite3.Connection) -> list[Member]:
    """Return known symbols without refreshing membership or requesting price bars."""
    entry = _get(db, "sp500")
    return [Member(*item) for item in json.loads(entry[0])] if entry else []


def completed_sessions(count: int, now: pd.Timestamp | None = None) -> pd.DatetimeIndex:
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    calendar = xcals.get_calendar("XNYS")
    local_date = now.tz_convert("America/New_York").normalize().tz_localize(None)
    # A year of sessions is usually 252, so leave enough space for holidays.
    start = local_date - timedelta(days=count * 2 + 14)
    sessions = calendar.sessions_in_range(start, local_date)
    while len(sessions) and calendar.session_close(sessions[-1]) > now:
        sessions = sessions[:-1]
    return sessions[-count:].tz_localize(None)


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


def latest_cached_download(db: sqlite3.Connection) -> float | None:
    return db.execute("SELECT max(updated) FROM cache WHERE key LIKE 'bars:%'").fetchone()[0]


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
