"""Read-only catalog and views of saved Range Radar research artifacts."""

from collections import defaultdict
import csv
from dataclasses import dataclass
import json
from math import isfinite
from pathlib import Path
import re
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from research.publication import phase4_router

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"
DOCS = ROOT / "docs"


@dataclass(frozen=True)
class Phase:
    id: str
    title: str
    day: str
    status: str
    question: str
    conclusion: str
    artifacts: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    configurations: str | None = None


def reports(prefix, *suffixes):
    return tuple(prefix + suffix for suffix in suffixes)


PHASES = (
    Phase("1", "Scanner and simulator baseline", "2026-11-29", "engineering",
          "Can the scanner rank horizontal ranges and expose the evidence behind each status?",
          "Established the original scanner, cache and watchlist. The baseline documentation records the rules and initial capabilities."),
    Phase("methods", "Pattern library review", "2026-11-29", "engineering",
          "Can existing pattern libraries reproduce Range Radar’s point-in-time pivots, ranges and detection rules?",
          "The review retained the repository’s existing pivot detection and Plotly components and documented candidate library limitations."),
    Phase("2.5", "React dashboard baseline", "2026-11-29", "engineering",
          "Can the React dashboard share the stored scan and replay behavior with the original Streamlit application?",
          "Moved presentation to the React dashboard while keeping the scanner and simulator calculations shared."),
    Phase("3.1", "Fixed-horizon research protocol", "2026-11-29", "engineering",
          "How will the historical benchmark and chronological splits be evaluated?",
          "Specified the training, validation and holdout periods and six historical holding caps."),
    Phase("3.2A", "Execution foundation", "2026-11-29", "engineering",
          "Can a dated, fixed-horizon replay enforce risk and execution rules without lookahead?",
          "Established the replay protocol, modeled costs and synthetic execution checks."),
    Phase("3.2B", "Historical data pilot", "2026-11-29", "pilot",
          "Can short Yahoo Finance histories establish a defensible historical cohort?",
          "Continuing listings were usable in sampled windows. Ticker changes, delistings and price basis remained material."),
    Phase("3.3A", "Support bounce pilot", "2026-11-29", "engineering",
          "Does the support-bounce runner produce reproducible plans and ledger outcomes?",
          "Synthetic checks exercised the engine. The retained pilot histories were insufficient to score strategy performance.",
          ("support-bounce-pilot.json", "support-bounce-synthetic.json")),
    Phase("3.3A.1", "Original support bounce", "2026-11-29", "exploratory",
          "What does the fixed support-bounce baseline do on the original historical sample?",
          "Supplies the original replay baseline. The selected continuing stocks limit generalization.",
          reports("support-bounce-", "configurations.csv", "by-stock.csv", "data-coverage.csv", "example-trades.csv", "report.md", "real-ledger.json"),
          configurations="support-bounce-configurations.csv"),
    Phase("3.3B", "Direct breakout", "2026-11-29", "inconclusive",
          "Do confirmed resistance breakouts remain executable within the entry cap?",
          "Too few distinct fills to establish an edge or compare holding caps.", reports("direct-breakout-",
              "by-stock.csv", "configurations.csv", "cost-sensitivity.csv", "example-trades.csv", "ledger.json", "observation-counts.csv",
              "profit-concentration.csv", "report.md", "support-comparison.csv", "support-skips.csv"),
          configurations="direct-breakout-configurations.csv"),
    Phase("3.3C", "Breakout retest", "2026-11-29", "inconclusive",
          "Can a pullback and recovery after a breakout improve entry feasibility?",
          "Eligible recovery signals did not become modeled fills. Performance ratios are undefined.", reports("breakout-retest-",
              "by-stock.csv", "configurations.csv", "cost-sensitivity.csv", "direct-breakout-funnel.csv", "entry-decisions.csv",
              "fill-comparison.csv", "funnel.csv", "ledger.json", "report.md", "strategy-comparison.csv"),
          configurations="breakout-retest-configurations.csv"),
    Phase("3.3D", "Resting-limit execution", "2026-11-29", "exploratory",
          "What changes when approved plans rest as limits for one session?",
          "Resting limits added inferred fills. Daily bars leave their timing and ordering uncertain.",
          reports("limit-order-", "configurations.csv", "distinct-entries.csv", "gained-opportunities.csv", "ledger.json", "report.md"),
          configurations="limit-order-configurations.csv"),
    Phase("3.3D.1", "Strict reversal confirmation", "2026-11-29", "rejected",
          "Does a bullish reversal with a close above the preceding high improve support entries?",
          "The gate admitted too few signals and produced no fills. It was not adopted.", reports("support-reversal-",
              "by-stock.csv", "configurations.csv", "ledger.json", "report.md", "subgroups.csv", "trades.csv"),
          configurations="support-reversal-configurations.csv"),
    Phase("3.4A", "Expanded support bounce", "2026-11-29", "exploratory",
          "Do baseline and resting-limit results persist in the frozen expanded sample?",
          "Results were sensitive to costs, contributors and fill assumptions. Missing and quarantined listings limit coverage.",
          reports("expanded-support-", "by-sector.csv", "by-stock.csv", "by-year.csv", "cohorts.csv", "concentration.csv", "configurations.csv",
              "coverage.csv", "distinct.csv", "ledger.json", "paired-uncertainty.csv", "report.md", "spy-configurations.csv", "subgroups.csv", "trades.csv"),
          configurations="expanded-support-configurations.csv"),
    Phase("3.4A.1", "Support range diagnosis", "2026-11-29", "exploratory",
          "Why did comparable high-scoring ranges produce different outcomes?",
          "Visual and cohort diagnostics exposed stale resistance, recent declines and profit concentration.",
          ("support-diagnosis/support-trade-review.html", *reports("support-diagnosis/support-diagnosis-", "conditions.csv", "configurations.csv",
              "trade-paths.csv", "outcomes.csv", "sample.csv"), "support-diagnosis/support-diagnosis.md"),
          configurations="support-diagnosis/support-diagnosis-configurations.csv"),
    Phase("3.4A.2", "Range integrity experiments", "2026-11-30", "exploratory",
          "Can selling pressure, recovery shapes or risk-based levels improve the approved baseline?",
          "No arm passed the full statistical comparison. The simple support-recovery arm was frozen as a validation candidate.",
          reports("range-integrity-", "by-sector.csv", "by-stock.csv", "by-year.csv", "concentration.csv", "configurations.csv", "distinct.csv",
              "ledger.json", "paired-uncertainty.csv", "rejections.csv", "report.md", "review.html", "signals.csv", "trades.csv"),
          ("range_integrity_preregistration.md",), "range-integrity-configurations.csv"),
    Phase("3.4A.3", "Independent support-recovery validation", "2026-11-30", "inconclusive",
          "Does the unchanged recovery rule generalize to the independent 2021–2022 partition?",
          "The primary and secondary comparisons missed the prespecified sample requirements. The outcome remains inconclusive.",
          reports("support-recovery-validation/", "by-stock.csv", "concentration.csv", "configurations.csv", "coverage.csv", "ledger.json", "paired.csv", "report.md"),
          ("support_recovery_validation_protocol.md",), "support-recovery-validation/configurations.csv"),
    Phase("3.4A.4", "Market regime diagnosis", "2026-11-30", "exploratory",
          "How did the saved strategies behave across market and stock regimes?",
          "Regime differences are descriptive. The reused 2021–2022 data carries exploratory status in this study.",
          reports("market-regime-diagnosis/", "concentration.csv", "inputs.json", "report.md", "same-symbol-exclusions.csv", "summary.csv", "trades.csv"),
          ("market_regime_diagnosis_protocol.md",)),
    Phase("3.4B.1", "Multi-timeframe data feasibility", "2026-11-30", "pilot",
          "Can an affordable consolidated source support US equity intraday research?",
          "Session-anchored aggregation was feasible. Broader coverage, licensing and feed quality required an audit."),
    Phase("3.4B.2", "Alpaca historical SIP pilot", "2026-11-30", "pilot",
          "Can explicitly requested Alpaca SIP reproduce sampled historical minutes and listing transitions?",
          "The sampled archive and aggregations were feasible. Daily-bar reconciliation and continuous coverage remained open.",
          ("alpaca-intraday-pilot/audit.json",)),
    Phase("3.4B.3", "Stage 1 SIP archive", "2026-11-30", "blocked",
          "Can the original securities and SPY pass the archive coverage gate?",
          "The archive build is complete. The integrity gate blocked expansion.",
          reports("alpaca-intraday-archive/stage-1-", "audit.json", "closures.csv", "missing.csv", "sessions.csv", "symbol-year.csv")),
    Phase("3.4B.3A", "Historical data integrity resolution", "2026-11-30", "restricted",
          "Can complete intraday intervals support defensible research despite archive gaps?",
          "Complete-input exploratory price-only research is feasible with an unresolved-outcome ledger. Broader replay remains blocked.",
          (*reports("alpaca-intraday-integrity/", "eligibility-counts.csv", "extended-gaps.csv", "gap-bands.csv", "gap-durations.csv", "gaps-by-symbol-year.csv",
              "integrity.json", "potential-path-coverage.csv", "synchronized-gaps.csv", "usable-opportunities.csv"), "alpaca-intraday-integrity-diagnostics/bounded-sip.json")),
    Phase("3.5A", "India support bounce", "2026-12-02", "exploratory",
          "Do the original support-bounce rules transfer to the frozen Nifty 50?",
          "Mean realized R was negative in all 24 baseline and fee-sensitivity cells.",
          ("india-support-report.md", "india-support-configurations.csv", "india-support-ledger.json", "india-support-fees-ledger.json"),
          configurations="india-support-configurations.csv"),
    Phase("3.5B", "Trend and resistance-recency filters", "2026-12-02", "rejected",
          "Do trend and resistance recency improve support bounce across the US and India samples?",
          "None of the three filter arms met the predefined two-market pass criteria.",
          ("trend-filter-report.md", "trend-filter-configurations.csv", "trend-filter-decision.csv",
           "trend-filter-us-ledger.json", "trend-filter-india-ledger.json"), configurations="trend-filter-configurations.csv"),
    Phase("4.0", "Dynamic selection research foundation", "2026-12-06", "engineering",
          "How will dynamic eligibility, risk, outcomes and evidence be defined and displayed?",
          "The draft protocol and read-only publication interface are available for review.",
          documents=("phase4_protocol.md", "phase4_publication.md")),
    Phase("4.1", "Daily historical data readiness", "2026-12-06", "readiness",
          "Can the saved daily archives support point-in-time broad US equity selection?",
          "The saved tapes support bounded engineering checks. A broad historical security master and complete warm-up remain acquisition gates.",
          documents=("phase4_data_readiness.md",)),
)
SUMMARY_TABLES = frozenset({"india-support-configurations.csv", "trend-filter-configurations.csv", "trend-filter-decision.csv"})
SUMMARY_INPUTS = {
    "3.5A": ("yahoo_india_support_2016_2020",),
    "3.5B": ("yahoo_india_support_2016_2020", "yahoo_support_bounce_2016_2020", "benchmark_trend_2014_2020"),
}
VERIFICATION = ("research-verification.json", "research-lab/stage-1-verification.json", "research-lab/checkpoint-verification.json",
                "phase4-verification/receipt.json")
