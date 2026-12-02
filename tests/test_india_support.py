from datetime import date, timezone
from decimal import Decimal as D
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import exchange_calendars as xcals
import pandas as pd

from backtest_execution import DailyBar
from research.fetch_support_bounce import capture
from support_bounce import build_study, run_support_bounce
from test_backtest_execution import change_bar

XBOM = xcals.get_calendar("XBOM")


def nse_bars(volume=300_000):
    """The synthetic oscillating range from the US tests, on NSE sessions and with NSE-sized volume."""
    bars = []
    for i, label in enumerate(XBOM.sessions_in_range("2020-01-02", "2020-07-01")):
        close = D(str(round(100 - 5 * math.cos(i * 2 * math.pi / 12), 3)))
        opening = D("95.2") if i % 12 == 1 else close + D("0.2")
        if i % 12 == 5:
            opening = D("104.28")
        bars.append(DailyBar(label.date(), opening, close + D("0.6"), close - D("0.6"), close, D(volume)))
    return change_bar(bars, date(2020, 4, 1), low=D(92))


def run(bars, **market):
    return run_support_bounce("SYNTHETIC.NS", bars, start=date(2020, 1, 2), end=date(2020, 7, 1), **market)


class IndiaSupportBounceTests(unittest.TestCase):
    def test_nse_calendar_times_signals_at_the_ist_close_and_entries_at_the_open(self):
        result = run(nse_bars(), calendar_name="XBOM", min_average_volume=200_000)
        comparison = result["comparisons"][1]
        self.assertEqual(result["coverage"]["status"], "complete_calendar_coverage")
        self.assertTrue(all(row.known_at == XBOM.session_close(row.session) for row in comparison["candidates"]))
        decisions = comparison["runs"][0]["entry_decisions"]
        self.assertTrue(decisions)
        self.assertTrue(all(item.known_at == XBOM.session_open(item.scheduled_session) for item in decisions if item.skip_reason is None))
        self.assertGreater(comparison["runs"][0]["metrics"]["fills"], 0)
        # 15:30 IST is 10:00 UTC.
        self.assertEqual(comparison["candidates"][0].known_at.astimezone(timezone.utc).hour, 10)

    def test_the_market_volume_gate_is_explicit_and_the_default_stays_two_million(self):
        bars = nse_bars()
        self.assertGreater(run(bars, calendar_name="XBOM", min_average_volume=200_000)["comparisons"][0]["runs"][0]["metrics"]["signals"], 0)
        self.assertEqual(run(bars, calendar_name="XBOM")["comparisons"][0]["runs"][0]["metrics"]["signals"], 0)

    def test_us_sessions_are_rejected_on_the_nse_calendar(self):
        # February 21, 2020 traded on the NYSE but was an NSE holiday (Mahashivratri).
        holiday = date(2020, 2, 21)
        self.assertFalse(XBOM.is_session(holiday))
        bars = sorted([*nse_bars(), DailyBar(holiday, D(100), D(101), D(99), D(100), D(300_000))], key=lambda bar: bar.session)
        with self.assertRaisesRegex(ValueError, "XBOM session dates"):
            run(bars, calendar_name="XBOM", min_average_volume=200_000)

    def test_manifest_market_settings_reach_the_study_and_ledger(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            lines = ["session,open,high,low,close,volume"] + [
                f"{bar.session},{bar.open},{bar.high},{bar.low},{bar.close},{bar.volume}" for bar in nse_bars()
            ]
            (root / "SYN.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
            (root / "manifest.json").write_text(json.dumps({
                "dataset": "synthetic", "start": "2020-01-02", "end": "2020-07-01", "calendar": "XBOM",
                "currency": "INR", "min_average_volume": 200_000, "benchmark": "BENCH.NS",
                "securities": [{"symbol": "SYN.NS", "bars_csv": "SYN.csv"}],
            }), encoding="utf-8")
            study = build_study(root / "manifest.json")
        self.assertEqual((study["calendar"], study["min_average_volume"], study["currency"], study["benchmark"]),
                         ("XBOM", 200_000, "INR", "BENCH.NS"))
        self.assertGreater(study["symbols"][0]["comparisons"][1]["runs"][0]["metrics"]["fills"], 0)

    def test_muhurat_evening_sessions_are_recorded_and_removed(self):
        sessions = list(XBOM.sessions_in_range("2020-11-09", "2020-11-17"))
        muhurat = pd.Timestamp("2020-11-14")  # Diwali evening session on a Saturday, absent from XBOM.
        index = pd.DatetimeIndex(sorted([*sessions, muhurat])).tz_localize("Asia/Kolkata")
        frame = pd.DataFrame({"Open": 10.0, "High": 11.0, "Low": 9.0, "Close": 10.5, "Volume": 1_000,
                              "Dividends": 0.0, "Stock Splits": 0.0}, index=index)
        ticker = MagicMock(history_metadata={"currency": "INR", "fullExchangeName": "NSE", "exchangeTimezoneName": "Asia/Kolkata"})
        ticker.history.return_value = frame
        with TemporaryDirectory() as folder, patch("research.fetch_support_bounce.yf.Ticker", return_value=ticker):
            entry = capture("TEST.NS", Path(folder), "2020-11-09", "2020-11-18", calendar="XBOM", currency="INR", drop_unscheduled=True)
            saved = pd.read_csv(Path(folder) / "TEST.NS.csv")["session"].tolist()
        self.assertEqual(entry["unscheduled_sessions_removed"], ["2020-11-14"])
        self.assertNotIn("2020-11-14", saved)
        self.assertEqual(entry["valid_sessions"], len(sessions))
        with TemporaryDirectory() as folder, patch("research.fetch_support_bounce.yf.Ticker", return_value=ticker):
            with self.assertRaisesRegex(ValueError, "unexpected Yahoo session labels"):
                capture("TEST.NS", Path(folder), "2020-11-09", "2020-11-18", calendar="XBOM", currency="INR")
