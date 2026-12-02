"""Index approved local research results for the dashboard without running a study."""

from argparse import ArgumentParser
from contextlib import closing
import csv
import json
from math import isfinite
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile

from research_dashboard import BUNDLE, initialize
from research.trade_dashboard_chart import CACHE


REPORTS = {
    "3.3A.1": ("Support bounce", "support-bounce-report.md", "phase-3-3a-1-real-historical-run"),
    "3.3B": ("Direct resistance breakout", "direct-breakout-report.md", "phase-3-3b-direct-breakout-study"),
    "3.3C": ("Breakout retest", "breakout-retest-report.md", "phase-3-3c-breakout-retest-study"),
    "3.3D": ("Alternative entry execution", "limit-order-report.md", "phase-3-3d-alternative-entry-execution"),
    "3.3D.1": ("Reversal confirmation and range characteristics", "support-reversal-report.md", "phase-3-3d-1-support-and-resistance-research"),
    "3.4A": ("Expanded support-bounce universe", "expanded-support-report.md", "phase-3-4a-expanded-support-bounce"),
    "3.4A.1": ("Support and resistance diagnosis", "support-diagnosis/support-diagnosis.md", "phase-3-4a-1-support-range-diagnosis"),
    "3.5A": ("India support bounce", "india-support-report.md", "phase-3-5a-india-support-bounce"),
    "3.5B": ("Trend and resistance-recency filters", "trend-filter-report.md", "phase-3-5b-trend-and-resistance-recency-filters"),
}
# Phase 3.5B filter arms, published as support-bounce variants. The no-filter arm duplicates the approved study.
FILTER_STRATEGIES = {"trend": "trend_filter", "recency": "recency_filter", "both": "trend_recency_filter"}
FILTER_LEDGERS = (("trend-filter-us-ledger.json", "original"), ("trend-filter-india-ledger.json", "india"))
# Phase 3.5A ledgers and their cost scenarios. The benchmark ETF is reported separately and never indexed as a trade.
INDIA_LEDGERS = (("india-support-ledger.json", "baseline"), ("india-support-fees-ledger.json", "india_fees"))
EARLIER_MILESTONES = (
    {"id": "3.1", "title": "Fixed-horizon research protocol", "section": "fixed-horizon-backtesting-protocol"},
    {"id": "3.2A", "title": "Opening-only execution foundation", "document": "methodology", "section": "historical-execution-foundation"},
    {"id": "3.2B", "title": "Historical-data pilot", "section": "phase-3-2b-historical-data-pilot"},
    {"id": "3.3A", "title": "Support-bounce replay foundation", "section": "phase-3-3a-support-bounce-study"},
)
EXECUTION = {"opening_only": "opening", "resting_limit": "limit"}
COST = {"10bps_slippage": "higher", "20bps_slippage_5bps_commission": "high"}
HIGHER_COSTS = {"higher", "high"}
RESULT_FIELDS = (
    "signals", "fills", "skips", "scored_trades", "unresolved_trades", "distinct_entries_in_configuration",
    "win_rate", "average_realized_r", "net_expectancy", "profit_factor", "fill_rate", "transaction_costs",
    "intraday_fills", "expectancy_low", "expectancy_high", "mean_r_low", "mean_r_high",
    "positive_stocks", "stocks_with_scored_trades", "average_winner", "average_loser", "average_holding_sessions",
)


def number(value):
    if value in (None, ""):
        return None
    value = float(value)
    return value if isfinite(value) else None


def records(path):
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as handle:
            yield from csv.DictReader(handle)


def local_json(path):
    return json.loads(path.read_bytes()) if path.is_file() else None


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def normalized(row, *, study, strategy, execution, cost):
    return {
        "study": study, "strategy": strategy, "execution": EXECUTION.get(execution, execution), "cost": COST.get(cost, cost),
        "formation": int(row["formation"]), "cap": int(row.get("cap") or row["holding_cap"]),
        **{field: number(row.get(field)) for field in RESULT_FIELDS},
        "skipped_by_reason": json.loads(row.get("skipped_by_reason") or "{}"),
        "exits_by_reason": json.loads(row.get("exits_by_reason") or "{}"),
    }


