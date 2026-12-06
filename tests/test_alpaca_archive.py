from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import pandas as pd

from research.alpaca_archive import Part, download_part, unpack
from research.audit_alpaca_archive import group_bars, minute_labels, planned_calendar, stage_gate


def bar(timestamp):
    return {"t": timestamp, "o": 10, "h": 12, "l": 9, "c": 11, "v": 10, "n": 2, "vw": 11}


class Client:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.cursors = []

    def get(self, endpoint, params):
        self.cursors.append(params.get("page_token"))
        self.assert_sip(params["feed"])
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response

    @staticmethod
    def assert_sip(feed):
        if feed != "sip":
            raise AssertionError("Unexpected feed")


class AlpacaArchiveTests(unittest.TestCase):
    def test_interrupted_page_chain_resumes_and_completed_shards_are_immutable(self):
        part = Part("AAPL", "AAPL", "2020-11-27", "2020-11-28", "1Min")
        first = {"bars": {"AAPL": [bar("2020-11-27T14:30:00Z")]}, "next_page_token": "second"}
        second = {"bars": {"AAPL": [bar("2020-11-27T14:31:00Z")]}, "next_page_token": None}
        with TemporaryDirectory() as workspace:
            directory = Path(workspace)
            with self.assertRaisesRegex(RuntimeError, "simulated"):
                download_part(part, Client([first, RuntimeError("simulated interruption")]), root=directory)
            resume = Client([second])
            result = download_part(part, resume, root=directory)
            self.assertEqual(resume.cursors, ["second"])
            self.assertEqual([page["archived_rows"] for page in result["pages"]], [1, 1])
            self.assertEqual(download_part(part, None, root=directory), result)
            page = part.directory(directory) / result["pages"][0]["file"]
            with page.open("ab") as stream:
                stream.write(b"corruption")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                download_part(part, None, root=directory)

    def test_close_minute_is_counted_separately_and_duplicate_is_rejected(self):
        lo, hi = "2020-11-27T05:00:00Z", "2020-11-28T05:00:00Z"
        times = ("2020-11-27T14:29:00Z", "2020-11-27T14:30:00Z", "2020-11-27T18:00:00Z")
        table, last, boundary = unpack([bar(t) for t in times], None, "1Min", lo, hi)
        self.assertEqual((table.num_rows, last, boundary), (1, times[-1], 1))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            unpack([bar(times[-1])], last, "1Min", lo, hi)

    def test_early_close_derives_a_short_and_incomplete_parent_without_fake_prices(self):
        dates, opens, _, durations = planned_calendar("2020-11-28")
        position = dates.get_loc("2020-11-27")
        start = opens[position]
        rows = pd.DataFrame([bar(None), bar(None)]).drop(columns="t")
        result = group_bars(rows, np.array([position, position]), np.array([0, 209]), opens, durations,
                            np.full(len(dates), 4.0), 240).iloc[0]
        self.assertEqual(result["started_at"], start)
        self.assertEqual(result["completed_at"], start + pd.Timedelta(minutes=210))
        self.assertEqual(result["core_volume"], 20)
        self.assertEqual(result["duration_minutes"], 210)
        self.assertEqual(result["missing_minutes"], 208)
        self.assertTrue(result["partial_duration"])
        self.assertEqual(result["split_adjusted_o"], 2.5)
        self.assertEqual(result["o"], 10)

    def test_known_halt_requires_the_whole_minute_to_lie_inside_the_halt(self):
        rows = minute_labels("2020-03-09", pd.Timestamp("2020-03-09T13:30:00Z"), range(4, 20))
        self.assertEqual([(r["classification"], r["minutes"]) for r in rows],
                         [("unexplained", 1), ("documented_market_halt", 14), ("unexplained", 1)])
        self.assertTrue(stage_gate([], [], {("2020-03-09", offset): 8 for offset in range(10, 15)}))
