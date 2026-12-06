"""Synthetic publication fixtures. No historical outcome is computed here."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from research.publication import phase4_router


def fixture():
    return {
        "schema_version": 1, "approved": True, "experiment_id": "synthetic-range", "title": "Synthetic range fixture",
        "strategy_version": "fixture-v1",
        "configuration": {"strategy": "range_bounce", "entry": "direct", "stop_atr": 1.0,
                          "target_buffer": "range_width", "planned_r": 2.0, "details": "Synthetic configuration"},
        "manifest": {"id": "fixture", "source": "Synthetic fixture", "sha256": "0" * 64, "coverage": "Synthetic only"},
        "period": {"partition": "training", "start": "2016-01-01", "end": "2017-12-31"},
        "execution_assumptions": ["Synthetic prices"], "limitations": ["Fixture only"], "verification": "reported",
        "annual": [
            {"year": 2016, "basis": "entry_cohort", "executed": 2, "wins": 1, "losses": 0, "unresolved": 1},
            {"year": 2016, "basis": "calendar_realized", "wins": 0, "losses": 0},
            {"year": 2017, "basis": "calendar_realized", "wins": 1, "losses": 0, "expectancy_r": 2.0},
        ],
        "funnel": [{"year": 2016, "stage": "liquid", "unit": "stocks", "accepted": 2, "excluded": 1,
                    "reasons": {"volume_at_or_below_gate": 1}}],
        "selection": [
            {"date": "2016-12-28", "security_id": "synthetic-001", "symbol": "DEMO.A", "stage": "risk", "status": "accepted", "reason": "Fixture accepted"},
            {"date": "2016-12-28", "security_id": "synthetic-002", "symbol": "FAIL", "stage": "liquid", "status": "rejected", "reason": "Volume at gate"},
        ],
        "trades": [{"id": "demo-trade", "security_id": "synthetic-001", "symbol": "DEMO.A", "signal": "2016-12-28", "entry_date": "2016-12-29",
                    "entry": 10.0, "stop": 9.0, "target": 12.0, "planned_r": 2.0, "atr": 0.5,
                    "support": {"bottom": 9.5, "top": 10.0}, "resistance": {"bottom": 12.2, "top": 12.5},
                    "touches": ["2016-12-27"], "status": "closed", "exit_date": "2017-01-03", "exit": 12.0,
                    "realized_r": 2.0, "net_pnl": 2.0, "exit_reason": "Target", "holding_sessions": 3,
                    "explanation": "Synthetic trade carried across year end.", "candles": [
                        {"date": "2016-12-27", "open": 10.2, "high": 10.4, "low": 9.6, "close": 10.1},
                        {"date": "2016-12-28", "open": 10.1, "high": 10.4, "low": 9.8, "close": 10.2},
                        {"date": "2016-12-29", "open": 10.0, "high": 11.0, "low": 9.9, "close": 10.9},
                        {"date": "2017-01-03", "open": 11.3, "high": 12.2, "low": 11.0, "close": 12.1},
                    ]}],
    }


def seed_phase4(root, record=None, partition="training"):
    record = fixture() if record is None else record
    directory = root / "approved-research" / partition
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record['experiment_id']}.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


class Phase4PublicationTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name).resolve()
        app = FastAPI()
        app.include_router(phase4_router(self.root))
        self.client = TestClient(app)

    def test_discovery_and_annual_accounting_preserve_null_and_zero(self):
        self.assertEqual(self.client.get("/phase-4").json(), {"experiments": [], "rejected_receipts": 0})
        seed_phase4(self.root)
        result = self.client.get("/phase-4").json()["experiments"][0]
        self.assertEqual(result["schema_version"], 1)
        self.assertNotIn("trades", result)
        annual = self.client.get("/phase-4/synthetic-range/annual", params={"year": 2016}).json()
        self.assertEqual(annual[0]["unresolved"], 1)
        self.assertEqual(annual[1]["wins"], 0)
        self.assertIsNone(annual[0]["max_drawdown"])

    def test_filters_and_trade_review_keep_cross_year_exit(self):
        seed_phase4(self.root)
        detail = self.client.get("/phase-4/synthetic-range/selection", params={"year": 2016, "symbol": "fail", "status": "rejected"}).json()
        self.assertEqual(detail["total"], 1)
        self.assertEqual(detail["rows"][0]["reason"], "Volume at gate")
        self.assertEqual(detail["funnel"][0]["excluded"], 1)
        row = self.client.get("/phase-4/synthetic-range/trades", params={"year": 2016}).json()["rows"][0]
        self.assertNotIn("candles", row)
        trade = self.client.get("/phase-4/synthetic-range/trades/demo-trade").json()
        self.assertEqual(trade["security_id"], "synthetic-001")
        self.assertEqual(trade["exit_date"], "2017-01-03")
        self.assertEqual(len(trade["candles"]), 4)

    def test_locked_or_invalid_receipts_cannot_be_loaded(self):
        seed_phase4(self.root, partition="holdout")
        self.assertEqual(self.client.get("/phase-4").json(), {"experiments": [], "rejected_receipts": 0})
        self.assertEqual(self.client.get("/phase-4/synthetic-range/trades/demo-trade").status_code, 404)
        result = fixture()
        result["trades"][0]["exit_date"] = "2023-01-03"
        seed_phase4(self.root, result)
        self.assertEqual(self.client.get("/phase-4").json()["rejected_receipts"], 1)
        self.assertEqual(self.client.get("/phase-4/synthetic-range/annual?year=2016").status_code, 404)

    def test_unapproved_or_misleading_portfolio_receipts_are_excluded(self):
        unapproved = fixture()
        unapproved.update(experiment_id="unapproved", approved=False)
        seed_phase4(self.root, unapproved)
        unsupported = fixture()
        unsupported["annual"][0]["max_drawdown"] = 0.1
        seed_phase4(self.root, unsupported)
        self.assertEqual(self.client.get("/phase-4").json(), {"experiments": [], "rejected_receipts": 2})
