"""Shared scan orchestration and durable snapshots for the local dashboards."""

from contextlib import closing
from dataclasses import asdict, dataclass
import json
from math import isfinite
import time
from uuid import uuid4
import zlib

import pandas as pd

import market_data
from market_data import BarHistory, Member
from range_detection import Assessment, QualityBreakdown, RangeMetrics, RangeRules, SupportReview, Zone, assess_range


@dataclass
class Result:
    member: Member
    history: BarHistory
    assessment: Assessment


@dataclass
class Scan:
    id: str
    results: list[Result]
    session: pd.Timestamp
    rules: RangeRules
    note: str | None
    finished_at: float

    def streamlit_payload(self):
        return self.results, self.session, self.rules, self.note


def evaluate(member: Member, history: BarHistory, rules: RangeRules) -> Result:
    if history.status == "Complete":
        assessment = assess_range(history.bars, rules)
    else:
        assessment = Assessment("Reject", float("nan"), history.detail)
    return Result(member, history, assessment)


def run_market_scan(rules: RangeRules, refresh: bool, progress=lambda *_: None) -> Scan:
    sessions = market_data.completed_sessions(rules.lookback)
    with closing(market_data.open_store()) as db:
        members, note = market_data.load_universe(db)
        by_symbol = {member.symbol: member for member in members}
        results = [
            evaluate(by_symbol[symbol], history, rules)
            for symbol, history in market_data.load_histories(db, list(by_symbol), sessions, refresh, progress)
        ]
        downloaded = any(item.history.downloaded_sessions for item in results)
        if refresh and not downloaded:
            raise RuntimeError("The requested refresh returned no valid price bars. Any previous scan has been kept.")
        if not downloaded and not any(item.history.status == "Complete" for item in results):
            raise RuntimeError("No complete price histories were available for this scan. Any previous scan has been kept.")
        scan = Scan(uuid4().hex, results, sessions[-1], rules, note, time.time())
        _save(db, scan)
    return scan


def ranked_results(results: list[Result]) -> list[tuple[int | None, Result]]:
    qualified = sorted(
        (item for item in results if item.assessment.status != "Reject"),
        key=lambda item: (-item.assessment.metrics.quality, item.member.symbol),
    )
    rejects = (item for item in results if item.assessment.status == "Reject")
    return list(enumerate(qualified, start=1)) + [(None, item) for item in rejects]


def snapshot_results(cached: Scan | None = None) -> Scan | None:
    """Read the last published snapshot, reusing the caller's decoded copy if current."""
    with closing(market_data.open_store()) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'saved_scan'").fetchone()
        if not exists:
            return None
        row = db.execute("SELECT scan_id FROM saved_scan WHERE slot = 1").fetchone()
        if row is None:
            return None
        if cached and row[0] == cached.id:
            return cached
        payload = db.execute("SELECT payload FROM saved_scan WHERE slot = 1").fetchone()[0]
    data = json.loads(zlib.decompress(payload))
    return Scan(
        data["id"], [_result(item) for item in data["results"]], pd.Timestamp(data["session"]),
        RangeRules(**data["rules"]), data["note"], data["finished_at"],
    )


def _save(db, scan: Scan) -> None:
    records = []
    for item in scan.results:
        bars = item.history.bars
        assessment = asdict(item.assessment)
        if not isfinite(item.assessment.average_volume):
            assessment["average_volume"] = None
        records.append({
            "member": asdict(item.member),
            "history": {
                "status": item.history.status,
                "detail": item.history.detail,
                "downloaded_sessions": item.history.downloaded_sessions,
                "last_download_at": item.history.last_download_at,
                "sessions": [date.date().isoformat() for date in bars.index],
                "ohlcv": bars.to_numpy().tolist(),
            },
            "assessment": assessment,
        })
    payload = zlib.compress(json.dumps({
        "id": scan.id, "session": scan.session.date().isoformat(), "rules": asdict(scan.rules),
        "note": scan.note, "finished_at": scan.finished_at, "results": records,
    }, default=lambda value: value.isoformat(), allow_nan=False).encode())
    with db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS saved_scan (
                slot INTEGER PRIMARY KEY CHECK (slot = 1), scan_id TEXT NOT NULL, payload BLOB NOT NULL
            )
        """)
        db.execute("INSERT OR REPLACE INTO saved_scan VALUES (1, ?, ?)", (scan.id, payload))


def _zone(data: dict) -> Zone:
    return Zone(data["center"], data["half_width"], tuple(data["touches"]))


def _result(record: dict) -> Result:
    history = record["history"]
    index = pd.DatetimeIndex(history.pop("sessions"))
    bars = pd.DataFrame(history.pop("ohlcv"), columns=market_data.COLUMNS, index=index)
    assessment = record["assessment"]
    metrics = assessment["metrics"]
    if metrics is not None:
        metrics["support"] = _zone(metrics["support"])
        metrics["resistance"] = _zone(metrics["resistance"])
        metrics["score_breakdown"] = QualityBreakdown(**metrics["score_breakdown"])
        assessment["metrics"] = RangeMetrics(**metrics)
    review = assessment["support_review"]
    if review is not None:
        review["zone"] = _zone(review["zone"])
        review["last_break"] = pd.Timestamp(review["last_break"]) if review["last_break"] else None
        assessment["support_review"] = SupportReview(**review)
    if assessment["average_volume"] is None:
        assessment["average_volume"] = float("nan")
    return Result(Member(**record["member"]), BarHistory(bars, **history), Assessment(**assessment))
