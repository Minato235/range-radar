"""Deterministic daily range research on complete, ordered OHLCV bars."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from currency import price


@dataclass(frozen=True)
class RangeRules:
    lookback: int = 60
    min_average_volume: int = 2_000_000
    pivot_radius: int = 2
    zone_tolerance_atr: float = 0.50
    min_touch_gap: int = 3
    min_touches: int = 2
    min_alternations: int = 3
    min_width_pct: float = 3.0
    max_width_pct: float = 25.0
    min_containment_pct: float = 80.0
    max_trend_ratio: float = 0.55
    min_quality: int = 65
    watch_below_pct: float = 35.0
    support_review_sessions: int = 10
    reclaim_confirmation_closes: int = 2


@dataclass(frozen=True)
class Zone:
    center: float
    half_width: float
    touches: tuple[int, ...]

    @property
    def low(self) -> float:
        return self.center - self.half_width

    @property
    def high(self) -> float:
        return self.center + self.half_width


@dataclass(frozen=True)
class QualityBreakdown:
    containment: float
    alternations: float
    balanced_touches: float
    trend: float

    @property
    def raw_total(self) -> float:
        return self.containment + self.alternations + self.balanced_touches + self.trend


@dataclass(frozen=True)
class SupportReview:
    zone: Zone
    reference: str
    sessions: int
    state: str
    closing_breaks: int
    wick_violations: int
    last_break: pd.Timestamp | None
    confirmation_closes: int
    required_closes: int

    @property
    def blocks_entry(self) -> bool:
        return self.state in {"Broken", "Reclaim pending"}

    @property
    def confirmation_rule(self) -> str:
        return (
            f"Require {self.required_closes} consecutive completed closes at or above "
            f"{price(self.zone.high)} after the latest close below support."
        )

    @property
    def summary(self) -> str:
        evidence = (
            f"{self.closing_breaks} closing break(s), {self.wick_violations} wick-only violation(s) "
            f"in {self.sessions} sessions against {self.reference.lower()} support "
            f"{price(self.zone.low)}–{price(self.zone.high)}."
        )
        if self.last_break is None:
            return f"{self.state} · {evidence}"
        return (
            f"{self.state} · {evidence} Latest close below the support band: {self.last_break:%Y-%m-%d}. "
            f"Reclaim confirmation: {self.confirmation_closes}/{self.required_closes} consecutive closes."
        )


@dataclass(frozen=True)
class RangeMetrics:
    support: Zone
    resistance: Zone
    width_pct: float
    containment_pct: float
    alternations: int
    trend_ratio: float
    position_pct: float
    quality: int
    score_breakdown: QualityBreakdown


@dataclass(frozen=True)
class Assessment:
    status: str
    average_volume: float
    reason: str
    metrics: RangeMetrics | None = None
    support_review: SupportReview | None = None


def confirmed_pivot_indices(prices: np.ndarray, radius: int) -> np.ndarray:
    """Return local highs whose right-hand confirmation bars are all present."""
    return np.asarray([
        i for i in range(radius, len(prices) - radius)
        if prices[i] > prices[i - radius:i].max()
        and prices[i] >= prices[i + 1:i + radius + 1].max()
    ], dtype=int)


def _zones(prices: np.ndarray, radius: int, tolerance: float, gap: int) -> list[Zone]:
    """Group confirmed pivots into horizontal zones and deduplicate touch sets."""
    pivots = confirmed_pivot_indices(prices, radius)
    values = prices[pivots]
    zones = {}
    for seed in values:
        center = np.median(values[np.abs(values - seed) <= tolerance])
        touches: list[int] = []
        for i in pivots[np.abs(values - center) <= tolerance]:
            if not touches or i - touches[-1] >= gap:
                touches.append(int(i))
        if touches:
            zones.setdefault(tuple(touches), Zone(float(center), tolerance, tuple(touches)))
    return list(zones.values())


def _alternations(support: Zone, resistance: Zone) -> int:
    # A bar that hits both zones has no knowable touch order from daily OHLC.
    ambiguous = set(support.touches) & set(resistance.touches)
    events = sorted(
        (i, side) for side, zone in enumerate((support, resistance))
        for i in zone.touches if i not in ambiguous
    )
    return sum(a[1] != b[1] for a, b in zip(events, events[1:]))


def _range_failures(metrics: RangeMetrics, rules: RangeRules) -> list[str]:
    failures = []
    if min(len(metrics.support.touches), len(metrics.resistance.touches)) < rules.min_touches:
        failures.append(f"needs {rules.min_touches} distinct touches on each side")
    if metrics.alternations < rules.min_alternations:
        failures.append(f"needs {rules.min_alternations} side changes")
    if not rules.min_width_pct <= metrics.width_pct <= rules.max_width_pct:
        failures.append(f"width outside {rules.min_width_pct:g}–{rules.max_width_pct:g}%")
    if metrics.containment_pct < rules.min_containment_pct:
        failures.append(f"fewer than {rules.min_containment_pct:g}% of closes contained")
    if metrics.trend_ratio > rules.max_trend_ratio:
        failures.append("closing prices trend too far relative to the range width")
    if metrics.quality < rules.min_quality:
        failures.append(f"quality below {rules.min_quality}/100")
    return failures


def _best_range(window: pd.DataFrame, rules: RangeRules) -> tuple[RangeMetrics | None, list[str]]:
    high, low, close = (window[column].to_numpy(dtype=float) for column in ("High", "Low", "Close"))
    true_range = np.maximum.reduce([
        high[1:] - low[1:], np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])
    ])
    tolerance = float(true_range[-14:].mean()) * rules.zone_tolerance_atr
    if not np.isfinite(tolerance) or tolerance <= 0:
        return None, ["No measurable price movement."]

    supports = [
        Zone(-z.center, z.half_width, z.touches)
        for z in _zones(-low, rules.pivot_radius, tolerance, rules.min_touch_gap)
    ]
    resistances = _zones(high, rules.pivot_radius, tolerance, rules.min_touch_gap)
    drift = abs(float(np.polyfit(np.arange(len(close)), close, 1)[0])) * (len(close) - 1)
    best = None
    for support in supports:
        for resistance in resistances:
            if support.high >= resistance.low:
                continue
            width = resistance.center - support.center
            width_pct = 100 * width / ((resistance.center + support.center) / 2)
            containment = float(np.mean((close >= support.low) & (close <= resistance.high)))
            switches = _alternations(support, resistance)
            balanced_touches = min(len(support.touches), len(resistance.touches))
            trend = drift / width
            breakdown = QualityBreakdown(
                40 * containment, 25 * min(switches / 6, 1),
                15 * min(balanced_touches / 4, 1), 20 * max(0, 1 - trend),
            )
            score = round(breakdown.raw_total)
            metrics = RangeMetrics(
                support, resistance, width_pct, containment * 100, switches, trend,
                float(100 * (close[-1] - support.center) / width), score, breakdown,
            )
            failures = _range_failures(metrics, rules)
            key = (not failures, score, switches, balanced_touches, containment)
            if best is None or key > best[0]:
                best = (key, metrics, failures)
    if best is None:
        return None, ["No distinct support and resistance zones."]
    _, metrics, failures = best
    return metrics, failures


def review_support(
    bars: pd.DataFrame, zone: Zone, rules: RangeRules, *, reference: str = "Selected range",
) -> SupportReview:
    recent = bars.tail(rules.support_review_sessions)
    closing_breaks = recent["Close"] < zone.low
    wick_violations = (recent["Low"] < zone.low) & ~closing_breaks
    breaks = recent.index[closing_breaks]
    required = rules.reclaim_confirmation_closes
    if len(breaks) == 0:
        return SupportReview(zone, reference, len(recent), "Intact", 0, int(wick_violations.sum()), None, 0, required)

    last_break = breaks[-1]
    confirmations = 0
    for close in reversed(recent.loc[recent.index > last_break, "Close"].tolist()):
        if close < zone.high:
            break
        confirmations += 1
    confirmations = min(confirmations, required)
    state = "Reclaimed" if confirmations == required else "Reclaim pending" if confirmations else "Broken"
    return SupportReview(
        zone, reference, len(recent), state, len(breaks), int(wick_violations.sum()),
        last_break, confirmations, required,
    )


def _range_support_review(
    window: pd.DataFrame, metrics: RangeMetrics | None, rules: RangeRules,
) -> SupportReview | None:
    selected = review_support(window, metrics.support, rules) if metrics else None
    # Fit a reference known before the review interval, so refitting on the
    # breach candles cannot hide a break of previously established support.
    review_size = min(rules.support_review_sessions, len(window))
    earlier = window.iloc[:-review_size]
    if len(earlier) < max(20, 2 * rules.pivot_radius + 1):
        return selected
    if earlier["Volume"].tail(20).mean() <= rules.min_average_volume:
        return selected
    prior, failures = _best_range(earlier, rules)
    if not prior or failures or not prior.support.low <= earlier["Close"].iloc[-1] <= prior.resistance.high:
        return selected
    anchored = review_support(window, prior.support, rules, reference="Pre-review range")
    return controlling_support(selected, anchored)


def controlling_support(selected: SupportReview | None, anchored: SupportReview) -> SupportReview | None:
    """An unresolved break outranks a reclaimed one; prefer the stricter edge on ties."""
    if anchored.last_break is None:
        return selected
    if selected is None or anchored.blocks_entry and not selected.blocks_entry:
        return anchored
    if anchored.blocks_entry == selected.blocks_entry and (
        selected.last_break is None or anchored.zone.high > selected.zone.high
    ):
        return anchored
    return selected


def assess_range(bars: pd.DataFrame, rules: RangeRules = RangeRules()) -> Assessment:
    """Fit the range, then separately gate the setup on recent support behavior."""
    if len(bars) < max(rules.lookback, 20, 2 * rules.pivot_radius + 1):
        return Assessment("Reject", float("nan"), "Insufficient trading history.")
    average_volume = float(bars["Volume"].tail(20).mean())
    if average_volume <= rules.min_average_volume:
        return Assessment("Reject", average_volume, "20-session volume did not exceed the minimum.")

    window = bars.tail(rules.lookback)
    metrics, failures = _best_range(window, rules)
    support = _range_support_review(window, metrics, rules)
    if not metrics:
        return Assessment("Reject", average_volume, failures[0], support_review=support)
    if support and support.blocks_entry:
        return Assessment("Reject", average_volume, f"{support.summary} {support.confirmation_rule}", metrics, support)
    if failures:
        return Assessment("Reject", average_volume, "Weak range: " + "; ".join(failures) + ".", metrics, support)
    if window["Close"].iloc[-1] > metrics.resistance.high:
        return Assessment("Wait", average_volume, "Latest close is above resistance. Avoid chasing.", metrics, support)
    if metrics.position_pct > rules.watch_below_pct:
        return Assessment("Wait", average_volume, "Range qualifies, but price is outside the watch area near support.", metrics, support)
    reason = "Support reclaim confirmed and price remains in the watch area." if (
        support and support.state == "Reclaimed"
    ) else "Range qualifies and price is near support. Watch for confirmation."
    return Assessment("Watch", average_volume, reason, metrics, support)
