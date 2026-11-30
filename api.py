"""Loopback API for Range Radar's web dashboard."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, closing
from dataclasses import asdict
from datetime import date
from decimal import Decimal
import json
import logging
from math import isfinite
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, create_model
import plotly
from starlette.middleware.trustedhost import TrustedHostMiddleware

from charts import ChartLayers, ENTRY_COLOR, RISK_COLOR, TARGET_COLOR, price_chart
from knowledge_base import dashboard_markdown, load_documents
import market_data
from research_dashboard import BUNDLE, research_router
from range_detection import RangeMetrics, RangeRules, SupportReview
from scan_service import Result, Scan, evaluate, ranked_results, run_market_scan, snapshot_results
from trade_setups import SetupRules, analyze_setups
from trade_simulator import simulate_trade

DIST = Path(__file__).resolve().parent / "frontend" / "dist"
SYMBOL = r"^[A-Z0-9][A-Z0-9.\-]{0,15}$"
LOGGER = logging.getLogger(__name__)

# Bounds match the Streamlit controls. Defaults come from the Python rules.
# Each tuple contains the field, UI label, minimum, maximum, step and Learn topic.
SCAN_FIELDS = (
    ("lookback", "Range lookback · sessions", 20, 252, 1, "glossary/trading-sessions"),
    ("min_average_volume", "Minimum avg. daily shares · 20 sessions", 0, None, 100_000, "glossary/average-daily-volume"),
    ("min_quality", "Minimum range quality", 0, 100, 1, "glossary/range-quality"),
    ("min_width_pct", "Minimum range width · %", 0, 100, 0.5, "glossary/range-width"),
    ("max_width_pct", "Maximum range width · %", 0, 100, 0.5, "glossary/range-width"),
    ("min_touches", "Minimum touches per zone", 1, 20, 1, "glossary/touches"),
    ("min_alternations", "Minimum changes between zones", 1, 30, 1, "glossary/side-changes"),
    ("min_touch_gap", "Minimum sessions between touches", 1, 20, 1, "glossary/touch-spacing"),
    ("pivot_radius", "Pivot confirmation · bars per side", 1, 9, 1, "glossary/pivot-confirmation"),
    ("zone_tolerance_atr", "Zone half-width · ATR multiple", 0.05, 3.0, 0.05, "glossary/zone-half-width"),
    ("min_containment_pct", "Minimum closes inside range · %", 0.0, 100.0, 1, "glossary/close-containment"),
    ("max_trend_ratio", "Maximum trend · fraction of width", 0.0, 2.0, 0.05, "glossary/trend-ratio"),
    ("watch_below_pct", "Watch at or below · % of range", 0.0, 100.0, 1, "glossary/watch-area"),
    ("support_review_sessions", "Recent support review · sessions", 2, 60, 1, "glossary/support-integrity"),
    ("reclaim_confirmation_closes", "Consecutive reclaim closes", 1, 19, 1, "glossary/reclaimed-support"),
)
SETUP_FIELDS = (
    ("base_lookback", "Setup range lookback · sessions", 20, 252, 1, "methodology/visual-setup-replay"),
    ("breakout_buffer_pct", "Breakout buffer · % of range width", 0.0, 100.0, 1, "glossary/breakout"),
    ("breakout_volume_multiple", "Breakout volume · multiple of prior average", 0.0, 10.0, 0.05, "glossary/breakout"),
    ("retest_window", "Retest window · sessions", 1, 60, 1, "glossary/pullback"),
    ("retest_tolerance_pct", "Retest tolerance · % of range width", 0.0, 50.0, 1, "glossary/pullback"),
    ("entry_band_position_pct", "Default entry · % of entry band", 0.0, 100.0, 1, "methodology/hypothetical-trade-levels"),
    ("stop_buffer_pct", "Stop buffer · % of range width", 0.1, 100.0, 1, "glossary/invalidation"),
    ("breakout_target_multiple", "Breakout target · multiple of range width", 0.25, 10.0, 0.25, "methodology/hypothetical-trade-levels"),
    ("range_target_zone_pct", "Range target · % through resistance band", 0.0, 100.0, 1, "methodology/hypothetical-trade-levels"),
    ("min_reward_to_risk", "Minimum reward / risk", 0.0, 10.0, 0.1, "glossary/reward-to-risk"),
)


def settings_model(name, rules, settings):
    return create_model(name, __config__=ConfigDict(extra="forbid", allow_inf_nan=False), **{
        key: (type(getattr(rules, key)), Field(default=getattr(rules, key), ge=low, le=high))
        for key, _, low, high, _, _ in settings
    })


ScanSettings = settings_model("ScanSettings", RangeRules(), SCAN_FIELDS)
SetupSettings = settings_model("SetupSettings", SetupRules(), SETUP_FIELDS)


class ScanRequest(BaseModel):
    rules: ScanSettings = Field(default_factory=ScanSettings)
    refresh: bool = False


class ChartRequest(BaseModel):
    symbol: str = Field(pattern=SYMBOL)
    snapshot_id: str | None = None
    as_of: date | None = None
    setup_rules: SetupSettings = Field(default_factory=SetupSettings)
    layers: ChartLayers = Field(default_factory=ChartLayers)


class ScenarioRequest(BaseModel):
    entry: Decimal
    target: Decimal
    stop: Decimal
    budget: Decimal


class WatchRequest(BaseModel):
    watched: bool


class ScanJobs:
    """A single worker with independent job progress and published results."""

    def __init__(self):
        self.lock = Lock()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="market-scan")
        self.job: dict | None = None
        self.saved: Scan | None = None

    def current(self) -> Scan | None:
        with self.lock:
            self.saved = snapshot_results(self.saved)
            return self.saved

    def status(self) -> dict | None:
        with self.lock:
            return self.job.copy() if self.job else None

    def start(self, rules, refresh) -> dict:
        with self.lock:
            if self.job and self.job["state"] == "running":
                return self.job.copy()
            self.job = {"id": uuid4().hex, "state": "running", "done": 0, "total": 0, "message": "Loading S&P 500 membership"}
            self.worker.submit(self._scan, rules, refresh)
            return self.job.copy()

    def _update(self, **changes) -> None:
        with self.lock:
            self.job.update(changes)

    def _scan(self, rules, refresh) -> None:
        def report(done, total):
            self._update(done=done, total=total, message=f"Checked {done} of {total} symbols")

        try:
            scan = run_market_scan(rules, refresh, report)
        except RuntimeError as error:
            self._update(state="failed", message=str(error))
        except Exception:
            LOGGER.exception("Market scan failed")
            self._update(state="failed", message="The scan failed. See the local server log. Any previous scan has been kept.")
        else:
            self._update(state="complete", snapshot_id=scan.id, message="Scan complete")


def _fields(settings) -> list[dict]:
    return [
        dict(key=key, label=label, min=low, max=high, step=step, topic=topic)
        for key, label, low, high, step, topic in settings
    ]


def _review(review: SupportReview | None) -> dict | None:
    if review is None:
        return None
    return {"state": review.state, "summary": review.summary, "confirmation": review.confirmation_rule}


def _metrics(metrics: RangeMetrics | None) -> dict | None:
    if metrics is None:
        return None
    return {
        **asdict(metrics),
        "support": {**asdict(metrics.support), "low": metrics.support.low, "high": metrics.support.high},
        "resistance": {**asdict(metrics.resistance), "low": metrics.resistance.low, "high": metrics.resistance.high},
        "raw_quality": metrics.score_breakdown.raw_total,
    }


def _row(rank, item: Result) -> dict:
    history, assessment = item.history, item.assessment
    metrics = assessment.metrics
    return {
        **asdict(item.member), "rank": rank, "status": assessment.status, "reason": assessment.reason,
        "quality": metrics.quality if metrics else None, "position": metrics.position_pct if metrics else None,
        "width": metrics.width_pct if metrics else None, "review": _review(assessment.support_review),
        "support_touches": len(metrics.support.touches) if metrics else None,
        "resistance_touches": len(metrics.resistance.touches) if metrics else None,
        "volume": assessment.average_volume if isfinite(assessment.average_volume) else None,
        "coverage": history.status, "coverage_detail": history.detail,
        "close": float(history.bars["Close"].iloc[-1]) if len(history.bars) else None,
    }


def _source(latest, histories=(), session=None, fallback=None) -> dict:
    last = max((item.last_download_at for item in histories if item.last_download_at is not None), default=fallback)
    count = sum(len(item.bars) for item in histories)
    fresh = sum(item.downloaded_sessions for item in histories)
    source = "No bars in view" if not count else "Cached" if not fresh else (
        "Freshly downloaded" if count == fresh else "Mixed (fresh + cached)"
    )
    coverage = {item.status for item in histories}
    status = "Not checked"
    if session is not None and session != latest:
        status = "Stale scan"
    elif len(coverage) > 1:
        status = "Partial coverage"
    elif coverage:
        status = "Current" if coverage == {"Complete"} else next(iter(coverage))
    return {"provider": market_data.DATA_PROVIDER, "latest_session": str(latest.date()), "downloaded_at": last, "source": source, "freshness": status}


def _summary(scan: Scan) -> dict:
    return {
        "id": scan.id, "session": str(scan.session.date()), "finished_at": scan.finished_at,
        "note": scan.note, "rules": asdict(scan.rules),
        "counts": dict(Counter(item.assessment.status for item in scan.results)),
        "coverage": dict(Counter(item.history.status for item in scan.results)),
        "rows": [_row(rank, item) for rank, item in ranked_results(scan.results)],
    }


def _setup(setup) -> dict:
    levels = setup.levels
    return {
        "pattern": setup.pattern, "status": setup.status, "reason": setup.reason,
        "confirmation": setup.confirmation, "invalidation": setup.invalidation,
        "metrics": _metrics(setup.metrics), "review": _review(setup.support_review),
        "levels": {**asdict(levels), "entry": levels.entry, "reward_to_risk": levels.reward_to_risk} if levels else None,
    }


def create_app(*, research_path: Path = BUNDLE) -> FastAPI:
    jobs = ScanJobs()

    @asynccontextmanager
    async def lifespan(_):
        yield
        jobs.worker.shutdown(wait=True)

    app = FastAPI(title="Range Radar", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])
    app.include_router(research_router(research_path))

    @app.middleware("http")
    async def protect_local_writes(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method in {"POST", "PUT"} and origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Use the local Range Radar origin."}, status_code=403)
        return await call_next(request)

    @app.get("/api/bootstrap")
    def bootstrap():
        scan = jobs.current()
        latest = market_data.completed_sessions(1)[0]
        with closing(market_data.open_store()) as db:
            members = {member.symbol: member for member in market_data.cached_universe(db)}
            last = market_data.latest_cached_download(db)
        watchlist = market_data.read_watchlist()
        if scan:
            members.update((item.member.symbol, item.member) for item in scan.results)
        members.update((member.symbol, member) for member in watchlist)
        return {
            "snapshot": _summary(scan) if scan else None,
            "source": _source(latest, [item.history for item in scan.results], scan.session) if scan else _source(latest, fallback=last),
            "symbols": [asdict(member) for member in sorted(members.values(), key=lambda member: member.symbol)],
            "watchlist": watchlist, "job": jobs.status(),
            "defaults": {"scan": asdict(RangeRules()), "setup": asdict(SetupRules()), "layers": asdict(ChartLayers())},
            "fields": {"scan": _fields(SCAN_FIELDS), "setup": _fields(SETUP_FIELDS)},
        }

    @app.get("/api/source")
    def source():
        scan = jobs.current()
        latest = market_data.completed_sessions(1)[0]
        if scan:
            return _source(latest, [item.history for item in scan.results], scan.session)
        with closing(market_data.open_store()) as db:
            return _source(latest, fallback=market_data.latest_cached_download(db))

    @app.get("/api/scan")
    def scan_status():
        return jobs.status()

    @app.post("/api/scan", status_code=202)
    def start_scan(request: ScanRequest):
        rules = RangeRules(**request.rules.model_dump())
        if rules.min_width_pct > rules.max_width_pct:
            raise HTTPException(422, "Minimum range width must be at or below the maximum.")
        if rules.reclaim_confirmation_closes >= rules.support_review_sessions:
            raise HTTPException(422, "Consecutive reclaim closes must be fewer than the support review sessions.")
        return jobs.start(rules, request.refresh)

    @app.post("/api/analysis")
    def analysis(request: ChartRequest):
        scan = jobs.current()
        if request.snapshot_id and (scan is None or request.snapshot_id != scan.id):
            raise HTTPException(409, "The scan changed. Select the symbol again in the latest results.")
        rules = scan.rules if scan else RangeRules()
        latest = market_data.completed_sessions(1)[0]
        item = next((item for item in scan.results if item.member.symbol == request.symbol), None) if scan else None
        session = scan.session if scan and item is not None else latest
        if item is None:
            with closing(market_data.open_store()) as db:
                member = next((member for member in market_data.cached_universe(db) if member.symbol == request.symbol), None)
                if member is None:
                    member = next((member for member in market_data.read_watchlist() if member.symbol == request.symbol), None)
                if member is None:
                    raise HTTPException(404, "Symbol is outside the local S&P 500 membership and watchlist.")
                item = evaluate(member, market_data.cached_history(db, request.symbol, market_data.completed_sessions(rules.lookback)), rules)
        history = item.history
        full_bars = history.bars
        output = {
            "row": _row(None, item), "scanner_metrics": _metrics(item.assessment.metrics),
            "source": _source(latest, [history], session),
            "sessions": [value.date().isoformat() for value in full_bars.index],
            "as_of": None, "setup": None, "figure": None,
        }
        if full_bars.empty:
            return output
        if request.as_of and (history.status != "Complete" or request.as_of.isoformat() not in output["sessions"]):
            raise HTTPException(422, "Choose a completed session available for this stock.")
        bars = full_bars.loc[:request.as_of.isoformat()] if request.as_of else full_bars
        setup = chart_metrics = None
        if history.status == "Complete":
            setup = analyze_setups(bars, rules, SetupRules(**request.setup_rules.model_dump()))
            chart_metrics = setup.current.metrics
            if chart_metrics is None and bars.index[-1] == full_bars.index[-1]:
                chart_metrics = item.assessment.metrics
        figure = price_chart(bars, chart_metrics, analysis=setup, layers=request.layers)
        return {
            **output, "as_of": bars.index[-1].date().isoformat(), "setup": _setup(setup.current) if setup else None,
            "figure": json.loads(figure.to_json()),
            "trade_colors": {"entry": ENTRY_COLOR, "target": TARGET_COLOR, "stop": RISK_COLOR},
        }

    @app.post("/api/simulator")
    def simulator(request: ScenarioRequest):
        try:
            result = simulate_trade(request.entry, request.target, request.stop, request.budget)
        except (ValueError, ArithmeticError) as error:
            raise HTTPException(422, str(error)) from error
        return {key: str(value) if isinstance(value, Decimal) else value for key, value in asdict(result).items()}

    @app.get("/api/watchlist")
    def watchlist():
        return market_data.read_watchlist()

    @app.put("/api/watchlist/{symbol}")
    def update_watchlist(symbol: str, request: WatchRequest):
        scan = jobs.current()
        with closing(market_data.open_store()) as db:
            members = {member.symbol: member for member in market_data.cached_universe(db)}
        members.update((member.symbol, member) for member in market_data.read_watchlist())
        if scan:
            members.update((item.member.symbol, item.member) for item in scan.results)
        if symbol not in members:
            raise HTTPException(404, "Unknown local symbol.")
        market_data.set_watched(members[symbol], request.watched)
        return market_data.read_watchlist()

    @app.get("/api/docs")
    def docs():
        return {
            key: {
                "title": document.title, "markdown": dashboard_markdown(document.markdown),
                "sections": {
                    slug: {"title": section.title, "definition": section.definition}
                    for slug, section in document.sections.items()
                },
            }
            for key, document in load_documents().items()
        }

    @app.get("/api/plotly.js", include_in_schema=False)
    def plotly_bundle():
        bundle = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
        return FileResponse(bundle, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def dashboard():
        index = DIST / "index.html"
        if not index.is_file():
            raise HTTPException(503, "Build the Range Radar frontend first. See README.md.")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
