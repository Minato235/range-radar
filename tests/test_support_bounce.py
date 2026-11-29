from dataclasses import replace
from datetime import date
from decimal import Decimal as D
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import exchange_calendars as xcals

from backtest_execution import DailyBar, ExecutionPolicy, ExitReason, HOLDING_CAPS, SkipReason, run_execution
from support_bounce import build_study, run_support_bounce, write_study
from test_backtest_execution import ENTRY_DAY, change_bar, fixture_bars, plan_for


def synthetic_training_bars():
    """A fabricated oscillating range with eligible opens and one adverse excursion."""
    calendar = xcals.get_calendar("XNYS")
    bars = []
    for i, label in enumerate(calendar.sessions_in_range("2020-01-02", "2020-07-01")):
        close = D(str(round(100 - 5 * math.cos(i * 2 * math.pi / 12), 3)))
        opening = D("95.2") if i % 12 == 1 else close + D("0.2")
        if i % 12 == 5:
            opening = D("104.28")
        bars.append(DailyBar(label.date(), opening, close + D("0.6"), close - D("0.6"), close, D(3_000_000)))
    return change_bar(bars, date(2020, 4, 1), low=D(92))


def synthetic_backtest(bars=None, *, end=date(2020, 7, 1)):
    tape = synthetic_training_bars() if bars is None else bars
    return run_support_bounce(
        "SYNTHETIC", tape, start=date(2020, 1, 2), end=end,
        policy=ExecutionPolicy(commission_per_fill=D("0.10")),
    )


