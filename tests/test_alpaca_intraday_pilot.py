import unittest

import pandas as pd

from research.alpaca_intraday_pilot import XNYS, core_buckets, grid, query


class AlpacaIntradayPilotTests(unittest.TestCase):
    def test_early_close_excludes_the_boundary_minute_and_flags_an_internal_gap(self):
        opening, closing = XNYS.session_open("2020-11-27"), XNYS.session_close("2020-11-27")
        minute = {"o": 10, "h": 12, "l": 9, "c": 11, "v": 2}
        bars = {stamp: minute for stamp in grid(opening, closing)}
        bars.pop(opening + pd.Timedelta(minutes=5))
        bars[closing] = {**minute, "h": 99, "v": 1000}
        bucket, = core_buckets(bars, opening, closing, 240)
        self.assertEqual(bucket["duration_minutes"], 210)
        self.assertEqual(bucket["observed_minutes"], 209)
        self.assertEqual(bucket["known_at_utc"], closing.isoformat())
        self.assertFalse(bucket["complete"])
        self.assertEqual(bucket["bar"]["h"], 12)
        self.assertEqual(bucket["bar"]["v"], 418)

    def test_full_session_buckets_follow_new_york_time_in_both_seasons(self):
        for day, open_hour in (("2019-04-30", 13), ("2020-11-25", 14)):
            opening, closing = XNYS.session_open(day), XNYS.session_close(day)
            buckets = list(core_buckets({}, opening, closing, 240))
            self.assertEqual(opening.hour, open_hour)
            self.assertEqual([row["duration_minutes"] for row in buckets], [240, 150])
            self.assertEqual(buckets[-1]["known_at_utc"], closing.isoformat())

    def test_query_is_explicitly_sip_and_rejects_holdout_dates(self):
        self.assertEqual(query("2022-12-30")["feed"], "sip")
        with self.assertRaises(ValueError):
            query("2023-01-03")
