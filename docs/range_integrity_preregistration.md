# Phase 3.4A.2 range-integrity preregistration

Status: frozen before running Phase 3.4A.2 outcomes. This is exploratory training research because the 2016–2020 partition has already been examined. No threshold may be changed after results are generated. Validation and holdout data remain unopened.

## Fixed inputs and baseline

- Consume only the saved Phase 3.4A expanded-universe manifest and its digest-matched 2016–2020 bars, with the August 2015 warm-up.
- Consume the approved Phase 3.4A support-bounce plans. Replay must reproduce those plans before any experimental filter or level substitution is evaluated.
- Preserve 40- and 60-session formations; 3, 5, 7, 10, 15 and 21-session caps; opening-only and one-session resting-limit execution; 5 bps baseline slippage; 10 bps higher-cost slippage; 20 bps slippage plus 5 bps commission per fill; and the baseline-cost sensitivity that excludes OHLC-inferred intraday limit fills.
- A completed signal candle is known only at its close. It can submit an order only for the next session. It cannot receive a retrospective fill in its own range.
- Run each symbol as an isolated stream. A signal is rejected while a position in that symbol remains open. Stops and targets are frozen at entry, and no stop can be widened afterward.
- Keep the approved support-bounce baseline as an unchanged comparison arm. Do not modify the scanner, setup implementation, execution engine, frontend or live cache.

## Signal-time measurements

All measurements below use the completed formation window ending on the approved signal session. The range width is resistance center minus support center.

Recent selling pressure records:

- `drawdown_10_widths`: the maximum close in the latest 10 completed sessions minus the signal close, divided by range width.
- `net_decline_5_widths`: the positive part of the close five sessions before the signal minus the signal close, divided by range width.
- `max_bear_body_3_to_median_body`: the largest open-minus-close body among bearish candles in the latest three completed sessions, divided by the median absolute candle body in the 20 sessions preceding the signal.
- `max_bear_body_3_to_atr`: the same bearish body divided by the 14-session arithmetic mean true range ending one session before the signal.
- `resistance_touch_age`: completed sessions since the newest confirmed resistance pivot in the signal-time range.

A candle is a `large_recent_bear` when its bearish body is at least 1.50 times the preceding 20-session median body and at least 0.75 times the preceding 14-session ATR. Resistance is `stale` at an age of 15 sessions. The selling-pressure arm rejects only when `drawdown_10_widths >= 0.50` and either a large recent bear exists or resistance is stale. The conjunction avoids treating an old resistance touch or an isolated ordinary down candle as sufficient deterioration. Thresholds are round scale ratios; the 15-session marker was already declared for Phase 3.4A.1.

Support recovery records:

- Body is absolute close minus open. Upper and lower wicks are measured outside that body. `close_location` is `(close - low) / (high - low)` and is 0.5 for a zero-range candle.
- `near_support` requires the signal low at or below the support-zone high and the signal close no more than 0.10 range widths above the support center.
- A `small_bullish_recovery` closes above its open, has body no larger than the preceding 20-session median body and 0.75 preceding ATR, and has `close_location >= 0.55`.
- A `hammer_rejection` has a lower wick at least twice its body, a lower wick at least half of the full candle range, and `close_location >= 0.55`. Candle color is not mandatory.
- The support-recovery arm accepts `near_support` and either recovery shape. It does not require an engulfing candle, a close above the prior high, or any volume threshold.
- `relative_volume` is signal volume divided by the preceding 20-session median volume. It is descriptive context only.

## Risk-based plans

Every alternative plan is constructed at the signal close from the same frozen range. Entry low and close invalidation remain the approved support floor. The risk entry cap is the lower of the approved entry high and support floor plus 0.10 range widths.

Two stops are compared:

- `formula_stop`: the approved support floor minus 0.05 range widths.
- `structure_stop`: the lower of the support floor and the lowest raw low at a confirmed support-pivot touch, minus 0.25 of the preceding 14-session ATR.

Two targets are compared:

- `resistance_floor`: the approved resistance-zone low.
- `resistance_center`: the center of the approved resistance zone.

The four predefined risk arms form the 2-by-2 stop/target comparison while holding the nearer entry band fixed. A plan is rejected if its prices are not strictly ordered or if its reference entry, at the midpoint of the narrowed band, offers less than 1.5 reward units per risk unit. The execution engine independently enforces at least 1.5 at the modeled fill. No level changes after entry.

## Predefined arms

1. `baseline`: approved plans and levels, unchanged.
2. `selling_pressure`: approved levels after the deterioration rejection above.
3. `support_recovery`: approved levels after the recovery acceptance above.
4. `risk_formula_floor`: nearer entry band, approved formula stop and resistance-floor target.
5. `risk_structure_floor`: nearer entry band, structure stop and resistance-floor target.
6. `risk_formula_center`: nearer entry band, approved formula stop and resistance-center target.
7. `risk_structure_center`: nearer entry band, structure stop and resistance-center target.
8. `combined`: passes the selling-pressure rule, passes the support-recovery rule, and uses the `risk_structure_center` plan.

This is a deliberately small family. The BMY and SLB dates supplied by the trader are reference charts, not targets for rule adjustment.

## Reporting and uncertainty

- Report approved signals, arm-accepted signals, execution decisions, distinct entries, closed and scored trades, fills, filter rejections and execution rejection reasons.
- Report win rate, one-share net expectancy, mean net realized R, profit factor and protective-stop frequency by configuration, plus stock, frozen 2015 sector and signal year.
- Normalize risk comparisons with net realized R and a fixed hypothetical $100 initial-risk budget per filled trade. This is a per-trade normalization, not a portfolio simulation.
- Report symbol profit concentration and results after excluding the largest one and five positive symbol contributors in each primary cell.
- Use the existing fixed-seed, 2,000-draw circular moving-block resampling of joint 42-session exit-date totals. Paired arm-minus-baseline intervals use the same date-block weights. This preserves temporal clustering and cross-symbol dependence within each cell.
- Do not pool configurations as independent observations. Identify repeated signal/fill occurrences across formations, caps and executions. Apply a two-sided Holm adjustment to the paired baseline-cost comparison family across seven experimental arms, two formations, six caps and two execution policies. Report unadjusted 95% paired intervals and adjusted p-values; findings remain exploratory.
- Report the approved cost scenarios and the intraday-fill exclusion sensitivity. State whether any apparent improvement survives costs, conservative execution and contributor exclusions.
- Produce offline Plotly examples for the trader-supplied BMY and SLB review dates, including accepted and rejected classifications where the approved signal inventory permits.

