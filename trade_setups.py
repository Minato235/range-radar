"""As-of visual setup research, independent of scanner rankings."""

from dataclasses import dataclass, replace

import pandas as pd

from currency import price
from range_detection import (
    Assessment, RangeMetrics, RangeRules, SupportReview, Zone, assess_range, confirmed_pivot_indices,
    controlling_support, review_support,
)


@dataclass(frozen=True)
class SetupRules:
    base_lookback: int = 40
    breakout_buffer_pct: float = 5.0
    breakout_volume_multiple: float = 1.25
    retest_window: int = 8
    retest_tolerance_pct: float = 10.0
    stop_buffer_pct: float = 5.0
    breakout_target_multiple: float = 1.0
    entry_band_position_pct: float = 50.0
    range_target_zone_pct: float = 0.0
    min_reward_to_risk: float = 1.5


@dataclass(frozen=True)
class TradeLevels:
    entry_low: float
    entry_high: float
    target: float
    stop: float
    invalidation: float
    entry_band_position_pct: float = 50.0

    @property
    def entry(self) -> float:
        return self.entry_low + (self.entry_high - self.entry_low) * self.entry_band_position_pct / 100

    @property
    def reward_to_risk(self) -> float:
        return (self.target - self.entry) / (self.entry - self.stop)


@dataclass(frozen=True)
class Setup:
    pattern: str
    status: str
    reason: str
    confirmation: str
    invalidation: str
    metrics: RangeMetrics | None = None
    levels: TradeLevels | None = None
    support_review: SupportReview | None = None
    invalidation_price: float | None = None


@dataclass(frozen=True)
class Pivot:
    date: pd.Timestamp
    confirmed_on: pd.Timestamp
    price: float
    side: str


@dataclass(frozen=True)
class PatternEvent:
    date: pd.Timestamp
    price: float
    pattern: str
    reason: str


@dataclass(frozen=True)
class SetupAnalysis:
    current: Setup
    pivots: tuple[Pivot, ...]
    events: tuple[PatternEvent, ...]


@dataclass
class _Breakout:
    metrics: RangeMetrics
    index: int
    reason: str
    touched: bool = False
    recovered: bool = False


@dataclass(frozen=True)
class BreakoutConfirmation:
    minimum_close: float
    relative_volume: float | None
    rejection: str | None


def check_breakout(
    metrics: RangeMetrics, close: float, volume: float, prior_volume: float, rules: SetupRules,
) -> BreakoutConfirmation:
    """Evaluate the close and volume against a pre-breakout range and volume baseline."""
    ceiling = metrics.resistance.high
    width = metrics.resistance.center - metrics.support.center
    threshold = ceiling + width * rules.breakout_buffer_pct / 100
    relative_volume = volume / prior_volume if prior_volume > 0 else None
    rejection = None
    if not close > ceiling:
        rejection = "close_not_above_resistance"
    elif not close >= threshold:
        rejection = "below_breakout_buffer"
    elif relative_volume is None:
        rejection = "unavailable_volume_baseline"
    elif not relative_volume >= rules.breakout_volume_multiple:
        rejection = "insufficient_breakout_volume"
    return BreakoutConfirmation(threshold, relative_volume, rejection)


def breakout_levels(
    metrics: RangeMetrics, rules: SetupRules, *, floor_pct: float, cap_pct: float,
) -> TradeLevels:
    """Derive breakout prices from frozen resistance and range width."""
    ceiling = metrics.resistance.high
    width = metrics.resistance.center - metrics.support.center
    invalidation = metrics.resistance.low
    return TradeLevels(
        ceiling + width * floor_pct / 100,
        ceiling + width * cap_pct / 100,
        ceiling + width * rules.breakout_target_multiple,
        invalidation - width * rules.stop_buffer_pct / 100,
        invalidation,
        rules.entry_band_position_pct,
    )


def _trade_plan(
    metrics: RangeMetrics, rules: SetupRules, watch_pct: float, *,
    breakout: bool = False, support_review: SupportReview | None = None,
) -> tuple[TradeLevels | None, str]:
    support, resistance = metrics.support, metrics.resistance
    width = resistance.center - support.center
    if breakout:
        levels = breakout_levels(metrics, rules, floor_pct=0, cap_pct=rules.retest_tolerance_pct)
    else:
        low = support.low
        watch_ceiling = support.center + width * watch_pct / 100
        high = min(support.high, watch_ceiling)
        target = resistance.low + (resistance.high - resistance.low) * rules.range_target_zone_pct / 100
        invalidation = support.low
        if support_review and support_review.state == "Reclaimed":
            low = max(low, support_review.zone.high)
            high = watch_ceiling
            invalidation = max(invalidation, support_review.zone.low)
        stop = invalidation - width * rules.stop_buffer_pct / 100
        levels = TradeLevels(low, high, target, stop, invalidation, rules.entry_band_position_pct)
    if not 0 < levels.stop < levels.entry_low <= levels.entry_high < levels.target:
        return None, "The settings do not produce an ordered, positive entry band, target and stop."
    if levels.reward_to_risk < rules.min_reward_to_risk:
        return None, (
            f"Hypothetical reward-to-risk {levels.reward_to_risk:.2f}× is below "
            f"the configured {rules.min_reward_to_risk:g}× minimum."
        )
    return levels, ""


