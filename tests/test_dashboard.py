from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import market_data
from market_data import BarHistory, Member
from test_range_detection import cycling_bars


class DashboardTests(unittest.TestCase):
    def test_scan_chart_statuses_and_persistent_watchlist(self):
        sessions = market_data.completed_sessions(60)
        bars = cycling_bars(sessions)
        alpha, beta = Member("TEST", "Test Company"), Member("MISS", "Missing Company")
        open_store = market_data.open_store
        with TemporaryDirectory() as folder:
            path = Path(folder) / "state.sqlite"
            with (
                patch("market_data.open_store", side_effect=lambda: open_store(path)),
                patch("market_data.load_universe", return_value=([alpha, beta], None)),
                patch("market_data.load_histories", side_effect=lambda *_: iter([
                    (alpha.symbol, BarHistory(bars, "Complete", "")),
                    (beta.symbol, BarHistory(bars.iloc[:0], "Missing", "Missing test bars.")),
                ])),
                patch("market_data.cached_history", return_value=BarHistory(bars, "Complete", "")),
            ):
                app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
                self.assertFalse(app.exception)
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertIn("1 missing", app.warning[0].value)
                self.assertEqual(app.selectbox[0].value, alpha.symbol)
                self.assertEqual(len(app.get("plotly_chart")), 1)
                next(button for button in app.button if button.label == "Add to watchlist").click().run()
                app.radio[0].set_value("Watchlist").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.selectbox[0].value, alpha.symbol)
                self.assertEqual(market_data.read_watchlist(), [alpha])
                next(button for button in app.button if button.label == "Remove from watchlist").click().run()
                self.assertFalse(app.exception)
                self.assertEqual(market_data.read_watchlist(), [])
