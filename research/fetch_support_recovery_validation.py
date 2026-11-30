"""Save a bounded, digest-verified Phase 3.4A.3 snapshot in the research cache."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd
import requests
import yfinance as yf
from curl_cffi.requests.exceptions import RequestException as YahooRequestError
from yfinance.exceptions import YFPricesMissingError, YFRateLimitError, YFTzMissingError

from research.fetch_expanded_support import CACHE as TRAINING_CACHE, TERMINAL, write_json
from research.fetch_support_bounce import capture
from research.freeze_expanded_universe import MEMBERSHIP, UNIVERSE


CACHE = TRAINING_CACHE.parent / "yahoo_support_recovery_2021_2022"
WARMUP = "2020-06-01"
OVERLAP = "2020-12-24"
START = "2021-01-01"
END = "2022-12-31"
END_EXCLUSIVE = "2023-01-01"
TERMINATIONS = {
    "FTR": ("2021-04-30", "https://www.sec.gov/Archives/edgar/data/20520/000114036121015250/brhc10023633_1512b.htm"),
    "XEC": ("2021-10-01", "https://www.sec.gov/Archives/edgar/data/1168054/000110465921122062/tm2129003d1_8k.htm"),
}
OTC = {"FTR": "FTRCQ"}
OHLC = ["open", "high", "low", "close"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load_tape(path, expected_digest):
    if digest(path) != expected_digest:
        raise ValueError(f"{path.name}: tape digest mismatch.")
    return pd.read_csv(path, index_col="session", float_precision="round_trip")


def join_warmup(earlier, later, sessions):
    """Return a one-basis tape when overlap checks establish compatible scales."""
    overlap = [str(label.date()) for label in sessions if OVERLAP <= str(label.date()) < START]
    warmup = [str(label.date()) for label in sessions if str(label.date()) < START]
    if len(overlap) != 5 or not set(warmup).issubset(earlier.index) or not set(overlap).issubset(later.index):
        return None, None
    before, after = earlier.loc[overlap], later.loc[overlap]
    required = OHLC + ["volume", "adj_close"]
    if not (earlier.loc[warmup, required].gt(0).all().all() and after[required].gt(0).all().all()):
        return None, None
    prices = (after[OHLC] / before[OHLC]).to_numpy().ravel()
    factor = float(pd.Series(prices).median())
    adjusted = after["adj_close"] / before["adj_close"]
    adjusted_factor = float(adjusted.median())
    if (abs(prices / factor - 1).max() > .005
        or abs(after["volume"] * factor / before["volume"] - 1).max() > .01
        or abs(adjusted / adjusted_factor - 1).max() > .005):
        return None, None
    prefix = earlier.loc[warmup].copy()
    prefix[OHLC] = prefix[OHLC] * factor
    prefix["volume"] = prefix["volume"] / factor
    prefix["adj_close"] = prefix["adj_close"] * adjusted_factor
    return pd.concat([prefix, later.loc[START:]]), {"ohlc_factor": factor, "adjusted_close_factor": adjusted_factor}


def snapshot_tape(row, training, sessions):
    symbol = row["symbol"]
    vendor = OTC.get(symbol, row["vendor_symbol"])
    terminal, evidence = TERMINATIONS.get(symbol, (TERMINAL.get(symbol, END_EXCLUSIVE), None))
    base = {**row, "validation_vendor": vendor, "request_end_exclusive": terminal, "terminal_evidence": evidence}
    result_path = CACHE / f"{symbol}.json"
    if result_path.exists():
        prior = json.loads(result_path.read_bytes())
        if not prior.get("retryable"):
            if prior.get("bars_csv"):
                load_tape(CACHE / prior["bars_csv"], prior["sha256"])
            return prior
    if terminal <= START:
        return {**base, "status": "terminated_before_validation", "reason": "Original security ended before validation."}

    def download(first):
        raw_dir = CACHE / ("overlap" if first == OVERLAP else "contiguous")
        raw_dir.mkdir(exist_ok=True)
        metadata_path = raw_dir / f"{symbol}.json"
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_bytes())
        else:
            metadata = capture(symbol, raw_dir, first, terminal, vendor_symbol=vendor)
            write_json(metadata_path, metadata)
        return metadata, load_tape(raw_dir / metadata["bars_csv"], metadata["sha256"])

    try:
        joined, basis = None, None
        if training.get("bars_csv"):
            old = load_tape(TRAINING_CACHE / training["bars_csv"], training["sha256"])
            old = old.drop(index=training["invalid_sessions"], errors="ignore")
            metadata, later = download(OVERLAP)
            joined, basis = join_warmup(old, later, sessions)
        if joined is None:
            metadata, joined = download(WARMUP)
            actions = metadata["actions"]
            warmup_source = "contiguous_vendor"
        else:
            actions = [item for item in training["actions"] if WARMUP <= item["session"] < START]
            actions += [item for item in metadata["actions"] if START <= item["session"]]
            warmup_source = "approved_training_cache"
        if symbol in OTC:
            result = {**base, "status": "unavailable", "reason": "Original OTC listing is outside the modeled exchange-opening coverage."}
        else:
            joined.index.name = "session"
            path = CACHE / f"{symbol}.csv"
            temporary = path.with_suffix(".tmp")
            joined.to_csv(temporary, float_format="%.17g")
            temporary.replace(path)
            result = {
                **base, **{key: metadata[key] for key in ("source", "currency", "exchange", "exchange_timezone", "retrieved_at_utc")},
                "status": "saved", "bars_csv": path.name, "sha256": digest(path), "invalid_sessions": metadata["invalid_sessions"],
                "actions": actions, "warmup_source": warmup_source, "overlap_basis": basis,
                "vendor_tape_sha256": metadata["sha256"],
                "training_tape_sha256": training.get("sha256") if basis else None,
            }
    except (YFPricesMissingError, YFTzMissingError, YFRateLimitError, YahooRequestError, RuntimeError) as error:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
        retryable = isinstance(error, (YFRateLimitError, YahooRequestError)) and status_code not in (404, 410)
        result = {**base, "status": "unavailable", "retryable": retryable,
                  "reason": f"{type(error).__name__}: {error}"}
    write_json(result_path, result)
    print(f"{symbol}: {result.get('warmup_source', result.get('reason'))}", flush=True)
    return result


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    manifest = CACHE / "manifest.json"
    if manifest.exists():
        print(f"Using existing snapshot {manifest}")
        return
    universe = json.loads(UNIVERSE.read_bytes())
    training_path = TRAINING_CACHE / "manifest.json"
    training = json.loads(training_path.read_bytes())
    if digest(UNIVERSE) != training["universe_sha256"]:
        raise ValueError("Frozen universe and archived manifest disagree.")
    archive_path = CACHE / "membership.csv"
    archive_hash = universe["sources"][MEMBERSHIP]
    if not archive_path.exists():
        response = requests.get(MEMBERSHIP, timeout=30)
        response.raise_for_status()
        if sha256(response.content).hexdigest() != archive_hash:
            raise ValueError("Membership archive digest mismatch.")
        archive_path.write_bytes(response.content)
    if digest(archive_path) != archive_hash:
        raise ValueError("Membership archive digest mismatch.")
    yf.set_tz_cache_location(str(CACHE / "provider"))
    yf.config.debug.hide_exceptions = False
    # US listing dates use New York time. Seed the isolated provider cache so
    # yfinance need not fetch an unrelated current candle to infer this.
    timezones = yf.cache.get_tz_cache()
    for row in universe["securities"]:
        timezones.store(OTC.get(row["symbol"], row["vendor_symbol"]), "America/New_York")
    by_symbol = {row["symbol"]: row for row in training["securities"]}
    sessions = xcals.get_calendar("XNYS").sessions_in_range(WARMUP, date.fromisoformat(START) - timedelta(days=1))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda row: snapshot_tape(row, by_symbol[row["symbol"]], sessions), universe["securities"]))
    if any(row.get("retryable") for row in results):
        raise SystemExit("Transient download errors recorded. Retry missing tapes before freezing the manifest.")
    write_json(manifest, {
        "phase": "3.4A.3", "start": START, "end": END, "warmup_start": WARMUP,
        "universe_sha256": digest(UNIVERSE), "training_manifest_sha256": digest(training_path),
        "membership_url": MEMBERSHIP, "membership_sha256": archive_hash, "vendor_version": yf.__version__,
        "securities": sorted(results, key=lambda row: row["symbol"]),
    })
    print(f"Saved {manifest}")


if __name__ == "__main__":
    main()
