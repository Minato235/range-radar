from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from market_data import check_history, clean_bars, completed_sessions, load_histories, open_store
from test_range_detection import cycling_bars


class MarketDataTests(unittest.TestCase):
    def test_early_close_and_holiday(self):
        # Black Friday session closes at 13:00 Eastern following Thanksgiving.
        before = completed_sessions(2, pd.Timestamp("2026-11-27 17:59:00Z"))
        at_close = completed_sessions(2, pd.Timestamp("2026-11-27 18:00:00Z"))
        self.assertEqual(before.strftime("%Y-%m-%d").tolist(), ["2026-11-24", "2026-11-25"])
        self.assertEqual(at_close.strftime("%Y-%m-%d").tolist(), ["2026-11-25", "2026-11-27"])

    def test_data_quality_treats_invalid_bars_as_missing(self):
        bars = cycling_bars()
        sessions = bars.index
        bars.loc[sessions[1], "High"] = np.nan
        clean = clean_bars(bars)
        self.assertEqual(check_history(clean, sessions).status, "Incomplete")
        self.assertEqual(check_history(clean.iloc[:-1], sessions).status, "Stale")
        self.assertEqual(check_history(clean.iloc[:0], sessions).status, "Missing")

    def test_cache_reuses_completed_window_and_fetches_next_session_only(self):
        first = cycling_bars()
        sessions = pd.bdate_range(first.index[0], periods=61)
        last_bar = first.iloc[[-1]].set_axis(sessions[-1:])
        with TemporaryDirectory() as folder, closing(open_store(Path(folder) / "cache.sqlite")) as db:
            with patch("market_data.yf.set_tz_cache_location"), patch("market_data.yf.download") as download:
                download.return_value = pd.concat({"TEST": first}, axis=1)
                first_result = dict(load_histories(db, ["TEST"], sessions[:-1]))
                self.assertEqual(first_result["TEST"].status, "Complete")
                dict(load_histories(db, ["TEST"], sessions[:-1]))
                download.assert_called_once()

                download.return_value = pd.concat({"TEST": last_bar}, axis=1)
                next_result = dict(load_histories(db, ["TEST"], sessions[1:]))
                self.assertEqual(next_result["TEST"].status, "Complete")
                self.assertEqual(download.call_args.kwargs["start"], sessions[-1].strftime("%Y-%m-%d"))

    def test_partial_response_cools_down_before_retrying_subset(self):
        bars = cycling_bars()
        with TemporaryDirectory() as folder, closing(open_store(Path(folder) / "cache.sqlite")) as db:
            with patch("market_data.yf.set_tz_cache_location"), patch("market_data.yf.download") as download:
                download.return_value = pd.concat({"TEST": bars.drop(bars.index[12])}, axis=1)
                for _ in range(2):
                    result = dict(load_histories(db, ["TEST"], bars.index))
                    self.assertEqual(result["TEST"].status, "Incomplete")
                download.assert_called_once()
