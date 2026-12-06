"""Resumable, private 2016–2022 SIP archive. One immutable Parquet shard per page."""

from argparse import ArgumentParser
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock, local
import time

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests

from research.alpaca_intraday_pilot import ENDPOINT, ET, XNYS, credentials
from research.fetch_expanded_support import TERMINAL, write_json
from research.fetch_support_recovery_validation import TERMINATIONS
from research.freeze_expanded_universe import UNIVERSE

ROOT = Path(__file__).resolve().parent / ".cache" / "alpaca_sip_archive_2016_2022"
START = "2016-01-01"
STOP = "2023-01-01"
ORIGINAL = ("AAPL", "AMZN", "NVDA", "MSFT", "JPM", "KO", "XOM", "WMT", "INTC", "AMD", "SPY")
ACTION_ENDPOINT = "https://data.alpaca.markets/v1/corporate-actions"
COLUMNS = ("t", "o", "h", "l", "c", "v", "n", "vw")
BAR_SCHEMA = pa.schema([
    ("t", pa.timestamp("ns", tz="UTC")), *((name, pa.float64()) for name in ("o", "h", "l", "c")),
    ("v", pa.int64()), ("n", pa.int64()), ("vw", pa.float64()),
])
SCHEDULE = {
    str(day.date()): (XNYS.session_open(day).strftime("%H:%M"), XNYS.session_close(day).strftime("%H:%M"))
    for day in XNYS.sessions_in_range(START, "2022-12-31")
}


def digest(path):
    with path.open("rb") as stream:
        hasher = sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(block)
        return hasher.hexdigest()


class BasicClient:
    """One rate limit shared across worker threads, with independent connections."""

    def __init__(self, headers):
        self.headers = headers
        self.state = local()
        self.lock = Lock()
        self.calls = deque()
        self.cooldown = 0.0
        self.rate = 180
        self.requests = 0
        self.retry_count = 0

    def acquire(self):
        while True:
            with self.lock:
                now = time.monotonic()
                while self.calls and self.calls[0] <= now - 60:
                    self.calls.popleft()
                delay = max(0, self.cooldown - now)
                if len(self.calls) >= self.rate:
                    delay = max(delay, self.calls[0] + 60.02 - now)
                if not delay:
                    self.calls.append(now)
                    self.requests += 1
                    return
            time.sleep(min(delay, 2))

    def get(self, endpoint, params):
        if endpoint not in (ENDPOINT, ACTION_ENDPOINT):
            raise ValueError("Unexpected archive endpoint.")
        if endpoint == ENDPOINT and params.get("feed") != "sip":
            raise ValueError("Only explicit SIP is allowed for price queries.")
        if not hasattr(self.state, "session"):
            self.state.session = requests.Session()
            self.state.session.headers.update(self.headers)
        for attempt in range(7):
            self.acquire()
            status = None
            delay = min(2 ** attempt, 30)
            try:
                with self.state.session.get(endpoint, params=params, timeout=(15, 45), allow_redirects=False) as response:
                    status = response.status_code
                    ceiling = response.headers.get("X-RateLimit-Limit", "")
                    if ceiling.isdecimal() and int(ceiling) > 0:
                        with self.lock:
                            self.rate = min(self.rate, int(ceiling))
                    if status == 200:
                        return response.json()
                    if status not in (429, 500, 502, 503, 504):
                        raise RuntimeError(f"Historical API returned HTTP {status}.")
                    if status == 429:
                        retry = response.headers.get("Retry-After", "")
                        reset = response.headers.get("X-RateLimit-Reset", "")
                        if retry.isdecimal():
                            delay = max(delay, int(retry))
                        elif reset.isdecimal():
                            delay = max(delay, int(reset) - time.time() + 1)
                        else:
                            delay = max(delay, 60)
            except (requests.RequestException, ValueError):
                pass
            if attempt == 6:
                raise RuntimeError(f"Historical API retry budget exhausted (HTTP {status or 'unavailable'}).") from None
            with self.lock:
                self.retry_count += 1
                if status == 429:
                    self.cooldown = max(self.cooldown, time.monotonic() + delay)
            if status != 429:
                time.sleep(delay)


