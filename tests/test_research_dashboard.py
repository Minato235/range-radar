from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from api import create_app
from research.publish_dashboard import normalized, storage_row, trade_record
from research_dashboard import initialize


def seed_research_bundle(path):
    opening = normalized(
        {"formation": "60", "cap": "5", "signals": "4", "fills": "2", "skips": "2",
         "win_rate": "0.5", "net_expectancy": "-0.25", "average_realized_r": "-0.10", "profit_factor": "0.80"},
        study="expanded", strategy="support_bounce", execution="opening", cost="baseline",
    )
    limit = {**opening, "execution": "limit", "fills": 3, "skips": 1, "net_expectancy": 0.50}
    reversal = {**opening, "study": "original", "strategy": "reversal", "signals": 0, "fills": 0, "skips": 0,
                "net_expectancy": None, "average_realized_r": None, "win_rate": None, "profit_factor": None}
    entries = [
        ("expanded", "support_bounce", "BMY", "2020-05-12", "win", "profit_target", 5),
        ("expanded", "support_bounce", "BMY", "2020-03-09", "skipped", "open_above_entry_cap", 5),
        ("expanded", "support_bounce", "SLB", "2020-03-02", "loss", "protective_stop", 5),
        ("original", "reversal", "BMY", "2019-08-19", "rejected", "bullish_reversal_filter", None),
    ]
    dates = ["2020-05-11", "2020-05-12", "2020-05-13"]
    figure = {"data": [{"type": "candlestick", "name": "Daily OHLC", "x": dates, "open": [48, 49, 50], "high": [50, 51, 52],
                        "low": [47, 48, 49], "close": [49, 50, 51]}], "layout": {"xaxis": {"rangeslider": {"visible": False}}}}
    sections = {
        "overview": {"coverage": {"frozen": 100, "usable": 83, "unavailable": 17}, "reasons": [item[5] for item in entries],
                     "milestones": [{"id": "3.4A.1", "title": "Support and resistance diagnosis",
                                     "section": "phase-3-4a-1-support-range-diagnosis", "report": True}]},
        "configurations": [opening, limit, reversal],
        "distinct": [{"study": "original", "strategy": "reversal", "execution": "opening", "cost": "baseline",
                      "distinct": 0, "repeated": 0}],
        "uncertainty": [{"formation": 60, "cap": 5, "expectancy_difference": 0.75, "expectancy_low": -0.4, "expectancy_high": 1.9}],
        "verification": [{"suite": "Synthetic fixture", "passed": 1, "skipped": 0, "failed": 0,
                          "verified_at": "2020-12-31T15:00:00-05:00", "evidence": "Placeholder data for browser tests."}],
    }
    with closing(sqlite3.connect(path)) as db, db:
        initialize(db)
        db.executemany("INSERT INTO sections VALUES (?,?)", ((key, json.dumps(value)) for key, value in sections.items()))
        db.execute("INSERT INTO reports VALUES (?,?,?)", ("3.4A.1", "Support and resistance diagnosis", "# Saved synthetic report\n\nFixture content."))
        for case, symbol, outcome in [(6, "BMY", "win"), (20, "SLB", "loss")]:
            sample = {"case": case, "symbol": symbol, "outcome": outcome, "signal": dates[1], "range_quality": 72,
                      "support_touches": 3, "resistance_touches": 4, "net_pnl": 1, "realized_r": 1.5}
            db.execute("INSERT INTO samples VALUES (?,?,?)", (case, json.dumps(sample), json.dumps(figure)))
        for study, strategy, symbol, day, outcome, reason, cap in entries:
            execution = "opening" if cap else None
            row = trade_record(study, symbol, strategy, 60, cap, "baseline" if cap else None, execution, day,
                               outcome=outcome, reason=reason)
            db.execute("INSERT INTO trades (study,strategy,symbol,signal,outcome,reason,execution,formation,cap,cost,value) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)", storage_row(row))


class ResearchDashboardTests(unittest.TestCase):
    def setUp(self):
        self.bundle = Path(self.enterContext(TemporaryDirectory())) / "bundle.sqlite3"
        self.client = self.enterContext(TestClient(create_app(research_path=self.bundle), base_url="http://localhost"))

    def test_missing_bundle_is_nonfatal_and_read_only(self):
        root = self.client.get("/api/research")
        self.assertFalse(root.json()["available"])
        self.assertEqual(self.client.get("/api/research/trades").json()["rows"], [])
        self.assertEqual(self.client.get("/api/research/samples/20").status_code, 404)
        self.assertFalse(self.bundle.exists())
        self.assertEqual(self.client.get("/api/docs").status_code, 200)

    def test_configuration_retains_null_and_zero(self):
        seed_research_bundle(self.bundle)
        self.assertEqual(self.client.get("/api/research").json()["coverage"]["usable"], 83)
        rows = self.client.get("/api/research/table/configurations").json()["rows"]
        self.assertIsNone(rows[-1]["net_expectancy"])
        self.assertEqual(rows[-1]["fills"], 0)
        self.assertEqual(rows[0]["net_expectancy"], -0.25)
        self.assertEqual(self.client.get("/api/research/table/tapes").status_code, 404)

    def test_trade_page_filters_and_validates(self):
        seed_research_bundle(self.bundle)
        filters = {"symbol": "bmy", "study": "expanded", "strategy": "support_bounce", "size": 1}
        first = self.client.get("/api/research/trades", params=filters).json()
        self.assertEqual(first["total"], 2)
        self.assertEqual(first["rows"][0]["outcome"], "win")
        second = self.client.get("/api/research/trades", params={**filters, "page": 2}).json()
        self.assertEqual(second["rows"][0]["reason"], "open_above_entry_cap")
        rejected = self.client.get("/api/research/trades", params={"outcome": "rejected", "end": "2019-12-31"}).json()
        self.assertEqual(rejected["rows"][0]["symbol"], "BMY")
        self.assertEqual(self.client.get("/api/research/trades?start=2020-01-01&end=2019-01-01").status_code, 422)
        self.assertEqual(self.client.get("/api/research/trades?symbol=%27+OR+1%3D1").json()["total"], 0)
        self.assertEqual(self.client.get(f"/api/research/trades/{first['rows'][0]['id']}/chart").status_code, 404)

    def test_visual_review_and_report(self):
        seed_research_bundle(self.bundle)
        rows = self.client.get("/api/research/samples").json()["rows"]
        self.assertEqual([row["symbol"] for row in rows], ["BMY", "SLB"])
        self.assertEqual(self.client.get("/api/research/samples/6").json()["figure"]["data"][0]["type"], "candlestick")
        self.assertEqual(self.client.get("/api/research/reports/3.4A.1").json()["title"], "Support and resistance diagnosis")

    def test_corrupt_bundle_and_out_of_period_signals(self):
        self.bundle.write_text("bad database")
        self.assertFalse(self.client.get("/api/research").json()["available"])
        with self.assertRaises(ValueError):
            trade_record("expanded", "ABC", "support_bounce", 60, 5, "baseline", "opening", "2021-01-02")