def configurations(root):
    original = [normalized(row, study="original", strategy=row["strategy"], execution=row["execution"], cost="baseline")
                for row in records(root / "limit-order-configurations.csv") if row["group"] == "ten_stocks"]
    if not original:
        original = [normalized(row, study="original", strategy="support_bounce", execution="opening", cost="baseline")
                    for row in records(root / "support-bounce-configurations.csv")]
    for name in ("direct-breakout", "breakout-retest"):
        strategy = name.replace("-", "_")
        has_baseline = any(row["strategy"] == strategy and row["execution"] == "opening" for row in original)
        original.extend(normalized(row, study="original", strategy=strategy, execution="opening", cost=row["scenario"])
                        for row in records(root / f"{name}-cost-sensitivity.csv") if row["scenario"] != "baseline" or not has_baseline)
    original.extend(normalized(row, study="original", strategy="reversal", execution="opening", cost="baseline")
                    for row in records(root / "support-reversal-configurations.csv") if row["arm"] == "reversal")
    original.extend(normalized(row, study="original", strategy="support_bounce", execution=row["execution"], cost=row["scenario"])
                    for row in records(root / "support-diagnosis/support-diagnosis-configurations.csv")
                    if row["cohort"] == "original" and row["scenario"] in HIGHER_COSTS)
    expanded = [normalized(row, study="expanded", strategy="support_bounce", execution=row["execution"], cost=row["scenario"])
                for row in records(root / "expanded-support-configurations.csv")]
    india = [normalized(row, study="india", strategy="support_bounce", execution="opening", cost=row["scenario"])
             for row in records(root / "india-support-configurations.csv")]
    filters = [normalized(row, study="original" if row["market"] == "us" else "india", strategy=FILTER_STRATEGIES[row["arm"]],
                          execution="opening", cost="baseline")
               for row in records(root / "trend-filter-configurations.csv") if row["arm"] in FILTER_STRATEGIES]
    return original + expanded + india + filters


def distinct_rows(root, db, results):
    saved = []
    for file, study in (("limit-order-distinct-entries.csv", "original"), ("expanded-support-distinct.csv", "expanded")):
        for row in records(root / file):
            if row.get("group", "ten_stocks") != "ten_stocks":
                continue
            saved.append({
                "study": study, "strategy": row.get("strategy", "support_bounce"),
                "execution": EXECUTION.get(row["execution"], row["execution"]),
                "cost": row.get("scenario", "baseline"), "distinct": int(row["distinct_entries"]),
                "repeated": int(row.get("repeated_fill_occurrences", row.get("repeated_occurrences", "0"))),
            })
    present = {(row["study"], row["strategy"], row["execution"], row["cost"]) for row in saved}
    for study, strategy, execution, cost in sorted({tuple(row[key] for key in ("study", "strategy", "execution", "cost")) for row in results} - present):
        count = db.execute(
            """SELECT count(*) FROM trades WHERE study=? AND strategy=? AND execution=? AND cost=?
               AND outcome IN ('win','loss','flat','open','unresolved')""", (study, strategy, execution, cost),
        ).fetchone()[0]
        distinct = db.execute(
            """SELECT count(*) FROM (SELECT DISTINCT symbol,signal,json_extract(value,'$.entry_date') FROM trades
               WHERE study=? AND strategy=? AND execution=? AND cost=? AND outcome IN ('win','loss','flat','open','unresolved'))""",
            (study, strategy, execution, cost),
        ).fetchone()[0]
        expected = [row["fills"] for row in results if (row["study"], row["strategy"], row["execution"], row["cost"]) ==
                    (study, strategy, execution, cost)]
        saved.append({"study": study, "strategy": strategy, "execution": execution, "cost": cost,
                      "distinct": distinct if sum(value or 0 for value in expected) == count else None,
                      "repeated": count - distinct if sum(value or 0 for value in expected) == count else None})
    return saved