class SupportBounceTests(unittest.TestCase):
    def test_two_windows_share_the_same_eligibility_and_run_every_cap(self):
        report = synthetic_backtest()
        short, long = report["comparisons"]
        self.assertEqual([short["formation_lookback"], long["formation_lookback"]], [40, 60])
        self.assertEqual([short["candidates"][38].status, long["candidates"][58].status], ["warmup", "warmup"])
        short_plans = {row.session: row.plan for row in short["candidates"] if row.plan}
        long_plans = {row.session: row.plan for row in long["candidates"] if row.plan}
        common_session = min(short_plans.keys() & long_plans.keys())
        self.assertEqual(short_plans[common_session], long_plans[common_session])
        for comparison in (short, long):
            self.assertEqual(tuple(run["holding_cap"] for run in comparison["runs"]), HOLDING_CAPS)
            self.assertTrue(all(run["metrics"]["fills"] > 0 for run in comparison["runs"]))
            for run in comparison["runs"]:
                for first, second in zip(run["trades"], run["trades"][1:]):
                    self.assertLess(first["exit"].session, second["entry"].session)
                self.assertTrue(all(row["holding_sessions"] <= run["holding_cap"] for row in run["trades"]))

    def test_reuses_legacy_levels_and_reports_cost_adjusted_performance(self):
        run = synthetic_backtest()["comparisons"][1]["runs"][3]
        trades = run["trades"]
        self.assertIn(ExitReason.STOP, {row["exit_reason"] for row in trades})
        self.assertIn(ExitReason.TARGET, {row["exit_reason"] for row in trades})
        self.assertTrue(all(row["entry"].price == D("95.24760") for row in trades))
        self.assertTrue(all(row["net_pnl"] == row["gross_pnl"] - D("0.20") for row in trades))
        metrics = run["metrics"]
        net = [row["net_pnl"] for row in trades]
        self.assertEqual(metrics["net_expectancy"], sum(net) / len(net))
        self.assertEqual(metrics["win_rate"], D(sum(value > 0 for value in net)) / len(net))
        self.assertEqual(metrics["profit_factor"], sum(value for value in net if value > 0) / -sum(value for value in net if value < 0))
        self.assertEqual(metrics["signal_to_fill_rate"], D(metrics["fills"]) / metrics["signals"])
        planned = [(row["entry"].price - row["frozen_levels"].stop) * row["entry"].shares for row in trades]
        self.assertEqual(metrics["average_realized_r"], sum(pnl / risk for pnl, risk in zip(net, planned, strict=True)) / len(net))
        self.assertEqual(metrics["gross_pnl"], sum(row["gross_pnl"] for row in trades))
        self.assertEqual(metrics["net_pnl"], sum(net))

    def test_confirmed_pivot_windows_and_earlier_opening_decisions_are_prefix_invariant(self):
        bars = synthetic_training_bars()
        cutoff = date(2020, 3, 31)
        prefix = synthetic_backtest([bar for bar in bars if bar.session <= cutoff], end=cutoff)
        amended = change_bar(bars, date(2020, 4, 1), high=D(115), low=D(90), volume=D(100_000_000))
        full = synthetic_backtest(amended)
        calendar = xcals.get_calendar("XNYS")
        for earlier, later in zip(prefix["comparisons"], full["comparisons"], strict=True):
            self.assertEqual(earlier["candidates"], [row for row in later["candidates"] if row.session <= cutoff])
            self.assertTrue(all(row.known_at == calendar.session_close(row.session) for row in earlier["candidates"]))
            for a, b in zip(earlier["runs"], later["runs"], strict=True):
                self.assertEqual(a["entry_decisions"], tuple(item for item in b["entry_decisions"] if item.scheduled_session <= cutoff))
        self.assertTrue(prefix["comparisons"][1]["runs"][0]["entry_decisions"])

    def test_report_keeps_proximity_and_support_breaks_outside_entry_signals(self):
        bars = synthetic_training_bars()
        near, broken = date(2020, 4, 6), date(2020, 4, 7)
        bars = change_bar(bars, near, open=D(105), close=D(106), high=D("106.2"), low=D("104.8"))
        bars = change_bar(bars, broken, open=D(92), close=D(90), high=D(93), low=D(89))
        comparison = synthetic_backtest(bars)["comparisons"][1]
        observations = {(item.session, item.kind): item for item in comparison["observations"]}
        self.assertLess(observations[near, "resistance_proximity"].reference_session, near)
        self.assertEqual(observations[broken, "support_breakdown"].reference_session, near)
        candidates = {row.session: row for row in comparison["candidates"]}
        self.assertIsNone(candidates[near].plan)
        self.assertEqual(candidates[broken].status, "reject")
        self.assertEqual(candidates[broken].support_state, "Broken")

    def test_unavailable_open_is_recorded_and_formation_restarts(self):
        missed = date(2020, 3, 13)
        for bars in (
            [bar for bar in synthetic_training_bars() if bar.session != missed],
            change_bar(synthetic_training_bars(), missed, volume=D(0)),
        ):
            with self.subTest(zero_volume=any(bar.session == missed for bar in bars)):
                result = synthetic_backtest(bars)
                self.assertIn(missed, result["coverage"]["unavailable_sessions"])
                comparison = result["comparisons"][0]
                days = {row.session: row.status for row in comparison["candidates"]}
                self.assertEqual(days[missed], "unavailable")
                self.assertEqual(days[date(2020, 3, 16)], "warmup")
                decision = comparison["runs"][0]["entry_decisions"][0]
                self.assertEqual(decision.scheduled_session, missed)
                self.assertEqual(decision.skip_reason, SkipReason.NO_OPENING_BAR)

    def test_liquidity_gate_cannot_be_lowered_for_the_study(self):
        thin = [replace(bar, volume=D(2_000_000)) for bar in synthetic_training_bars()]
        result = run_support_bounce(
            "SYNTHETIC", thin, start=date(2020, 1, 2), end=date(2020, 7, 1),
            policy=ExecutionPolicy(min_average_volume=D(1)),
        )
        self.assertEqual(result["comparisons"][0]["runs"][0]["metrics"]["signals"], 0)
        rejected = [row for row in result["comparisons"][0]["candidates"] if row.status == "reject"]
        self.assertTrue(rejected)
        self.assertTrue(all("volume did not exceed" in row.reason for row in rejected))

    def test_a_missing_session_while_holding_keeps_the_trade_out_of_performance(self):
        missed = date(2020, 3, 16)
        bars = [bar for bar in synthetic_training_bars() if bar.session != missed]
        run = synthetic_backtest(bars)["comparisons"][0]["runs"][0]
        affected = [trade for trade in run["trades"] if trade["unobserved_sessions"]]
        first, = affected
        self.assertEqual(first["unobserved_sessions"], [missed])
        self.assertEqual(run["metrics"]["unscored_trades"], 1)
        self.assertEqual(run["metrics"]["scored_trades"], len(run["trades"]) - 1)

    def test_real_pilot_lists_missing_and_delisted_securities_with_undefined_metrics(self):
        study = build_study(Path("research/pilot_training.json"))
        self.assertEqual(study["status"], "exploratory")
        symbols = {entry["symbol"]: entry for entry in study["symbols"]}
        self.assertIn("delisted", symbols["FRC"]["source"]["security_status"])
        self.assertIn("delisted", symbols["TWTR"]["source"]["security_status"])
        for entry in symbols.values():
            self.assertEqual(entry["coverage"]["status"], "no_training_bars")
            for comparison in entry["comparisons"]:
                for run in comparison["runs"]:
                    self.assertEqual(run["trades"], [])
                    self.assertIsNone(run["metrics"]["win_rate"])
                    self.assertIsNone(run["metrics"]["net_pnl"])

    def test_manifest_records_unavailable_prices_and_never_parses_holdout_prices(self):
        with TemporaryDirectory() as temp:
            temp = Path(temp)
            (temp / "prices.csv").write_text(
                "session,open,high,low,close,volume\n"
                "2020-01-02,100,106,98,101,3000000\n"
                "2020-01-03,,107,99,102,3000000\n"
                "2023-01-03,held-out,held-out,held-out,held-out,held-out\n",
                encoding="utf-8",
            )
            manifest = temp / "manifest.json"
            spec = {
                "dataset": "synthetic test", "start": "2020-01-02", "end": "2020-01-10",
                "securities": [{"symbol": "X", "bars_csv": "prices.csv"}, {"symbol": "Y", "bars_csv": "absent.csv"}],
            }
            manifest.write_text(json.dumps(spec), encoding="utf-8")
            study = build_study(manifest)
            x, y = study["symbols"]
            self.assertEqual(x["coverage"]["tradable_bars"], 1)
            self.assertEqual([item["session"] for item in x["coverage"]["input_issues"]], [date(2020, 1, 3)])
            self.assertTrue(y["coverage"]["input_issues"])
            ledger = temp / "output.json"
            write_study(study, ledger)
            self.assertEqual(json.loads(ledger.read_text())["training_end"], "2020-01-10")
            with self.assertRaisesRegex(ValueError, "training partition"):
                run_support_bounce("X", [], start=date(2020, 1, 2), end=date(2023, 1, 3))

    def test_warmup_supplies_formation_and_liquidity_without_pre_study_trades(self):
        bars = synthetic_training_bars()
        start = date(2020, 3, 30)
        end = date(2020, 4, 8)
        warm = run_support_bounce("WARM", bars, start=start, end=end, warmup_start=bars[0].session)
        cold = run_support_bounce("COLD", bars, start=start, end=end)
        self.assertGreaterEqual(warm["coverage"]["warmup_bars"], 60)
        first = warm["comparisons"][1]["candidates"][0]
        self.assertEqual((first.session, first.status), (start, "signal"))
        self.assertEqual(cold["comparisons"][1]["candidates"][0].status, "warmup")
        for comparison in warm["comparisons"]:
            self.assertTrue(all(candidate.session >= start for candidate in comparison["candidates"]))
            for run in comparison["runs"]:
                decision = run["entry_decisions"][0]
                self.assertIsNone(decision.skip_reason)
                self.assertEqual(decision.average_volume, D(3_000_000))

    def test_costs_and_unresolved_sensitivity_use_fill_references(self):
        missed = date(2020, 3, 16)
        bars = [bar for bar in synthetic_training_bars() if bar.session != missed]
        run = synthetic_backtest(bars)["comparisons"][0]["runs"][0]
        metrics = run["metrics"]
        self.assertEqual(metrics["unresolved_trades"], 1)
        trade = next(trade for trade in run["trades"] if trade["unobserved_sessions"])
        self.assertEqual(trade["entry"].slippage_cost, D("0.04760"))
        paid = sum(fill.commission for row in run["trades"] for fill in (row["entry"], row["exit"]))
        slip = sum(fill.slippage_cost for row in run["trades"] for fill in (row["entry"], row["exit"]))
        self.assertEqual(metrics["transaction_costs"], paid + slip)
        at_stop = metrics["unresolved_sensitivity"]["at_stop"]
        deeper = metrics["unresolved_sensitivity"]["five_percent_below_stop"]
        self.assertEqual(at_stop["imputed_trades"], 1)
        self.assertLess(deeper["net_pnl"], at_stop["net_pnl"])
        self.assertLess(at_stop["net_pnl"], metrics["net_pnl"])


