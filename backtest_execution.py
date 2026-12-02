"""Daily execution for a single long-only research stream."""

from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Iterable

import exchange_calendars as xcals


LIQUIDITY_SESSIONS = 20
HOLDING_CAPS = (3, 5, 7, 10, 15, 21)
BASIS_POINTS = Decimal(10_000)


def _require_aware(value: datetime) -> None:
    if value.utcoffset() is None:
        raise ValueError("known_at must be a timezone-aware timestamp.")


@dataclass(frozen=True)
class PatternObservation:
    symbol: str
    pattern: str
    session: date
    known_at: datetime

    def __post_init__(self):
        if type(self.session) is not date:
            raise ValueError("An observation session must be a trading date.")
        _require_aware(self.known_at)


@dataclass(frozen=True)
class Levels:
    entry_low: Decimal
    entry_high: Decimal
    target: Decimal
    stop: Decimal
    invalidation: Decimal

    def __post_init__(self):
        values = (self.entry_low, self.entry_high, self.target, self.stop, self.invalidation)
        if not all(value.is_finite() for value in values) or not (
            0 < self.stop < self.invalidation <= self.entry_low <= self.entry_high < self.target
        ):
            raise ValueError("Require 0 < stop < invalidation <= entry low <= entry high < target.")


@dataclass(frozen=True)
class EntryPlan:
    observation: PatternObservation
    levels: Levels
    known_at: datetime

    def __post_init__(self):
        _require_aware(self.known_at)
        if self.known_at < self.observation.known_at:
            raise ValueError("An entry plan cannot be known before its observation.")


@dataclass(frozen=True)
class DailyBar:
    session: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self):
        if type(self.session) is not date:
            raise ValueError("A bar session must be a trading date.")
        prices = (self.open, self.high, self.low, self.close)
        if not all(price.is_finite() and price > 0 for price in prices) or not (
            self.low <= min(self.open, self.close) and self.high >= max(self.open, self.close)
        ):
            raise ValueError("Daily OHLC must be finite, positive, and ordered.")
        if not self.volume.is_finite() or self.volume < 0:
            raise ValueError("Daily volume must be finite and nonnegative.")


@dataclass(frozen=True)
class ExecutionPolicy:
    holding_sessions: int = 5
    min_average_volume: Decimal = Decimal(2_000_000)
    min_reward_to_risk: Decimal = Decimal("1.5")
    slippage_bps: Decimal = Decimal(5)
    commission_bps: Decimal = Decimal(0)
    commission_per_fill: Decimal = Decimal(0)
    shares: int = 1
    strict_time_cap: bool = False

    def __post_init__(self):
        if type(self.holding_sessions) is not int or self.holding_sessions not in HOLDING_CAPS:
            raise ValueError(f"The holding period must be one of {HOLDING_CAPS} sessions.")
        if type(self.shares) is not int or self.shares <= 0:
            raise ValueError("Trade size must be a positive whole number of shares.")
        amounts = (
            self.min_average_volume, self.min_reward_to_risk, self.slippage_bps,
            self.commission_bps, self.commission_per_fill,
        )
        if any(not amount.is_finite() or amount < 0 for amount in amounts) or self.slippage_bps >= BASIS_POINTS:
            raise ValueError("Costs and thresholds must be finite and nonnegative, with slippage below 100%.")


class SkipReason(StrEnum):
    LATE_PLAN = "plan_unavailable_before_open"
    POSITION_OPEN = "position_already_open"
    ENTRY_PENDING = "entry_already_pending"
    UNRESOLVED_POSITION = "prior_position_unresolved_at_cap"
    NO_OPENING_BAR = "no_opening_bar"
    INCOMPLETE_LIQUIDITY = "incomplete_liquidity_history"
    LOW_LIQUIDITY = "insufficient_liquidity"
    OPEN_ABOVE_CAP = "open_above_entry_cap"
    OPEN_BELOW_FLOOR = "open_below_entry_floor"
    SLIPPED_ABOVE_CAP = "slipped_price_above_entry_cap"
    REWARD_TO_RISK = "insufficient_reward_to_risk"
    LIMIT_NO_PRICE_ROOM = "limit_has_no_in_band_trade_through_room"
    LIMIT_OPEN_BELOW_FLOOR = "limit_canceled_at_open_below_floor"
    LIMIT_OPEN_THROUGH_STOP = "limit_canceled_at_open_through_stop"
    LIMIT_UNTOUCHED = "limit_not_reached_by_session_end"
    LIMIT_NO_CLEARANCE = "limit_reached_without_clear_trade_through"
    LIMIT_INTRADAY_EXCLUDED = "intraday_trade_through_excluded_by_sensitivity"