def trade_record(study, symbol, strategy, formation, cap, cost, execution, day, levels=None, **fields):
    # Reject non-training rows even if a source later contains more dates.
    if not "2016-01-01" <= day <= "2020-12-31":
        raise ValueError(f"Unexpected signal date {day}.")
    return {
        "study": study, "symbol": symbol, "strategy": strategy, "formation": formation, "cap": cap,
        "cost": COST.get(cost, cost), "execution": EXECUTION.get(execution, execution), "signal": day,
        **{key: number((levels or {}).get(key)) for key in ("entry_low", "entry_high", "target", "stop", "invalidation")},
        **fields,
    }


def orders(study, symbol, strategy, formation, run, execution, cost, plans, anchors):
    completed = {row["signal_session"]: row for row in run["trades"]}
    cap = run.get("cap", run.get("holding_cap"))
    for decision in run.get("decisions", run.get("entry_decisions", ())):
        plan = decision.get("plan") or plans.get(decision.get("signal"), {})
        day = decision.get("signal") or plan["observation"]["session"]
        trade = completed.get(day)
        reason = decision["skip_reason"]
        pnl = number(trade["net_pnl"]) if trade else None
        if reason:
            outcome = "skipped"
        elif trade and not trade.get("unobserved_sessions"):
            outcome = "win" if pnl > 0 else "loss" if pnl < 0 else "flat"
        else:
            outcome = "unresolved" if trade or run.get("unresolved_exit") else "open"
        levels = trade["frozen_levels"] if trade else plan.get("levels")
        yield trade_record(
            study, symbol, strategy, formation, cap, cost, execution, day, levels,
            anchor=anchors.get(day), outcome=outcome, reason=reason or (trade["exit_reason"] if trade else None),
            scheduled=decision["scheduled_session"], entry_date=(trade["entry"]["session"] if trade else
                        decision["scheduled_session"] if not reason else None),
            entry=number(trade["entry"]["price"] if trade else decision.get("modeled_price") if not reason else None),
            exit_date=trade["exit"]["session"] if trade else None, exit=number(trade["exit"]["price"]) if trade else None,
            realized_r=number(trade["realized_r"]) if trade and outcome != "unresolved" else None,
            net_pnl=pnl if outcome != "unresolved" else None, quality=trade.get("range_quality") if trade else None,
            timing=decision.get("fill_timing") or ("opening" if not reason and execution in {"opening", "opening_only"} else None),
            ambiguities=decision.get("ambiguities", []), opening_price=number(decision.get("opening_price")),
            limit_price=number(decision.get("limit_price")),
        )


