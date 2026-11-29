# Trading rules

## Watch

The range passes all checks and the latest close is in the configured Watch area near support. Review it for confirmation.

There is no coded confirmation trigger, entry price, or order associated with this status.

## Wait

The range passes its structural checks, but the latest close is outside the Watch area or above the resistance zone. Avoid chasing.

A Wait result keeps its place in the structural ranking. The screen does not track missed entries over time or confirm that a close above resistance is a tradable breakout.

## Reject

The symbol failed a data, liquidity, range, or support confirmation check.

Open the result for the reason. A rejected symbol has no ranking. When a range was found, the app can still display its metrics and zones for diagnosis.

## Decision order

1. Reject stale, incomplete, or missing data. The detector also rejects insufficient input history when called directly.
2. Reject if the 20-session average volume is less than or equal to the minimum.
3. Reject if zone width cannot be calculated or there is no distinct, nonoverlapping pair of zones.
4. Select the best pair using the [quality and candidate rules](methodology.md#quality-and-candidate-selection).
5. Reject an unresolved close below support within the review window. Check the selected support and any qualifying pre-review support that was breached. A wick-only breach has no independent veto.
6. Reject if the pair fails touch counts, side changes, width bounds, close containment, trend, or quality.
7. Wait when the latest close is strictly above the top of resistance, or its position is above the Watch cutoff.
8. Otherwise, label the setup Watch.

Patience is part of the workflow. An empty Watch list is a valid result. Statuses classify a daily setup for review and do not issue trade recommendations.

## Visual setup rules

The selected-symbol chart gives a separate Watch, Wait, or Reject assessment. It uses the rules in [Visual setup replay](methodology.md#visual-setup-replay) and never changes the scanner's ranking.

- **Range-bound.** Watch when the qualifying range's close is in its hypothetical support entry band. Wait if price is elsewhere in the range. An unresolved closing break, invalid plan geometry, or insufficient reward-to-risk produces Reject.
- **Reclaimed support.** Watch is possible only after the configured streak at or above the broken band's upper edge and a close within the qualified entry band. One recovering close defaults to Reject.
- **Upside breakout.** Reject an attempted breakout when the close, buffer or relative-volume gate fails. A confirmed close above the previous range can show Wait while a retest is pending.
- **Pullback.** Watch after a test of former resistance and a recovering close inside the hypothetical entry band. Reject a tested band without a recovering close. Wait if the recovery is already extended beyond the band. A close below the former resistance lower edge invalidates the breakout.
- **Breakdown.** A close below the prior range's support marks Reject and produces no automatic long scenario.

Confirmation refers to the observable daily criteria above. It does not imply that an order should be placed or can be filled.

## Proposed rules

The following ideas are for later research and have no effect on this scanner.

- Multi-timeframe confirmation, invalidation, and entry expiry using intraday data.
- Risk and sizing rules based on the user's trading plan. The [fixed-horizon backtesting protocol](research.md#fixed-horizon-backtesting-protocol) compares 3, 5, 7, 10, 15 and 21 trading sessions with stops, targets, invalidation, and risk limits active throughout. Holding longer never permits widening a stop or giving a losing trade extra time.
- Adaptive exits based on continued setup validity are a separate future strategy with their own validation.

The scenario calculator doesn't simulate historical fills, manage positions, or place brokerage orders.