class ExitReason(StrEnum):
    GAP_STOP = "gap_through_stop"
    GAP_TARGET = "gap_through_target"
    STOP = "protective_stop"
    TARGET = "profit_target"
    STOP_FIRST = "ambiguous_bar_stop_first"
    INVALIDATION = "closing_invalidation"
    TIME = "time_exit"


@dataclass(frozen=True)
class EntryDecision:
    plan: EntryPlan
    scheduled_session: date
    known_at: datetime
    skip_reason: SkipReason | None
    opening_price: Decimal | None = None
    modeled_price: Decimal | None = None
    average_volume: Decimal | None = None
    reward_to_risk: Decimal | None = None


class IntradayLimit(StrEnum):
    TRADE_THROUGH = "trade_through"
    EXCLUDE = "exclude"
    STRESS_STOP = "stress_stop"


@dataclass(frozen=True)
class LimitOrderPolicy:
    intraday: IntradayLimit = IntradayLimit.TRADE_THROUGH


@dataclass(frozen=True)
class LimitEntryDecision(EntryDecision):
    limit_price: Decimal | None = None
    reference_price: Decimal | None = None
    fill_timing: str | None = None
    ambiguities: tuple[str, ...] = ()


@dataclass(frozen=True)
class Fill:
    session: date
    known_at: datetime
    price: Decimal
    shares: int
    commission: Decimal
    reference_price: Decimal | None = None

    @property
    def slippage_cost(self) -> Decimal:
        return abs(self.price - self.reference_price) * self.shares if self.reference_price is not None else Decimal(0)


@dataclass(frozen=True)
class Position:
    decision: EntryDecision
    entry: Fill
    time_exit_session: date

    @property
    def levels(self) -> Levels:
        return self.decision.plan.levels


@dataclass(frozen=True)
class PositionExit:
    reason: ExitReason
    fill: Fill


@dataclass(frozen=True)
class Trade:
    position: Position
    exit: PositionExit

    @property
    def gross_pnl(self) -> Decimal:
        return (self.exit.fill.price - self.position.entry.price) * self.position.entry.shares

    @property
    def net_pnl(self) -> Decimal:
        return self.gross_pnl - self.position.entry.commission - self.exit.fill.commission


@dataclass(frozen=True)
class UnresolvedExit:
    position: Position
    session: date
    known_at: datetime
    reason: str = "exit_price_unavailable_at_holding_cap"


@dataclass(frozen=True)
class ExecutionReport:
    decisions: tuple[EntryDecision, ...]
    trades: tuple[Trade, ...]
    open_position: Position | None
    pending_plan: EntryPlan | None
    unresolved_exit: UnresolvedExit | None = None


def _entry_volume(completed_volumes, policy) -> tuple[Decimal | None, SkipReason | None]:
    if len(completed_volumes) != LIQUIDITY_SESSIONS or None in completed_volumes:
        return None, SkipReason.INCOMPLETE_LIQUIDITY
    average = sum(volume for volume in completed_volumes if volume is not None) / LIQUIDITY_SESSIONS
    return average, SkipReason.LOW_LIQUIDITY if average <= policy.min_average_volume else None


def _entry_decision(
    plan: EntryPlan, session: date, opens_at: datetime, opening_price: Decimal | None,
    completed_volumes: deque[Decimal | None], policy: ExecutionPolicy,
) -> EntryDecision:
    """Opening gate with access to the opening print and prior volumes only."""
    context = {"opening_price": opening_price}
    levels = plan.levels
    if opening_price is None:
        reason = SkipReason.NO_OPENING_BAR
    else:
        average, reason = _entry_volume(completed_volumes, policy)
        if reason is None:
            if opening_price > levels.entry_high:
                reason = SkipReason.OPEN_ABOVE_CAP
            elif opening_price < levels.entry_low:
                reason = SkipReason.OPEN_BELOW_FLOOR
            else:
                price = opening_price * (1 + policy.slippage_bps / BASIS_POINTS)
                context["modeled_price"] = price
                if price > levels.entry_high:
                    reason = SkipReason.SLIPPED_ABOVE_CAP
                else:
                    ratio = (levels.target - price) / (price - levels.stop)
                    context["reward_to_risk"] = ratio
                    reason = SkipReason.REWARD_TO_RISK if ratio < policy.min_reward_to_risk else None
        context["average_volume"] = average
    return EntryDecision(plan, session, opens_at, reason, **context)


def _limit_terms(plan: EntryPlan, policy: ExecutionPolicy) -> tuple[Decimal | None, SkipReason | None]:
    levels = plan.levels
    ratio = policy.min_reward_to_risk
    ceiling = (levels.target + ratio * levels.stop) / (1 + ratio)
    limit = min(levels.entry_high, ceiling)
    if limit < levels.entry_low:
        return None, SkipReason.REWARD_TO_RISK
    if (levels.target - limit) / (limit - levels.stop) < ratio:
        limit = limit.next_minus()
    if limit < levels.entry_low:
        return None, SkipReason.REWARD_TO_RISK
    if levels.entry_low * (1 + policy.slippage_bps / BASIS_POINTS) >= limit:
        return limit, SkipReason.LIMIT_NO_PRICE_ROOM
    return limit, None


