from decimal import Decimal
import unittest

import pandas as pd

from research.intraday_eligibility import (
    Eligibility, RecordedLong, assess_long_path, candle_coverage, eligible_history, eligible_open,
    minute_grid, summarize_ledger,
)


def timestamp(wall):
    return pd.Timestamp(wall, tz="America/New_York").tz_convert("UTC")


def tape(*values):
    rows = [{"t": timestamp(wall), "o": open_, "h": high, "l": low, "c": open_, "v": 10, "n": 2}
            for wall, open_, high, low in values]
    return pd.DataFrame(rows).set_index("t")


def position(at, identifier="entry"):
    return RecordedLong(identifier, timestamp(at), Decimal(100), Decimal(95), Decimal(110))


class IntradayEligibilityTests(unittest.TestCase):
    def test_empty_and_partial_buckets_are_retained_without_prices(self):
        raw = tape(("2020-11-27 09:30", 100, 102, 98))
        minutes = minute_grid(raw, "2020-11-28", start="2020-11-27")
        candles = candle_coverage(minutes, 60)
        self.assertEqual(list(candles.duration_minutes), [60, 60, 60, 30])
        self.assertEqual(list(candles.observed_minutes), [1, 0, 0, 0])
        self.assertEqual(set(candles.eligibility), {Eligibility.INCOMPLETE})
        self.assertTrue(pd.isna(minutes.at[timestamp("2020-11-27 09:31"), "o"]))
        for status in (Eligibility.QUARANTINED, Eligibility.UNAVAILABLE):
            unavailable = minute_grid(raw.iloc[0:0], "2020-11-28", start="2020-11-27", symbol_status=status)
            self.assertEqual(set(candle_coverage(unavailable, 60, status).eligibility), {status})

    def test_history_requires_completed_contiguous_slots_and_uses_no_future_gap(self):
        day = "2021-01-04"
        raw = tape(*[(f"{day} 09:{minute:02}", 100, 102, 98) for minute in range(30, 45)],
                   (f"{day} 09:45", 100, 102, 98))
        minutes = minute_grid(raw, "2021-01-05", start=day)
        grid = candle_coverage(minutes, 15)
        open_ = timestamp(f"{day} 09:45")
        self.assertFalse(eligible_history(grid, as_of=open_ - pd.Timedelta(seconds=1), required_count=1))
        self.assertTrue(eligible_history(grid, as_of=open_, required_count=1))
        self.assertFalse(eligible_history(grid, as_of=open_, required_count=2))
        self.assertFalse(eligible_history(grid, as_of=timestamp(f"{day} 10:00"), required_count=1))
        self.assertTrue(eligible_open(minutes, information_available_at=open_, opens_at=open_))
        self.assertFalse(eligible_open(minutes, information_available_at=open_, opens_at=open_ - pd.Timedelta(minutes=1)))

    def test_unknown_gap_retains_position_and_does_not_credit_later_target(self):
        start = "2021-01-04 09:30"
        raw = tape((start, 100, 102, 98), ("2021-01-04 09:32", 93, 112, 92))
        minute = minute_grid(raw, "2021-01-05", start="2021-01-04")
        entered = position(start)
        pending = assess_long_path(entered, minute, cap_close=timestamp("2021-01-04 09:33"))
        self.assertEqual(pending.position, entered)
        self.assertIsNone(pending.net_r)
        self.assertIsNone(pending.exit_price_entry_basis)
        self.assertEqual(pending.first_unexplained_at, timestamp("2021-01-04 09:31"))
        self.assertTrue(pending.position_open_at(timestamp("2021-01-05 10:00")))
        self.assertLess(pending.sensitivity_r["stop_or_adverse_reopen_stress_r"], Decimal(-1))
        settled = assess_long_path(position(start, "settled"), minute, cap_close=timestamp("2021-01-04 09:31"))
        summary = summarize_ledger([pending, settled])
        self.assertEqual((summary["entries"], summary["unresolved"]), (2, 1))
        self.assertEqual(summary["mean_net_r_by_scenario"]["target_scenario_r"], (2 + settled.net_r) / 2)

    def test_documented_halt_blocks_transition_and_uses_adverse_reopen_open(self):
        start = "2020-03-09 09:33"
        raw = tape((start, 100, 102, 98), ("2020-03-09 09:34", 100, 120, 90),
                   ("2020-03-09 09:49", 100, 120, 90), ("2020-03-09 09:50", 90, 110, 89))
        minute = minute_grid(raw, "2020-03-10", start="2020-03-09")
        for wall in ("09:34", "09:40", "09:49"):
            at = timestamp(f"2020-03-09 {wall}")
            self.assertFalse(eligible_open(minute, information_available_at=timestamp(start), opens_at=at))
        outcome = assess_long_path(position(start), minute, cap_close=timestamp("2020-03-09 09:51"))
        self.assertEqual(outcome.known_at, timestamp("2020-03-09 09:50"))
        self.assertEqual(outcome.exit_price_entry_basis, Decimal("89.955"))
        self.assertFalse(outcome.position_open_at(timestamp("2020-03-09 09:50")))
        self.assertTrue(outcome.position_open_at(timestamp("2020-03-09 09:49")))
        capped = assess_long_path(position(start), minute, cap_close=timestamp("2020-03-09 09:46"))
        self.assertEqual(capped.status, "unresolved")
        self.assertEqual(capped.reason, "documented_halt_at_cap")
        self.assertIsNone(capped.first_unexplained_at)

    def test_favorable_reopen_does_not_earn_target_credit_and_splits_preserve_levels(self):
        start = "2020-03-09 09:33"
        raw = tape((start, 100, 102, 98), ("2020-03-09 09:50", 112, 115, 109),
                   ("2020-03-09 09:51", 105, 110, 103))
        minute = minute_grid(raw, "2020-03-10", start="2020-03-09")
        reopened = assess_long_path(position(start), minute, cap_close=timestamp("2020-03-09 09:52"))
        self.assertEqual(reopened.known_at, timestamp("2020-03-09 09:52"))
        self.assertEqual(reopened.exit_price_entry_basis, Decimal("104.9475"))
        before = "2020-08-28 15:59"
        raw = tape((before, 100, 102, 98), ("2020-08-31 09:30", 25, 26, 24.5))
        minute = minute_grid(raw, "2020-09-01", start="2020-08-28", splits={"2020-08-31": 4})
        split = assess_long_path(position(before), minute, cap_close=timestamp("2020-08-31 09:31"))
        self.assertEqual(split.exit_price_entry_basis, Decimal("99.9500"))
