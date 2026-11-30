from datetime import date
import unittest

import exchange_calendars as xcals
import pandas as pd

from research.fetch_support_recovery_validation import OHLC, OVERLAP, START, WARMUP, join_warmup
from support_bounce import TRAINING_END, _formation_ledger


class SupportRecoveryValidationTests(unittest.TestCase):
    def test_approved_adapter_keeps_its_training_default(self):
        self.assertEqual(_formation_ledger.__kwdefaults__["partition_end"], TRAINING_END)
        calendar = xcals.get_calendar("XNYS")
        prior = calendar.sessions_in_range("2020-11-01", TRAINING_END)[-30]
        self.assertEqual(calendar.session_offset(calendar.date_to_session(TRAINING_END), -29), prior)
        validation_end = date(2022, 12, 31)
        sessions = calendar.sessions_in_range("2022-10-01", validation_end)
        cutoff = calendar.session_offset(calendar.date_to_session(validation_end, direction="previous"), -29)
        self.assertEqual(cutoff, sessions[-30])

    def test_warmup_join_reconciles_a_constant_share_basis(self):
        calendar = xcals.get_calendar("XNYS")
        warmup = calendar.sessions_in_range(WARMUP, "2020-12-31")
        recent = calendar.sessions_in_range(OVERLAP, "2021-01-05")
        columns = OHLC + ["adj_close", "volume"]
        earlier = pd.DataFrame([[100, 104, 96, 102, 90, 3_000_000]] * len(warmup),
                               index=[str(label.date()) for label in warmup], columns=columns)
        later = pd.DataFrame([[25, 26, 24, 25.5, 21, 12_000_000]] * len(recent),
                             index=[str(label.date()) for label in recent], columns=columns)
        joined, basis = join_warmup(earlier, later, warmup)
        self.assertEqual(basis["ohlc_factor"], .25)
        self.assertEqual(len(joined), len(warmup) + len(later.loc[START:]))
        self.assertTrue(joined.index.is_unique)
        pd.testing.assert_series_equal(joined.loc["2020-12-31"], later.loc["2020-12-31"], check_dtype=False)
        later.loc["2020-12-31", "volume"] *= 1.05
        self.assertEqual(join_warmup(earlier, later, warmup), (None, None))
