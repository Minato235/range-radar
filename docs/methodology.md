# Scanner methodology

This document describes the current daily scanner. The reference implementation is in [range_detection.py](../range_detection.py), [market_data.py](../market_data.py), and [app.py](../app.py). Update this page and [the changelog](changelog.md) whenever trading logic, defaults, or status semantics change.

## Trading settings

The scanner uses these initial values. Sidebar edits take effect when you select **Scan Market**. All percentages below use percentage points unless the setting is an ATR multiplier or the trend ratio.

| Rule field | Default | Sidebar input range | Exact behavior |
| --- | ---: | --- | --- |
| `lookback` | `60` | 20–252 sessions | Require the full window of completed sessions and calculate range metrics over it. |
| `min_average_volume` | `2000000` | Nonnegative integer, 100,000-share step | 20-session average must be strictly greater. |
| `pivot_radius` | `2` | 1–9 bars per side | Require this many neighbors on each side of a pivot. |
| `zone_tolerance_atr` | `0.50` | 0.05–3.00, step 0.05 | Multiply the mean of 14 true ranges to get the zone half-width in dollars. |
| `min_touch_gap` | `3` | 1–20 sessions | Accept a later touch at least this many session indices after the last retained touch in the same zone. |
| `min_touches` | `2` | 1–20 | Require at least this many touches in each zone. |
| `min_alternations` | `3` | 1–30 | Require at least this many switches between sides. |
| `min_width_pct` | `3.0` | 0–100%, step 0.5 | Width floor, inclusive. |
| `max_width_pct` | `25.0` | 0–100%, step 0.5 | Width ceiling, inclusive. |
| `min_containment_pct` | `80.0` | 0–100% | Minimum percentage of closes inside the outer edges, inclusive. |
| `max_trend_ratio` | `0.55` | 0–2.00, step 0.05 | Maximum fitted move divided by the dollar width, inclusive. |
| `min_quality` | `65` | 0–100 integer | Minimum rounded quality score, inclusive. |
| `watch_below_pct` | `35.0` | 0–100% | Maximum range position eligible for Watch, inclusive, after the other checks. |
| `support_review_sessions` | `10` | 2–60 sessions | Check for closes and wick-only breaches below the applicable support band. Use the available range window if it is shorter. |
| `reclaim_confirmation_closes` | `2` | 1–19 closes and fewer than the review length | Require this many consecutive completed closes at or above the broken band's upper edge after the most recent break. |