def _retest(
    active: _Breakout, low: float, high: float, close: float, age: int, rules: SetupRules, watch_pct: float,
) -> tuple[Setup, bool]:
    metrics = active.metrics
    band = metrics.resistance
    invalidation = f"A daily close below {price(band.low)} invalidates the breakout reference."
    if close < band.low:
        return Setup(
            "Invalidation", "Reject", "Price closed below the former resistance zone.",
            "Wait for a new qualifying range.", invalidation, metrics, invalidation_price=band.low,
        ), True
    ceiling = band.high + (band.center - metrics.support.center) * rules.retest_tolerance_pct / 100
    active.touched |= low <= ceiling and high >= band.low
    levels, plan_failure = _trade_plan(metrics, rules, watch_pct, breakout=True)
    confirmation = (
        f"Within {rules.retest_window} sessions, a later bar must touch "
        f"{price(band.low)}–{price(ceiling)} and a daily close must recover to at least {price(band.high)}."
    )
    if not active.touched:
        return Setup(
            "Breakout", "Reject" if plan_failure else "Wait",
            f"{active.reason} No retest after {age} session(s)." + (f" {plan_failure}" if plan_failure else ""),
            confirmation, invalidation, metrics, levels, invalidation_price=band.low,
        ), False
    recovered_now = close >= band.high
    first_recovery = recovered_now and not active.recovered
    active.recovered |= recovered_now
    if not recovered_now:
        reason = "The former resistance area was tested. The close has not held above its upper edge."
        status = "Reject"
    elif plan_failure:
        reason, status = plan_failure, "Reject"
    elif close > ceiling:
        reason = "The close recovered after the retest but is beyond the entry zone. Avoid chasing."
        status = "Wait"
    else:
        reason = "The retest recovered and the close is within the hypothetical entry zone."
        status = "Watch"
    return Setup(
        "Pullback", status, reason, confirmation, invalidation, metrics,
        levels if status != "Reject" else None, invalidation_price=band.low,
    ), first_recovery


def _retain_broken_reference(assessment: Assessment, review: SupportReview) -> Assessment:
    if controlling_support(assessment.support_review, review) is not review:
        return assessment
    if review.blocks_entry:
        return replace(assessment, status="Reject", reason=review.summary, support_review=review)
    return replace(assessment, support_review=review)


