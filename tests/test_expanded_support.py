from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import exchange_calendars as xcals

from research.expanded_support_study import validate_data
from research.fetch_support_bounce import TICKERS
from research.freeze_expanded_universe import UNIVERSE


class ExpandedSupportCoverageTests(unittest.TestCase):
    def test_frozen_names_preserve_originals_and_two_removal_cases_per_year(self):
        rows = json.loads(UNIVERSE.read_bytes())["securities"]
        self.assertEqual(len({row["symbol"] for row in rows}), 100)
        self.assertEqual({row["symbol"] for row in rows if row["cohort"] == "original"}, set(TICKERS) - {"SPY"})
        self.assertEqual(Counter(row["archived_removed"][:4] for row in rows if row["cohort"] == "removal"),
                         Counter({str(year): 2 for year in range(2016, 2021)}))
        cusips = [row["anchor_cusip"][:6] for row in rows if row["anchor_cusip"]]
        self.assertEqual(len(cusips), len(set(cusips)))

    def test_missing_bar_cannot_qualify_as_a_liquidity_window(self):
        calendar = xcals.get_calendar("XNYS")
        dates = calendar.sessions_in_range("2016-01-04", "2016-02-09")
        missing = dates[6].date()
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "CUSIP.csv"
            path.write_text(
                "session,open,high,low,close,volume,adj_close\n"
                + "".join(f"{item.date()},100,101,99,100,3000000,98\n" for item in dates if item.date() != missing),
                encoding="utf-8",
            )
            source = {"symbol": "CUSIP", "sha256": sha256(path.read_bytes()).hexdigest(), "invalid_sessions": [],
                      "request_end_exclusive": "2016-02-10", "actions": []}
            bars, coverage, _ = validate_data(source, path, dates, date(2016, 1, 4), date(2016, 2, 9), date(2016, 1, 4))
        self.assertEqual(coverage["missing_training"], [missing])
        self.assertEqual(coverage["available_training"], len(dates) - 1)
        self.assertEqual(len(bars), len(dates) - 1)
        self.assertEqual(coverage["liquidity_windows"], max(0, len(dates) - 26))
        self.assertEqual(coverage["status"], "partial")

    def test_unavailable_security_is_kept_with_zero_observed_sessions(self):
        calendar = xcals.get_calendar("XNYS")
        sessions = calendar.sessions_in_range("2016-01-04", "2016-01-08")
        bars, coverage, benchmark = validate_data({"reason": "No verified identity"}, None, sessions,
                                                date(2016, 1, 4), date(2016, 1, 8), date(2016, 1, 4))
        self.assertEqual(bars, [])
        self.assertIsNone(benchmark)
        self.assertEqual(coverage["available_training"], 0)
        self.assertEqual(len(coverage["missing_training"]), 5)
        self.assertEqual(coverage["reason"], "No verified identity")
