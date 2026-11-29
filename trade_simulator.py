"""Whole-share long scenarios from user-supplied prices and budget."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class TradeScenario:
    shares: int
    capital_used: Decimal
    return_pct: Decimal
    risk_pct: Decimal
    risk_per_share: Decimal
    reward_to_risk: Decimal
    target_pnl: Decimal
    stop_pnl: Decimal


def simulate_trade(entry: float, target: float, stop: float, budget: float) -> TradeScenario:
    entry, target, stop, budget = (Decimal(str(value)) for value in (entry, target, stop, budget))
    if not all(value.is_finite() and value > 0 for value in (entry, target, stop, budget)):
        raise ValueError("Enter finite, positive prices and a positive budget.")
    if not stop < entry < target:
        raise ValueError("For a long scenario, stop must be below entry and target must be above entry.")
    shares = int(budget // entry)
    risk = entry - stop
    reward = target - entry
    return TradeScenario(
        shares, entry * shares, 100 * reward / entry, 100 * risk / entry,
        risk, reward / risk, reward * shares, -risk * shares,
    )