The volume window, 14 true ranges, score weights, and saturation points are fixed in the current scanner. **Refresh cached price bars** is off by default. [Show statuses](glossary.md#result-visibility) is a display filter only.

## Data and cache

The scan covers one market at a time, selected with **Market** above the scanner. Both markets use daily Yahoo Finance OHLCV through yfinance.

| Market | Membership | Sessions | Currency | Default minimum average volume |
| --- | --- | --- | --- | --- |
| US · S&P 500 | Current [S&P 500 constituent table](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies) | XNYS calendar, completed in New York time | USD | 2,000,000 shares |
| India · Nifty 500 | Current [Nifty 500 constituent list](https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv) from NSE Indices, with Yahoo's `.NS` suffix | XBOM (NSE/BSE) calendar, completed at the 15:30 IST close | INR | 200,000 shares |

The installed exchange calendar lists Indian holidays through December 31, 2026. After that date, the Indian sessions are the dates on which Yahoo reports a Nifty 50 (`^NSEI`) daily bar, once 15:30 IST has passed. These dates are cached for 15 minutes. A missing index bar is therefore treated as a closed market. Upgrading `exchange_calendars` with a newer holiday list restores the calendar for the dates it covers. Each market has its own saved scan, filters and scan job. Search and the watchlist cover both markets, and each stock is analyzed on its own market's sessions and currency. Range, setup and simulator formulas are identical in both markets. The other thresholds are percentages, ATR multiples or session counts.

The membership snapshot is cached for 24 hours. A failed refresh can reuse the old snapshot with a warning. A first-time membership failure aborts the scan. The scanner accepts 490–520 distinct normalized symbols as a guard against a bad membership table. It requests yfinance daily bars with `auto_adjust=False` and reads Yahoo's OHLC and volume columns. Yahoo's OHLC already reflects split adjustments. The scanner omits Yahoo's separate dividend-adjusted `Adj Close` column. The provider can still revise history. [yfinance price adjustments](https://ranaroussi.github.io/yfinance/advanced/price_adjustment.html)

Bars require finite prices and volume, strictly positive OHLC, nonnegative volume, a low at or below the lesser of open and close, and a high at or above the greater. Session dates are normalized without shifting the provider's local date. The last valid duplicate for a session is kept. The scan retains only requested sessions and rejects symbols without a [Complete history](glossary.md#data-coverage).

## Refresh cached price bars

A forced refresh requests the entire selected window for each symbol, bypassing cache reuse and the retry cooldown. Returned valid bars replace their cached dates, while older valid entries remain available.

An ordinary scan reuses complete windows and requests from the earliest missing session among each group of pending symbols. It processes batches of up to 25 symbols, uses five download threads, and sets an eight-second yfinance request timeout. A fetch that covers the requested date span is not retried for 15 minutes. Three successive download batches with no usable bars stop further downloads in that run. The scan still checks and reports available cached bars. A forced refresh also follows this stop rule.

Stored price bars have no time-based expiration or automatic eviction. A window with valid bars that lacks the newly completed session's bar is marked Stale until that bar arrives. An ordinary scan can reuse older cached bars indefinitely, so corrections to dates already present may require a forced refresh. See the [data-source indicator](glossary.md#data-source) for the difference between download time and session coverage.

The dashboard saves the last completed scan with the exact bars, settings and provenance used at completion. A refresh that returns zero valid bars, or an ordinary scan with neither complete histories nor newly received bars, leaves the previous snapshot visible. A saved snapshot becomes stale when a newer market session completes. Stock Analysis can replay the saved window without another download.

## Pivot and zone construction

The scanner takes confirmed swing highs and lows, clusters nearby pivot prices into candidate zones, and counts spaced touches within each zone.

For resistance, the high at index `i` must be strictly above all highs in the previous `r` bars and at least as high as all highs in the next `r` bars, where `r` is the selected pivot radius. For support, the low must be strictly below all the previous lows and no higher than any of the following lows. The asymmetric comparisons resolve ties toward the earlier qualifying pivot.

For each bar with a preceding close inside the selected window, true range is calculated as follows.

```text
TR[i] = max(high[i] − low[i], |high[i] − close[i−1]|, |low[i] − close[i−1]|)
zone half-width = mean(last 14 TR values) × zone_tolerance_atr
```

The mean is a simple arithmetic average. A nonfinite or nonpositive half-width rejects the candidate symbol. For each pivot price used as a seed, the candidate zone center is the median of same-side pivot prices within one half-width of that seed. The scanner then retains pivots within one half-width of the resulting center, accepting them in chronological order according to the touch gap. If candidates retain the same touch indices, the first is kept. A support/resistance pair is considered only if the top of support is strictly below the bottom of resistance.

## Metric formulas

Let `S` and `R` be the support and resistance midpoints, `S_low` and `R_high` their outer edges, `N` the lookback bars, and `C_last` the last close.

```text
average daily volume = sum(volume over last 20 sessions) / 20
dollar width = R − S
range width (%) = 100 × (R − S) / ((R + S) / 2)
range position (%) = 100 × (C_last − S) / (R − S)
containment fraction = count(S_low ≤ close ≤ R_high) / N
close containment (%) = 100 × containment fraction
fitted move = |least-squares slope of closes against session indices| × (N − 1)
trend ratio = fitted move / (R − S)
```

Support and resistance touch counts use each zone's retained pivots. [Side changes](glossary.md#side-changes) use their combined sequence, excluding sessions with counted touches on both sides.

## Quality and candidate selection

The quality score is a deterministic structural score. It uses the containment fraction from 0 to 1, the number of side changes, the smaller zone touch count, and the trend ratio.

```text
quality = round(
    40 × containment_fraction
  + 25 × min(side_changes / 6, 1)
  + 15 × min(min(support_touches, resistance_touches) / 4, 1)
  + 20 × max(0, 1 − trend_ratio)
)
```

The scanner uses Python's integer rounding. A candidate that passes every structural gate takes precedence over one that fails, even if the failed candidate has a higher score. Remaining ties are broken in order by higher rounded quality, more side changes, more touches on the less-touched side, and higher containment. A complete tie retains the first encountered pair. The scanner can show the strongest rejected pair for diagnosis. Latest range position is applied after candidate selection, though the latest close is part of the window used for containment and trend.

If containment is 90%, there are six side changes and four touches on the less-touched side, and the trend ratio is 0.20, the score is 92. That means the observed structure scored 92 out of 100. It does not estimate a win rate, payoff, or future return.

## Worked range example

Suppose support is $94–$96 and resistance is $104–$106, the structure passes every gate, and the earlier closes had no unresolved support break. The midpoint width is $10, or 10% of the $100 average midpoint.

| Latest close | Range position | Outcome using the default Watch cutoff |
| --- | ---: | --- |
| $98.50 | 35% | Watch at the cutoff. |
| $101 | 60% | Wait outside the Watch area. |
| $107 | 120% | Wait above the top of resistance. |
| $93 | −20% | Reject below the bottom of support. |

The $94 and $106 edges themselves do not trigger the strict below-support or above-resistance checks. Scope and limitations are documented in [Trading rules](trading_rules.md) and [Research](research.md).

## Recent support and reclaim

The scanner checks support separately from the range-quality score. A high score cannot override a recent, unconfirmed closing break.

- A **closing break** is a completed daily close strictly below the bottom of the applicable support band. A **wick-only violation** is a daily low strictly below the bottom with a close at or above it. Wicks are counted separately and do not block a setup by themselves. Daily OHLC does not reveal the sequence of intraday moves.
- **Intact** means there are no closing breaks in the review. After a break, count consecutive closes at or above the band's upper edge, ending at the latest close and starting after the most recent break. A close below the upper edge resets the streak. Zero qualifying closes means **Broken**, a positive streak below the configured count means **Reclaim pending**, and reaching the count means **Reclaimed**.
- Both Broken and Reclaim pending produce Reject and suppress automatic setup prices. Reclaimed still has to pass the regular range gates and be within the Watch area. Visual replay also checks the hypothetical entry band and plan quality.

The scanner always checks the selected range when one exists. It also tries to fit a separate range ending immediately before the review window, using the same structural and liquidity gates. This requires at least 20 completed sessions and enough bars for pivot confirmation. The prefix close must be inside that range's outer edges. If the prefix's support was breached, it remains in the comparison even when the later fit selects a different band. An unresolved break controls over a cleared break. Among two broken or two reclaimed references with the same blocking status, the higher upper edge controls. Replay also retains support from a detected breakdown of a qualifying prior-close range for as long as a closing break remains in the review window. The panel states which band and reference it used. If a pre-review range cannot qualify, it cannot guard against a refit.

For $94–$96 support, an intraday low of $93 with a close of $94 is wick-only. A close of $93.50 makes support Broken. A close of $96 followed by $96.25 confirms the default two-close reclaim. A close of $95.50 between them interrupts that streak. Review expiry only means the break fell outside the configured lookback. It is not evidence of a successful reclaim.

## Visual setup replay

The selected-symbol chart evaluates each setup at a completed daily close using only data available through that close. Choose **Analyze through** to see the chart and analysis as of an earlier session.

Replay uses the complete cached window supplied to the chart. It inherits the scanner's structural, liquidity, pivot, and zone settings, with a separate range lookback. It never changes scanner ranks or statuses. A current chart range can differ from the scanner's longer range. Dates before the replay lookback is available show Wait. Stale or incomplete data disables replay.

| Setup setting | Default | Allowed input |
| --- | ---: | --- |
| Range lookback | 40 sessions | 20–252 |
| Breakout close buffer | 5% of range width | 0–100% |
| Breakout relative volume | 1.25× | 0–10× |
| Retest window after breakout | 8 completed sessions | 1–60 |
| Retest tolerance beyond resistance | 10% of range width | 0–50% |
| Stop buffer below invalidation | 5% of range width | 0.1–100% |
| Breakout target extension | 1.0× range width | 0.25–10× |
| Default entry position through its band | 50% | 0–100% |
| Range target position through resistance | 0% (bottom) | 0–100% |
| Minimum automatic reward-to-risk | 1.5× | 0–10× |

For a breakout or breakdown, the reference had to pass the range checks at the immediately preceding close and that close had to lie inside its outer edges. An upside breakout requires a close strictly above the upper resistance edge, at or above that edge plus the breakout buffer, and relative volume at least the selected multiple. Relative volume is current reported share volume divided by the **preceding** 20-session mean. A zero prior mean cannot confirm a breakout. A wick above resistance or a missed close or volume gate is Reject, with no confirmed event or automatic levels. After an unconfirmed close outside the range, a later breakout needs a qualifying inside close to establish a new reference.

A confirmed breakout freezes its prior range for the retest window. A later bar tests the former resistance band when its daily low reaches the retest ceiling and its high reaches the lower edge. Recovery requires a completed close at or above the upper resistance edge, on the retest day or later within the window. A tested band without a recovering close is Reject, but the replay can still track the frozen range while the window is open. The setup is Watch only if the recovered close also remains at or below the retest ceiling and the proposed levels pass. A close strictly below the frozen resistance lower edge invalidates the breakout. Outside the retest window, replay evaluates a new reference instead of continuing the old one.

Historical markers show transitions into a range, confirmed breakouts, first retest recovery, and invalidations or breakdowns. Pivot markers sit on the original extreme and report their later confirmation date in hover text. Trendlines connect the last two confirmed pivots of the same type and are known only after the second pivot's confirmation. They are descriptive and are not extrapolated or used as gates. Zone shading shows the as-of reference on the chart. It does not establish that those zones were known at every earlier candle.

The default chart hides pivots and trendlines and shows the three most recent pattern observations. **Technical annotations** restores the full pattern history, a legend outside the price pane and the setup's score breakdown. Pivot and trendline controls remain independent. The chart fits the shown candles and enabled levels with half a day of horizontal padding at each edge and 6% of the fitted price span as its normal vertical padding. These settings change presentation only.

## Hypothetical trade levels

Green entry, blue target, and red stop lines describe an editable hypothetical long scenario. The red dotted invalidation boundary belongs to the setup and is independent of the simulator inputs.

Let `W` be the dollar distance between the support and resistance midpoints. Buffers expressed as percentages multiply `W / 100`.

| Level | Intact range | Reclaimed support | Confirmed breakout or pullback |
| --- | --- | --- | --- |
| Entry band | Bottom of support to the lesser of its top or the Watch cutoff price | Higher of selected support bottom and reclaimed support top, through the Watch cutoff price | Top of former resistance to that top plus retest tolerance |
| Default entry | Configured percentage through the entry band | Same rule | Same rule |
| Target | Resistance bottom + configured fraction × resistance band height | Same rule | Top of former resistance plus target multiple × W |
| Invalidation boundary | Bottom of support | Higher of selected and reclaimed support bottoms | Bottom of former resistance |
| Hypothetical stop | Invalidation boundary minus stop buffer | Same rule | Same rule |

Automatic prices must satisfy `0 < stop < entry_low ≤ entry_high < target`. Reward-to-risk is `(target − default entry) / (default entry − stop)` and must reach the configured minimum. Invalid geometry or insufficient reward-to-risk rejects the automatic setup and suppresses its entry, target, and stop. The stop is a hypothetical exit price. A completed close strictly below the invalidation boundary invalidates the setup. Manual simulator edits remain available and do not change pattern status, reference bands or invalidation.

## Support-bounce reversal confirmation

The research variant starts with an eligible legacy support-bounce signal, including its approved near-support entry band. Require the immediately preceding XNYS candle to close below its own open. The completed signal candle must close above its own open and **strictly above the preceding candle's high**. Equal closes, dojis and missing preceding candles fail the rule. The rule adds a single gate at the existing signal time. The original plan, including its entry band and frozen levels, goes to the same next-session opening-only execution model.

Trade characteristics use the signal-time range fit, with confirmed pivot touches counted separately for each zone. Let `W` be the difference between resistance and support midpoints. Entry distance from support is `100 × (modeled fill − support floor) / W`. Planned reward-to-risk at the signal uses the existing reference price within the entry band. Fill-adjusted planned R is `(target − modeled fill) / (modeled fill − stop)`. Realized R uses the net outcome divided by the original filled position's risk. See the [training protocol and subgroup definitions](research.md#phase-3-3d-1-support-and-resistance-research).

## Direct resistance breakout research

The training runner tests 40- and 60-session formations under the same range qualification rules. It uses the immediately preceding XNYS session's completed window, including confirmed pivots, structural quality, liquidity and support integrity. That preceding close must lie within the qualified range's outer edges. A gap in the daily data restarts formation.

Let `C` be the prior resistance ceiling, `L` the lower edge of that resistance zone, and `W` the distance between the support and resistance midpoints. The completed breakout close must be strictly above `C` and at least `C + 0.05W`. Its volume must reach `1.25 ×` the mean of the preceding 20 completed sessions, with the breakout day excluded from that mean. A wick through the ceiling alone is a failed observation. An otherwise confirmed close above `C + 0.10W` is too extended to submit an entry.

| Level | Formula |
| --- | --- |
| Entry band | `[C + 0.05W, C + 0.10W]`, inclusive |
| Target | `C + W` |
| Invalidation | `L`, breached by a completed close strictly below it |
| Protective stop | `L − 0.05W` |

The plan becomes known at the scheduled close of the breakout bar. The next XNYS open is the sole entry opportunity. The engine rechecks the preceding 20 completed sessions' volume, now including the breakout session. Both the opening print and the modeled fill after slippage must lie in the band. Reward-to-risk must be at least `1.5` using that modeled fill. Entry analysis uses no hypothetical midpoint. A fill freezes its levels. The normal stop, target, invalidation and 3-, 5-, 7-, 10-, 15- or 21-session time-cap logic applies.

For `C = $100`, `L = $98` and `W = $10`, the breakout close must be between $100.50 and $101.00 and pass the volume gate. The target is $110.00, the invalidation boundary is $98.00 and the stop is $97.50. An opening print of $100.80 models a $100.8504 fill with 5 bps of slippage, yielding about 2.73R in planned reward-to-risk before costs. A $101.00 opening print fails once slippage takes the modeled price above the cap. [Training study and reproduction](research.md#phase-3-3b-direct-breakout-study)

## Breakout retest research

The research run uses the [same breakout confirmation](methodology.md#direct-resistance-breakout-research), including the pre-breakout range, completed close, 5% width buffer and 1.25× prior-volume gate. A confirmed breakout freezes its original range even if the breakout close was too extended for direct entry. It opens an eight-session observation window starting on the next XNYS session.

Let `C` be the frozen resistance ceiling, `L` the frozen resistance floor, and `W` the distance between the original support and resistance midpoints. A later bar touches the retest area if its daily low is at or below `C + 0.10W` and its high reaches `L`. On or after that touch, a completed close in `[C, C + 0.10W]` can confirm recovery. A close below `L` ends the episode. A touch without recovery or a recovery above the cap generates no entry that session. A later in-band recovery can qualify before expiration, including on day eight. A missing bar also ends the episode because the support test cannot be verified.

The first eligible recovery submits one opening-only plan and consumes the episode. The existing visual setup checks both ordered levels and a 1.5 minimum reward-to-risk at the reference entry. The execution engine separately requires at least 1.5 at the actual modeled fill. It rechecks 20-session liquidity and the same inclusive band at the opening print and after slippage. The frozen target is `C + W`, the protective stop is `L − 0.05W`, and the invalidation boundary is `L`. The original risk and time-exit rules apply once filled. [Training study and reproduction](research.md#phase-3-3c-breakout-retest-study)

## Trade simulator

The simulator calculates alternative target and stop outcomes for a hypothetical long position using the entered prices and whole-share position budget.

The initial budget is $1,000. Entry, target, stop and budget are editable. All must be finite and positive, with stop < entry < target. If the budget is smaller than one share, position size and dollar outcomes are zero.

```text
shares = floor(position budget / entry)
capital used = shares × entry
potential price return (%) = 100 × (target − entry) / entry
planned risk per share = entry − stop
planned risk (%) = 100 × (entry − stop) / entry
planned position risk = shares × (entry − stop)
reward-to-risk = (target − entry) / (entry − stop)
target P/L = shares × (target − entry)
stop P/L = shares × (stop − entry)
```

For a $1,050 budget, a $100 entry, a $108 target and a $96 stop, the simulator shows 10 shares, $1,000 used, 8% potential price return, $40 planned position risk, 2× reward-to-risk, and alternative outcomes of +$80 or −$40. The calculation assumes the selected prices can be filled and excludes costs, taxes, spread, slippage, gaps, and intrabar execution ordering. It gives no probability or expected return and does not backtest historical trades.

## Historical execution foundation

Phase 3.2A runs an isolated long-only simulation for one symbol and one position at a time. The legacy scanner and setup rules are pinned by commit `e89d0af` and tag `v0.2.5`. The execution model consumes precomputed pattern observations and entry plans, then records eligibility, fills, position exits, and skipped entries independently.

### Opening entry

Supply ascending, unique daily bars on the XNYS calendar and entry plans in timestamp order. Observations and plans use timezone-aware `known_at` timestamps. An observation must be known at or after its trading session's close, and its plan must be known before the next XNYS opening. That opening is the plan's only fill opportunity. The entry gate uses the opening print and the preceding 20 completed sessions' volumes. It requires a complete volume window and a strictly greater-than minimum average, initially 2 million shares. The opening print and the buy price after adverse slippage must both be within the inclusive entry band. Gross reward-to-risk is recomputed as `(target − fill price) / (fill price − stop)` and must be at least 1.5 by default. A failed gate records a reason and expires that plan.

### Open position and exits

A fill freezes its modeled entry price, target, stop and close-based invalidation. A new range observation cannot replace those levels. The entry session counts as session one. The engine supports time exits after 3, 5, 7, 10, 15 or 21 scheduled sessions, with five as the default for the single-run execution policy. Weekends and exchange holidays do not count. The [support bounce study](research.md#phase-3-3a-support-bounce-study) uses strict holding caps. When the price at the cap is unavailable, the study records an unresolved exit and suppresses later entries for that run. The original execution foundation's default policy instead uses the next observed open. Protective exits and predefined risk limits apply throughout the hold. The separate adaptive experiment is specified in the [fixed-horizon backtesting protocol](research.md#fixed-horizon-backtesting-protocol).

On later sessions an opening gap through the stop uses the opening price, with adverse slippage. An opening gap through the target gets the target price. For each session after the open, including the entry session, a stop or target reached by the daily low or high is resolved before the time exit. When both levels are touched and the order is unknown, the stop takes precedence and the exit records that ambiguity. A completed close strictly below invalidation schedules an exit at the next observed opening if the position survives its protective and time exits. OHLC-derived exits are recorded as known at the completed session close. Their precise intraday execution time is unknown.

Slippage is configurable in basis points. The default assumption is 5 bps on buy fills and on sell fills for stops, timed exits, and invalidation exits. Target fills use the target price. Commission is the configurable flat cost per fill plus a configurable rate on notional. Reported net P/L deducts both commissions from the price-based P/L. The default research size is one whole share. The opening print and daily high/low crossings are fill proxies with no auction queue, quote, or intraday path information. Positions still open at the input cutoff remain open in the report.

## One-session limit-order experiment

The historical engine defaults to opening-only entry. The separate limit policy consumes the same completed and eligible entry plans. At signal time it sets the buy limit to the smaller of the approved entry cap and `(target + 1.5 × stop) / (1 + 1.5)`, the highest price that clears the gross reward-to-risk requirement. The order is rejected if the band cannot accommodate the modeled cost and a strict trade-through. The study uses identical target, stop, invalidation, and holding rules under both policies.

The order is valid for the next XNYS session only. At the open it is canceled if the opening print is at or below the frozen stop, or below the approved entry floor. It also requires the preceding 20 completed sessions' mean volume to exceed two million shares. The opening print serves as a fill proxy only if `open × (1 + slippage)` is strictly below the limit. Otherwise the order rests. A resting fill is modeled at the limit only if `low × (1 + slippage)` is strictly below it. An exact touch or insufficient clearance expires unfilled at the close. The entry price never exceeds the limit. Resting fills use `limit / (1 + slippage)` as the friction reference, without taking credit for the session low. Commission is charged separately, and realized R uses the filled price and original stop. The open check models a conditional order. A buy limit already submitted to the opening auction could execute on a gap below the floor.

An intraday fill is recorded at the completed bar's timestamp, since daily OHLC cannot establish its time or queue priority. If that bar reaches the stop, the model assumes entry and then a protective exit, including bars that also reach the target. A resting fill receives no entry-day target credit, since the high could precede entry. Later sessions use the standard gap, stop, target, daily-close invalidation, and time rules. One sensitivity excludes all intraday fills. The other prices an intraday entry-day protective exit at that day's low with slippage while holding the stop level fixed. [Training comparison and reproduction](research.md#phase-3-3d-alternative-entry-execution)

## Research dashboard metrics

Research dashboard values come from locally published exploratory studies. An em dash indicates an undefined or unavailable metric. A zero records an observed zero, such as a completed run with no modeled fills.

- Signals are eligible plans. Fills are modeled entries. Skips are submitted plans that did not open a position, with the saved execution reason. Rejections shown in the trade explorer are earlier candidate or pattern decisions where the ledgers kept them.
- Each configuration can contain the same symbol and modeled entry as other combinations of formation, holding cap or execution. A distinct entry counts the saved symbol, signal session and fill session once within a study, strategy and execution scenario. Repeated fills count the extra occurrences. Consult the saved report for which configurations contributed to each count.
- Net expectancy is the arithmetic mean of net P/L per scored trade. P/L uses split-normalized one-share dollars after modeled costs. Mean realized R averages each scored trade's net P/L divided by its original modeled fill-to-stop risk. Profit factor divides gross positive net trade outcomes by the absolute sum of negative net trade outcomes. Without a defined denominator or scored sample, the corresponding metric is unavailable. Open and unresolved records remain visible and are excluded from scored metrics.
- Costs apply to each fill according to the saved scenario. A basis point is one hundredth of a percentage point. The approved higher-cost settings use 10 bps slippage or 20 bps slippage with 5 bps commission. Intraday exclusion and adverse-stop sensitivities preserve their separate execution assumptions.
- The historical figures mark the boundary at the signal close. The source includes subsequent daily bars through the recorded exit or next eligible session as available. Daily OHLC leaves the ordering of intraday prices uncertain. Training intervals are descriptive date-block estimates and the symbols do not share simulated capital.

See [Research dashboard](research.md#research-dashboard) for the study scope, local publication and reproduction steps.