def ledger_records(root):
    anchors_by_symbol = {}
    expanded = local_json(root / "expanded-support-ledger.json")
    if expanded:
        for equity in expanded["symbols"]:
            if equity["symbol"] == "SPY":
                continue
            for item in equity["comparisons"]:
                plans = {plan["observation"]["session"]: plan for plan in item["signals"]}
                for run in item["runs"]:
                    yield from orders("expanded", equity["symbol"], "support_bounce", item["formation"],
                                      run, run["execution"], run["scenario"], plans, {})
                    if equity["source"].get("cohort") == "original" and run["scenario"] in HIGHER_COSTS:
                        yield from orders("original", equity["symbol"], "support_bounce", item["formation"],
                                          run, run["execution"], run["scenario"], plans, {})
        del expanded
    use_limits = (root / "limit-order-ledger.json").is_file()
    for file, strategy in (
        ("support-bounce-real-ledger", "support_bounce"), ("direct-breakout-ledger", "direct_breakout"),
        ("breakout-retest-ledger", "breakout_retest"), ("support-reversal-ledger", "reversal"),
    ):
        ledger = local_json(root / f"{file}.json")
        if not ledger:
            continue
        for equity in ledger["symbols"]:
            symbol = equity["symbol"]
            if symbol == "SPY":
                continue
            for item in equity["comparisons"]:
                formation = item["formation_lookback"]
                anchors = {}
                if strategy == "direct_breakout":
                    anchors = {row["session"]: row["reference_session"] for row in item["observations"]}
                    rejected = [(row, row["status"]) for row in item["observations"] if row["status"] != "signal"]
                elif strategy == "breakout_retest":
                    anchors = {row["session"]: row["reference_session"] for row in item["events"] if row["kind"] == "signal"}
                    rejected = [(row, row["kind"]) for row in item["events"] if row["kind"] in {
                        "invalidated", "expired", "failed_retest", "extended_recovery", "plan_rejected", "partition_boundary", "missing_session",
                    }]
                elif strategy == "reversal":
                    rejected = [(row, "bullish_reversal_filter") for row in item["signals"] if not row["confirmed"]]
                else:
                    rejected = [(row, "range_not_qualified") for row in item["candidates"] if row["status"] == "reject"]
                anchors_by_symbol[symbol, strategy, formation] = anchors
                for row, reason in rejected:
                    yield trade_record("original", symbol, strategy, formation, None, None, None, row["session"],
                                       outcome="rejected", reason=reason, detail=row.get("reason"),
                                       quality=row.get("quality", row.get("range_quality")), anchor=row.get("reference_session"))
                for run in item["runs"]:
                    scenario = run.get("cost_scenario", "baseline")
                    if use_limits and strategy != "reversal" and scenario == "baseline":
                        continue
                    row = {**run["reversal"], "holding_cap": run["holding_cap"]} if strategy == "reversal" else run
                    yield from orders("original", symbol, strategy, formation, row, "opening", scenario, {}, anchors)
        del ledger
    for file, cost in INDIA_LEDGERS:
        ledger = local_json(root / file)
        if not ledger:
            continue
        for equity in ledger["symbols"]:
            symbol = equity["symbol"]
            if symbol == ledger.get("benchmark"):
                continue
            # Like the expanded study, only eligible signals and their execution decisions are indexed.
            for item in equity["comparisons"]:
                for run in item["runs"]:
                    yield from orders("india", symbol, "support_bounce", item["formation_lookback"], run, "opening", cost, {}, {})
        del ledger
    for file, study in FILTER_LEDGERS:
        ledger = local_json(root / file)
        if not ledger:
            continue
        for equity in ledger["symbols"]:
            for item in equity["comparisons"]:
                for arm, strategy in FILTER_STRATEGIES.items():
                    for run in item["arms"][arm]:
                        yield from orders(study, equity["symbol"], strategy, item["formation_lookback"], run, "opening", "baseline", {}, {})
        del ledger
    limit = local_json(root / "limit-order-ledger.json")
    if limit:
        for equity in limit["symbols"]:
            if equity["symbol"] == "SPY":
                continue
            for strategy, group in equity["strategies"].items():
                for item in group:
                    formation = item["formation"]
                    anchors = anchors_by_symbol.get((equity["symbol"], strategy, formation), {})
                    for run in item["runs"]:
                        yield from orders("original", equity["symbol"], strategy, formation, run, run["execution"], "baseline", {}, anchors)


def storage_row(row):
    return tuple(row.get(key) for key in ("study", "strategy", "symbol", "signal", "outcome", "reason", "execution", "formation", "cap", "cost")) + (encode(row),)


def import_samples(root, db):
    folder = root / "support-diagnosis"
    html_path = folder / "support-trade-review.html"
    if not html_path.is_file():
        return
    source = html_path.read_text(encoding="utf-8")
    entries = {int(row["case"]): row for row in records(folder / "support-diagnosis-sample.csv")}
    keys = {(row["symbol"], row["signal"]) for row in entries.values()}
    details = {(row["symbol"], row["signal_session"]): row for row in records(folder / "support-diagnosis-trade-paths.csv")
               if (row["formation"], row["cap"], row["execution"]) == ("60", "5", "opening")
               and (row["symbol"], row["signal_session"]) in keys}
    decoder = json.JSONDecoder()
    for chart in re.finditer(r'Plotly\.newPlot\(\s*"price-(\d+)"\s*,\s*', source):
        case = int(chart.group(1))
        if case not in entries:
            continue
        data, end = decoder.raw_decode(source, chart.end())
        layout, _ = decoder.raw_decode(source, end + re.match(r"\s*,\s*", source[end:]).end())
        row = entries[case]
        trade = details.get((row["symbol"], row["signal"]), {})
        info = {key: number(trade.get(key)) for key in ("range_quality", "support_touches", "resistance_touches", "net_pnl", "realized_r")}
        db.execute("INSERT INTO samples VALUES (?,?,?)", (case, encode({**row, **info, "case": case}),
                                                          encode({"data": data, "layout": layout})))


