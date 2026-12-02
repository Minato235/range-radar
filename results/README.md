# Research results summary

Saved findings from the 2016–2020 training studies, so they can be read without rerunning them. The 2021–2025 data has not been used.
These files hold aggregate statistics only. Price tapes, trade ledgers and the dashboard database stay local and out of Git, as described in
[docs/research.md](../docs/research.md#research-dashboard), which also has the commands to rebuild them.

The direct breakout and breakout retest studies are left out of this summary. They produced one and zero trades.

## Bottom line

No strategy shows a reliable edge. The one positive result, the US 60-session support bounce, did not hold on 100 US stocks or in India,
and two filters recorded before testing both failed.

## Money view

If every trade risks $100 (the loss when the stop is hit), with the 60-session range and five-session holding cap unless noted:

| Strategy | Trades | Average per trade | Total over 2016–2020 |
| --- | ---: | ---: | ---: |
| Support bounce, 10 US stocks | 33 | +$31 | +$1,020 |
| Same, 40-session range | 26 | −$32 | −$840 |
| Support bounce, 100 US stocks | 271 | +$6 | +$1,570 |
| Same, 40-session range | 312 | −$18 | −$5,460 |
| Support bounce, India Nifty 50 | 193 | −$11 | −$2,180 |
| India with Indian fees | 193 | −$26 | −$5,060 |
| India, 40-session range | 218 | −$27 | −$5,950 |
| US with the recent-resistance filter | 20 | +$68 | +$1,350 |
| India with both filters | 109 | −$1 | −$120 |

Average per trade is mean realized R × $100. Costs are 5 bps slippage and no fees unless noted. The 10-stock gain came almost entirely
from MSFT, and the filter result rests on 20 trades. For comparison, $100 in SPY at the end of 2015 grew to about $202 by the end of 2020
with dividends reinvested.

## Studies

| Milestone | Study | Finding |
| --- | --- | --- |
| 3.3A.1 | Support bounce, 10 US stocks | Slightly positive in 60-session cells, driven by MSFT |
| 3.3D | Resting limit entries | More fills, but the gains depend on intraday fills daily bars cannot verify |
| 3.3D.1 | Bullish reversal candle gate | 3 signals, no fills |
| 3.4A | Support bounce, 100 US stocks | Every dollar-expectancy interval includes zero |
| 3.4A.1 | Diagnosis | Losses cluster in stale resistance and steep recent declines |
| 3.5A | Support bounce, India Nifty 50 (2015 members) | Negative mean R in all 24 cells |
| 3.5B | Market-uptrend and recent-resistance filters | No filter passed the decision test in both markets |

## Files

| File | Contents |
| --- | --- |
| `support-bounce-configurations.csv` | 3.3A.1, 12 formation–cap cells |
| `limit-order-configurations.csv` | 3.3D, support bounce only |
| `support-reversal-configurations.csv` | 3.3D.1 baseline and reversal arms |
| `expanded-support-configurations.csv` | 3.4A, with costs, execution and 95% date-block intervals |
| `expanded-support-spy-configurations.csv` | 3.4A SPY stream |
| `support-diagnosis-configurations.csv` | 3.4A.1 by cohort |
| `india-support-configurations.csv` | 3.5A, baseline and Indian-fee scenarios |
| `trend-filter-configurations.csv` | 3.5B, four arms in both markets |
| `trend-filter-decision.csv` | 3.5B decision test |
