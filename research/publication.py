"""Read approved research receipts. This module never runs a study or fetches prices."""

from datetime import date
import logging
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator


LOG = logging.getLogger(__name__)
PARTITIONS = {"training": (2016, 2020), "validation": (2021, 2022)}
MAX_BYTES = 64 * 1024 * 1024
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")]
Symbol = Annotated[str, Field(pattern=r"^[A-Z0-9][A-Z0-9.\-]{0,23}$")]
Text = Annotated[str, Field(min_length=1, max_length=4000)]
Count = Annotated[int, Field(ge=0)]
Rate = Annotated[FiniteFloat, Field(ge=0, le=1)]
Strategy = Literal["range_bounce", "low_52_day", "low_52_week"]
FunnelStage = Literal["listed", "liquid", "complete", "pattern", "entry", "risk", "executed", "outcomes"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Period(Record):
    partition: Literal["training", "validation"]
    start: date
    end: date


class Manifest(Record):
    id: Identifier
    source: Text
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    coverage: Text


class Configuration(Record):
    strategy: Strategy
    entry: Literal["direct", "confirmed", "control"]
    stop_atr: FiniteFloat | None = None
    target_buffer: Literal["range_width", "atr"] | None = None
    planned_r: FiniteFloat | None = None
    details: Text


class Annual(Record):
    year: int
    basis: Literal["entry_cohort", "calendar_realized"]
    currency: Literal["USD"] = "USD"
    stocks_scanned: Count | None = None
    eligible_stocks: Count | None = None
    signals: Count | None = None
    executed: Count | None = None
    wins: Count | None = None
    losses: Count | None = None
    breakeven: Count | None = None
    unresolved: Count | None = None
    win_rate: Rate | None = None
    mean_r: FiniteFloat | None = None
    expectancy_r: FiniteFloat | None = None
    expectancy_cash: FiniteFloat | None = None
    profit_factor: FiniteFloat | None = None
    mean_holding_sessions: FiniteFloat | None = None
    costs: FiniteFloat | None = None
    midyear_open_positions: Count | None = None
    exposure: Rate | None = None
    capital_utilization: Rate | None = None
    max_drawdown: Rate | None = None
    portfolio_model: Text | None = None
    opportunity_cost: Text | None = None

    @model_validator(mode="after")
    def portfolio_metrics_have_a_model(self):
        if self.portfolio_model is None and any(
            value is not None for value in (self.capital_utilization, self.max_drawdown)
        ):
            raise ValueError("Capital utilization and drawdown require a portfolio model.")
        return self


class Funnel(Record):
    year: int
    stage: FunnelStage
    unit: Literal["stocks", "opportunities", "trades"]
    accepted: Count | None = None
    excluded: Count | None = None
    unresolved: Count | None = None
    reasons: dict[str, Count] = Field(default_factory=dict)


class Selection(Record):
    date: date
    security_id: Identifier
    symbol: Symbol
    stage: FunnelStage
    status: Literal["accepted", "rejected", "unresolved"]
    reason: Text


class Candle(Record):
    date: date
    open: FiniteFloat
    high: FiniteFloat
    low: FiniteFloat
    close: FiniteFloat

    @model_validator(mode="after")
    def ordered_prices(self):
        if not 0 < self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high:
            raise ValueError("Chart requires valid, ordered OHLC prices.")
        return self


class Zone(Record):
    bottom: FiniteFloat
    top: FiniteFloat

    @model_validator(mode="after")
    def ordered_prices(self):
        if not 0 < self.bottom <= self.top:
            raise ValueError("Zone prices must be positive and ordered.")
        return self


class Trade(Record):
    id: Identifier
    security_id: Identifier
    symbol: Symbol
    signal: date
    entry_date: date
    entry: FiniteFloat
    stop: FiniteFloat
    target: FiniteFloat
    atr: FiniteFloat
    support: Zone
    resistance: Zone | None = None
    touches: list[date] = Field(default_factory=list)
    planned_r: FiniteFloat
    status: Literal["closed", "unresolved"]
    exit_date: date | None = None
    exit: FiniteFloat | None = None
    realized_r: FiniteFloat | None = None
    net_pnl: FiniteFloat | None = None
    exit_reason: Text
    holding_sessions: Count | None = None
    explanation: Text
    candles: list[Candle] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def ordered_path(self):
        exit_fields = (self.exit_date, self.exit, self.realized_r, self.net_pnl)
        if not 0 < self.stop < self.entry < self.target or self.atr <= 0 or self.planned_r < 1.5:
            raise ValueError("Invalid long levels, ATR or net planned R.")
        if self.entry_date <= self.signal or any(touch > self.signal for touch in self.touches):
            raise ValueError("Entry and touch dates must respect the signal clock.")
        if self.status == "closed":
            if any(value is None for value in exit_fields) or self.exit_date < self.entry_date or self.exit < 0:
                raise ValueError("Closed outcomes require a valid exit and scored outcome.")
        elif any(value is not None for value in exit_fields):
            raise ValueError("An unresolved trade cannot supply a realized outcome.")
        dates = [candle.date for candle in self.candles]
        if sorted(set(dates)) != dates:
            raise ValueError("Chart candles must be unique and ordered.")
        return self


class Result(Record):
    schema_version: Literal[1]
    approved: Literal[True]
    experiment_id: Identifier
    title: Text
    strategy_version: Text
    configuration: Configuration
    manifest: Manifest
    period: Period
    execution_assumptions: list[Text] = Field(min_length=1)
    limitations: list[Text] = Field(min_length=1)
    verification: Literal["reported", "reconciled", "summary_only"]
    question: Text | None = None
    hypothesis: Text | None = None
    conclusion: Text | None = None
    next_step: Text | None = None
    annual: list[Annual] = Field(default_factory=list)
    funnel: list[Funnel] = Field(default_factory=list)
    selection: list[Selection] = Field(default_factory=list)
    trades: list[Trade] = Field(default_factory=list)

    @model_validator(mode="after")
    def partition_boundaries(self):
        first, last = PARTITIONS[self.period.partition]
        start, end = self.period.start, self.period.end
        if not first <= start.year <= end.year <= last or end < start:
            raise ValueError("Period exceeds its publishable partition.")
        if self.verification == "summary_only" and (self.selection or self.trades):
            raise ValueError("Summary-only receipts cannot supply row-level evidence.")
        if any(not start.year <= row.year <= end.year for row in (*self.annual, *self.funnel)):
            raise ValueError("Annual rows must be within the declared period.")
        if any(not start <= row.date <= end for row in self.selection):
            raise ValueError("Selection rows must be within the declared period.")
        if len({(row.year, row.basis) for row in self.annual}) != len(self.annual):
            raise ValueError("Duplicate annual row.")
        if len({row.id for row in self.trades}) != len(self.trades):
            raise ValueError("Duplicate trade ID.")
        for trade in self.trades:
            dates = (trade.signal, trade.entry_date, trade.exit_date or trade.entry_date)
            if not all(start <= day <= end for day in dates) or any(candle.date > end for candle in trade.candles):
                raise ValueError("Trade outcome or chart crosses the declared period.")
        return self


def approved_results(root: Path, identifier: str | None = None):
    """Only look in explicit publishable partitions. Skip incomplete/invalid receipts."""
    root = root / "approved-research"
    accepted, duplicates, rejected = {}, set(), 0
    for partition in PARTITIONS:
        directory = root / partition
        if directory.resolve() != directory or not directory.is_dir():
            continue
        files = [directory / f"{identifier}.json"] if identifier else sorted(directory.glob("*.json"))
        for path in files:
            try:
                if path.resolve() != path or not path.is_file():
                    continue
                if path.stat().st_size > MAX_BYTES:
                    raise ValueError("Receipt exceeds size limit.")
                record = Result.model_validate_json(path.read_bytes())
                if record.period.partition != partition or record.experiment_id != path.stem:
                    raise ValueError("Receipt identity does not match its publication location.")
                if record.experiment_id in accepted:
                    duplicates.add(record.experiment_id)
                accepted[record.experiment_id] = record
            except (OSError, ValueError):
                LOG.warning("Skipping an invalid approved research receipt in %s.", partition)
                rejected += 1
    for identifier in duplicates:
        del accepted[identifier]
    return accepted, rejected + len(duplicates)


def phase4_catalog(root: Path):
    receipts, rejected = approved_results(root)
    return {"experiments": [
        result.model_dump(exclude={"approved", "selection", "funnel", "trades"})
        for result in receipts.values()
    ], "rejected_receipts": rejected}


def phase4_router(root: Path):
    router = APIRouter(prefix="/phase-4")

    def find(identifier: Identifier):
        receipts, _ = approved_results(root, identifier)
        if identifier not in receipts:
            raise HTTPException(404, "Approved research result unavailable.")
        return receipts[identifier]

    @router.get("")
    def catalog():
        return phase4_catalog(root)

    @router.get("/{identifier}/annual")
    def annual(identifier: Identifier, year: Annotated[int, Query(ge=2016, le=2025)]):
        return [row for row in find(identifier).annual if row.year == year]

    @router.get("/{identifier}/selection")
    def selection(identifier: Identifier, year: Annotated[int, Query(ge=2016, le=2025)],
                  symbol: Annotated[str, Query(max_length=24)] = "", status: Literal["", "accepted", "rejected", "unresolved"] = "",
                  page: Annotated[int, Query(ge=1)] = 1):
        result = find(identifier)
        symbol = symbol.strip().upper()
        rows = [row for row in result.selection if row.date.year == year
                and (not symbol or row.symbol.upper() == symbol) and (not status or row.status == status)]
        return {"rows": rows[(page - 1) * 25:page * 25], "total": len(rows),
                "funnel": [row for row in result.funnel if row.year == year]}

    @router.get("/{identifier}/trades")
    def trades(identifier: Identifier, year: Annotated[int, Query(ge=2016, le=2025)],
               symbol: Annotated[str, Query(max_length=24)] = "",
               outcome: Literal["", "win", "loss", "flat", "unresolved"] = "",
               sort: Literal["entry_date", "symbol", "status", "exit_reason"] | None = None,
               direction: Literal["asc", "desc"] = "asc",
               page: Annotated[int, Query(ge=1)] = 1):
        symbol = symbol.strip().upper()

        def matches_outcome(row):
            if not outcome:
                return True
            if row.status == "unresolved":
                return outcome == "unresolved"
            return {"win": row.net_pnl > 0, "loss": row.net_pnl < 0, "flat": row.net_pnl == 0}.get(outcome, False)

        rows = [row for row in find(identifier).trades if row.entry_date.year == year
                and (not symbol or row.symbol.upper() == symbol) and matches_outcome(row)]
        if sort:
            rows.sort(key=lambda row: (getattr(row, sort), row.id), reverse=direction == "desc")
        return {"rows": [row.model_dump(include={"id", "security_id", "symbol", "entry_date", "status", "exit_reason"})
                         for row in rows[(page - 1) * 25:page * 25]], "total": len(rows)}

    @router.get("/{identifier}/trades/{trade_id}")
    def trade(identifier: Identifier, trade_id: Identifier):
        for row in find(identifier).trades:
            if row.id == trade_id:
                return row
        raise HTTPException(404, "Saved trade unavailable.")

    return router
