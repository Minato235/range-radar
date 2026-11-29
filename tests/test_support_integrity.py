from dataclasses import replace
import unittest

import pandas as pd

from range_detection import RangeRules, Zone, assess_range, controlling_support, review_support
from test_range_detection import cycling_bars
from test_trade_setups import append_session
from trade_setups import SetupRules, analyze_setups


def prices(closes, lows=None):
    return pd.DataFrame(
        {"Close": closes, "Low": closes if lows is None else lows},
        index=pd.bdate_range("2026-01-05", periods=len(closes)),
    )


class SupportIntegrityTests(unittest.TestCase):
    def test_wick_only_does_not_break_support(self):
        review = review_support(prices([95, 94], [92, 93]), Zone(95, 1, ()), RangeRules())
        self.assertEqual(review.state, "Intact")
        self.assertEqual((review.wick_violations, review.closing_breaks), (2, 0))
        self.assertFalse(review.blocks_entry)

    def test_reclaim_requires_consecutive_completed_closes_above_top(self):
        zone = Zone(95, 1, ())
        bars = prices([95, 93, 96, 95.5, 96.25, 96])
        rules = RangeRules()
        states = [review_support(bars.iloc[:end], zone, rules) for end in range(2, len(bars) + 1)]
        self.assertEqual([state.state for state in states], [
            "Broken", "Reclaim pending", "Broken", "Reclaim pending", "Reclaimed",
        ])
        self.assertTrue(all(state.blocks_entry for state in states[:-1]))
        self.assertEqual(states[-1].last_break, bars.index[1])
        one_close = replace(rules, reclaim_confirmation_closes=1)
        self.assertEqual(review_support(bars.iloc[:3], zone, one_close).state, "Reclaimed")
        after_new_break = prices([93, 96, 96.25, 93.75, 96])
        self.assertEqual(review_support(after_new_break, zone, rules).state, "Reclaim pending")

    def test_lower_refit_cannot_hide_previous_support_break(self):
        rules = RangeRules()
        bars = prices([97, 93, 95, 96])
        selected = review_support(bars, Zone(93, 1, ()), rules)
        historical = review_support(bars, Zone(95, 1, ()), rules, reference="Pre-review range")
        self.assertEqual(selected.state, "Intact")
        self.assertEqual(historical.state, "Reclaim pending")
        self.assertIs(controlling_support(selected, historical), historical)

    def test_broken_then_reclaimed_range_never_watches_before_confirmation(self):
        base = cycling_bars(pd.bdate_range("2026-01-05", periods=80))
        broken = append_session(base, 92, 91.9, 92.5)
        pending = append_session(broken, 96.5, 95.6, 96.8)
        recovered = append_session(pending, 96.6, 96.1, 96.9)
        for bars, state in ((broken, "Broken"), (pending, "Reclaim pending")):
            with self.subTest(state=state):
                assessment = assess_range(bars)
                self.assertEqual((assessment.status, assessment.support_review.state), ("Reject", state))
                self.assertGreaterEqual(assessment.metrics.quality, RangeRules().min_quality)
                snapshot = analyze_setups(recovered, as_of=bars.index[-1]).current
                self.assertEqual(snapshot.status, "Reject")
                self.assertIsNone(snapshot.levels)
        assessment = assess_range(recovered)
        self.assertEqual((assessment.status, assessment.support_review.state), ("Watch", "Reclaimed"))
        setup = analyze_setups(recovered).current
        self.assertEqual((setup.pattern, setup.status), ("Reclaimed support", "Watch"))
        self.assertGreaterEqual(setup.levels.entry_low, setup.support_review.zone.high)

    def test_quality_breakdown_matches_score_and_auto_plan_gate_is_separate(self):
        bars = cycling_bars()
        metrics = assess_range(bars).metrics
        score = metrics.score_breakdown
        self.assertEqual((score.containment, score.alternations, score.balanced_touches), (40, 25, 15))
        self.assertAlmostEqual(score.trend, 20 * (1 - metrics.trend_ratio))
        self.assertEqual(round(score.raw_total), metrics.quality)

        configured = analyze_setups(
            bars, rules=replace(SetupRules(), entry_band_position_pct=25, range_target_zone_pct=100),
        ).current
        plan = configured.levels
        self.assertAlmostEqual(plan.entry, plan.entry_low + (plan.entry_high - plan.entry_low) * 0.25)
        self.assertEqual(plan.target, configured.metrics.resistance.high)
        self.assertAlmostEqual(plan.reward_to_risk, (plan.target - plan.entry) / (plan.entry - plan.stop))
        rejected = analyze_setups(
            bars, rules=replace(SetupRules(), stop_buffer_pct=80, min_reward_to_risk=5),
        ).current
        self.assertEqual(rejected.status, "Reject")
        self.assertIn("reward-to-risk", rejected.confirmation)
        self.assertIsNone(rejected.levels)
