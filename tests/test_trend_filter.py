from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

import exchange_calendars as xcals

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))

from report_trend_filter import decision
from research.trend_filter_study import RECENT_SESSIONS, benchmark_trend, passes, resistance_age, run_study
from support_bounce import build_study, write_study
from test_support_bounce import synthetic_training_bars


def write_csv(path, rows):
    path.write_text("session,open,high,low,close,volume\n" + "".join(
        f"{day},{price},{price},{price},{price},{volume}\n" for day, price, volume in rows), encoding="utf-8")
    return sha256(path.read_bytes()).hexdigest()


class TrendFilterTests(unittest.TestCase):
    def test_trend_needs_200_closes_and_compares_the_close_with_its_average(self):
        sessions = xcals.get_calendar("XNYS").sessions_in_range("2019-01-02", "2020-06-30")
        # A rise for 250 sessions, then a steady fall that takes the close below its 200-session average.
        prices = [100 + i if i < 250 else 349 - (i - 250) for i in range(len(sessions))]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "SPY.csv"
            write_csv(path, [(day.date(), price, 1) for day, price in zip(sessions, prices)])
            trend = benchmark_trend(path)
        self.assertNotIn(sessions[198].date(), trend)
        self.assertTrue(trend[sessions[199].date()])
        self.assertFalse(trend[sessions[-1].date()])

    def test_resistance_age_counts_back_from_the_signal_bar(self):
        metrics = SimpleNamespace(resistance=SimpleNamespace(touches=(10, 45)))
        self.assertEqual(resistance_age(metrics, 60), 14)
        self.assertTrue(passes({"trend_up": None, "resistance_age": RECENT_SESSIONS - 1}, ("recency",)))
        self.assertFalse(passes({"trend_up": None, "resistance_age": RECENT_SESSIONS}, ("recency",)))
        self.assertFalse(passes({"trend_up": None, "resistance_age": 0}, ("trend",)))
        self.assertTrue(passes({"trend_up": True, "resistance_age": 99}, ()))

    def test_no_filter_arm_reproduces_the_approved_ledger_and_filters_only_remove_signals(self):
        bars = synthetic_training_bars()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "SYN.csv").write_text("session,open,high,low,close,volume\n" + "".join(
                f"{bar.session},{bar.open},{bar.high},{bar.low},{bar.close},{bar.volume}\n" for bar in bars), encoding="utf-8")
            digest = sha256((root / "SYN.csv").read_bytes()).hexdigest()
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({
                "dataset": "synthetic", "start": "2016-01-01", "end": "2020-12-31", "warmup_start": "2015-08-03",
                "securities": [{"symbol": "SYN", "bars_csv": "SYN.csv", "sha256": digest}],
            }), encoding="utf-8")
            approved = root / "approved.json"
            write_study(build_study(manifest), approved)
            # A falling benchmark is below its average on every signal day.
            sessions = xcals.get_calendar("XNYS").sessions_in_range("2019-01-02", "2020-12-31")
            spy = write_csv(root / "SPY.csv", [(day.date(), 1000 - i, 1) for i, day in enumerate(sessions)])
            benchmarks = root / "benchmarks.json"
            benchmarks.write_text(json.dumps({"securities": [
                {"symbol": "SPY", "bars_csv": "SPY.csv", "sha256": spy, "calendar": "XNYS"},
            ]}), encoding="utf-8")
            study = run_study(manifest, benchmarks, approved)
        comparison = study["symbols"][0]["comparisons"][1]
        signals = {arm: runs[0]["metrics"]["signals"] for arm, runs in comparison["arms"].items()}
        self.assertGreater(signals["none"], 0)
        self.assertEqual(signals["trend"], 0)
        self.assertEqual(signals["both"], 0)
        self.assertLessEqual(signals["recency"], signals["none"])
        self.assertEqual(signals["recency"], sum(row["resistance_age"] < RECENT_SESSIONS for row in comparison["signals"]))

    def test_decision_requires_ten_better_cells_in_both_markets_and_a_positive_reference(self):
        cells = [(formation, cap) for formation in (40, 60) for cap in (3, 5, 7, 10, 15, 21)]

        def rows(market, arm_r):
            return [{"market": market, "arm": arm, "formation": f, "cap": c, "average_realized_r": value}
                    for arm, value in arm_r.items() for f, c in cells]

        passing = rows("us", {"none": -0.1, "trend": 0.2, "recency": 0.2, "both": -0.2}) + \
            rows("india", {"none": -0.1, "trend": 0.1, "recency": -0.05, "both": 0.3})
        result = {row["arm"]: row["passed"] for row in decision(passing)}
        self.assertEqual(result, {"trend": True, "recency": False, "both": False})