def _limit_decision(
    plan: EntryPlan, session: date, opens_at: datetime, closes_at: datetime, bar: DailyBar | None,
    volumes, policy: ExecutionPolicy, limit: Decimal, limit_policy: LimitOrderPolicy,
) -> LimitEntryDecision:
    context = {"limit_price": limit, "opening_price": bar.open if bar else None}
    if bar is None:
        return LimitEntryDecision(plan, session, opens_at, SkipReason.NO_OPENING_BAR, **context)
    if bar.open <= plan.levels.stop:
        return LimitEntryDecision(plan, session, opens_at, SkipReason.LIMIT_OPEN_THROUGH_STOP, **context)
    if bar.open < plan.levels.entry_low:
        return LimitEntryDecision(plan, session, opens_at, SkipReason.LIMIT_OPEN_BELOW_FLOOR, **context)
    average, reason = _entry_volume(volumes, policy)
    context["average_volume"] = average
    if reason is not None:
        return LimitEntryDecision(plan, session, opens_at, reason, **context)

    factor = 1 + policy.slippage_bps / BASIS_POINTS
    slipped_open = bar.open * factor
    if slipped_open < limit:
        timing, known_at, price, reference = "opening", opens_at, slipped_open, bar.open
    else:
        if bar.low > limit:
            reason = SkipReason.LIMIT_UNTOUCHED
        elif bar.low * factor >= limit:
            reason = SkipReason.LIMIT_NO_CLEARANCE
        elif limit_policy.intraday is IntradayLimit.EXCLUDE:
            reason = SkipReason.LIMIT_INTRADAY_EXCLUDED
        if reason is not None:
            return LimitEntryDecision(plan, session, closes_at, reason, **context)
        timing, known_at, price, reference = "intraday", closes_at, limit, limit / factor

    levels = plan.levels
    ratio = (levels.target - price) / (price - levels.stop)
    if ratio < policy.min_reward_to_risk:
        return LimitEntryDecision(plan, session, known_at, SkipReason.REWARD_TO_RISK, reward_to_risk=ratio, **context)
    ambiguities = []
    if timing == "intraday":
        ambiguities.append("intraday_queue_and_timing_unobserved")
        if bar.low <= levels.stop:
            ambiguities.append("entry_stop_sequence_unobserved")
        if bar.high >= levels.target:
            ambiguities.append("entry_target_sequence_unobserved")
    return LimitEntryDecision(
        plan, session, known_at, None, modeled_price=price, reward_to_risk=ratio, reference_price=reference,
        fill_timing=timing, ambiguities=tuple(ambiguities), **context,
    )


def _opening_exit(
    position: Position, session: date, price: Decimal, invalidated: bool,
) -> tuple[ExitReason, Decimal] | None:
    if price <= position.levels.stop:
        return ExitReason.GAP_STOP, price
    if price >= position.levels.target:
        return ExitReason.GAP_TARGET, position.levels.target
    if invalidated:
        return ExitReason.INVALIDATION, price
    if session > position.time_exit_session:
        return ExitReason.TIME, price
    return None


def _completed_bar_exit(position: Position, bar: DailyBar) -> tuple[ExitReason, Decimal] | None:
    stop_hit = bar.low <= position.levels.stop
    target_hit = bar.high >= position.levels.target
    if stop_hit:
        return (ExitReason.STOP_FIRST if target_hit else ExitReason.STOP), position.levels.stop
    if target_hit:
        return ExitReason.TARGET, position.levels.target
    if bar.session == position.time_exit_session:
        return ExitReason.TIME, bar.close
    return None