@dataclass(frozen=True)
class Part:
    symbol: str
    ticker: str
    start: str
    stop: str
    timeframe: str

    def params(self):
        if not START <= self.start < self.stop <= STOP:
            raise ValueError("Archive query exceeds the research partition.")
        lo = pd.Timestamp(self.start, tz=ET).tz_convert("UTC")
        hi = pd.Timestamp(self.stop, tz=ET).tz_convert("UTC") - pd.Timedelta(microseconds=1)
        return {
            "symbols": self.ticker, "start": lo.isoformat(), "end": hi.isoformat(), "timeframe": self.timeframe,
            "feed": "sip", "adjustment": "raw", "asof": str((date.fromisoformat(self.stop) - pd.Timedelta(days=1))),
            "sort": "asc", "limit": 10_000,
        }

    def directory(self, root):
        return root / ("minute" if self.timeframe == "1Min" else "daily") / self.symbol / self.start


def inventory(stage):
    frozen = {row["symbol"]: row for row in json.loads(UNIVERSE.read_bytes())["securities"]}
    symbols = ORIGINAL if stage == 1 else (*ORIGINAL, *sorted(set(frozen) - set(ORIGINAL)))
    aliases = {
        "BRKB": ((START, "BRK.B"),), "FB": ((START, "FB"), ("2022-06-09", "META")),
        "PCLN": ((START, "PCLN"), ("2018-02-27", "BKNG")),
        "CTL": ((START, "CTL"), ("2020-09-18", "LUMN")),
    }
    result = []
    for symbol in symbols:
        data = frozen.get(symbol, {})
        termination = TERMINATIONS.get(symbol, (TERMINAL.get(symbol, STOP), None))[0]
        result.append({
            "symbol": symbol, "name": data.get("name", "SPDR S&P 500 ETF Trust"),
            "anchor_cusip": data.get("anchor_cusip"), "cohort": data.get("cohort", "benchmark"),
            "archived_removed": data.get("archived_removed"), "stop": termination,
            "aliases": [list(pair) for pair in aliases.get(symbol, ((START, symbol),))],
            "quarantine": "Legacy ticker identity unresolved" if symbol == "DD" else
            "Original listing moved to OTC before archive end" if symbol == "FTR" else None,
        })
    return result


def planned_parts(security, timeframe):
    if security["quarantine"]:
        return
    freq = "QS-JAN" if timeframe == "1Min" else "YS"
    starts = {str(stamp.date()) for stamp in pd.date_range(START, security["stop"], freq=freq)}
    starts.update(start for start, _ in security["aliases"] if start < security["stop"])
    bounds = sorted(starts | {security["stop"]})
    for first, stop in zip(bounds, bounds[1:]):
        ticker = next(ticker for start, ticker in reversed(security["aliases"]) if first >= start)
        yield Part(security["symbol"], ticker, first, stop, timeframe)


def verify_parts(manifest, directory):
    for page in manifest["pages"]:
        if digest(directory / page["file"]) != page["sha256"]:
            raise ValueError(f"{directory}: checkpoint digest mismatch.")


def unpack(rows, last, timeframe, lower, upper):
    core, boundary = [], 0
    for row in rows:
        stamp = row["t"]
        if not lower <= stamp < upper or (last is not None and stamp <= last):
            raise ValueError("SIP page contains a duplicate, unordered or out-of-bounds timestamp.")
        last = stamp
        if timeframe == "1Min":
            if len(stamp) != 20 or stamp[16:] != ":00Z":
                raise ValueError("SIP minute timestamp is off the UTC minute grid.")
            bounds = SCHEDULE.get(stamp[:10])
            if not bounds:
                continue
            opening, closing = bounds
            wall = stamp[11:16]
            if wall == closing:
                boundary += 1
            if not opening <= wall < closing:
                continue
        core.append(row)
    values = {name: [row[name] for row in core] for name in COLUMNS}
    values["t"] = pd.to_datetime(values["t"], utc=True, format="ISO8601")
    return pa.Table.from_pydict(values, schema=BAR_SCHEMA), last, boundary