def analyze_setups(
    bars: pd.DataFrame,
    scan_rules: RangeRules = RangeRules(),
    rules: SetupRules = SetupRules(),
    *,
    as_of: pd.Timestamp | None = None,
) -> SetupAnalysis:
    """Replay completed bars in order, freezing pre-breakout range levels."""
    history = bars if as_of is None else bars.loc[:as_of]
    pivots = []
    for column, side, sign in (("Low", "Low", -1), ("High", "High", 1)):
        prices = history[column].to_numpy(dtype=float)
        for i in confirmed_pivot_indices(sign * prices, scan_rules.pivot_radius):
            pivots.append(Pivot(history.index[i], history.index[i + scan_rules.pivot_radius], float(prices[i]), side))

    base_rules = replace(scan_rules, lookback=rules.base_lookback)
    current = Setup(
        "No setup", "Wait", f"Need {rules.base_lookback} completed sessions for the setup window.",
        "Wait for enough complete bars to evaluate the range.", "No active reference.",
    )
    events = []
    previous = active = None
    broken_support: Zone | None = None
    for i in range(rules.base_lookback - 1, len(history)):
        window = history.iloc[i - rules.base_lookback + 1:i + 1]
        assessment = assess_range(window, base_rules)
        if broken_support is not None:
            retained = review_support(window, broken_support, scan_rules, reference="Prior close range")
            if retained.last_break is None:
                broken_support = None
            else:
                assessment = _retain_broken_reference(assessment, retained)
        bar = window.iloc[-1]
        close, low, high = (float(bar[name]) for name in ("Close", "Low", "High"))
        reference = previous.metrics if previous and previous.status != "Reject" else None
        previous = assessment
        previous_pattern = current.pattern
        emit = False

        if active and i - active.index > rules.retest_window:
            active = None
        if active:
            current, emit = _retest(active, low, high, close, i - active.index, rules, scan_rules.watch_below_pct)
            if current.pattern == "Invalidation":
                active = None
        elif reference and reference.support.low <= history["Close"].iloc[i - 1] <= reference.resistance.high:
            s, r = reference.support, reference.resistance
            if close < s.low:
                broken_support = s
                review = review_support(window, s, scan_rules, reference="Prior close range")
                previous = _retain_broken_reference(assessment, review)
                current = Setup(
                    "Breakdown", "Reject", "The close broke below the prior range's support.",
                    review.confirmation_rule,
                    f"The prior range was invalidated below {price(s.low)}.", reference,
                    support_review=review, invalidation_price=s.low,
                )
                emit = True
            elif high > r.high:
                check = check_breakout(reference, close, float(bar["Volume"]), float(history["Volume"].iloc[i - 20:i].mean()), rules)
                threshold, volume_multiple = check.minimum_close, check.relative_volume
                volume_text = f"{volume_multiple:.2f}×" if volume_multiple is not None else "unavailable"
                reason = f"Close {price(close)} vs. {price(threshold)} required. Relative volume {volume_text}."
                confirmed = check.rejection is None
                confirmation = (
                    f"Require a close above {price(r.high)}, at least {price(threshold)}, with volume "
                    f"at least {rules.breakout_volume_multiple:g}× the prior 20-session mean."
                )
                levels, plan_failure = None, ""
                if confirmed:
                    active = _Breakout(reference, i, reason)
                    reason += " Breakout recorded. Wait for a retest."
                    confirmation = f"Watch for a retest and recovery within the next {rules.retest_window} sessions."
                    levels, plan_failure = _trade_plan(reference, rules, scan_rules.watch_below_pct, breakout=True)
                    if plan_failure:
                        reason += f" {plan_failure}"
                    emit = True
                else:
                    reason += " The bar did not confirm a breakout."
                current = Setup(
                    "Breakout", "Wait" if confirmed and not plan_failure else "Reject", reason, confirmation,
                    f"A close below {price(r.low)} invalidates the breakout reference.",
                    reference, levels, invalidation_price=r.low,
                )
            else:
                current = _range_setup(assessment, close, rules, scan_rules.watch_below_pct)
        else:
            current = _range_setup(assessment, close, rules, scan_rules.watch_below_pct)
        if emit or (current.pattern in {"Range-bound", "Reclaimed support"} and previous_pattern != current.pattern):
            events.append(PatternEvent(history.index[i], close, current.pattern, current.reason))

    return SetupAnalysis(current, tuple(sorted(pivots, key=lambda p: p.date)), tuple(events))


def _range_setup(assessment: Assessment, close: float, rules: SetupRules, watch_pct: float) -> Setup:
    metrics = assessment.metrics
    review = assessment.support_review
    if review and review.blocks_entry:
        return Setup(
            "Reclaim pending" if review.state == "Reclaim pending" else "Support break",
            "Reject", review.summary, review.confirmation_rule,
            f"A close below {price(review.zone.low)} resets the reclaim.",
            metrics, support_review=review, invalidation_price=review.zone.low,
        )
    if not metrics or assessment.status == "Reject":
        return Setup(
            "No setup", "Reject", assessment.reason, "Wait for a qualifying range.",
            "No active reference.", metrics, support_review=review,
        )
    if close > metrics.resistance.high:
        return Setup(
            "No setup", "Wait", "Price is above the range without a confirmed pre-bar breakout.",
            "Wait for a newly qualified setup.", f"Range support begins at {price(metrics.support.low)}.",
            metrics, support_review=review,
        )
    levels, plan_failure = _trade_plan(metrics, rules, watch_pct, support_review=review)
    status = "Reject" if plan_failure else "Watch" if levels.entry_low <= close <= levels.entry_high else "Wait"
    reclaimed = review is not None and review.state == "Reclaimed"
    reason = (
        f"Range quality {metrics.quality}/100, {len(metrics.support.touches)} support and "
        f"{len(metrics.resistance.touches)} resistance touches, {metrics.alternations} side changes."
    )
    if plan_failure:
        confirmation = plan_failure
    else:
        confirmation = (
            f"Look for a completed close in the hypothetical entry zone "
            f"{price(levels.entry_low)}–{price(levels.entry_high)} with support still holding."
        )
    if reclaimed:
        confirmation = f"{review.confirmation_rule} {confirmation}"
    boundary = max(metrics.support.low, review.zone.low) if reclaimed else metrics.support.low
    return Setup(
        "Reclaimed support" if reclaimed else "Range-bound", status, reason, confirmation,
        f"A daily close below {price(boundary)} invalidates the range.", metrics, levels,
        support_review=review, invalidation_price=boundary,
    )
