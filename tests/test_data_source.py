from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from app import evaluate
from market_data import (
    BarHistory, Member, cached_history, completed_sessions, latest_cached_download,
    load_histories, open_store,
)
from range_detection import RangeRules
from test_range_detection import cycling_bars


class DataSourceTests(unittest.TestCase):
    def test_provenance_tracks_used_bars_and_ignores_failed_attempts(self):
        bars = cycling_bars()
        sessions = bars.index
        with TemporaryDirectory() as folder, closing(open_store(Path(folder) / "data.sqlite3")) as db:
            with patch("market_data.yf.set_tz_cache_location"), patch("market_data.yf.download") as download:
                download.return_value = pd.DataFrame()
                missing = dict(load_histories(db, ["MISS"], sessions))["MISS"]
                self.assertEqual(missing.downloaded_sessions, 0)
                self.assertIsNone(latest_cached_download(db))

                download.return_value = pd.concat({"TEST": bars.iloc[:-1]}, axis=1)
                first = dict(load_histories(db, ["TEST"], sessions[:-1]))["TEST"]
                self.assertEqual(first.downloaded_sessions, len(sessions) - 1)
                download.return_value = pd.concat({"TEST": bars.iloc[-1:]}, axis=1)
                mixed = dict(load_histories(db, ["TEST"], sessions))["TEST"]
                self.assertEqual(mixed.status, "Complete")
                self.assertEqual(mixed.downloaded_sessions, 1)
                self.assertEqual(mixed.last_download_at, latest_cached_download(db))

                reused = dict(load_histories(db, ["TEST"], sessions))["TEST"]
                self.assertEqual(reused.downloaded_sessions, 0)
                self.assertEqual(reused.last_download_at, mixed.last_download_at)
                self.assertEqual(cached_history(db, "TEST", sessions).last_download_at, mixed.last_download_at)
                self.assertEqual(download.call_count, 3)

    def test_dashboard_labels_cache_use_and_freshness_separately(self):
        app_path = str(Path(__file__).resolve().parents[1] / "app.py")
        sessions = completed_sessions(60)
        bars = cycling_bars(sessions)
        member, rules = Member("TEST", "Test Company"), RangeRules()
        when = pd.Timestamp("2026-11-29 16:30:00Z").timestamp()

        with patch("market_data.read_watchlist", return_value=[]):
            for downloaded, session, labels in (
                (0, sessions[-1], ("Cached", "Freshness Current")),
                (1, sessions[-1], ("Mixed (fresh + cached)", "Freshness Current")),
                (len(bars), sessions[-1], ("Freshly downloaded", "Freshness Current")),
                (0, sessions[-2], ("Cached", "Freshness Stale scan")),
            ):
                with self.subTest(downloaded=downloaded, session=session):
                    app = AppTest.from_file(app_path)
                    history = BarHistory(bars, "Complete", "", downloaded, when)
                    app.session_state["scan"] = ([evaluate(member, history, rules)], session, rules, None)
                    app.run()
                    self.assertFalse(app.exception)
                    indicator = next(item.value for item in app.caption if "Last successful download" in item.value)
                    for label in (*labels, "Yahoo Finance", "Latest market session", "2026-11-29 11:30 EST"):
                        self.assertIn(label, indicator)

    def test_weekend_and_holiday_keep_the_last_closed_session(self):
        for moment, expected in (
            ("2026-11-26 16:00:00", "2026-11-25"),
            ("2026-11-27 12:59:59", "2026-11-25"),
            ("2026-11-27 13:00:00", "2026-11-27"),
            ("2026-11-28 16:00:00", "2026-11-27"),
            ("2026-11-29 11:48:00", "2026-11-27"),
        ):
            with self.subTest(moment=moment):
                now = pd.Timestamp(moment, tz="America/New_York")
                self.assertEqual(completed_sessions(1, now)[-1].strftime("%Y-%m-%d"), expected)
