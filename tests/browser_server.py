"""Serve a real API backed by a temporary seeded cache for Playwright."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api
import market_data
from range_detection import RangeRules
from scan_service import run_market_scan
from test_frontend_api import seed_cached_universe


def delayed_scan(*args):
    time.sleep(1.0)
    return run_market_scan(*args)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="range-radar-browser-") as directory:
        database = Path(directory) / "browser.sqlite3"
        open_store = market_data.open_store
        store = lambda: open_store(database)
        with (
            patch("market_data.open_store", store),
            patch("market_data.yf.download", return_value=None),
            patch("market_data.yf.set_tz_cache_location"),
            patch("api.run_market_scan", delayed_scan),
        ):
            seed_cached_universe(store)
            run_market_scan(RangeRules(), False)
            uvicorn.run(api.create_app(), host="127.0.0.1", port=8015)
