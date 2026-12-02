from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from api import create_app
import market_data
from scan_service import snapshot_results
from test_range_detection import cycling_bars
from trade_simulator import simulate_trade


def seed_cached_universe(store):
    sessions = market_data.completed_sessions(60)
    watch = cycling_bars(sessions)
    wait = watch.copy()
    wait.iloc[-1, :4] = [102, 103, 101, 102]
    reject = watch.copy()
    reject["Volume"] = 500_000
    candidates = {"ALFA": ("Alpha Industries", watch), "BETA": ("Beta Systems", wait), "GAMA": ("Gamma Labs", reject)}
    with closing(store()) as db, db:
        market_data._put(db, "sp500", json.dumps([[symbol, name] for symbol, (name, _) in candidates.items()]))
        for symbol, (_, bars) in candidates.items():
            market_data._put(db, "bars:" + symbol, bars.to_json(orient="split", date_format="iso", double_precision=15))
    return sessions


def seed_india_universe(store):
    """Seed a small Nifty 500 stand-in on NSE sessions, including a symbol with "&"."""
    sessions = market_data.completed_sessions(60, market=market_data.INDIA)
    watch = cycling_bars(sessions)
    watch["Volume"] = 300_000
    candidates = {"ALFA.NS": ("Alfa India Ltd.", watch), "M&M.NS": ("Mahindra & Mahindra Ltd.", watch.copy())}
    with closing(store()) as db, db:
        market_data._put(db, market_data.INDIA.universe_key, json.dumps([[symbol, name] for symbol, (name, _) in candidates.items()]))
        for symbol, (_, bars) in candidates.items():
            market_data._put(db, "bars:" + symbol, bars.to_json(orient="split", date_format="iso", double_precision=15))
    return sessions


class FrontendApiTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        filename = Path(folder) / "test.sqlite3"
        open_store = market_data.open_store
        self.store = lambda: open_store(filename)
        self.enterContext(patch("market_data.open_store", self.store))
        self.download = self.enterContext(patch("market_data.yf.download", return_value=None))
        self.enterContext(patch("market_data.yf.set_tz_cache_location"))
        self.sessions = seed_cached_universe(self.store)
        self.client = self.enterContext(TestClient(create_app(), base_url="http://localhost"))

    def wait_for_scan(self, expected="complete", refresh=False):
        response = self.client.post("/api/scan", json={"refresh": refresh})
        self.assertEqual(response.status_code, 202, response.text)
        deadline = monotonic() + 12
        while monotonic() < deadline:
            job = self.client.get("/api/scan").json()
            if job["state"] != "running":
                self.assertEqual(job["state"], expected, job)
                return job
            sleep(0.04)
        self.fail("Scan did not finish")

    def test_scan_restores_exact_result_after_recreating_app_and_downloads_no_bars(self):
        initial = self.client.get("/api/bootstrap").json()
        self.assertIsNone(initial["snapshot"])
        self.assertEqual([member["symbol"] for member in initial["symbols"]], ["ALFA", "BETA", "GAMA"])
        self.wait_for_scan()
        saved = self.client.get("/api/bootstrap").json()
        self.assertEqual(saved["source"]["source"], "Cached")
        self.assertEqual(saved["source"]["freshness"], "Current")
        self.assertEqual(
            {row["symbol"]: row["status"] for row in saved["snapshot"]["rows"]},
            {"ALFA": "Watch", "BETA": "Wait", "GAMA": "Reject"},
        )
        with TestClient(create_app(), base_url="http://localhost") as restarted:
            self.assertEqual(restarted.get("/api/bootstrap").json()["snapshot"], saved["snapshot"])
        self.download.assert_not_called()

    def test_api_and_streamlit_show_equivalent_rankings(self):
        self.wait_for_scan()
        expected = self.client.get("/api/bootstrap").json()["snapshot"]["rows"]
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        self.assertFalse(app.exception)
        app.multiselect[0].set_value(["Watch", "Wait", "Reject"]).run()
        self.assertFalse(app.exception)
        actual = app.dataframe[0].value.to_dict(orient="records")
        for row, frontend in zip(actual, expected, strict=True):
            self.assertEqual(row["Symbol"], frontend["symbol"])
            self.assertEqual(row["Status"], frontend["status"])
            if frontend["rank"] is not None:
                self.assertEqual(row["Rank"], frontend["rank"])
                self.assertEqual(row["Quality"], frontend["quality"])
        self.download.assert_not_called()

    def test_failed_refresh_preserves_snapshot_and_prices(self):
        self.wait_for_scan()
        first = self.client.get("/api/bootstrap").json()["snapshot"]
        history = snapshot_results().results[0].history.bars
        job = self.wait_for_scan(expected="failed", refresh=True)
        self.assertIn("no valid price bars", job["message"])
        self.assertEqual(self.client.get("/api/bootstrap").json()["snapshot"], first)
        self.assertTrue(history.equals(snapshot_results().results[0].history.bars))
        self.download.assert_called_once()

    def test_analysis_replays_only_past_candles_and_keeps_plotly_levels(self):
        self.wait_for_scan()
        saved = self.client.get("/api/bootstrap").json()["snapshot"]
        response = self.client.post("/api/analysis", json={"symbol": "ALFA", "snapshot_id": saved["id"]})
        self.assertEqual(response.status_code, 200, response.text[:300])
        latest = response.json()
        self.assertEqual(latest["row"]["coverage"], "Complete")
        self.assertEqual([trace["type"] for trace in latest["figure"]["data"][:2]], ["candlestick", "bar"])
        self.assertEqual(latest["setup"]["status"], "Watch")
        shapes = latest["figure"]["layout"]["shapes"]
        lines = {shape["name"].split(" ")[1]: shape["y0"] for shape in shapes if shape["name"].startswith("Hyp. ") and shape["type"] == "line"}
        for level in ("entry", "target", "stop"):
            self.assertEqual(lines[level], latest["setup"]["levels"][level])
        as_of = self.sessions[-4].date().isoformat()
        historical = self.client.post("/api/analysis", json={"symbol": "ALFA", "as_of": as_of}).json()
        self.assertEqual(historical["as_of"], as_of)
        self.assertTrue(all(date[:10] <= as_of for date in historical["figure"]["data"][0]["x"]))
        self.assertEqual(self.client.post("/api/analysis", json={"symbol": "ALFA", "as_of": "1900-01-01"}).status_code, 422)
        self.download.assert_not_called()

    def test_simulator_and_shared_watchlist_agree_with_python(self):
        prices = {"entry": "101", "target": "110", "stop": "98", "budget": "1000"}
        response = self.client.post("/api/simulator", json=prices)
        self.assertEqual(response.status_code, 200)
        expected = {key: str(value) if key != "shares" else value for key, value in asdict(simulate_trade(**prices)).items()}
        self.assertEqual(response.json(), expected)
        self.assertEqual(self.client.post("/api/simulator", json={**prices, "target": "80"}).status_code, 422)
        watched = self.client.put("/api/watchlist/ALFA", json={"watched": True})
        self.assertEqual(watched.json(), [{"symbol": "ALFA", "name": "Alpha Industries"}])
        self.assertEqual(market_data.read_watchlist()[0].symbol, "ALFA")
        self.assertEqual(self.client.put("/api/watchlist/ALFA", json={"watched": False}).json(), [])

    def test_settings_and_docs_are_served_without_network(self):
        self.assertEqual(self.client.post("/api/scan", json={"rules": {"min_width_pct": 60}}).status_code, 422)
        self.assertEqual(self.client.post("/api/scan", json={"rules": {"support_review_sessions": 2}}).status_code, 422)
        self.assertEqual(self.client.post("/api/scan", json={}, headers={"Origin": "https://example.org"}).status_code, 403)
        docs = self.client.get("/api/docs").json()
        self.assertIn("rounded 0–100", docs["glossary"]["sections"]["range-quality"]["definition"])
        self.assertIn("?learn=", docs["glossary"]["markdown"])
        self.download.assert_not_called()