class ExtendedExecutionTests(unittest.TestCase):
    def test_all_six_caps_count_exchange_sessions_from_the_fill(self):
        expected = [
            date(2026, 11, 25), date(2026, 11, 30), date(2026, 12, 2),
            date(2026, 12, 7), date(2026, 12, 14), date(2026, 12, 22),
        ]
        for cap, day in zip(HOLDING_CAPS, expected, strict=True):
            with self.subTest(cap=cap):
                report = run_execution(fixture_bars("2026-12-23"), [plan_for()], policy=ExecutionPolicy(holding_sessions=cap))
                trade, = report.trades
                self.assertEqual(trade.exit.reason, ExitReason.TIME)
                self.assertEqual(trade.exit.fill.session, day)

    def test_protective_exits_are_active_after_seven_sessions(self):
        day = date(2026, 12, 7)
        source = fixture_bars("2026-12-23")
        policy = ExecutionPolicy(holding_sessions=21, strict_time_cap=True, slippage_bps=D(0))
        for variations, reason in (
            (dict(high=D(112)), ExitReason.TARGET),
            (dict(low=D(93)), ExitReason.STOP),
            (dict(high=D(112), low=D(93)), ExitReason.STOP_FIRST),
            (dict(low=D(95), close=D(95)), ExitReason.INVALIDATION),
        ):
            with self.subTest(reason=reason):
                trade, = run_execution(change_bar(source, day, **variations), [plan_for()], policy=policy).trades
                self.assertEqual(trade.exit.reason, reason)
                self.assertEqual(trade.exit.fill.session, date(2026, 12, 8) if reason == ExitReason.INVALIDATION else day)

    def test_missing_time_cap_cannot_extend_or_open_an_overlapping_position(self):
        cap_day = date(2026, 11, 25)
        past = [row for row in fixture_bars() if row.session != cap_day]
        later_plan = plan_for(date(2026, 11, 27))
        policy = ExecutionPolicy(holding_sessions=3, strict_time_cap=True)
        report = run_execution(past, [plan_for(), later_plan], policy=policy)
        self.assertEqual(report.trades, ())
        self.assertIsNone(report.open_position)
        self.assertEqual(report.unresolved_exit.session, cap_day)
        self.assertEqual(report.unresolved_exit.position.entry.session, ENTRY_DAY)
        self.assertEqual(report.decisions[-1].skip_reason, SkipReason.UNRESOLVED_POSITION)


if __name__ == "__main__":
    unittest.main()
