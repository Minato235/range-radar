"""Read-only local interface to the published historical research bundle."""

from contextlib import closing, contextmanager
from datetime import date
import json
import logging
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query


BUNDLE = Path(__file__).resolve().parent / "artifacts" / "research-dashboard.sqlite3"
SCHEMA = 1
TABLES = {"configurations", "distinct", "coverage", "concentration", "uncertainty", "cohorts", "verification"}
TRAINING = {"start": "2016-01-01", "end": "2020-12-31"}
LOGGER = logging.getLogger(__name__)


def initialize(db):
    db.executescript(f"""
        PRAGMA user_version = {SCHEMA};
        CREATE TABLE sections (id TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE reports (id TEXT PRIMARY KEY, title TEXT NOT NULL, markdown TEXT NOT NULL);
        CREATE TABLE samples (id INTEGER PRIMARY KEY, value TEXT NOT NULL, figure TEXT NOT NULL);
        CREATE TABLE trades (
            id INTEGER PRIMARY KEY, study TEXT NOT NULL, strategy TEXT NOT NULL, symbol TEXT NOT NULL,
            signal TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT,
            execution TEXT, formation INTEGER, cap INTEGER, cost TEXT, value TEXT NOT NULL
        );
        CREATE INDEX trade_order ON trades (signal DESC, id DESC);
        CREATE INDEX trade_scope ON trades (study, strategy, symbol, signal);
        CREATE TABLE tapes (study TEXT NOT NULL, symbol TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (study, symbol));
    """)


class ResearchUnavailable(Exception):
    pass


@contextmanager
def research_db(path):
    if not path.is_file():
        raise ResearchUnavailable("Publish your local research artifacts to open these results.")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA:
                raise ResearchUnavailable("This research bundle needs to be republished for the current application.")
            yield db
    except sqlite3.Error as error:
        LOGGER.warning("Research bundle could not be read: %s", error)
        raise ResearchUnavailable("The local research bundle could not be read. Republish it from saved artifacts.") from error


def _section(db, name, default=None):
    row = db.execute("SELECT value FROM sections WHERE id = ?", (name,)).fetchone()
    return json.loads(row[0]) if row else default


def research_router(path):
    router = APIRouter(prefix="/api/research", tags=["local research"])

    @router.get("")
    def summary():
        try:
            with research_db(path) as db:
                return {
                    "available": True, "training": TRAINING, **_section(db, "overview", {}),
                    "tables": [name for name, in db.execute("SELECT id FROM sections WHERE id != 'overview' ORDER BY id")],
                    "reports": [{"id": name, "title": title} for name, title in db.execute("SELECT id,title FROM reports ORDER BY id")],
                    "sample_count": db.execute("SELECT count(*) FROM samples").fetchone()[0],
                }
        except ResearchUnavailable as error:
            return {"available": False, "training": TRAINING, "message": str(error), "tables": [], "reports": [], "sample_count": 0}

    @router.get("/table/{name}")
    def table(name: str):
        if name not in TABLES:
            raise HTTPException(404, "Unknown research table.")
        try:
            with research_db(path) as db:
                return {"rows": _section(db, name, [])}
        except ResearchUnavailable:
            return {"rows": []}

    @router.get("/reports/{name}")
    def report(name: str):
        try:
            with research_db(path) as db:
                row = db.execute("SELECT title,markdown FROM reports WHERE id = ?", (name,)).fetchone()
                if row:
                    return {"title": row[0], "markdown": row[1]}
        except ResearchUnavailable:
            pass
        raise HTTPException(404, "This report is unavailable in the local bundle.")

    @router.get("/samples")
    def samples():
        try:
            with research_db(path) as db:
                return {"rows": [json.loads(value) for value, in db.execute("SELECT value FROM samples ORDER BY id")]}
        except ResearchUnavailable:
            return {"rows": []}

    @router.get("/samples/{case}")
    def sample(case: int):
        try:
            with research_db(path) as db:
                row = db.execute("SELECT value,figure FROM samples WHERE id = ?", (case,)).fetchone()
                if row:
                    return {**json.loads(row[0]), "figure": json.loads(row[1])}
        except ResearchUnavailable:
            pass
        raise HTTPException(404, "This reviewed chart is unavailable in the local bundle.")

    @router.get("/trades")
    def trades(
        symbol: Annotated[str, Query(max_length=16)] = "",
        study: Annotated[str, Query(max_length=32)] = "",
        strategy: Annotated[str, Query(max_length=32)] = "",
        outcome: Annotated[str, Query(max_length=24)] = "",
        reason: Annotated[str, Query(max_length=160)] = "",
        execution: Annotated[str, Query(max_length=32)] = "",
        cost: Annotated[str, Query(max_length=32)] = "",
        formation: Annotated[int | None, Query(ge=1, le=100)] = None,
        cap: Annotated[int | None, Query(ge=1, le=30)] = None,
        start: date | None = None, end: date | None = None,
        search: Annotated[str, Query(max_length=100)] = "",
        sort: Literal["signal", "symbol", "outcome", "realized_r"] = "signal",
        direction: Literal["asc", "desc"] = "desc",
        page: Annotated[int, Query(ge=1, le=100_000)] = 1,
        size: Annotated[int, Query(ge=1, le=50)] = 25,
    ):
        if start and end and start > end:
            raise HTTPException(422, "Start date must be on or before end date.")
        pairs = (
            ("symbol = ?", symbol.strip().upper()), ("study = ?", study), ("strategy = ?", strategy),
            ("outcome = ?", outcome), ("reason = ?", reason), ("execution = ?", execution), ("cost = ?", cost),
            ("formation = ?", formation), ("cap = ?", cap),
            ("signal >= ?", start and start.isoformat()), ("signal <= ?", end and end.isoformat()),
        )
        active = [(sql, value) for sql, value in pairs if value]
        if search.strip():
            active.append(("instr(lower(symbol || ' ' || signal || ' ' || outcome || ' ' || replace(coalesce(reason, ''), '_', ' ')), ?) > 0",
                           search.strip().lower().replace("_", " ")))
        predicate = " WHERE " + " AND ".join(sql for sql, _ in active) if active else ""
        values = [value for _, value in active]
        order = {"realized_r": "CAST(json_extract(value, '$.realized_r') AS REAL)"}.get(sort, sort)
        try:
            with research_db(path) as db:
                total = db.execute("SELECT count(*) FROM trades" + predicate, values).fetchone()[0]
                rows = db.execute(
                    f"SELECT id,value FROM trades{predicate} ORDER BY {order} {direction} NULLS LAST,signal DESC,id DESC LIMIT ? OFFSET ?",
                    [*values, size, (page - 1) * size],
                )
                return {"total": total, "page": page, "size": size, "rows": [{"id": key, **json.loads(value)} for key, value in rows]}
        except ResearchUnavailable:
            return {"total": 0, "page": page, "size": size, "rows": []}

    @router.get("/trades/{key}/chart")
    def chart(key: int):
        from research.trade_dashboard_chart import historical_figure

        try:
            with research_db(path) as db:
                row = db.execute("SELECT study,symbol,value FROM trades WHERE id = ?", (key,)).fetchone()
                if row:
                    tape = db.execute("SELECT value FROM tapes WHERE study = ? AND symbol = ?", row[:2]).fetchone()
                    if tape:
                        result = historical_figure(json.loads(row[2]), json.loads(tape[0]))
                        if result:
                            return result
        except ResearchUnavailable:
            pass
        raise HTTPException(404, "The saved price window for this record is unavailable.")

    return router
