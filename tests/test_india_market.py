from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import pandas as pd

from api import create_app
import market_data
from market_data import INDIA, US, completed_sessions, load_universe, market_for, open_store
from test_frontend_api import seed_cached_universe, seed_india_universe


class IndiaMarketDataTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        filename = Path(folder) / "india.sqlite3"
        self.enterContext(patch("market_data.open_store", lambda: open_store(filename)))
        self.enterContext(patch("market_data.yf.set_tz_cache_location"))
        self.filename = filename

    def test_symbols_map_to_their_market(self):
        self.assertIs(market_for("M&M.NS"), INDIA)
        self.assertIs(market_for("BRK-B"), US)

    def test_nse_session_completes_at_the_1530_ist_close(self):
        before = completed_sessions(1, pd.Timestamp("2026-11-30 09:59Z"), market=INDIA)
        after = completed_sessions(1, pd.Timestamp("2026-11-30 10:00Z"), market=INDIA)
        self.assertEqual(before.strftime("%Y-%m-%d").tolist(), ["2026-11-27"])
        self.assertEqual(after.strftime("%Y-%m-%d").tolist(), ["2026-11-30"])

    def test_sessions_after_the_holiday_calendar_come_from_the_reference_index(self):
        traded = pd.DataFrame(
            {"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": 0},
            index=pd.DatetimeIndex(["2027-01-01", "2027-01-04", "2027-01-05"]),
        )
        with patch("market_data.yf.download", return_value=traded) as download:
            # 08:00 UTC on January 5 is before the IST close, so that session is still in progress.
            during = completed_sessions(3, pd.Timestamp("2027-01-05 08:00Z"), market=INDIA)
            after = completed_sessions(3, pd.Timestamp("2027-01-05 11:00Z"), market=INDIA)
        self.assertEqual(download.call_args.args[0], "^NSEI")
        self.assertEqual(during.strftime("%Y-%m-%d").tolist(), ["2026-12-31", "2027-01-01", "2027-01-04"])
        self.assertEqual(after.strftime("%Y-%m-%d").tolist(), ["2027-01-01", "2027-01-04", "2027-01-05"])
        download.assert_called_once()  # The second call reuses the cached reference dates.

    def test_nifty_500_list_keeps_nse_symbols_with_yahoo_suffix(self):
        rows = "\n".join(f"Company {index},Industry,SYM{index},EQ,INE{index:09d}" for index in range(498))
        csv = "Company Name,Industry,Symbol,Series,ISIN Code\n" + rows + "\nMahindra & Mahindra Ltd.,Automobile,M&M,EQ,INE101A01026\nBajaj Auto Ltd.,Automobile,BAJAJ-AUTO,EQ,INE917I01010\n"
        response = MagicMock(text=csv)
        with patch("market_data.requests.get", return_value=response) as get, closing(open_store(self.filename)) as db:
            members, note = load_universe(db, INDIA)
        self.assertIsNone(note)
        self.assertEqual(get.call_args.args[0], market_data.NIFTY_500_URL)
        self.assertEqual(len(members), 500)
        names = {member.symbol: member.name for member in members}
        self.assertEqual(names["M&M.NS"], "Mahindra & Mahindra Ltd.")
        self.assertIn("BAJAJ-AUTO.NS", names)


class IndiaApiTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        filename = Path(folder) / "test.sqlite3"
        store = lambda: open_store(filename)
        self.enterContext(patch("market_data.open_store", store))
        self.download = self.enterContext(patch("market_data.yf.download", return_value=None))
        self.enterContext(patch("market_data.yf.set_tz_cache_location"))
        seed_cached_universe(store)
        seed_india_universe(store)
        self.client = self.enterContext(TestClient(create_app(), base_url="http://localhost"))

    def scan(self, market):
        response = self.client.post("/api/scan", json={"market": market})
        self.assertEqual(response.status_code, 202, response.text)
        deadline = monotonic() + 12
        while monotonic() < deadline:
            job = self.client.get("/api/scan", params={"market": market}).json()
            if job["state"] != "running":
                self.assertEqual(job["state"], "complete", job)
                return
            sleep(0.04)
        self.fail("Scan did not finish")

    def test_markets_keep_separate_scans_defaults_and_currency(self):
        self.scan("us")
        self.scan("in")
        us = self.client.get("/api/bootstrap").json()
        india = self.client.get("/api/bootstrap", params={"market": "in"}).json()
        self.assertEqual(india["market"]["index_name"], "Nifty 500")
        self.assertEqual(india["defaults"]["scan"]["min_average_volume"], INDIA.min_average_volume)
        self.assertEqual(us["defaults"]["scan"]["min_average_volume"], US.min_average_volume)
        self.assertEqual(india["source"]["timezone"], "Asia/Kolkata")
        self.assertEqual([row["symbol"] for row in us["snapshot"]["rows"]].count("ALFA.NS"), 0)
        self.assertEqual({row["symbol"] for row in india["snapshot"]["rows"]}, {"ALFA.NS", "M&M.NS"})
        self.assertNotEqual(us["snapshot"]["id"], india["snapshot"]["id"])
        # Search covers both markets.
        symbols = {member["symbol"] for member in us["symbols"]}
        self.assertTrue({"ALFA", "ALFA.NS", "M&M.NS"} <= symbols)

        analysis = self.client.post("/api/analysis", json={"symbol": "M&M.NS", "snapshot_id": india["snapshot"]["id"]})
        self.assertEqual(analysis.status_code, 200, analysis.text)
        body = analysis.json()
        self.assertEqual(body["source"]["market"], "in")
        self.assertEqual(body["figure"]["layout"]["yaxis"]["tickprefix"], "₹")
        texts = [body["setup"][key] for key in ("reason", "confirmation", "invalidation")] if body["setup"] else []
        self.assertTrue(any("₹" in text for text in texts), texts)
        self.assertFalse(any("$" in text for text in texts), texts)

        us_chart = self.client.post("/api/analysis", json={"symbol": "ALFA"}).json()
        self.assertEqual(us_chart["figure"]["layout"]["yaxis"]["tickprefix"], "$")

    def test_unknown_market_is_rejected(self):
        self.assertEqual(self.client.get("/api/bootstrap", params={"market": "jp"}).status_code, 422)
        self.assertEqual(self.client.post("/api/scan", json={"market": "jp"}).status_code, 422)

    def test_watchlist_accepts_nse_symbols(self):
        response = self.client.put("/api/watchlist/" + "M%26M.NS", json={"watched": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("M&M.NS", [member["symbol"] for member in response.json()])