SAVED_FILES = frozenset((*VERIFICATION, *(name for phase in PHASES for name in phase.artifacts)))
DIMENSIONS = frozenset("partition formation cap arm strategy variant scenario execution policy cost mode study cohort symbol sector year signal_year axis group minutes prior_sessions holding_cap classification".split())
SERIES = {
    "expanded": ("expanded-support-trades.csv", {"scenario": "baseline", "execution": "opening"}),
    "integrity": ("range-integrity-trades.csv", {"scenario": "baseline", "execution": "opening", "arm": "baseline"}),
    "regimes": ("market-regime-diagnosis/trades.csv", {"scenario": "baseline", "execution": "opening", "arm": "baseline", "partition": "training"}),
    "reversal": ("support-reversal-trades.csv", {"arm": "baseline"}),
}


def document_sections(path):
    parts = re.split(r"^## (.+)\n", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    phases = {heading.split()[1]: value for heading, value in sections.items() if heading.startswith("Phase ")}
    fixed_horizon = sections.get("Fixed-horizon backtesting protocol", "")
    return {**phases, "3.1": fixed_horizon, "3.2A": fixed_horizon,
            "methods": sections.get("Pattern library review", "")}


def label_file(name):
    return Path(name).stem.replace("-", " ").replace("_", " ").capitalize()


def file_record(path, name):
    return {"id": name, "label": label_file(name), "type": path.suffix[1:], "bytes": path.stat().st_size}


def read_saved(path, fallback=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else fallback


def filter_values(filters, fields):
    selected = {}
    for item in filters:
        key, separator, value = item.partition(":")
        if not separator or key not in fields or not value or key in selected:
            raise HTTPException(422, "Use distinct column:value filters from the selected data table.")
        selected[key] = value
    return selected


def matches(row, filters):
    return all(row.get(key) == value for key, value in filters.items())


def table_page(path, filters, search, page, size):
    matching, total = [], 0
    options = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames or []
        selected = filter_values(filters, columns)
        dimensions = [name for name in columns if name in DIMENSIONS]
        search = search.casefold()
        start = (page - 1) * size
        for row in reader:
            for key in dimensions:
                if row[key] and len(options[key]) <= 150:
                    options[key].add(row[key])
            if matches(row, selected) and (not search or any(search in (value or "").casefold() for value in row.values())):
                if start <= total < start + size:
                    matching.append(row)
                total += 1
    return {"columns": columns, "rows": matching, "total": total, "options": {
        key: sorted(values) for key, values in options.items() if 1 < len(values) <= 150}}


def finite(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def trade_series(path, configuration, symbol):
    values = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if not matches(row, configuration) or (symbol and row["symbol"] != symbol) or row.get("scored") == "False":
                continue
            exit_date = row.get("exit_date") or row.get("exit")
            realized = finite(row["realized_r"])
            if exit_date and realized is not None:
                values.append((exit_date, row["symbol"], row["signal"], realized, finite(row.get("net_pnl"))))
    values.sort()
    by_day = defaultdict(float)
    for day, _, _, realized, _ in values:
        by_day[day] += realized
    cumulative, peak, points = 0.0, 0.0, []
    for day, result in by_day.items():
        cumulative += result
        peak = max(peak, cumulative)
        points.append({"date": day, "cumulative_r": cumulative, "drawdown_r": cumulative - peak})
    scored = [pnl for *_, pnl in values if pnl is not None]
    return {"curve": points, "returns": [row[3] for row in values], "trades": len(values),
            "win_rate": sum(pnl > 0 for pnl in scored) / len(scored) if scored else None}


def research_lab_router(artifacts=ARTIFACTS, docs=DOCS):
    router = APIRouter(prefix="/api/research-lab", tags=["local research lab"])
    artifacts, docs = artifacts.resolve(), docs.resolve()
    router.include_router(phase4_router(artifacts))

    def saved_path(name):
        path = artifacts / name
        if path.is_file() and path.resolve() == path:
            return path
        if name in SUMMARY_TABLES:
            path = ROOT / "results" / name
            if path.is_file() and path.resolve() == path:
                return path
        return None

    def allowed_file(name):
        file = saved_path(name) if name in SAVED_FILES else None
        if file is None:
            raise HTTPException(404, "This saved research artifact is unavailable.")
        return file

    @router.get("")
    def index():
        phases = []
        for phase in PHASES:
            files = []
            for name in sorted(phase.artifacts):
                path = saved_path(name)
                if path is not None:
                    files.append(file_record(path, name))
            evidence = {item["id"] for item in files}
            needs = {name for name in phase.artifacts if name.endswith(("-ledger.json", "-report.md"))}
            inputs = SUMMARY_INPUTS.get(phase.id)
            summary_only = inputs is not None and (not needs <= evidence or not all(
                (ROOT / "research" / ".cache" / name / "manifest.json").is_file() for name in inputs
            ))
            phases.append({"id": phase.id, "title": phase.title, "date": phase.day, "status": phase.status,
                           "question": phase.question, "conclusion": phase.conclusion, "files": files,
                           "summary_only": summary_only,
                           "configurations": phase.configurations if any(item["id"] == phase.configurations for item in files) else None})
        evidence = [row for name in VERIFICATION for row in (read_saved(artifacts / name, []) or [])]
        return {"phases": phases, "verification": evidence, "series": [key for key, (name, _) in SERIES.items() if (artifacts / name).is_file()]}

    @router.get("/phase/{identifier}")
    def notes(identifier: str):
        phase = next((phase for phase in PHASES if phase.id == identifier), None)
        if phase is None:
            raise HTTPException(404, "Unknown research phase.")
        sections = document_sections(docs / "research.md")
        if phase.id in {"1", "2.5"}:
            changelog = (docs / "changelog.md").read_text(encoding="utf-8")
            baseline = changelog.split("## Phase 1 baseline\n", 1)[-1].split("\nFor every", 1)[0]
            sections["1"] = baseline
            sections["2.5"] = "\n".join(line for line in changelog.splitlines() if line.startswith("- Added the Phase 2.5 React dashboard"))
        return {"markdown": sections.get(phase.id, "").strip(), "protocols": [
            {"title": label_file(name), "markdown": (docs / name).read_text(encoding="utf-8")}
            for name in phase.documents if (docs / name).is_file()]}

    @router.get("/table/{name:path}")
    def table(name: str, filters: Annotated[list[str], Query(max_length=16)] = [],
              search: Annotated[str, Query(max_length=100)] = "", page: Annotated[int, Query(ge=1, le=100000)] = 1,
              size: Annotated[int, Query(ge=1, le=250)] = 25):
        path = allowed_file(name)
        if path.suffix != ".csv":
            raise HTTPException(404, "The saved file is not a CSV research table.")
        return table_page(path, filters, search, page, size)

    @router.get("/report/{name:path}")
    def report(name: str):
        path = allowed_file(name)
        if path.suffix != ".md":
            raise HTTPException(404, "No Markdown report is available for this artifact.")
        return {"markdown": path.read_text(encoding="utf-8")}

    @router.get("/file/{name:path}")
    def download(name: str):
        path = allowed_file(name)
        headers = {"X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin"}
        if path.suffix == ".html":
            headers["Content-Security-Policy"] = ("sandbox allow-scripts allow-downloads; default-src 'none'; "
                "script-src 'unsafe-inline' 'unsafe-eval' blob:; style-src 'unsafe-inline'; img-src data: blob:; worker-src blob:")
            return FileResponse(path, media_type="text/html", headers=headers)
        return FileResponse(path, filename=path.name, headers=headers)

    @router.get("/integrity")
    def integrity():
        archive = read_saved(artifacts / "alpaca-intraday-archive/stage-1-audit.json")
        eligibility = read_saved(artifacts / "alpaca-intraday-integrity/integrity.json")
        coverage_path = artifacts / "alpaca-intraday-archive/stage-1-symbol-year.csv"
        if archive is None or not coverage_path.is_file():
            return {"available": False}
        with coverage_path.open(newline="", encoding="utf-8") as stream:
            coverage = [row for row in csv.DictReader(stream) if row["year"] != "all"]
        return {"available": True, "passed": archive["passed"], "issues": archive["material_issues"],
                "symbols": [stock["symbol"] for stock in archive["securities"]], "coverage": coverage,
                "warmup": [archive["warmup_first_session"], archive["warmup_last_session"]],
                "dividends": eligibility["dividends"] if eligibility else [],
                "adjusted_bars_verified": eligibility["adjusted_bars_verified"] if eligibility else None,
                "restricted": eligibility is not None and not eligibility["stage_1_gate_passed"]}

    @router.get("/series/{source}")
    def series(source: str, formation: int = 60, cap: int = 5, execution: str = "", arm: str = "", scenario: str = "",
               partition: str = "", symbol: Annotated[str, Query(max_length=16)] = ""):
        if source not in SERIES:
            raise HTTPException(404, "Unknown saved trade series.")
        name, defaults = SERIES[source]
        selectors = {"execution": execution, "arm": arm, "scenario": scenario, "partition": partition}
        selected = {key: selectors[key] or value for key, value in defaults.items()}
        return trade_series(allowed_file(name), {"formation": str(formation), "cap": str(cap), **selected}, symbol.upper())

    return router