def download_part(part, client, root=ROOT):
    directory = part.directory(root)
    index = directory / "part.json"
    if index.exists():
        manifest = json.loads(index.read_bytes())
        if manifest["part"] != asdict(part):
            raise ValueError("Saved partition identity differs from the archive specification.")
        verify_parts(manifest, directory)
        return manifest
    if client is None:
        raise RuntimeError(f"Missing checkpoint for {part.symbol} {part.start}.")
    directory.mkdir(parents=True, exist_ok=True)
    params = part.params()
    marker = sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    lower = params["start"].replace("+00:00", "Z")
    upper = pd.Timestamp(part.stop, tz=ET).tz_convert("UTC").isoformat().replace("+00:00", "Z")
    seen = set()
    token, last = None, None
    pages = []
    for number in range(1000):
        page = directory / f"{number:04}.parquet"
        if page.exists():
            blob = pq.read_metadata(page).metadata[b"archive"]
            info = json.loads(blob)
            if info["query_sha256"] != marker or info["input_token"] != token or info["prior_timestamp"] != last:
                raise ValueError("Checkpoint belongs to a different query or cursor.")
        else:
            body = client.get(ENDPOINT, {**params, "page_token": token} if token else params)
            grouped = body.get("bars") or {}
            if set(grouped) - {part.ticker}:
                raise ValueError("SIP returned a different listing ticker than requested.")
            rows = grouped.get(part.ticker, [])
            table, end_stamp, boundary = unpack(rows, last, part.timeframe, lower, upper)
            info = {
                "query_sha256": marker, "input_token": token, "next_token": body.get("next_page_token"),
                "prior_timestamp": last, "last_timestamp": end_stamp, "response_rows": len(rows),
                "archived_rows": table.num_rows, "close_boundary_rows": boundary,
            }
            temporary = page.with_suffix(".tmp")
            pq.write_table(table.replace_schema_metadata({b"archive": json.dumps(info).encode()}), temporary,
                           compression="zstd")
            temporary.replace(page)
        pages.append({"file": page.name, "sha256": digest(page), "bytes": page.stat().st_size,
                      **{key: info[key] for key in ("response_rows", "archived_rows", "close_boundary_rows")}})
        token, last = info["next_token"], info["last_timestamp"]
        if not token:
            result = {"part": asdict(part), "query": params, "pages": pages}
            write_json(index, result)
            return result
        if token in seen:
            raise ValueError("SIP pagination repeated a cursor.")
        seen.add(token)
    raise ValueError("SIP pagination exceeded the partition budget.")


def acquire_stage(stage, workers, offline=False):
    securities = inventory(stage)
    if stage == 2:
        readiness = json.loads((ROOT / "stage-1-audit.json").read_bytes())
        if not readiness["passed"] or readiness["manifest_sha256"] != digest(ROOT / "stage-1-manifest.json"):
            raise RuntimeError("Stage 1 did not pass or no longer matches the verified manifest.")
    client = None if offline else BasicClient(credentials())
    ROOT.mkdir(parents=True, exist_ok=True)
    tasks = [part for security in securities for frame in ("1Min", "1Day") for part in planned_parts(security, frame)]
    existing = {part for part in tasks if (part.directory(ROOT) / "part.json").exists()}
    began = time.monotonic()
    parts = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(download_part, part, client): part for part in tasks}
        for i, future in enumerate(as_completed(futures), 1):
            parts[futures[future]] = future.result()
            if i == len(tasks) or i % 25 == 0:
                print(f"Stage {stage}: {i}/{len(tasks)} partitions verified.", flush=True)
    manifest = {
        "stage": stage, "start": START, "end_exclusive": STOP, "feed": "sip", "adjustment": "raw",
        "source": ENDPOINT, "universe_sha256": digest(UNIVERSE), "securities": securities,
        "warmup_sessions": list(SCHEDULE)[:60], "parts": [parts[part] for part in tasks],
    }
    write_json(ROOT / f"stage-{stage}-manifest.json", manifest)
    elapsed = round(time.monotonic() - began, 1)
    if client and client.requests:
        write_json(ROOT / f"stage-{stage}-last-acquisition.json", {
            "elapsed_seconds": elapsed, "verified_existing_partitions": len(existing),
            "new_partitions": len(tasks) - len(existing), "requests_this_run": client.requests,
            "retries_this_run": client.retry_count,
        })
    print(f"Verified {len(existing)} existing partitions and saved {len(tasks) - len(existing)} new partitions in "
          f"{elapsed:.1f}s with {client.requests if client else 0} requests "
          f"and {client.retry_count if client else 0} retries.", flush=True)
    return manifest


@contextmanager
def archive_lock():
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / ".archive.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another archive process is already active.") from None
        yield


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=int, required=True, choices=(1, 2))
    parser.add_argument("--workers", type=int, default=9)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    with archive_lock():
        acquire_stage(args.stage, args.workers, args.offline)


if __name__ == "__main__":
    main()
