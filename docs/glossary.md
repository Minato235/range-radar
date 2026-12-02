# Glossary

## Trading sessions

The lookback is the number of completed NYSE-calendar trading sessions included in the scan.

A session counts once its scheduled close has passed, including on early-close days. Weekends and exchange holidays do not count. See [Trading settings](methodology.md#trading-settings).

## Scan summary

The summary shows the latest expected session, the selected lookback, the number of symbols checked, and totals for Watch, Wait, and Reject.

The counts cover the whole scan, even when the results table hides a status. A scan's session date can become old while the results are still open.

## Symbol

A symbol is a ticker for a security in the S&P 500 or Nifty 500 membership list used by the scan. NSE symbols keep their exchange spelling with Yahoo's `.NS` suffix, as in M&M → M&M.NS.

Some companies have more than one listed share class. The app converts dots to hyphens for Yahoo Finance, as in BRK.B → BRK-B.

## Rank

Rank is the order of Watch and Wait results by descending range quality, with ticker used to break ties. Reject results have no rank.

Rank keeps its original value when you hide statuses or sort the displayed table.

## Setup status

Watch, Wait, and Reject describe how the current daily setup compares with the scanner's rules.

See the [decision order](trading_rules.md#decision-order) for exact boundaries and examples.

## Daily OHLCV

Each candle shows a completed session's open, high, low, and close. The volume bar shows the number of shares reported for that session.

The two plots share a time axis. The volume bar uses the rising color when the close is at least the open and the falling color otherwise. The chart hides weekends. It can show available bars for a stale or incomplete history, even though those bars do not qualify for ranking.

## Support and resistance

Support is a lower price zone formed from confirmed swing lows. Resistance is an upper price zone formed from confirmed swing highs.

Shaded bands show the zone edges. The two values on the horizontal range bar are the zone midpoints. See [Pivot and zone construction](methodology.md#pivot-and-zone-construction).

## Range width

Range width is the distance between the support and resistance midpoints, shown as a percentage of their average.

For midpoints of $95 and $105, the dollar width is $10 and the displayed width is 10%. Both width limits are inclusive.

## Range position

Range position expresses the latest available daily close relative to the zone midpoints. Support is 0% and resistance is 100%.

With midpoints of $95 and $105, a $98 close is 30%. A close outside the midpoints can produce a value below 0% or above 100%. The bar marker stops at an edge, but the label keeps the actual value. The trading rules compare the close to both the zone edges and the Watch threshold.

## Average daily volume

Average daily volume is the arithmetic mean of the last 20 completed sessions' reported share volumes. The result must strictly exceed the configured minimum. The default minimum is 2,000,000 shares for the S&P 500 and 200,000 shares for the Nifty 500.

The table's **Avg vol · M** expresses this average in millions of shares per session. A value of 2.50 means 2.5 million shares per session, before display rounding. The filter uses share volume rather than dollar turnover.

## Range quality

Range quality is a rounded 0–100 score for how closely the observed range matches the scanner's structural criteria.

The score combines close containment, side changes, touches on the less-touched side, and trend. It has no probability or profitability interpretation. A high-scoring range can still be Wait or Reject. See [Quality and candidate selection](methodology.md#quality-and-candidate-selection).

## Support integrity

Support integrity tracks completed closes below the applicable support floor separately from intraday lows that recovered by the close.

The default review covers 10 completed sessions. A wick-only violation has a daily low below support but a close at or above its bottom. It counts as evidence without breaking support by itself. Broken and Reclaim pending block Watch even when the structural score is high. See [Recent support and reclaim](methodology.md#recent-support-and-reclaim).

## Reclaimed support

Reclaimed support requires consecutive completed closes at or above the top of the broken band after its most recent closing break.

The default is two closes. A shorter streak is Reclaim pending and zero is Broken. A later close below the band's top resets the streak while a closing break is still in the review window. Reclaimed is eligible for further checks. It does not by itself make a hypothetical entry eligible.

## Touches

Touches are confirmed pivots inside a zone after spacing is applied. The scanner checks the minimum separately on each side.

**Touches S / R** displays support then resistance. An arbitrary wick that enters a zone is insufficient unless it also meets the pivot and spacing rules.

## Touch spacing

Touch spacing is the minimum number of trading-session indices between counted touches within the same zone.

For a gap of three, touches at indices 10 and 13 count. A pivot at index 12 would be skipped if index 10 was the previous accepted touch.

## Pivot confirmation

Pivot confirmation specifies how many completed bars on each side are needed to identify a local high or low.

The first and last bars within that radius cannot be pivots for the current window. A wider radius delays confirmation and can reduce the number of touches.

## Zone half-width

The ATR multiple controls how far each zone extends above and below its midpoint.

Range Radar uses a simple mean of 14 true ranges. For a $2 mean and a 0.50 multiple, a $95 midpoint produces a $94–$96 zone. See [Pivot and zone construction](methodology.md#pivot-and-zone-construction).

## Side changes

Side changes count switches between support and resistance in the time-ordered sequence of counted touches.

Support → support → resistance → support gives two changes. A session with counted touches on both sides is omitted from this sequence because the daily candle does not reveal which came first.

## Close containment

Close containment is the percentage of closes within the range's outer edges, including both edges.

The lower boundary is the bottom of support and the upper boundary is the top of resistance. The calculation tests closes, so a wick outside the range does not lower containment by itself.

## Trend ratio

Trend ratio is the absolute change across the fitted closing-price trend divided by the distance between the zone midpoints.

A fitted move of $4 across a $10 range gives a ratio of 0.40. Higher values indicate a larger directional move relative to the candidate range. Upward and downward slopes are treated alike.

## Watch area

The Watch area ends at the configured percentage of the range measured from the support midpoint toward resistance.

It applies only after the range passes the structural checks and the latest close is at or above the bottom of support. A close within the lower half of the support zone can have a negative range position and still be Watch.

## Data coverage

Data coverage shows whether each expected session in the lookback has a valid daily bar.

| State | Meaning |
| --- | --- |
| Complete | Every expected session is present. |
| Stale | Some expected sessions are present, but the latest is missing. |
| Incomplete | The latest session is present, but at least one earlier required bar is missing or invalid. |
| Missing | No valid bar is available within the requested window. |

Missing, Stale, and Incomplete histories produce a setup status of Reject before any range assessment. This is different from a warning that the entire displayed scan is from an earlier session or that the membership list is stale. See [Data and cache](methodology.md#data-and-cache).

## Data source

The data-source indicator shows the provider, latest closed exchange session, most recent successful price-bar download, and whether the view uses fresh or cached bars.

The latest market session is a calendar date. Yahoo can publish bars later. The download time is the latest time this app stored at least one valid price bar across the scan's symbols, or for the selected watchlist symbol. Before a scan, it shows the newest such timestamp in the local cache and leaves freshness unchecked. A recent download is not a guarantee that all bars are current.

**Freshly downloaded** means every bar shown or analyzed in the view came from the current scan's provider response. **Cached** means all came from the local database. **Mixed** means both contributed. **Current** requires full session coverage, **Partial coverage** means symbols have different coverage states, and **Stale scan** means a newer exchange session has closed since the scan was run. See [Data coverage](glossary.md#data-coverage) for symbol-level states.

## Result visibility

Show statuses controls which categories the table displays. It starts with Watch and Wait selected.

Selecting Reject reveals failed setups and their reasons. Changing this filter does not rerun the scanner or change the totals or rank.

## Personal watchlist

The watchlist stores selected symbols and names locally. Opening a saved symbol reads cached bars and reassesses them using the current scan's rules, or defaults if no scan has run in this session.

Saving a symbol does not place an order, subscribe it to a live feed, change its status, or guarantee that cached bars are complete.

## Breakout

The visual replay confirms an upside breakout when a completed close clears the prior range's resistance and buffer and satisfies the relative-volume gate.

A wick or insufficient confirmation is Reject for the proposed breakout. A confirmed breakout can remain Wait while the retest is pending.

## Pullback

In visual replay, a pullback tests the frozen former resistance area after a confirmed breakout. It also needs a recovering close within the configured window.

An extended close can confirm the recovery while remaining Wait because it exceeds the hypothetical entry band.

## Invalidation

Invalidation is the daily-close price boundary below which the setup's reference no longer holds.

An editable hypothetical stop is a separate scenario assumption. It does not determine whether the pattern is valid.

## Reward to risk

Reward-to-risk divides the hypothetical gain per share at target by the planned loss per share at stop.

A value of 2× means the target is twice as far above entry as the stop is below it. It says nothing about the probability of either outcome. See [Trade simulator](methodology.md#trade-simulator).

Automatic setup levels must meet a configurable minimum, 1.5× by default. The manual simulator reports the entered scenario independently. See [Hypothetical trade levels](methodology.md#hypothetical-trade-levels).