def run_execution(
    bars: Iterable[DailyBar], plans: Iterable[EntryPlan], *,
    policy: ExecutionPolicy = ExecutionPolicy(), through: date | None = None,
    limit_order: LimitOrderPolicy | None = None, calendar_name: str = "XNYS",
) -> ExecutionReport:
    """Process one symbol on an exchange calendar (XNYS by default). A missing bar never supplies a fill.

    The default is opening-only. An optional conditional limit rests for the
    scheduled entry session and records an intraday decision at the close.
    The simulation ends at the close on or before `through` (the last supplied
    session by default). Open positions and timely plans remain open or pending
    in the report when the input ends.
    """
    calendar = xcals.get_calendar(calendar_name)
    prices: dict[date, DailyBar] = {}
    previous = None
    for bar in bars:
        if (previous is not None and bar.session <= previous) or not calendar.is_session(bar.session):
            raise ValueError(f"Price bars must be unique {calendar_name} sessions in ascending order.")
        prices[bar.session] = bar
        previous = bar.session
    if not prices:
        raise ValueError("Provide at least one price bar.")
    first = next(iter(prices))
    last = through if through is not None else previous
    if last < first:
        raise ValueError("The simulation end must be on or after the first price bar.")

    queue: deque[tuple[EntryPlan, date, datetime]] = deque()
    symbol = None
    for plan in plans:
        obs = plan.observation
        if symbol is not None and (obs.symbol != symbol or plan.known_at < queue[-1][0].known_at):
            raise ValueError("Provide plans for one symbol in known_at order.")
        if obs.session < first:
            raise ValueError("An observation session cannot precede the input price series.")
        if not calendar.is_session(obs.session) or obs.known_at < calendar.session_close(obs.session):
            raise ValueError("A daily observation cannot be known before its exchange session close.")
        next_session = calendar.next_session(obs.session)
        queue.append((plan, next_session.date(), calendar.session_open(next_session).to_pydatetime()))
        symbol = obs.symbol

    decisions: list[EntryDecision] = []
    trades: list[Trade] = []
    volumes: deque[Decimal | None] = deque(maxlen=LIQUIDITY_SESSIONS)
    pending = None
    position = None
    unresolved = None
    invalidated = False

    def receive_plans(now: datetime) -> None:
        nonlocal pending
        while queue and queue[0][0].known_at <= now:
            plan, due, opens_at = queue.popleft()
            if plan.known_at >= opens_at:
                reason = SkipReason.LATE_PLAN
            elif unresolved is not None:
                reason = SkipReason.UNRESOLVED_POSITION
            elif position is not None:
                reason = SkipReason.POSITION_OPEN
            elif pending is not None:
                reason = SkipReason.ENTRY_PENDING
            else:
                limit = None
                if limit_order is not None:
                    limit, reason = _limit_terms(plan, policy)
                    if reason is not None:
                        decisions.append(LimitEntryDecision(plan, due, plan.known_at, reason, limit_price=limit))
                        continue
                pending = (plan, due, limit)
                continue
            decisions.append(EntryDecision(plan, due, plan.known_at, reason))

    def fill(session: date, known_at: datetime, price: Decimal, reference_price: Decimal) -> Fill:
        commission = policy.commission_per_fill + price * policy.shares * policy.commission_bps / BASIS_POINTS
        return Fill(session, known_at, price, policy.shares, commission, reference_price)

    def close_position(execution: tuple[ExitReason, Decimal], session: date, known_at: datetime) -> None:
        nonlocal position, invalidated
        reason, reference_price = execution
        price = reference_price
        if reason not in {ExitReason.TARGET, ExitReason.GAP_TARGET}:
            price *= 1 - policy.slippage_bps / BASIS_POINTS
        trades.append(Trade(position, PositionExit(reason, fill(session, known_at, price, reference_price))))
        position = None
        invalidated = False

    for label in calendar.sessions_in_range(first, last):
        session = label.date()
        opens_at = calendar.session_open(label).to_pydatetime()
        closes_at = calendar.session_close(label).to_pydatetime()
        bar = prices.get(session)
        entered_intraday = False
        receive_plans(opens_at)
        if bar is not None and position is not None:
            execution = _opening_exit(position, session, bar.open, invalidated)
            if execution:
                close_position(execution, session, opens_at)

        if pending is not None and pending[1] == session:
            plan, _, limit = pending
            pending = None
            if limit_order is None:
                decision = _entry_decision(plan, session, opens_at, bar.open if bar else None, volumes, policy)
                reference_price = decision.opening_price
            else:
                decision = _limit_decision(plan, session, opens_at, closes_at, bar, volumes, policy, limit, limit_order)
                reference_price = decision.reference_price
                entered_intraday = decision.fill_timing == "intraday"
            decisions.append(decision)
            if decision.skip_reason is None:
                time_exit = calendar.session_offset(label, policy.holding_sessions - 1).date()
                position = Position(decision, fill(session, decision.known_at, decision.modeled_price, reference_price), time_exit)

        if bar is not None and position is not None:
            execution = _completed_bar_exit(position, bar)
            if entered_intraday and execution is not None:
                reason, reference_price = execution
                if reason is ExitReason.TARGET:
                    execution = None
                elif limit_order.intraday is IntradayLimit.STRESS_STOP:
                    execution = (reason, bar.low)
            if execution:
                close_position(execution, session, closes_at)
            else:
                invalidated = bar.close < position.levels.invalidation
        elif position is not None and policy.strict_time_cap and session == position.time_exit_session:
            unresolved = UnresolvedExit(position, session, closes_at)
            position = None

        volumes.append(bar.volume if bar else None)
        receive_plans(closes_at)

    return ExecutionReport(tuple(decisions), tuple(trades), position, pending[0] if pending else None, unresolved)
