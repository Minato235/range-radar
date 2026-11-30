# Phase 3.4A.3 independent support-recovery validation protocol

Frozen November 30, 2026 before computing any 2021–2022 strategy outcomes. The frozen Phase 3.4A.2 implementation is commit `3a198eb`. The candidate calls its existing `signal_characteristics` and accepts precisely the `support_recovery` flag on otherwise unchanged baseline plans.

## Strategy and execution

The baseline is the approved support bounce implemented by `support_bounce.py`, `range_detection.py`, `trade_setups.py` and `backtest_execution.py` at the frozen commit. The only baseline adapter change is to parameterize the existing partition end and its 30-session reserve. Formations are 40 and 60 XNYS sessions and caps are 3, 5, 7, 10, 15 and 21 sessions.

The candidate requires the signal low at or below support high and the signal close at or below support center plus 0.10 of the center-to-center range width. It also requires either of the following completed candle shapes.

- A bullish candle with body at most the median absolute body of the preceding 20 candles and at most 0.75 times prior 14-session arithmetic ATR, with the close at or above 0.55 of the candle's low-to-high span.
- A lower wick at least twice the absolute body and at least 0.50 of the candle's low-to-high span, with the close at or above 0.55 of the span. Candle color is unrestricted. A zero-span candle has closing location 0.5.

The variant retains baseline entry levels, target, stop, invalidation, liquidity requirement and minimum 1.5:1 reward-to-risk at the modeled fill. Relative volume has no gate. A completed signal first becomes actionable the next XNYS session. The engine enforces one position per symbol, fixed levels, protective exits and the existing conservative ordering for daily bars. Replay opening-only and next-session resting limit separately.

Use one split-normalized share, 5 bps modeled slippage and zero commission at base cost. Apply the existing higher scenario of 10 bps and zero commission, and the high scenario of 20 bps plus 5 bps commission per fill. Re-run limits at base cost with every uncertain intraday entry excluded. Cash distributions and merger proceeds are outside trade P/L. If a session is unavailable, apply the existing engine treatment and show unresolved and unscored counts.

## Data and coverage

Evaluate January 1, 2021 through December 31, 2022. Use June 1, 2020 onward for warm-up only and reserve the final 30 XNYS sessions from entry signals. Open each strategy stream flat. All prices used for outcomes must end by December 31, 2022.

Use the digest-matched 100-name frozen 2015 IVV-anchor universe with its original, anchor and archived-removal cohorts. SPY is outside this trade-level comparison. Preserve original security identities, including continuing ticker aliases, and cap eligible sessions at documented listing termination. Keep known former index members if the original listing continued, and use historical membership as an audit field. Do not substitute successors or replace missing names.

Reuse verified training warm-up with a five-session December 2020 overlap to reconcile price and volume scales with the validation tape. Require all five matching session labels and use a constant OHLC factor with at most 0.5% deviation on each overlapping quote. Check volume agreement within 1% after reciprocal scaling. If the archived warm-up is unavailable, incomplete or incompatible, request a contiguous June 2020 warm-up on the same vendor basis. Save a separate validation manifest and verify each used price tape. Request only the uncovered validation dates, the overlap, and any required warm-up fallback. Audit eligibility counts on the XNYS grid, missing/invalid bars, overlapping basis checks, provider action records, unexplained adjusted-close ratio steps above 0.5%, and close changes over 40%.

Use the pinned membership archive and original aliases/CIKs to attribute in-period membership and removals where resolvable. Report any archive gaps and knowledge of later survival as limitations. Exclude verified pre-partition terminations from the coverage denominator and retain all other missing tapes in that denominator through the documented end of their eligibility.

## Primary comparison and decision

The sole primary endpoint is the candidate-minus-baseline difference in mean net realized R, at base costs, with 60-session formation, five-session cap and opening-only execution. Realized R is net P/L divided by the original fill-to-stop risk. The comparison is the difference between full arm means and includes the different trades made possible by the one-position rule. It does not condition on entries shared by both arms. Report one-share net expectancy and its paired difference alongside the primary endpoint. Across-stock trade statistics have no shared capital model.

Pair the two arms with identical circular 42-session moving-block resamples on the full XNYS validation exit-date grid. Include all symbols on each drawn date. Use 10,000 draws with seed 340403. Report individual two-sided 95% percentile intervals and two-sided bootstrap sign-tail probabilities with a plus-one correction. Withhold inference if either arm has fewer than 30 scored trades or 20 distinct exit dates, or if fewer than 95% of draws have both arm means. Primary sufficiency also requires at least 10 candidate symbols with scored trades and 95% valid sessions across the eligible frozen universe.

Accept generalization only if the primary sample is sufficient, the paired 95% interval for mean-R lift lies above zero, the candidate has positive mean net R and dollar expectancy at both base and high costs, and both the candidate mean R and the paired point-estimate lift stay positive when the largest positive candidate symbol by total R is removed from both arms. Resolve ties alphabetically. Also show removal of the top five by candidate total R, and report contributor concentration in dollars and R. Classify an insufficient primary sample or an interval touching zero as **inconclusive**. A sufficient-sample interval entirely below zero contradicts improvement. A positive interval that fails a practical guard yields **acceptance criteria not met**.

The 23 remaining formation/cap/execution combinations at base costs are secondary. Apply Holm to their mean-R p-values as a single 23-comparison family, counting unavailable comparisons conservatively as p=1 for adjustment and displaying them as unavailable. Report descriptive paired dollar intervals, cost sensitivities and limit results excluding intraday fills without additional hypothesis claims. Secondary results cannot override the primary decision.
