from dataclasses import replace
import unittest

import pandas as pd

from charts import ChartLayers, RISK_COLOR, TARGET_COLOR, price_chart
from range_detection import RangeRules, assess_range
from test_range_detection import cycling_bars
from trade_setups import SetupRules, analyze_setups


def append_session(bars, close, low, high, volume=5_000_000):
    date = bars.index[-1] + pd.offsets.BDay()
    row = pd.DataFrame([[close, high, low, close, volume]], columns=bars.columns, index=[date])
    return pd.concat([bars, row])


def example():
    base = cycling_bars()
    reference = assess_range(base, RangeRules(lookback=40)).metrics
    res = reference.resistance
    width = res.center - reference.support.center
    close = res.high + width * 0.07
    breakout = append_session(base, close, close - 0.05, close + 0.15)
    recovery = res.high + width * 0.02
    retest = append_session(breakout, recovery, res.center, recovery + 0.15)
    invalid = append_session(retest, res.low - 0.5, res.low - 0.75, res.low + 0.1)
    return base, breakout, retest, invalid, reference


class SetupTests(unittest.TestCase):
    def test_range_at_support_watch_and_levels_are_ordered(self):
        setup = analyze_setups(cycling_bars()).current
        self.assertEqual((setup.pattern, setup.status), ("Range-bound", "Watch"))
        levels = setup.levels
        self.assertLess(levels.stop, levels.invalidation)
        self.assertEqual(levels.invalidation, levels.entry_low)
        self.assertLess(levels.entry_high, levels.target)

    def test_breakout_freezes_range_then_retest_recovers_and_invalidates(self):
        _, breakout, retest, invalid, reference = example()
        initial = analyze_setups(breakout)
        self.assertEqual((initial.current.pattern, initial.current.status), ("Breakout", "Wait"))
        self.assertEqual(initial.current.metrics, reference)
        self.assertEqual(initial.events[-1].date, breakout.index[-1])
        setup = analyze_setups(retest).current
        self.assertEqual((setup.pattern, setup.status), ("Pullback", "Watch"))
        self.assertEqual(setup.levels.invalidation, reference.resistance.low)
        rejected = analyze_setups(invalid)
        self.assertEqual((rejected.current.pattern, rejected.current.status), ("Invalidation", "Reject"))
        self.assertIsNone(rejected.current.levels)
        chart = price_chart(invalid, rejected.current.metrics, analysis=rejected)
        self.assertTrue(any(
            shape.y0 == reference.resistance.low and shape.line.color == RISK_COLOR and shape.line.dash == "dot"
            for shape in chart.layout.shapes
        ))

    def test_breakout_volume_and_wick_gates(self):
        base, breakout, _, _, reference = example()
        low_volume = breakout.copy()
        low_volume.loc[low_volume.index[-1], "Volume"] = 3_749_999
        wick = append_session(base, reference.resistance.high - 0.1, reference.resistance.center, reference.resistance.high + 1)
        for bars in (low_volume, wick):
            with self.subTest(close=bars.Close.iloc[-1], volume=bars.Volume.iloc[-1]):
                analysis = analyze_setups(bars)
                self.assertEqual((analysis.current.pattern, analysis.current.status), ("Breakout", "Reject"))
                self.assertIn("did not confirm", analysis.current.reason)
                self.assertFalse(any(event.date == bars.index[-1] for event in analysis.events))
                self.assertIsNone(analysis.current.levels)
        at_volume = breakout.copy()
        at_volume.loc[at_volume.index[-1], "Volume"] = 3_750_000
        self.assertEqual(analyze_setups(at_volume).events[-1].pattern, "Breakout")

    def test_rejected_pullback_can_recover_before_expiry(self):
        _, breakout, _, _, reference = example()
        band = reference.resistance
        pending = append_session(breakout, band.center, band.low, band.high)
        setup = analyze_setups(pending).current
        self.assertEqual((setup.pattern, setup.status), ("Pullback", "Reject"))
        self.assertIsNone(setup.levels)
        recovered = append_session(pending, band.high, band.center, band.high + 0.15)
        self.assertEqual(analyze_setups(recovered).current.status, "Watch")

    def test_recovery_outside_entry_band_is_wait_and_window_expires(self):
        _, breakout, retest, _, reference = example()
        res = reference.resistance
        extended = append_session(breakout, res.high + 4, res.center, res.high + 4.5)
        setup = analyze_setups(extended).current
        self.assertEqual((setup.pattern, setup.status), ("Pullback", "Wait"))
        self.assertIn("Avoid chasing", setup.reason)

        untouched = append_session(breakout, res.high + 4, res.high + 3, res.high + 5)
        delayed = append_session(untouched, retest.Close.iloc[-1], retest.Low.iloc[-1], retest.High.iloc[-1])
        short_window = replace(SetupRules(), retest_window=1)
        self.assertFalse(any(event.pattern == "Pullback" for event in analyze_setups(delayed, rules=short_window).events))

    def test_replay_never_uses_future_bars(self):
        base, breakout, retest, invalid, _ = example()
        all_events = analyze_setups(invalid).events
        for prefix in (base, breakout, retest):
            cutoff = prefix.index[-1]
            snapshot = analyze_setups(invalid, as_of=cutoff)
            self.assertEqual(snapshot, analyze_setups(prefix))
            self.assertEqual(snapshot.events, tuple(event for event in all_events if event.date <= cutoff))
        pivots = analyze_setups(base).pivots
        for pivot in pivots:
            cutoff = pivot.confirmed_on - pd.offsets.BDay()
            self.assertNotIn(pivot, analyze_setups(base, as_of=cutoff).pivots)

    def test_plotly_layers_are_independently_switchable(self):
        _, _, bars, _, _ = example()
        analysis = analyze_setups(bars)
        chart = price_chart(bars, analysis.current.metrics, analysis=analysis)
        self.assertNotIn("Pivot high", {trace.name for trace in chart.data})
        self.assertFalse(chart.layout.annotations)
        self.assertEqual(chart.layout.xaxis.range[-1], bars.index[-1] + pd.Timedelta(hours=12))
        chart = price_chart(
            bars, analysis.current.metrics, analysis=analysis,
            layers=ChartLayers(pivots=True, trendlines=True, detailed=True),
        )
        names = {trace.name for trace in chart.data}
        self.assertTrue({"Pivot high", "Pivot low trendline", "Pattern observations"}.issubset(names))
        self.assertTrue(any(shape.name.startswith("Hyp. target") and shape.line.color == TARGET_COLOR for shape in chart.layout.shapes))
        overlay = price_chart(bars, analysis.current.metrics, analysis=analysis, scenario=(106, 120, 104))
        self.assertIn(120, {shape.y0 for shape in overlay.layout.shapes})
        plain = price_chart(
            bars, analysis.current.metrics, analysis=analysis,
            layers=ChartLayers(patterns=False, zones=False, trendlines=False, pivots=False, trade_levels=False),
        )
        self.assertEqual([trace.type for trace in plain.data], ["candlestick", "bar"])
        self.assertFalse(plain.layout.shapes)
