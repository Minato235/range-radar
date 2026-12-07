import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from research_lab import DOCS, research_lab_router


def save_csv(root, name, columns, rows):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


def save_json(root, name, data):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def seed_research_lab(root):
    save_json(root, "alpaca-intraday-archive/stage-1-audit.json", {
        "passed": False, "material_issues": ["Synthetic missing minute."], "securities": [{"symbol": "TEST"}, {"symbol": "SPY"}],
        "warmup_first_session": "2016-01-04", "warmup_last_session": "2016-03-30",
    })
    save_csv(root, "alpaca-intraday-archive/stage-1-symbol-year.csv", (
        "symbol", "year", "observed_minutes", "expected_minutes", "unexplained_minutes", "empty_sessions", "coverage"),
        [("TEST", "2021", 891, 900, 9, 0, .99), ("SPY", "2021", 900, 900, 0, 0, 1), ("TEST", "all", 891, 900, 9, 0, .99)])
    save_json(root, "alpaca-intraday-integrity/integrity.json", {"stage_1_gate_passed": False, "dividends": [], "adjusted_bars_verified": 123})
    save_csv(root, "alpaca-intraday-integrity/gap-bands.csv", ("duration_band", "runs", "missing_minutes"), [("1", 9, 9)])
    save_csv(root, "alpaca-intraday-integrity/usable-opportunities.csv", (
        "symbol", "year", "minutes", "prior_sessions", "nominal_or_daily_slots", "stock_and_spy_prior_and_current_complete"), [
        (symbol, 2021, width, history, 30, eligible + history // 20)
        for symbol in ("TEST", "SPY") for width, eligible in ((15, 21), (60, 9), (240, 3), (390, 2)) for history in (40, 60)
    ])
    save_csv(root, "alpaca-intraday-integrity/potential-path-coverage.csv", (
        "symbol", "year", "holding_cap", "prior_sessions", "eligible_openings", "later_interruption_full_cap", "archive_right_censored"), [
        ("TEST", 2021, 5, history, 15, 3, 2) for history in (40, 60)
    ])
    save_json(root, "research-lab/stage-1-verification.json", [{"suite": "Synthetic verification fixture", "passed": 42, "failed": 0,
        "skipped": 0, "scope": "3.4B.3A", "verified_at": "2026-11-30T15:30:00-05:00", "evidence": "UI fixture"}])
    save_csv(root, "expanded-support-trades.csv", ("formation", "cap", "scenario", "execution", "symbol", "signal", "exit", "realized_r", "net_pnl"), [
        (60, 5, "baseline", "opening", "TEST", "2020-01-03", "2020-01-08", -1, -2),
        (60, 5, "baseline", "opening", "TEST", "2020-01-02", "2020-01-06", 2, 3),
        (60, 5, "baseline", "opening", "TEST", "2020-01-03", "2020-01-08", -.5, -1),
        (60, 5, "baseline", "opening", "TEST", "2020-01-10", "2020-01-11", "", ""),
        (40, 5, "baseline", "opening", "TEST", "2020-01-03", "2020-01-08", 99, 99),
        (60, 5, "baseline", "limit", "TEST", "2020-01-03", "2020-01-08", 98, 98),
    ])
    save_csv(root, "range-integrity-configurations.csv", ("formation", "cap", "arm", "scored_trades", "win_rate"), [
        (60, 5, "baseline", 3, ""), (60, 5, "support_recovery", 2, ".50"), (40, 5, "baseline", 1, ".25"),
    ])
    save_csv(root, "range-integrity-by-year.csv", (
        "signal_year", "formation", "arm", "cap", "scenario", "execution", "signals", "fills",
        "scored_trades", "win_rate", "net_expectancy", "average_realized_r", "profit_factor",
    ), [(2016, 60, "baseline", 5, "baseline", "opening", 5, 3, 2, .5, .25, .125, 2)])
    save_csv(root, "range-integrity-trades.csv", (
        "formation", "arm", "cap", "scenario", "execution", "signal", "net_pnl",
    ), [(60, "baseline", 5, "baseline", "opening", "2016-04-04", 1),
        (60, "baseline", 5, "baseline", "opening", "2016-04-05", -.5),
        (40, "baseline", 5, "baseline", "opening", "2016-04-04", 99)])
    (root / "range-integrity-report.md").write_text("## Saved study report\n\nRecorded synthetic fixture.", encoding="utf-8")
    (root / "range-integrity-review.html").write_text("<!doctype html><title>Saved chart fixture</title>", encoding="utf-8")


class ResearchLabTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        seed_research_lab(self.artifacts)
        app = FastAPI()
        app.include_router(research_lab_router(self.artifacts, DOCS))
        self.client = TestClient(app, base_url="http://localhost")

    def test_catalog_keeps_rejected_studies_and_reads_saved_gate_and_receipt(self):
        catalog = self.client.get("/api/research-lab").json()
        self.assertIn("rejected", [phase["status"] for phase in catalog["phases"]])
        self.assertEqual(catalog["verification"][0]["passed"], 42)
        audit = self.client.get("/api/research-lab/integrity").json()
        self.assertTrue(audit["restricted"])
        self.assertFalse(audit["passed"])
        self.assertEqual(sum(int(row["observed_minutes"]) for row in audit["coverage"]), 1791)
        (self.artifacts / "alpaca-intraday-archive/stage-1-symbol-year.csv").unlink()
        self.assertEqual(self.client.get("/api/research-lab/integrity").json(), {"available": False})

    def test_workspace_annual_reconciles_distinct_source_scopes_without_holdout(self):
        catalog = self.client.get("/api/research-lab/workspace").json()
        phase = next(phase for phase in catalog["phases"] if phase["id"] == "3.4A.2")
        self.assertEqual((phase["strategy"], phase["annual_source"]), ("range_bounce", "range-integrity-by-year.csv"))
        endpoint = "/api/research-lab/annual/3.4A.2"
        response = self.client.get(endpoint, params={"year": 2016}).json()
        self.assertEqual(response["trade_source"], "range-integrity-trades.csv")
        self.assertEqual([response["metrics"][key] for key in ("signals", "wins", "losses", "unresolved")], [5, 1, 1, 1])
        self.assertIsNone(response["metrics"]["mean_holding_sessions"])
        self.assertIsNone(self.client.get(endpoint, params={"year": 2017}).json()["metrics"])
        self.assertEqual(self.client.get(endpoint, params={"year": 2023}).status_code, 422)
        (self.artifacts / "range-integrity-trades.csv").unlink()
        annual = self.client.get(endpoint, params={"year": 2016}).json()
        self.assertIsNone(annual["trade_source"])
        self.assertEqual(annual["metrics"]["win_rate"], .5)
        self.assertNotIn("wins", annual["metrics"])

    def test_table_preserves_undefined_metrics_and_filters_paginate(self):
        endpoint = "/api/research-lab/table/range-integrity-configurations.csv"
        response = self.client.get(endpoint, params={"filters": "formation:60", "size": 1})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["rows"][0]["win_rate"], "")
        self.assertEqual(data["options"]["arm"], ["baseline", "support_recovery"])
        self.assertEqual(self.client.get(endpoint, params={"filters": "noSuchColumn:any"}).status_code, 422)
        self.assertEqual(self.client.get(endpoint, params={"search": "support_"}).json()["total"], 1)

    def test_curve_groups_exit_days_and_uses_one_configuration_without_unscored_rows(self):
        data = self.client.get("/api/research-lab/series/expanded").json()
        self.assertEqual(data["trades"], 3)
        self.assertEqual(data["returns"], [2, -1, -.5])
        self.assertEqual(data["curve"][-1], {"date": "2020-01-08", "cumulative_r": .5, "drawdown_r": -1.5})
        self.assertEqual(data["win_rate"], 1 / 3)

    def test_only_indexed_files_are_served_and_html_is_sandboxed(self):
        (self.root / "outside.csv").write_text("private", encoding="utf-8")
        (self.artifacts / "range-integrity-escape.csv").symlink_to(self.root / "outside.csv")
        (self.artifacts / "research-dashboard.sqlite3").touch()
        for name in ("../outside.csv", "range-integrity-escape.csv", "research-dashboard.sqlite3", ".env"):
            self.assertEqual(self.client.get("/api/research-lab/file/" + name).status_code, 404)
        html = self.client.get("/api/research-lab/file/range-integrity-review.html")
        self.assertEqual(html.status_code, 200)
        self.assertIn("sandbox allow-scripts", html.headers["content-security-policy"])
        self.assertIn("Saved study report", self.client.get("/api/research-lab/report/range-integrity-report.md").json()["markdown"])