def import_tapes(db, cache):
    for study, folder in (("original", "yahoo_support_bounce_2016_2020"), ("expanded", "yahoo_expanded_support_2016_2020"),
                          ("india", "yahoo_india_support_2016_2020")):
        manifest = cache / folder / "manifest.json"
        data = local_json(manifest)
        if data and (data["start"], data["end"]) != ("2016-01-01", "2020-12-31"):
            raise ValueError("Only the approved training tape can be indexed.")
        for row in data["securities"] if data else ():
            if not row.get("bars_csv"):
                continue
            path = (manifest.parent / row["bars_csv"]).resolve()
            if path.is_relative_to(cache.resolve()):
                db.execute("INSERT INTO tapes VALUES (?,?,?)", (study, row["symbol"], encode({
                    "path": str(path.relative_to(cache.resolve())), "sha256": row["sha256"], "invalid_sessions": row["invalid_sessions"],
                })))


def publish(root, output, *, cache=CACHE):
    results = configurations(root)
    report_files = {key: root / value[1] for key, value in REPORTS.items() if (root / value[1]).is_file()}
    if not results and not report_files:
        raise ValueError("Generate at least one approved research report before publishing.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=".research-", suffix=".sqlite3", delete=False) as file:
        temporary = Path(file.name)
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            initialize(db)
            db.executemany(
                "INSERT INTO trades (study,strategy,symbol,signal,outcome,reason,execution,formation,cap,cost,value) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (storage_row(row) for row in ledger_records(root)),
            )
            import_tapes(db, cache)
            import_samples(root, db)
            for key, path in report_files.items():
                db.execute("INSERT INTO reports VALUES (?,?,?)", (key, REPORTS[key][0], path.read_text(encoding="utf-8")))
            coverage = [row for row in records(root / "expanded-support-coverage.csv") if row["symbol"] != "SPY"]
            for row in coverage:
                for field in ("available_training", "expected_training", "missing_training_sessions"):
                    row[field] = int(row[field])
            cohort_path = root / "support-diagnosis/support-diagnosis-configurations.csv"
            cohorts = [{
                **normalized(row, study="expanded", strategy="support_bounce", execution=row["execution"], cost=row["scenario"]),
                "cohort": row["cohort"],
            } for row in records(cohort_path) if row["cohort"] in {"original", "remaining"}]
            overview = {
                "milestones": [*EARLIER_MILESTONES, *({"id": key, "title": value[0], "section": value[2], "report": key in report_files}
                                                      for key, value in REPORTS.items())],
                "coverage": {"frozen": len(coverage), "usable": sum(row["available_training"] > 0 for row in coverage),
                             "unavailable": sum(row["available_training"] == 0 for row in coverage)} if coverage else None,
                "trade_count": db.execute("SELECT count(*) FROM trades").fetchone()[0],
                "reasons": [reason for reason, in db.execute("SELECT DISTINCT reason FROM trades WHERE reason IS NOT NULL ORDER BY reason")],
            }
            concentration = [{**row, **{key: number(row[key]) for key in ("formation", "cap", "exclude_top", "net_expectancy", "average_realized_r", "scored_trades")}}
                             for row in records(root / "expanded-support-concentration.csv")]
            uncertainty = [{key: number(value) for key, value in row.items()} for row in records(root / "expanded-support-paired-uncertainty.csv")]
            verification = local_json(root / "research-verification.json") or []
            sections = {
                "overview": overview, "configurations": results, "distinct": distinct_rows(root, db, results),
                "coverage": coverage, "concentration": concentration, "uncertainty": uncertainty,
                "cohorts": cohorts, "verification": verification,
            }
            db.executemany("INSERT INTO sections VALUES (?,?)", ((key, encode(value)) for key, value in sections.items() if value))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Published {len(results)} saved configurations and {overview['trade_count']} records to {output}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=BUNDLE.parent)
    parser.add_argument("--output", type=Path, default=BUNDLE)
    args = parser.parse_args()
    publish(args.artifacts, args.output)


if __name__ == "__main__":
    main()
