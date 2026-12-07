# Research and references

## Interpreting results

Use the scan to narrow a review list. Check data coverage first, then inspect the candles, both zones, the sequence of touches and the latest close. A structural score summarizes the window it was calculated from. It does not predict a profitable trade.

A dense cluster of touches may be sensitive to the chosen lookback, pivot spacing, or zone width. Try plausible neighboring settings and check whether the range persists. Keep the rule settings and scan date with any notes so you can distinguish a change in the data from a change in the rules.

## Limitations

- A daily bar records extrema but cannot reveal execution order, spread, liquidity near a particular level, or the path within that session.
- Zones are reconstructed from the selected window and can move as the window rolls. A pivot needs later completed bars for confirmation. Testing historical decisions with pivots or zones assembled from future data would introduce look-ahead bias.
- Current S&P 500 membership is not a point-in-time historical universe. Using it to evaluate earlier signals can omit past constituents and introduce survivorship or selection bias.
- Yahoo bars can arrive late, have gaps, or be revised. Splits, dividends, and other events can alter how a historical price series should be interpreted. Reported share volume is not a measure of execution quality.
- The support-bounce study provides descriptive training statistics. Define entries, exits, costs, and gap behavior before testing, and reserve time-ordered out-of-sample data. Keep transaction costs and unfilled setups visible in the analysis.

## Research dashboard

Research presents the earlier fixed-horizon studies, the separate 2021–2022 validation and exploratory regime research, and any approved Phase 4 receipts. The Results workspace preserves each period and accounting basis, including signal-year summaries for selected historical studies. A reliable statistical trading edge has not been established. The original cohort was small, unavailable and delisted symbols limit the expanded sample, daily prices leave some limit fills ambiguous, and transaction costs materially affect results. The 2023–2025 final holdout remains locked.

The read-only dashboard uses saved outputs. If the approved manifests, tapes, ledgers and reports already exist locally, run only the publication step. It can publish a partial set of reports and configurations. The scanner and Learn run with an empty research directory. Individual trade charts also need the original, digest-matched price tape. The 20 diagnostic figures are imported with their saved overlays.

After cloning, follow the setup and launch instructions in the project README and run the steps below from the project root. Restore the private snapshots if available. The download and universe-freeze steps are explicit and only needed for missing inputs. The later study steps use the locally saved manifests and ledgers. Current vendor downloads can differ from the approved archival snapshots because of revisions, symbol availability and corporate-action corrections. Preserve any approved artifacts before generating a new snapshot. Keep raw market data, the local CUSIP and weight snapshot, generated research artifacts, and the dashboard database out of Git.

Download the original training tapes only if they are missing:

```sh
mkdir -p artifacts
.venv/bin/python -B research/fetch_support_bounce.py
```

Run the ten-stock studies:

```sh
.venv/bin/python -B -m support_bounce --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --output artifacts/support-bounce-real-ledger.json
.venv/bin/python -B research/report_support_bounce.py artifacts/support-bounce-real-ledger.json
.venv/bin/python -B -m direct_breakout --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --output artifacts/direct-breakout-ledger.json
.venv/bin/python -B research/report_direct_breakout.py artifacts/direct-breakout-ledger.json artifacts/support-bounce-real-ledger.json
.venv/bin/python -B -m breakout_retest --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --output artifacts/breakout-retest-ledger.json
.venv/bin/python -B research/report_breakout_retest.py artifacts/breakout-retest-ledger.json artifacts/direct-breakout-ledger.json artifacts/support-bounce-real-ledger.json
.venv/bin/python -B -m research.limit_order_study --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --support-bounce artifacts/support-bounce-real-ledger.json --direct-breakout artifacts/direct-breakout-ledger.json --breakout-retest artifacts/breakout-retest-ledger.json --output artifacts/limit-order-ledger.json
.venv/bin/python -B research/report_limit_orders.py artifacts/limit-order-ledger.json
.venv/bin/python -B -m research.support_reversal_study --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --approved artifacts/support-bounce-real-ledger.json --output artifacts/support-reversal-ledger.json
.venv/bin/python -B research/report_support_reversal.py artifacts/support-reversal-ledger.json
```

Freeze the universe only if the local universe file is missing. The fetch downloads only the missing tapes:

```sh
.venv/bin/python -B -m research.freeze_expanded_universe
.venv/bin/python -B -m research.fetch_expanded_support
```

Run the 100-stock study and diagnosis:

```sh
.venv/bin/python -B -m research.expanded_support_study --manifest research/.cache/yahoo_expanded_support_2016_2020/manifest.json --output artifacts/expanded-support-ledger.json
.venv/bin/python -B research/report_expanded_support.py artifacts/expanded-support-ledger.json
PYTHONPATH=. .venv/bin/python -B research/diagnose_support.py --ledger artifacts/expanded-support-ledger.json --manifest research/.cache/yahoo_expanded_support_2016_2020/manifest.json --output artifacts/support-diagnosis
```

Run the India study. The fetch is needed only if its tapes are missing:

```sh
.venv/bin/python -B -m research.fetch_india_support
.venv/bin/python -B -m support_bounce --manifest research/.cache/yahoo_india_support_2016_2020/manifest.json --output artifacts/india-support-ledger.json
.venv/bin/python -B -m support_bounce --manifest research/.cache/yahoo_india_support_2016_2020/manifest.json --output artifacts/india-support-fees-ledger.json --commission-bps 11
.venv/bin/python -B research/report_india_support.py artifacts/india-support-ledger.json artifacts/india-support-fees-ledger.json --us artifacts/support-bounce-real-ledger.json
```

Publish the existing reports and ledgers without replaying any study:

```sh
.venv/bin/python -B -m research.publish_dashboard
```

The Journal can display a local `artifacts/research-verification.json` array on publication. Each entry contains `suite`, `passed`, `skipped`, `failed`, `verified_at` (ISO 8601 with offset) and `evidence`. Omit the file until a verification run has been recorded. Regression tests use synthetic fixtures and, when available, the audited HONA input. Historical study outputs come from the separate Yahoo training tapes. See [Research dashboard metrics](methodology.md#research-dashboard-metrics) for definitions.

## Fixed-horizon backtesting protocol

Test three separate long-only strategies: a range-bound support bounce, a confirmed resistance breakout, and a breakout retest. Evaluate fixed holding caps of **3, 5, 7, 10, 15 and 21 XNYS trading sessions** for each. Twenty-one sessions is approximately one month. The modeled fill session is day one. Stop-loss, target, invalidation, and position-risk rules apply at every horizon, including on entry day. Hold lengths are maximums. They never authorize widening a stop, increasing planned risk, or retaining a losing position after an exit trigger or time cap. Gaps or an unavailable market can still delay execution or increase the realized loss. The [support-bounce study](research.md#phase-3-3a-support-bounce-study), [direct breakout study](research.md#phase-3-3b-direct-breakout-study) and [breakout retest study](research.md#phase-3-3c-breakout-retest-study) support all six caps.

Preserve the scanner and visual replay at legacy baseline `e89d0af`. Compare 40- and 60-session formations under identical eligibility and execution on training and validation data. Freeze one main lookback per strategy before opening the test results. Use the same fill model, risk constraints and baseline costs for all six horizons. Keep the three strategies' portfolios separate, with identical initial capital and deterministic cash allocation. The strategy selection log records every window, cost, threshold and horizon evaluated.

| Partition | Sessions | Use |
| --- | --- | --- |
| Training | 2016–2020 | Check data, develop the rules, and examine formation-window sensitivity. |
| Validation | 2021–2022 | Select the primary formation windows, lock assumptions and expected effects, and specify the tests. |
| Untouched test | 2023–2025 | Apply the frozen rules once and publish all 18 strategy–horizon results. |

Use past bars for warm-up and keep positions and pending entry orders within their partition. Reserve the last 30 XNYS sessions of each partition from new originating observations to cover the eight-session retest window, the next-open entry opportunity, and the maximum holding period. Report unresolved cross-boundary exits separately. The 2026 HONA fixture checks execution semantics outside the study. The data pilot checks coverage and event metadata only and does not estimate strategy returns on the test period.

The confirmatory family is **18** one-sided tests of positive mean daily net excess return against exposure-matched SPY, one per strategy–horizon pair. Use only exposures known at the benchmark comparison timestamp. Report SPY buy-and-hold with distributions reinvested over the same dates as a separate benchmark. Estimate uncertainty by resampling synchronized blocks of trading dates across all symbols and benchmarks, preserving same-date market moves and overlapping positions. Predefine the block method and lengths before testing. Use a stationary bootstrap with a mean block length of 42 sessions as the proposed main specification and report sensitivity at 21 and 63 sessions. Apply Holm control at 5% across all confirmatory tests and present adjusted p-values alongside labeled individual intervals. If both lookbacks are tested confirmatorily, the family grows to **36**. Any extra cost levels, benchmarks, or rule variants used to make confirmatory claims also count toward the family. Otherwise label them exploratory or sensitivity checks. Report net expectancy, turnover, exposure, drawdown, fill and skip rates, and the number of usable observations. Require positive after-cost trade expectancy and Holm-adjusted evidence of positive excess return before claiming an advantage. Inadequate coverage, cost sensitivity, or wide uncertainty can leave the result inconclusive. [Stationary bootstrap](https://doi.org/10.1080/01621459.1994.10476870) · [Holm procedure](https://www.ime.usp.br/~abe/lista/pdf4R8xPVzCnX.pdf) · [SPY fund and distributions](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy)

### Future adaptive holding strategy

Evaluate continued setup validity as a separate strategy in a later milestone. Define observable checks using completed data and freeze the rules before evaluation. Retain the original protective levels and risk cap. Exit when the setup fails or a protective rule triggers, with 21 sessions as the planned upper time cap. Use a fresh chronological holdout if the fixed-horizon test has already been viewed. If both are tested together, preregister the adaptive comparisons and include them in the same multiple-testing family.

## Phase 3.2B historical-data pilot

On November 29, 2026, the pilot queried short daily windows with yfinance 1.8.0 using `actions=True`, `auto_adjust=False`, and `repair=False`. The dates below are inclusive and were checked against XNYS sessions. The requests used a temporary cache outside the project. The live SQLite cache was preserved. The community membership cross-check used only the membership change log at commit `a2430f2`. Its sample entries agree with the issuer or index notices, and the maintainer describes incomplete public inputs. Three matching entries cannot establish historical completeness or data-use rights. [Community change log](https://github.com/fja05680/sp500/blob/a2430f2/sp500_changes_since_2019.csv) · [Maintainer's provenance notes](https://github.com/fja05680/sp500/blob/master/README.md)

| Pilot case | Observed result and implication |
| --- | --- |
| **AAPL split and dividend** | Yahoo returned 5/5 sessions for August 27–September 2, 2020 and a 4-for-1 event on August 31, the first split-adjusted trading date per Apple. The August 28 close was already in split-adjusted units despite `auto_adjust=False`. The November 5–9 window returned 3/3 sessions and a `$0.205` November 6 dividend record, matching Apple's declared amount. Record adjustment conventions explicitly and apply a split or cash distribution only once. [Apple split announcement](https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/) · [Apple dividend history](https://investor.apple.com/dividend-history/default.aspx) |
| **FB → META ticker change** | For June 7–13, 2022, Yahoo returned 5/5 sessions under META, including dates before its effective use on June 9. The FB request returned no prices. The community log expresses the rename as a removal and an addition on June 9. Treat the Class A shares as a single security with dated aliases rather than two securities or a forced trade exit. [Meta announcement](https://investor.atmeta.com/investor-news/press-release-details/2022/Meta-Platforms-Inc.-to-Change-Ticker-Symbol-to-META-on-June-9/default.aspx) |
| **TWTR → ACGL and a cash takeover** | The October 24–28, 2022 TWTR request returned no bars. NYSE's notice records the October 27 merger at **$54.20 cash per common share** and suspension before the October 28 open. S&P made the replacement by ACGL effective before the November 1 open, matching the community log. Preserve last tradability, cash entitlement, and index effective date as separate events. [NYSE filing](https://www.sec.gov/Archives/edgar/data/876661/000087666122000890/ruleprovisionnotice.htm) · [S&P index notice](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20221027-1457121/1457121_5twtr-4xpo.pdf) |
| **FRC → FRCB and AXON replacement** | The April 26–May 4, 2023 FRC request returned no bars. The April 27–May 5 FRCB response included earlier history, then flat **$3.51** rows with **zero volume** on May 1 and 2. The OCC dates the OTC symbol change to May 3, when the returned tape again had positive volume. S&P dates the replacement by AXON to May 4, matching the community log. The shuttered bank, the NYSE and OTC trading status, and index membership had different timelines. The zero-volume rows cannot supply fills, and the OTC close does not establish terminal common-share proceeds. [FDIC receivership](https://www.fdic.gov/bank-failures/frequently-asked-questions-first-republic-bank-san-francisco-ca.pdf) · [NYSE suspension](https://s2.q4cdn.com/154085107/files/doc_news/NYSE-to-Suspend-Trading-Immediately-in-First-Republic-Bank-FRC-and-Commence-Delisting-Proceedings-2023.pdf) · [OCC symbol notice](https://infomemo.theocc.com/infomemos?number=52352) · [S&P index notice](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20230501-1463787/1463787_frc5.pdf) |
| **SPY benchmark distribution** | Yahoo returned 4/4 sessions for December 14–19, 2023 and reported a December 15 distribution of `$1.906`. Use the fund's distribution records or a verified total-return series for the benchmark. When using a total-return series, cash distributions are already incorporated. [State Street historical distributions](https://www.ssga.com/us/en/intermediary/resources/documents/etf-dividend-distributions) |

The pilot establishes usable sample windows for continuing listings and concrete failure modes for historical names. It does not establish a complete point-in-time universe, complete pre-delisting prices, payout coverage, or executable OTC opens. An authenticated consolidated SIP sample remains a candidate cross-check for prices and volume. Alpaca documents access to older SIP queries, and the pilot did not test that entitlement or its delisted coverage. The corporate-action samples are checks of event handling, with no strategy performance measured. [Alpaca SIP FAQ](https://docs.alpaca.markets/us/docs/market-data-faq) · [CRSP delisting definitions](https://www.crsp.org/crsp_pdf/crsp-us-stock-indexes-databases-data-descriptions-guide-crspaccess/)

### Gate for a full historical dataset

Build a separate research manifest with security identifiers, dated ticker and venue alias intervals, point-in-time membership and its published/effective timestamps, trading status, vendor and retrieval date, adjustment mode, and corporate-action or delisting evidence. Compare expected tradable member-sessions with valid rows and track whether a held position can be valued through its actual exit, including all 21 scheduled sessions when applicable. Track excluded and unresolved cases by year and by exit cause. A missing or non-tradable row cannot create a price or fill; an unresolved delisting is neither a carry-forward fill nor an assumed zero recovery. Only report confirmatory universe-wide results after independent coverage and data-use checks. If end-of-life gaps remain, publish the missing coverage and sensitivity bounds as exploratory research.

## Phase 3.3A support bounce study

This training-only study uses the legacy range detector, support-integrity review and non-breakout trade-plan rules. The 40- and 60-session runs differ only in formation length. Each needs a contiguous window of observed trading sessions, scores only through the current completed candle, and inherits legacy pivot confirmation, quality, liquidity and reward-to-risk. Compare an entry close against the legacy support entry band. A close within the top 10% of the prior range width below its resistance ceiling is a resistance-proximity observation. A close below the prior qualified support floor is a breakdown observation and activates the existing support-integrity review. Time stamps use the scheduled XNYS close as the publication proxy for completed daily bars. The study reserves the final 30 sessions of the training partition from new signals.

The runner records candidates and diagnostic observations once per formation length. It then evaluates the six caps independently for that security. Entry decisions include skip reasons and gross reward-to-risk at the modeled fill. Trades record the frozen plan, both fills, costs, elapsed XNYS sessions, exit reason, and gross and net P/L. An exit price missing at the cap leaves the trade unresolved at that session and blocks later entries for that run. A closed trade with an unobserved session during its hold remains visible in the ledger and is excluded from the performance metrics because an earlier protective exit cannot be ruled out.

Win rate counts positive net P/L among scored closes. Net expectancy is mean net P/L per scored close. Realized R divides net P/L by the original fill-to-stop dollar risk for the position. Profit factor divides positive net P/L by the absolute negative net P/L and is undefined when there are no scored losses. Signal-to-fill conversion divides accepted opening fills by the eligible signal count, including pending signals in the denominator. An empty denominator yields an undefined metric. Each symbol and configuration has its own results, with no shared capital model. These estimates use reported daily prices on a consistent price basis and price-based P/L, without an action settlement ledger. Split and dividend handling, archived market membership, and delisting recovery would need verification for a larger study.

### Reproduce the pilot and example ledgers

The Phase 3.2B pilot retained its event findings; the queried bar windows were temporary. Only two short AAPL windows were from 2016–2020, with five and three sessions respectively. The live-cache inventory at Phase 3.3A start showed 30,157 bars across 503 symbols, all between September 3 and November 27, 2026. The six pilot securities have zero retained training bars. TWTR and FRC remain in the inventory, and SPY remains listed as a benchmark reference. No 2023–2025 prices or performance enter this run. The pilot ledger lists coverage and undefined performance for every requested configuration, so it provides no evidence of an edge.

Run from the project root using the existing Python environment:

```sh
mkdir -p artifacts
.venv/bin/python -B -m support_bounce --manifest research/pilot_training.json --output artifacts/support-bounce-pilot.json
PYTHONPATH=tests .venv/bin/python -B -c 'from pathlib import Path; from support_bounce import write_study; from test_support_bounce import synthetic_backtest; write_study({"status": "exploratory", "dataset": "synthetic acceptance fixture", "symbols": [synthetic_backtest()]}, Path("artifacts/support-bounce-synthetic.json"))'
```

A local manifest can reference a `bars_csv` for each security with ascending, unique XNYS dates and columns `session,open,high,low,close,volume`. The CLI accepts a 2016–2020 evaluation interval and an optional earlier `warmup_start`. Warm-up bars seed the range and prior-session volume without generating candidates or orders. Reported fees are configurable with `--commission-bps`, `--commission-per-fill`, and `--slippage-bps`. The ledger fingerprints the input. Synthetic examples exercise mechanics and represent fictional prices.

## Phase 3.3A.1 real historical run

The exploratory run covers AAPL, AMZN, NVDA, MSFT, JPM, KO, XOM, WMT, INTC, AMD and SPY. Each has 1,259 training sessions and 106 warm-up sessions, with no missing XNYS sessions or invalid OHLCV rows. The cache manifest preserves retrieval timestamps, request options, source metadata, corporate actions and CSV digests. Validation and test periods remain reserved. The chosen continuing listings cannot measure the effects of delistings or reconstruct historical S&P 500 membership.

Signals use completed daily bars. Entries use the next session's open with the existing eligibility, liquidity and reward-to-risk checks. The run used the existing one-share, 5 basis points slippage and zero commission assumptions. The last 30 sessions are reserved for managing any open trades. Each ticker runs independently. The summary pools ten stocks' trade observations and reports SPY separately as a strategy on the ETF.

Yahoo reports split-normalized OHLC even with `auto_adjust=False`. The runner uses those OHLC fields, retains adjusted close and action records for audit, and excludes cash distributions from price P/L. The 4-for-1 AAPL split is the only split recorded in the downloaded interval. Every reported 20-session average volume clears two million shares. A cross-check that reversed published split factors for AAPL, AMZN, NVDA and WMT found five 2016 AMZN sessions at or below the cutoff. Both formation rules already rejected those dates. Reported volume is the modeled input, and the cross-check is not an independent verification of historical share counts. [Yahoo adjustment conventions](https://help.yahoo.com/kb/SLN28256.html) · [Apple split announcement](https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/) · [yfinance history parameters](https://ranaroussi.github.io/yfinance/reference/api/yfinance.Ticker.history.html)

The report includes sensitivities that book an unresolved or unscored trade at the frozen stop or 5% below it, including modeled fees and slippage. There were no such trades, so neither scenario changed any result.

Run these commands from the project root. Keep the recorded snapshot to reproduce the exact results. Running the fetch on a different date may return revised history.

```sh
.venv/bin/python -B research/fetch_support_bounce.py
.venv/bin/python -B -m support_bounce --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --output artifacts/support-bounce-real-ledger.json
.venv/bin/python -B research/report_support_bounce.py artifacts/support-bounce-real-ledger.json
```

The download writes only to `research/.cache/yahoo_support_bounce_2016_2020/`. The report, ledger, 12-configuration table, per-symbol breakdown, coverage and example-trade CSVs are generated in `artifacts/`. Git ignores both directories.

## Phase 3.3B direct breakout study

The [direct breakout rules](methodology.md#direct-resistance-breakout-research) run on the same November 29 saved Yahoo snapshot as Phase 3.3A.1. The runner verifies the source CSV digests. The comparison reads the approved support-bounce ledger and checks dates, legacy baseline, source digests and base costs. SPY remains separate from the ten-stock trade statistics. The last 30 training sessions remain reserved for managing positions. Validation and test performance remain untouched.

The baseline uses 5 basis points of adverse slippage and zero commissions. Two fixed sensitivity runs use 10 bps slippage with zero commissions, and 20 bps slippage with 5 bps commission per fill. Each scenario reprocesses the same signals through the original execution engine. Higher slippage can change which entries qualify. All closed trades use one modeled share, in Yahoo's split-normalized share units, with cash distributions kept outside price P/L.

The 40-session formation produced three eligible signals and no fills at each cap. The 60-session formation produced two eligible signals and one fill, the same 2019 MSFT stop-out at every cap. It lost $3.08 per modeled share at baseline and $3.22 at 10 bps slippage. At 20 bps slippage the modeled entry exceeded the cap. There were zero winning trades or unresolved positions. Performance ratios that require closed trades or winning P/L are undefined when their denominators are empty. The single outcome cannot establish a strategy edge or distinguish holding caps. The selected sample and missing historical membership and delisting coverage limit generalization.

Run from the project root against the existing snapshot and approved support-bounce ledger.

```sh
.venv/bin/python -B -m direct_breakout --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --output artifacts/direct-breakout-ledger.json
.venv/bin/python -B research/report_direct_breakout.py artifacts/direct-breakout-ledger.json artifacts/support-bounce-real-ledger.json
```

The second command writes the Markdown report and CSVs for configuration metrics, stocks, cost scenarios, concentration by symbol and exit year, support-bounce comparison and skips, observed breakout attempts and example trades.

## Phase 3.3C breakout retest study

The [retest method](methodology.md#breakout-retest-research) uses the same 11-symbol saved training snapshot and baseline costs as the two previous studies. The comparison excludes SPY from the ten-stock pooled trade observations and tracks it separately. The last 30 training sessions are reserved from new originating breakouts, allowing a pre-cutoff episode to retest and complete its permitted time in the market. Validation and holdout performance remain reserved.

The 40-session formation produced six eligible recovery signals, and the 60-session formation produced three. The nine signals span eight distinct symbol and signal-date pairs. None filled. Opening prints or modeled fill prices exceeded the cap in eight of the nine formation-specific signals. One opening print was below the floor. Both higher-cost scenarios also produced zero fills. Win rate, average realized R, net expectancy, profit factor and average hold are therefore undefined. The 12 configurations share signals. The comparison counts distinct entries by symbol, signal session and opening session.

The direct-breakout funnel reads the approved ledger. Of 202 attempts across the two formations, 92 failed to close above resistance, 42 failed the relative-volume gate, and 26 closed above the ceiling but fell short of the required distance. Of the 42 confirmed observations, 35 were too extended, and two fell inside the partition reserve. These are first failed gates by formation. An attempt can recur across lookbacks. This audit leaves the original threshold values and approved ledger intact.

Run from the project root against the existing snapshot and approved baseline ledgers.

```sh
.venv/bin/python -B -m breakout_retest --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --output artifacts/breakout-retest-ledger.json
.venv/bin/python -B research/report_breakout_retest.py artifacts/breakout-retest-ledger.json artifacts/direct-breakout-ledger.json artifacts/support-bounce-real-ledger.json
```

The report includes both funnels, pre-entry and execution rejections, per-symbol results, baseline and higher-cost configurations, and the comparison of all three strategies. The limited sample of continuing listings and reliance on daily OHLC make these exploratory training results.

## Phase 3.3D alternative entry execution

The [one-session limit policy](methodology.md#one-session-limit-order-experiment) is an exploratory execution comparison on the saved 2016–2020 training snapshot. It consumes the approved eligible plans from all three strategy ledgers and verifies the opening-only decisions, fills, exits and metrics against those ledgers. Formation windows, holding caps, strategy thresholds, point-in-time signal constraints, and the baseline 5 bps slippage and zero commission assumptions apply to both policy runs. Validation and the final holdout remain reserved.

Across ten stocks, support bounce moved from 68 to 93 distinct entries, direct breakout from one to two, and breakout retest from zero to six. The additional direct breakout lost money. Every retest configuration with modeled fills had negative dollar expectancy. Excluding unverified intraday fills returned the original distinct entry and fill counts for all three strategies. The 40-session support bounce also showed worse expectancy when intraday entry-day protective exits were priced at the daily low. The model can screen for candidate execution opportunities. Daily bars cannot verify order priority, auction access, or the intraday path needed to validate the modeled gains.

Run from the project root against the same saved snapshot and approved ledgers.

```sh
.venv/bin/python -B -m research.limit_order_study --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --support-bounce artifacts/support-bounce-real-ledger.json --direct-breakout artifacts/direct-breakout-ledger.json --breakout-retest artifacts/breakout-retest-ledger.json --output artifacts/limit-order-ledger.json
.venv/bin/python -B research/report_limit_orders.py artifacts/limit-order-ledger.json
```

The generated report includes all strategy, lookback, horizon, and policy comparisons. The CSVs contain the execution metrics, distinct entries, and opportunities paired with their opening-only skip reasons. SPY stays separate from the ten-stock trade statistics. The daily-low adverse range is a bar-based envelope. It can include price movement before an intraday entry or after a same-day exit.

## Phase 3.3D.1 support and resistance research

The candle rule is specified before evaluation. The previous completed XNYS candle must be bearish and the current eligible support-bounce signal candle must be bullish and close strictly above the preceding high. Apply the gate only to previously eligible support-bounce plans. Keep the original entry band, quality, liquidity and risk gates, levels, execution costs, and next-open-only execution. Replay each symbol independently with the same 40- and 60-session formations and 3-, 5-, 7-, 10-, 15-, and 21-session holding caps. Use the saved 2016–2020 snapshot and the approved ledger. SPY remains separate from the equity trade statistics.

Compute all range features as of the original signal's completed candle. Use fixed descriptive bins independent of outcomes:

| Measure | Subgroups |
| --- | --- |
| Support and resistance touches, separately | 2, 3, or 4+ |
| Range quality | 65–74, 75–84, or 85–100 |
| Range width as a percentage of the midpoint | Below 8%, 8% to below 15%, or 15% and above |
| Modeled entry distance from the selected support floor, as a percentage of formation width | Below 5%, 5% to below 10%, or 10% and above |
| Fill-adjusted planned reward-to-risk | Below 2R, 2R to below 3R, or 3R and above |
| Net trade outcome | Win, loss, or breakeven |

Report sample counts, mean feature values, net P/L, mean realized R, and each subgroup's share of positive net trade dollars and absolute negative net trade dollars in the same configuration. Also report the largest winning symbol's share within each subgroup. Empty ratios are undefined. Dollar values use one split-normalized share and exclude cash distributions. The same eligible signal or filled position can recur across lookbacks and holding caps. Subgroups describe the sample and are never used to select thresholds.

The 40-session formation retained two of 73 equity signals. The 60-session formation retained one of 95. All three confirmed signals were AMD. Two opened above their entry caps, and one failed the 1.5 reward-to-risk check at its modeled open. The confirmation arm produced no fills at any holding cap. The [original support-bounce study](research.md#phase-3-3a-1-real-historical-run) supplies the trade outcomes for the descriptive subgroup analysis.

Run from the project root using the saved manifest and approved ledger.

```sh
.venv/bin/python -B -m research.support_reversal_study --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --approved artifacts/support-bounce-real-ledger.json --output artifacts/support-reversal-ledger.json
.venv/bin/python -B research/report_support_reversal.py artifacts/support-reversal-ledger.json
```

The runner verifies source hashes and reproduces the original signal plans when collecting signal-time range features. The report includes baseline and reversal results for all 12 cells, per-stock results, every trade's features, and subgroup sample sizes and P/L concentration. These are exploratory training comparisons. Validation and the final holdout remain reserved.

## Phase 3.4A expanded support bounce

The universe is frozen before any strategy replay or price availability review. The anchor is the December 31, 2015 iShares Core S&P 500 ETF (IVV) equity holdings from the archived issuer export. Keep the original ten names, including AMD as an explicit exception to the anchor. Fill a 90-name core from USD U.S. issuers, in descending anchor fund weight within each of the ten sectors as reported in 2015. Keep one share class per issuer using the six-character CUSIP issuer prefix. Aim for nine names per sector, then redistribute shortfalls one at a time in alphabetical sector order. Fill ten additional slots with two archived removals from each training year. Rank the remaining anchor names by effective removal date, then descending anchor weight and ticker. Use the pinned historical membership archive, skip ticker or sector relabeling with uninterrupted CIK membership, and preserve unavailable names without replacements. This retrospective removal cohort is documented separately from the size-stratified core. The fixed equity sample can retain a security after index removal if the original security continues to trade. SPY is separate.

Evaluate the approved 40- and 60-session range formations and six holding caps under opening-only and one-session resting-limit execution. Preserve the 2016–2020 training dates, August 2015 warm-up, thresholds, and opening-only baseline cost of 5 basis points slippage and zero commission. Compute separate sensitivities at 10 basis points slippage and at 20 basis points slippage plus 5 basis points commission per fill. The limit sensitivity excluding intraday fills uses baseline costs. Compute net expectancy and mean realized R intervals by resampling joint 42-session blocks on the XNYS exit-date grid, using 2,000 fixed-seed circular moving-block draws and percentile 95% intervals. Require at least 30 scored trades spread over at least 20 distinct exit sessions. This preserves shared dates across symbols, and the intervals are descriptive without multiple-testing adjustment. Exclusion sensitivity ranks symbols by total net trade dollars within each cell and reports results after removing the top one and top five positive contributors. Report both the fraction of traded stocks with positive expectancy and the fraction of the 100-name frozen universe with demonstrated positive expectancy.

Use the existing support-bounce, opening-only, and optional limit-order engines. Freeze the same range metrics at signal time. Categorize trade characteristics with the predeclared support-reversal study's descriptive bins. Measure profit in split-normalized one-share dollars and realized R. Do not pool positions into a shared-capital simulation. The study and its cost and fill variants use training data only.

The universe file records the pinned IVV and historical membership sources and their digests. The removal archive is community reconstructed and some dates may be approximate. Its CIK-based check avoids treating a continuous ticker change as a constituent exit where the archive identifies it. The 2015 sector labels predate the current classification. The sample adds later-removal cases retrospectively and does not reconstitute point-in-time membership each day. [Archived December 2015 IVV holdings](https://github.com/riazarbi/sp500-scraper/blob/f34fbc7102e949d33cecb2f4885f7c5f200e875d/ishares/sp500/csv/20151231.csv) · [Membership archive and caveats](https://github.com/lawcal/sp500-components-history/tree/580c2b76e6f0d11db7788f3dae960fd76854d0b3#data-source-caveats)

Only the 90 new equity names are requested from Yahoo. The ten original tapes and SPY are reused with their recorded digests. Retain missing and invalid sessions and original ticker and vendor ticker mappings. Truncate terminated securities at the recorded exclusive cutoff, which can be conservative where the index removal and exchange delisting differ. Quarantine DD because four contemporaneous prices did not match the Yahoo tape under a consistent adjustment factor. UTX uses the RTX lineage before April 3, 2020, with the same price factor at the anchor and an independently filed 2018 close. Merger settlements and distributions stay outside stock trade P/L. [Original DuPont price disclosures](https://www.sec.gov/Archives/edgar/data/1666700/000119312516618361/d125888d424b3.htm) · [Original DuPont annual report](https://www.sec.gov/Archives/edgar/data/30554/000003055417000004/dd-12312016x10k.htm) · [United Technologies historical price](https://www.sec.gov/Archives/edgar/data/1114446/000111444618003290/tc4423210i_0fwp.htm) · [UTC separation and merger](https://www.sec.gov/Archives/edgar/data/101829/000120677421000675/rtx_courtesy-pdf.pdf)

The coverage report validates the scheduled session grid, positive ordered OHLC and volume, and 20-session volume completeness. It also inventories provider split and distribution records, flags adjusted-close ratio changes exceeding 0.5% without a same-day cash event, and flags close moves beyond 40% for review. These flags are diagnostics. Stock prices use split-normalized OHLC as delivered. SPY's standalone buy-and-hold comparison uses adjusted close from the last close of 2015 to the last close of 2020, with annual marks. By-year trade statistics group by signal year, and inference resamples exit dates.

The snapshot supports 83 names, including 82 full training histories and the bounded UTX history. Sixteen names were unavailable from Yahoo, and DD is quarantined. The 83 usable tapes contain 12 split records and 1,625 cash dividends including warm-up. No usable tape had invalid OHLCV rows or an unexplained adjusted-close ratio step above the diagnostic threshold. Six large close moves are flagged. Issuer disclosures contextualize the AMD and February 2018 FOSL earnings moves, the March 2020 OXY selloff, and the January 2019 PCG news. The June 2020 FOSL move remains a flagged observation. Most archived-removal slots lack usable prices, so survivorship bias remains material. [AMD results](https://ir.amd.com/news-events/press-releases/detail/683/amd-reports-2016-first-quarter-results) · [Fossil results](https://www.sec.gov/Archives/edgar/data/883569/000088356918000006/q42017ex991.htm) · [Occidental proxy statement](https://www.sec.gov/Archives/edgar/data/797468/000120677420001182/oxy_courtesy-pdf.pdf) · [PG&E January 2019 filing](https://www.sec.gov/Archives/edgar/data/1004980/000119312519019657/d700325d8k.htm)

The resting limit produces 723 distinct modeled entries across all configurations versus 583 opening-only. Excluding intraday fills restores the opening-only outcome in every cell. All dollar-expectancy intervals include zero, as do all paired limit-minus-opening dollar intervals. In the 60-session, 5-session cell, the baseline-cost limit's net expectancy is about $0.02 per trade. It becomes negative under higher costs and after removing the largest contributor. These are exploratory results on the original training partition.

Run from the project root. The universe is already frozen. The download command resumes from the isolated cache, so omit it to reproduce a completed snapshot.

```sh
.venv/bin/python -B -m research.fetch_expanded_support
.venv/bin/python -B -m research.expanded_support_study --manifest research/.cache/yahoo_expanded_support_2016_2020/manifest.json --output artifacts/expanded-support-ledger.json
.venv/bin/python -B research/report_expanded_support.py artifacts/expanded-support-ledger.json
```

## Phase 3.4A.1 support range diagnosis

Use the approved Phase 3.4A ledger and exact saved training bars. The cohort split is the original ten equities and the other ninety frozen equities. The coverage gap stays visible, and SPY is used only for market context. Compare the same 24 primary cells and existing cost scenarios with the original 42-session date-block method. Trade characteristics are descriptive and repeated configurations can contain the same entry.

The visual review uses the 60-session formation, five-session cap, opening-only execution and baseline costs. This is the original reference execution. Sort scored trades by symbol and signal date, then sample 10 net winners and 10 net losers without replacement using seed `340401`. Draw before inspecting chart shape. The original sample and the expanded names are both eligible for this draw.

Reconstruct frozen ranges from the candles through each signal date and reconcile their reported levels and quality with the approved ledger. Measure the span between first and last confirmed zone touch, the age of the latest resistance touch, the full-window trend ratio, and the direction and size of the last 15-session fitted slope in formation widths. Use 15 or more sessions as the descriptive stale-resistance marker. A signal-time fit is called stable over five sessions when the independently qualified earlier range has overlapping support and resistance bands. This measures two fits and does not establish uninterrupted stability.

For support breakdowns, distinguish possible wick breaches in the daily price envelope from completed closes below the frozen support floor while the position was still held. Record stop, time, target, and invalidation exits separately from those diagnostics. A price envelope below the frozen resistance floor shows no observed reach to resistance. A high that reaches it can occur outside the actual holding interval on an intraday entry or exit day. Favorable and adverse excursions are daily-bar envelopes from the fill price, in units of original fill-to-stop risk. Include modeled exit price and exclude the rest of a known opening exit day. For market and sector conditions, use the signal-date 20-session SPY adjusted-close return and the median 20-session price return of the other available equities in the same frozen 2015 sector. Use at least three sector peers.

At the 60-session formation and five-session cap, opening-only net expectancy was $0.65 in the original ten and −$0.19 in the remaining names. MSFT supplied $21.75 of the original cohort's $21.57 total net P/L. The remaining names had more frequent stop exits and little separation in range quality and touch span between wins and losses. Sampled charts show both repeated swings between the zones and high-scoring fits with older resistance pivots followed by a steep recent decline. These findings are descriptive and leave the approved rules intact.

Generate the diagnosis and 20-chart offline review from the project root.

```sh
PYTHONPATH=. .venv/bin/python -B research/diagnose_support.py --ledger artifacts/expanded-support-ledger.json --manifest research/.cache/yahoo_expanded_support_2016_2020/manifest.json --output artifacts/support-diagnosis
```

## Phase 3.5A India support bounce

This study repeats the support-bounce rules on Indian stocks as an independent training check. It leaves the US validation and test periods untouched. The 40- and 60-session formations, six holding caps, next-open entry, 30-session partition reserve and reward-to-risk gate are unchanged. Two market settings differ. Sessions follow the XBOM (NSE/BSE) calendar with its 15:30 IST close. The share-volume gate is 200,000 shares, the India scanner default, because the original 2,000,000-share gate would exclude most NSE stocks. The manifest records both settings. Without them, a manifest uses the original NYSE settings, and the US ledger reproduces byte for byte.

The universe is frozen before any price request. It is the 50-member Nifty 50 from NSE's constituent file archived on March 10, 2016. Nifty 50 rebalances take effect at the end of March and September, so that file reflects the end-2015 membership. The fetch script checks the file against its recorded digest. Yahoo serves 47 members under their 2015 tickers. Cairn India (merged into Vedanta in 2017), HDFC Ltd (merged into HDFC Bank in 2023) and Tata Motors (renamed after its 2025 demerger) are unavailable and have no replacement. Nippon India ETF Nifty 50 BeES (NIFTYBEES) is a separate stream, as SPY is in the US study. Yahoo's four Diwali Muhurat evening bars fall outside XBOM and are removed and recorded. Every tape lacks the XBOM sessions of February 13 and March 29, 2019, which count as unavailable. [Archived NSE constituent file](https://web.archive.org/web/20160310050302/https://www.nseindia.com/content/indices/ind_nifty50list.csv)

The baseline uses 5 bps slippage and no fees, matching the US baseline. A second run adds 11 bps per fill for Indian delivery charges: securities transaction tax of 0.1% on each side, stamp duty of 0.015% on purchases and exchange charges, averaged across both fills. Intervals use the 42-session date-block method of Phase 3.4A on the XBOM date grid. Profit is one split-normalized share in rupees, and realized R compares across markets.

Mean realized R was negative in all 24 cells. At baseline, the 40-session formation ranged from −0.35R to −0.26R, with most intervals below zero. The 60-session formation ranged from −0.18R to −0.11R, with intervals that include zero. The same 60-session cells were +0.20R to +0.52R in the US ten-stock study. Rupee expectancy was positive in some 60-session cells because high-priced shares such as Bajaj Auto and Maruti Suzuki dominate one-share rupee totals. With Indian fees, R fell to between −0.52R and −0.26R. The rules did not transfer to this sample. These remain exploratory training results.

## Phase 3.5B trend and resistance-recency filters

These rules and the decision test were written down before the study was run. The study filters the existing support-bounce signals in two training samples: the US ten stocks of Phase 3.3A.1 and the India Nifty 50 of Phase 3.5A. Formations, entry band, levels, next-open entry, volume gate, reward-to-risk gate, holding caps and baseline costs (5 bps slippage, no fees) are unchanged. A filtered-out signal is simply not submitted, which can free a later signal for the same stock.

| Filter | Passes when, on the signal session's completed close |
| --- | --- |
| Market uptrend | The market benchmark's close is above the simple average of its last 200 available daily closes, including that session. SPY for the US and NIFTYBEES for India. A benchmark without 200 prior closes or without a bar that day fails. |
| Recent resistance | The latest confirmed resistance touch in the signal's formation window is fewer than 15 sessions before the signal session. This is the age measure of the [Phase 3.4A.1 diagnosis](research.md#phase-3-4a-1-support-range-diagnosis). |

Four arms run in each market: no filter, market uptrend only, recent resistance only, and both. The no-filter arm must reproduce the approved ledger's metrics exactly, or the study stops. The benchmark needs closes from mid-2014 for its first 200-session average, so it has its own pre-training tape. Benchmark prices never enter trade P/L.

**Decision test.** A filter arm counts as an improvement only if its mean realized R beats the no-filter arm in at least 10 of the 12 formation–cap cells in **both** markets, and its 60-session, five-session cell has positive mean R in both markets. Results are judged only in R, with 42-session date-block intervals. Anything else is reported as no improvement. These remain exploratory training comparisons, three arms across two markets, without a multiple-testing adjustment.

**Result.** No filter passed. The no-filter arm reproduced both approved ledgers exactly.

| Filter | US cells improved | India cells improved | US 60/5 R | India 60/5 R |
| --- | ---: | ---: | ---: | ---: |
| Market uptrend | 6 / 12 | 4 / 12 | 0.04R | −0.09R |
| Recent resistance | 6 / 12 | 9 / 12 | 0.67R | −0.12R |
| Both filters | 0 / 12 | 11 / 12 | 0.27R | −0.01R |

The combined filter improved 11 Indian cells, but mean R stayed below zero in all 12, from −0.33R to −0.01R. In the US it lowered R in every cell. Recent resistance alone lifted the US 60/5 cell to 0.67R on 20 scored trades, too few for an interval, and made no difference in India. Every filtered Indian cell still had negative mean R. The filters removed about a fifth to a half of the signals.

Reproduce from the project root after the support-bounce and India studies:

```sh
.venv/bin/python -B -m research.fetch_benchmark_trend
.venv/bin/python -B -m research.trend_filter_study --manifest research/.cache/yahoo_support_bounce_2016_2020/manifest.json --benchmarks research/.cache/benchmark_trend_2014_2020/manifest.json --approved artifacts/support-bounce-real-ledger.json --output artifacts/trend-filter-us-ledger.json
.venv/bin/python -B -m research.trend_filter_study --manifest research/.cache/yahoo_india_support_2016_2020/manifest.json --benchmarks research/.cache/benchmark_trend_2014_2020/manifest.json --approved artifacts/india-support-ledger.json --output artifacts/trend-filter-india-ledger.json
.venv/bin/python -B research/report_trend_filter.py artifacts/trend-filter-us-ledger.json artifacts/trend-filter-india-ledger.json
```

## Phase 3.4A.2 range integrity improvement

The [frozen preregistration](range_integrity_preregistration.md) defines eight training-only arms before replay: the unchanged approved baseline, a recent-selling-pressure filter, a small-bullish-or-hammer recovery filter, a two-by-two comparison of formula or structure stops and resistance-floor or resistance-center targets using a nearer entry band, and one combined arm. Relative volume is context only. Every completed signal remains a next-session order, the execution engine prevents another position in the same stock while one is open, and levels never change after entry.

The runner consumes only approved Phase 3.4A plans and digest-matched saved bars. It requires exact reproduction of the approved baseline plans, decisions, trades and metrics before evaluating an experimental arm. The report preserves both formations, all six holding caps, opening and limit execution, all approved transaction-cost scenarios and the sensitivity that excludes inferred intraday limit fills. Net realized R is also shown at a fixed hypothetical $100 risk per trade. Joint 42-session date blocks provide paired arm-minus-baseline intervals, and one Holm family covers 336 expectancy and mean-R comparisons. Configurations are not pooled as independent samples.

Across the two formations there were 1,379 approved signal occurrences and 1,229 distinct symbol-dates. The pressure rule marked 680 occurrences, including 177 with range quality of at least 85. It rejected SLB on April 30 as intended, but also rejected the three approved BMY February reference occurrences that the trader considered valid. The filter therefore did not distinguish those examples reliably and reduced 60-session/five-session opening expectancy from −$0.09 to −$0.23 per trade.

The support-recovery rule retained 133 signal occurrences and 124 distinct symbol-dates. In the 60-session/five-session opening cell, its 36 trades had 41.7% wins, 0.57 mean net realized R, $0.64 one-share net expectancy and a 1.73 profit factor. Net expectancy remained $0.07 under the high-cost scenario and $0.29 after removing BA, the largest positive contributor. It was positive in 22 of 24 primary cells at baseline costs, 11 at high costs and 21 after excluding each cell's largest contributor. However, the reference paired 95% expectancy interval was −$0.03 to $1.48, every adjusted p-value was 1.0, and no expectancy or mean-R comparison survived the full Holm family. The combined arm was too sparse for interval estimation in the reference cell. Structure-based risk variants were positive at baseline costs in that cell but negative at high costs.

The March 11–12 and March 19–26 SLB dates were not approved support-bounce signals. Their 60-session rolling assessments showed broken support or weak containment/trend, so they appear in the visual diagnostic but were not admitted retrospectively. These results identify the simple recovery shape as a possible prospectively frozen validation candidate, not an approved strategy change. No improvement is statistically meaningful after costs, conservative execution, contributor exclusion and multiplicity adjustment. Validation and holdout data remain untouched.

Run from the project root using only existing local artifacts:

```sh
.venv/bin/python -B -m research.range_integrity_study --manifest research/.cache/yahoo_expanded_support_2016_2020/manifest.json --approved artifacts/expanded-support-ledger.json --output artifacts/range-integrity-ledger.json
PYTHONPATH=. .venv/bin/python -B research/report_range_integrity.py artifacts/range-integrity-ledger.json
PYTHONPATH=. .venv/bin/python -B research/range_integrity_review.py --ledger artifacts/range-integrity-ledger.json --manifest research/.cache/yahoo_expanded_support_2016_2020/manifest.json --output artifacts/range-integrity-review.html
```

The generated Markdown report, configuration, stock, sector, year, rejection, concentration, uncertainty, signal, trade and distinct-entry CSVs, and nine-chart offline Plotly review remain local research artifacts.

## Phase 3.4A.3 independent support-recovery validation

The [frozen validation protocol](support_recovery_validation_protocol.md) applies the approved support-bounce baseline and the unchanged Phase 3.4A.2 recovery gate to 2021–2022. The primary test measures the paired change in mean net realized R for a 60-session formation, five-session hold cap and opening-only fills. Other base-cost combinations form the secondary family. The report includes higher-cost replays, a replay excluding intraday limit fills, shared date-block intervals, contributor exclusions, and an audit of missing data, corporate actions and historical membership. The final holdout is reserved.

The price snapshot lives in a separate research cache. Skip the download command when the saved validation manifest exists. Exact reproducibility requires this snapshot and the archived training cache.

```sh
mkdir -p artifacts/support-recovery-validation
.venv/bin/python -B -m research.fetch_support_recovery_validation
.venv/bin/python -B -m research.support_recovery_validation --output artifacts/support-recovery-validation/ledger.json
PYTHONPATH=. .venv/bin/python -B research/report_support_recovery_validation.py artifacts/support-recovery-validation/ledger.json --output artifacts/support-recovery-validation
```

## Phase 3.4A.4 market regime diagnosis

The [frozen regime definitions](market_regime_diagnosis_protocol.md) label the approved support-bounce and recovery trades at the signal close, using the same equal-weight market proxy across both periods. Direction and volatility are reported as separate axes. Results cover every year, existing cost and execution sensitivity, and contributor exclusions. The 2016–2020 and 2021–2022 samples are reported separately, with the latter reused for exploratory diagnosis.

```sh
PYTHONPATH=. .venv/bin/python -B research/market_regime_diagnosis.py --output artifacts/market-regime-diagnosis
```

## Phase 3.4B.1 multi-timeframe data feasibility

**Feasible for local research, subject to a full feed audit.** A consolidated historical feed can support regular-session 15-minute, hourly and four-hour features. Alpaca Basic is the first candidate for a no-cost authenticated SIP audit. Market History is a low-cost fallback with verified small historical samples and terms that expressly allow internal backtesting. The probes below used free public access on November 30, 2026. Strategy outcomes and the 2023–2025 holdout were outside the probes.

### Sources and access

| Source | Intervals and 2016–2022 access | Market coverage and constraints |
| --- | --- | --- |
| Yahoo Finance via yfinance | Free unofficial access offers 15-minute and hourly bars. Live historical requests returned a 60-day limit for 15-minute bars and 730 days for hourly bars. Four hours is outside the supported interval list. | Insufficient history for this partition, with no documented historical SIP entitlement or completeness commitment. The yfinance library license covers code. Yahoo's data terms apply separately. [Interval reference](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html) · [yfinance and data-use notes](https://github.com/ranaroussi/yfinance) |
| Alpaca | The plan table lists US equity history since 2016 and the bars endpoint accepts `15Min`, `1Hour` and `4Hour`. Basic is free at 200 historical calls per minute. The FAQ permits explicitly requesting older SIP with an authenticated Basic key when the query end is at least 15 minutes old. Algo Trader Plus is $99/month at 10,000 calls per minute and removes the recent-SIP restriction. | Explicit `feed=sip` uses the CTA and UTP consolidated feed. Free real-time IEX is one venue and produces different highs, lows and volume. Pagination is capped at 10,000 rows per page across all symbols. The API has raw, split, dividend and spin-off adjustment modes and an `asof` symbol mapping parameter. No configured key was available, and the bounded unauthenticated request returned HTTP 401. Delisting and ticker-reuse coverage still needs verification. [Plans](https://docs.alpaca.markets/us/v1.1/docs/about-market-data-api) · [SIP FAQ](https://docs.alpaca.markets/us/docs/market-data-faq) · [Bars API](https://docs.alpaca.markets/us/reference/stockbars) |
| Market History | The provider describes listed US consolidated one-minute data from January 2016, with 15-minute, hourly and four-hour aggregation. Fixed no-key samples of up to 100 rows are available. A free account lists 250,000 monthly rows for hour and longer intervals, at 10 requests per minute. Sub-hour history beyond the public samples requires paid rows. | Raw bars, optional split or total-return adjustment, symbol IDs and corporate-action records. OTC is outside this dataset and some delisted listings are still being backfilled. Native hourly and four-hour timestamps observed in the pilot were clock-aligned, so derive a separate open-anchored series. [Equity coverage](https://getmarkethistory.com/docs/guides/historical-stock-market-data) · [API and samples](https://getmarkethistory.com/docs/api/reference) · [Pricing](https://getmarkethistory.com/) · [Terms](https://getmarkethistory.com/docs/terms) |
| Massive, formerly Polygon.io | SIP aggregate history dates to September 2003. Free Basic is two rolling years at five calls per minute. Starter is $29/month for five years, Developer $79/month for 10 years, and Advanced $199/month for all listed history. Only Advanced spans the whole 2016–2022 period as of this study, including early 2016. Paid plans also offer bulk files. | Consolidated US equities and corporate-action/reference endpoints. Verify original listing identities. Published personal market-data terms constrain non-display and derivative uses unless licensed, so obtain written confirmation for the intended research use before treating the retail price as sufficient. [Coverage](https://massive.com/knowledge-base/article/how-much-historical-stock-data-does-massive-have) · [Plans and flat files](https://massive.com/docs/flat-files/stocks/overview?assetClass=stocks&license=personal&name=stocks_advanced) · [Market data terms](https://massive.com/terms/market_data_terms.pdf) |
| Marilux and FirstRate Data | Marilux advertises history back to 2003 for the five pilot names, minute, 15-minute and hourly CSV, and account-based free 31-day single-symbol exports with a three-per-day quota. Its public preview was accessible before sign-in. FirstRate Data advertises one-minute, five-minute, 30-minute and hourly stock history from 2000, with dated public two-week samples outside the research period at the time of this check. | Marilux claims third-party source data and documents adjustments and ticker stitching. SIP provenance was not independently verified. FirstRate aggregates multiple venues and advertises separate delisted archives. Its bundle API delivers full archives organized by ticker range and does not support a date-bounded pull. Verify terms, exact listing coverage and raw price availability before choosing either. [Marilux CSVs](https://marilux.dev/en/data) · [Marilux terms](https://marilux.dev/en/terms) · [FirstRate stock data](https://firstratedata.com/stock-data) · [FirstRate samples](https://firstratedata.com/free-intraday-data) · [FirstRate export FAQ](https://firstratedata.com/about/FAQ) |
| IEX HIST and HF Data Library | IEX offers historical exchange packets and advertises a latest-12-month download window. The legacy HIST index returned HTTP 403 in this environment. HF Data Library offers free academic one-minute bars beginning March 7, 2022, with up to 100 downloads per minute using a key. | IEX only. HF cannot cover 2016–2021 and its academic-use and underlying IEX terms constrain reuse. A venue-only pilot can help test ingestion, but nationwide prices, range extremes and liquidity require a broader feed. [IEX HIST](https://www.iex.io/products/market-data-connectivity) · [IEX terms](https://www.iex.io/legal/hist-data-terms) · [HF Data Library](https://hfdatalibrary.com/) · [HF terms](https://hfdatalibrary.com/pages/terms) |

### Verified five-stock pilot

- With yfinance 1.8.0, both intervals failed for each of AAPL, MSFT, AMD, BMY and SLB in the January 4, 2016 and November 25–27, 2020 windows. All 20 requests returned lookback-limit errors and zero usable bars. Alpaca authentication and the vendor's stated SIP entitlement are separate checks.
- Marilux's public regular-session preview reported 390 minute bars on January 4, 2016 and November 25, 2020 for each stock. On November 25 it showed 26 fifteen-minute bars and seven hourly bars per stock, including an hourly bar starting at 15:30 ET. It reported 211 one-minute bars per stock on the July 3, 2019 and November 27, 2020 early closes. The November 27 preview displayed a final **13:00 ET bar start**. The half-open core grid contains 210 starts through 12:59. The preview returned six displayed rows per queried session and leaves the internal grid and eligibility of trades in the close-stamped bar unverified.
- Market History's public price-estimate endpoint returned exact vendor row counts for the bounded 2016–2022 one-minute query. Against 684,840 expected core minute starts for a continuously traded stock, counts were AAPL **684,725**, MSFT **684,725**, AMD **684,471**, BMY **683,541**, and SLB **683,469**. The count ratios were about **99.80–99.98%**. Counts alone cannot establish which timestamps are missing, whether they are no-trade intervals, or whether any out-of-session bars offset gaps.
- Downloadable Market History samples yielded 100 five-minute rows each for AMD, BMY and SLB. The first day was complete for AMD on August 26, 2019, BMY on November 13, 2020, and SLB on October 27, 2017. Each had 78 unique, ordered core bars, valid OHLC relationships and zero vendor gap flags. The sample cap cut the second day after 22 bars. Each complete day produced 26 fifteen-minute bars, six full hourly bars plus one half-hour stub, and one full four-hour bar plus a 150-minute stub. All three aggregations conserved volume. The fixed AAPL and MSFT Market History sample headers showed dates in the reserved period, so their bar payloads were skipped. Those two names were included in the Yahoo, Marilux and count checks.

### Session construction and system design

| Core session in New York time | Hourly bars anchored at 09:30 | Four-hour bars anchored at 09:30 |
| --- | --- | --- |
| Regular day, 09:30–16:00 | Six full hours and a 15:30–16:00 stub | 09:30–13:30, then a 13:30–16:00 stub |
| Early close, 09:30–13:00 | Three full hours and a 12:30–13:00 stub | One 09:30–13:00 stub |

Use the existing XNYS calendar and `America/New_York` to define session boundaries. Store UTC timestamps and the exchange session label. An ordinary 09:30 open maps to 13:30 UTC in daylight time and 14:30 UTC in standard time. Assign child bars on a half-open interval from session open to session close. Audit closing auction prints separately because a bar at the close can contain later trading. Aggregate first open, maximum high, minimum low, last close and summed volume. Store actual duration, expected and observed child counts, and the time the parent interval completed. Track partial-duration stubs and missing source children separately. Release a parent bar to analysis only at its actual end. Four hours of clock time is available once on a normal core session and zero times on a typical early close. Pre-aggregated hourly bars that start on clock hours cannot recover the 09:30-anchored split at 13:30. [NYSE hours and auctions](https://www.nyse.com/trade/hours-calendars) · [Alpaca bar conditions](https://docs.alpaca.markets/us/docs/market-data-faq)

Reuse isolated research manifests, exchange calendars and digest checks. Keep vendor payloads and action records privately with query bounds, feed, adjustment mode, retrieval date, source timezone, listing aliases and quality flags. Store normalized minute bars by year and symbol in compressed Parquet or partitioned compressed CSV. Derive larger intervals from a single canonical tape and retain reproducible manifest hashes. Key joins by security identity and dated ticker, retain raw as-traded prices for execution, and apply known split factors consistently to research views. Validate against the archived AAPL four-for-one split on August 31, 2020, known ticker changes, early closes, halts and selected delistings. Compare rollups against same-feed reference bars and audit both session edges and longest internal gaps. Reconcile volume differences using the feed's eligible trade conditions and auction handling. Record unresolved gaps without forward-filling synthetic prices. Minute OHLC cannot determine sub-minute stop/target order, bid-ask spread, or limit queue position. Those execution questions require conservative bounds or appropriate trade and quote data.

### Cost and storage for about 100 stocks

The existing calendar gives 1,762 sessions in 2016–2022, including 13 early closes. With exhaustive regular-session coverage for 100 continuously eligible stocks, the approximate output is **68.48 million one-minute**, **4.57 million fifteen-minute**, **1.23 million hourly**, or **351,100 four-hour and stub bars**. The one-minute tape is roughly **5.5–8.2 GB** as plain CSV at an assumed 80–120 bytes per row, or **1.4–3.1 GB** as compressed columnar data at 20–45 bytes per row. Store space for raw responses and derived views in addition to the canonical tape. Extended hours and quote data increase the footprint.

- **Alpaca** lists $0 for the older historical feed on Basic. The calendar implies at least 6,849 full pages for one-minute bars or 457 for fifteen-minute bars if only those in-session rows are transferred. At 200 calls per minute the ideal one-minute request floor is about 34 minutes. Actual time is higher with windowing, smaller pages, retries or extended-hours rows. A corpus beginning before 2016 for intraday warm-up needs another source or a later analysis start.
- **Market History** costs about **$16 once** at 15-minute resolution or **$120 once** at one-minute resolution on the published marginal rates. A $15/10-million-row month covers the nominal 15-minute load, and a $79/100-million-row month covers the nominal regular-session minute load. These estimates omit additional lookback, page rounding, repeat pulls and reference rows. The free hourly quota does not provide the finer data needed for custom session-aligned candles. [Rates and billing](https://getmarkethistory.com/docs/limits)
- **Massive** lists $199/month for the full window at the individual rate. Confirm the research entitlements and contract separately. **Marilux** publishes illustrative rates of $0.50 per ticker-year for 15-minute and $1 for one-minute exports, implying $350 and $700 for 700 ticker-years before bulk pricing. The provider requests a quote above 50 ticker-years. [Massive plan history](https://massive.com/knowledge-base/article/how-much-historical-stock-data-does-massive-have) · [Marilux exports and prices](https://marilux.dev/en/data)

Keep the public repository limited to loaders, validation code, synthetic fixtures and permissible non-reconstructible results. Keep raw and reconstructible derived price tapes, credentials, and any licensed public chart data outside the repository unless the contract grants those uses. Alpaca prohibits redistribution, Market History explicitly permits internal analysis and limits external price display, and Marilux prohibits raw redistribution. [Alpaca redistribution](https://alpaca.markets/support/redistribute-alpaca-api) · [Market History terms](https://getmarkethistory.com/docs/terms) · [Marilux terms](https://marilux.dev/en/terms)

The pilot verified that calendar-aware bars can be constructed from actual history. It did not establish complete SIP coverage of the frozen universe, including terminated listings, or realistic intraday limit execution. A full venue and identity audit with an authenticated, bounded 2016–2022 feed is the remaining prerequisite for meaningful strategy research.

## Phase 3.4B.2 Alpaca historical intraday data pilot

**Authenticated historical SIP access worked with the supplied paper credentials.** Git ignored `.env`, the index had no entry for it, and no reachable history for that path was found. The pilot made read-only requests to `data.alpaca.markets/v2/stocks/bars` with explicit `feed=sip`. It captured 41 dated requests across 66 response pages, including 12 paginated requests. The rate-limit header reported 200 requests per minute. The latest requested session was December 30, 2022. [Historical bars API](https://docs.alpaca.markets/us/reference/stockbars) · [SIP access FAQ](https://docs.alpaca.markets/us/docs/market-data-faq)

### Coverage and session boundaries

AAPL, MSFT, AMD, BMY and SLB returned bars on 12 sampled sessions spanning every year from 2016 through 2022, with three early closes and one documented circuit-breaker day. Against the half-open XNYS minute grid, **20,622 of 20,700 scheduled core slots had bars (99.62%)**, and **55 of 60 symbol-sessions were complete**. All observed core bars had positive, ordered OHLC and positive volume. The parser checked timestamps for bounds, duplicates and order. All 78 absent slots fell on March 9, 2020. AAPL, MSFT, AMD and BMY had a shared 09:35–09:48 ET gap near the market-wide halt. SLB had gaps at 09:33–09:50 and 10:02–10:05 ET. The minute data alone cannot establish the cause of the later SLB gap. [NYSE circuit-breaker study](https://www.nyse.com/publicdocs/nyse/markets/nyse/Report_of_the_Market-Wide_Circuit_Breaker_Working_Group.pdf)

All 15 early-close symbol-sessions contained 210 core minutes. The 09:30–13:00 ET session yielded a single 210-minute four-hour stub. Normal sessions yielded a 240-minute bar and a 150-minute stub. Rollups conserved observed volume and the audit marked incomplete parents on the halt day. A bar timestamped exactly at the scheduled close appeared in 55 of 60 symbol-sessions and stayed outside the core grid. This audit records that boundary row separately because its OHLCV alone cannot identify eligible auction prints.

| Native Alpaca interval | Matches against complete minute rollups on the vendor's grid | Native intervals crossing a core-session boundary |
| --- | ---: | ---: |
| 15 minutes | 530/530 | 0 |
| 1 hour | 120/120 | 25 |
| 4 hours | 15/15 | 50 |

The comparisons covered five dates and used OHLCV. Native hour bars used clock hours. The four-hour grid shifted relative to New York market time between daylight and standard time. For example, native intervals began at 08:00 and 12:00 ET on July 3, 2019, and at 07:00, 11:00 and 15:00 ET on November 25, 2020. Use minutes to construct consistent 09:30-anchored parents.

Alpaca daily OHLCV and half-open core-minute OHLCV matched in **zero of 25** comparisons. High and low matched in all 25, but core-minute volume was **5.6–38.0% lower** than the daily bar. Adding the whole minute stamped at the close still yielded zero exact OHLCV matches. Alpaca documents separate minute and daily trade-eligibility rules. The pilot leaves the contribution of individual rules and trades unresolved. Price-level and liquidity checks should use an explicitly documented session and aggregation policy. [Alpaca bar calculation FAQ](https://docs.alpaca.markets/us/docs/market-data-faq)

### Corporate actions and listing history

- **AAPL split.** On August 28, 2020, all 390 paired split-adjusted core minutes had exactly four times raw volume and OHLC within half a cent of raw price divided by four. Exact equality failed before the split because of rounding. On August 31, all 390 paired minutes matched raw OHLCV exactly. Keep raw prices and dated split factors for a reproducible execution basis. [Apple split record](https://investor.apple.com/dividend-history/default.aspx)
- **Ticker change.** Querying META with `asof=2022-06-09` returned the same 390 core minutes for June 8 as the explicit FB query. The June 9 META session also returned 390. Use dated symbol mappings and verify continuations on each affected security. [Meta ticker-change notice](https://www.sec.gov/Archives/edgar/data/1326801/000132680122000070/may312022-exhibit991.htm) · [Alpaca as-of semantics](https://docs.alpaca.markets/us/reference/stockbars)
- **Original listings.** BCR returned 273 of 390 core minute slots on December 28, 2017. XEC returned 388 of 390 on September 30, 2021 and zero bars on October 1, consistent with the documented listing termination. WBA returned all 390 slots on December 30, 2022. These are sampled recoveries of previously unavailable names. For an active listing, a missing slot can represent either a lack of qualifying trades or a feed gap. [BCR merger filing](https://www.sec.gov/Archives/edgar/data/9892/000119312517383532/d489045d8k.htm) · [XEC merger filing](https://www.sec.gov/Archives/edgar/data/1168054/000110465921122062/tm2129003d1_8k.htm)

The pilot supports Alpaca SIP as a candidate for a broader research archive. Coverage of the whole frozen universe and continuous histories remains unverified. Native daily bars require a separate reconciliation policy, and minute OHLCV leaves sub-minute sequencing and limit-order priority unresolved. Vendor payloads stay in the ignored research cache. The local audit contains summary measurements, query bounds and file digests.

```sh
# Recompute the audit from the local snapshots without authenticating.
.venv/bin/python -B -m research.alpaca_intraday_pilot --offline
```

## Phase 3.4B.3 historical intraday SIP archive

The archive covers 2016–2022. It starts with the ten original research stocks and SPY. The 100-name expansion depends on the first-stage integrity check. The Alpaca Basic history probe returned zero minute bars for AAPL, MSFT and SPY in August–December 2015. The archive retains January 2016 onward and identifies January 4–March 30 as the first 60-session warm-up. A 60-session research window can start on March 31, 2016.

Use explicit historical SIP requests with raw prices. Request no more than 10,000 rows per page, use the returned cursor, and cap the shared request rate below the observed Basic limit. Save each response page's regular-session rows as an atomic Zstandard-compressed Parquet shard. Checkpoint query fingerprints and cursors. Hash closed shards and record them in the partition and stage manifests. Completed partitions are verified and reused. Half-open calendar filtering keeps the minute stamped at the scheduled close outside core bars and records its occurrence separately. Vendor daily bars are retained in a separate partition family.

The Stage 1 check requires at least 99.5% minute coverage in every symbol-year after removing documented whole-minute halt windows, no entirely empty eligible sessions, no invalid OHLCV, no absent vendor daily references, no unreconciled split events, and no synchronized unexplained gap of at least five consecutive slots across at least eight original symbol streams. The audit checks duplicates and ordering before deriving bars. Small, unresolved gaps stay visible and are not filled. The only preclassified halts are the verified whole-minute portions of the four March 2020 market-wide circuit breakers. Scheduled closures are reported separately. [NYSE circuit-breaker study](https://www.nyse.com/publicdocs/nyse/markets/nyse/Report_of_the_Market-Wide_Circuit_Breaker_Working_Group.pdf)

The derived 15-, 60- and 240-minute bars start on the XNYS session-open grid. Each has actual duration, completion time, observed and missing minute counts, and a partial-duration flag. Empty buckets have no price row. Raw OHLC and observed core volume remain on the execution basis. The separate split-adjusted price columns use split factors through December 2022. Point-in-time research must rebase those factors to events effective by its analysis timestamp. Cash distributions are recorded separately, and the views do not reinvest them. The archive retains dated listing aliases and the frozen 2015 anchor metadata. The universe is a historical research sample with explicit lineage and survivorship limitations. It does not reconstruct daily historical membership.

The raw data, action files, manifests and derived Parquet are ignored by Git. The local reports include per-session and per-symbol-year coverage, classified gap runs, weekday exchange closures and corporate actions. All prices in the archive are bounded before January 2023. Refer to the provider's terms before sharing any price data. [Historical bars API](https://docs.alpaca.markets/us/reference/stockbars) · [Corporate actions API](https://docs.alpaca.markets/us/reference/corporateactions-1) · [Redistribution policy](https://alpaca.markets/support/redistribute-alpaca-api)

```sh
.venv/bin/python -B -m research.alpaca_archive --stage 1
.venv/bin/python -B -m research.audit_alpaca_archive --stage 1
# A matching, passing Stage 1 audit is required to start the expansion.
.venv/bin/python -B -m research.alpaca_archive --stage 2
.venv/bin/python -B -m research.audit_alpaca_archive --stage 2
```

Add `--offline` to verify or rebuild outputs from the saved local snapshots without authenticating.

### Stage 1 findings

The original ten stocks and SPY returned 7,527,276 of 7,533,240 scheduled core minutes (99.9208%) and all 19,382 expected vendor daily bars. There were zero duplicate or invalid minute rows. The audit classified 616 missing minute slots as documented market-wide halts and left 5,348 unexplained. The download took 422.6 seconds for 1,279 paginated requests with zero retries. Compressed raw minute and daily shards occupy 261.2 MB and the derived bars occupy 35.6 MB.

Stage 1 failed the coverage check. KO had no core minutes on March 8, 2022 despite an available SIP daily bar. AMZN covered 97,428 of 98,100 core minutes in 2021 (99.315%). All eleven streams were missing 11:19–11:26 ET on February 2, 2016. Narrow SIP re-queries returned the same emptiness for KO and the synchronized gap and the same AMZN counts for two sampled days. The cause of the missing data remains unresolved. The 100-stock expansion did not start.

All three split dates and factors matched the archived daily reference. The action audit also surfaced cash-dividend date discrepancies for WMT and SPY and limited SPY reference coverage after training. The archive supports inspection of observed bars and their coverage flags. It has yet to qualify for continuous multi-timeframe backtesting across the original sample.

## Phase 3.4B.3A historical data integrity resolution

The original 99.5% symbol-year coverage floor and the other Stage 1 conditions still apply. The Stage 1 result remains failed. The integrity audit reads the original digest-verified archive and writes new eligibility files. All 11 securities have an available archive. The audit used thirteen one-minute SIP trade requests and three bounded corporate-action requests for diagnosis, with no changes to the original archive or ledgers.

### Missing data findings

| Duration in minutes | Unexplained runs | Missing symbol-minutes |
| --- | ---: | ---: |
| 1 | 1,864 | 1,864 |
| 2–4 | 73 | 167 |
| 5–14 | 19 | 144 |
| 15–59 | 7 | 329 |
| 60–119 | 2 | 120 |
| 120–390 | 7 | 2,724 |

- **KO on March 8, 2022.** The daily bar is available with volume of 2,179,697, but no core minute is present. SIP trade queries at 10:00 and 13:00 ET returned zero. KO had 566 prints in the next day's 10:00 control. JPM, XOM and WMT retained only the 09:30 minute on March 8 and on October 25, 2021. Sampled JPM and XOM trade probes also returned zero within the gaps. These long gaps remain unexplained.
- **AMZN in 2021.** There were 645 missing runs across 170 sessions, totaling 672 minutes. The longest run was three minutes. All 179 trades in the sampled April 21 minute and all 125 in the sampled October 14 minute carried the odd-lot condition. The adjacent controls included price-eligible trades. This explains the absence of OHLC in those two sampled slots under Alpaca's trade-condition rules. It does not establish the cause of the remaining misses or provide a usable execution price for them. Median vendor daily volume was 2.97 million on affected sessions and 4.44 million on complete sessions. [Alpaca bar construction](https://docs.alpaca.markets/us/docs/market-data-faq)
- **Cross-symbol interruptions.** All 11 streams were missing 11:19–11:26 ET on February 2, 2016. AAPL and SPY had no sampled trades inside the gap and both returned trades in the 11:30 control. Six streams also shared a 46-minute run on February 22, 2016. For that run, AAPL's sampled minute returned zero and the JPM control returned 142 prints. No corroborating exchange notice established a halt for either interval. These gaps remain unexplained.

### Eligibility and open positions

- A slot is **complete** when all required scheduled minutes have valid OHLCV and no documented halt overlaps it. Scheduled short buckets retain their actual duration. A planned signal may use a short bucket only if the research protocol specifies its treatment in advance. A **documented trading halt** slot overlaps a verified halt or its transition minute and otherwise has no unexplained missing data. **Incomplete** takes precedence if a required minute is otherwise missing or invalid. An empty session of a security with other available sessions remains incomplete. **Quarantined** requires a recorded reason to withhold an otherwise available security. **Unavailable** means there is no usable tape for the security. There are no quarantined or unavailable symbols in Stage 1.
- The 15-, 60-, 240-minute and daily eligibility files contain every scheduled bucket, including empty ones, keyed by `started_at`. They carry completion times, actual durations and the observed, missing, unexplained and halt minute counts. Join price rows only from the corresponding immutable archive. Missing OHLCV stays null. An input is eligible only after every required scheduled candle has closed and its full formation and indicator history is complete. Use the available 2016 tape as warm-up. Do not shorten lookbacks across a gap or let a candle authorize a fill before its completion.
- Evaluate entry eligibility before assessing any post-fill minute. The research adapter retains an opening fill in the ledger after an unexplained gap and records the first missing slot. No subsequent price becomes a realized exit for that trade. The position remains open for exposure control. The ledger summary keeps unresolved entries in the denominator and gives a total-loss floor, an adverse reopening or stop stress, and a capped target scenario. Stress and target values are sensitivity scenarios. They do not establish executable prices.
- The halt guard blocks both partially halted transition minutes. Stops breached at the first reliable reopening minute use that observed opening as the reference, with slippage. A favorable reopening earns no target fill during that minute. Stops take priority when ordering is ambiguous, and ordinary target fills require a trade through the level. A cap during a halt or beyond the archive can leave the position unresolved. These minute-bar conventions cannot reconstruct exchange queueing, fractional-minute reopening or actual fills. [NYSE circuit-breaker study](https://www.nyse.com/publicdocs/nyse/markets/nyse/Report_of_the_Market-Wide_Circuit_Breaker_Working_Group.pdf)

### Corporate actions and price basis

| Security | Declared | Ex-dividend | Record | Payable | Cash per historical share |
| --- | --- | --- | --- | --- | ---: |
| WMT | 2022-02-17 | 2022-12-08 | 2022-12-09 | 2023-01-03 | $0.56 |
| SPY | Unverified | 2016-03-18 | 2016-03-22 | 2016-04-29 | $1.04960 |
| SPY | Unverified | 2018-06-15 | 2018-06-18 | 2018-07-31 | $1.24557 |
| SPY | Unverified | 2022-12-16 scheduled | 2022-12-19 scheduled | 2023-01-31 scheduled | Unverified |

Walmart's issuer notice supplies the declaration, record and payment dates. Under the then-applicable NYSE settlement rule, the ex-date was the session before the record date. The saved $0.186667 cash amount returns to $0.56 on the historical share basis, and Yahoo and Alpaca raw closes agree after applying the same scale. The bounded snapshot ended by processing date and could miss ex-dates with January payments. That is a plausible explanation for WMT and the December 2022 SPY scheduled distribution. The audit did not query a January market-data window. [Walmart announcement](https://corporate.walmart.com/news/2022/02/17/walmart-raises-annual-dividend-to-2-24-per-share-marking-49th-consecutive-year-of-dividend-increases) · [NYSE settlement change](https://www.nyse.com/publicdocs/nyse/regulation/nyse/Changes_Related_to_the_Shortened_Settlement_Cycle_T%2B2.pdf)

The contemporaneous SPY prospectuses and archived Yahoo reference reconcile the two older ex-dates with the corresponding record and payment schedules. The bounded Alpaca action queries still omitted both. Their scheduled payments fell within earlier search windows. The omission's cause remains unresolved. The adjusted-to-raw close factor changes agree with the expected cash factors in all three comparable cases within 0.03 basis points. A roughly ten-cent Yahoo/SIP raw close difference remains near the June 2018 SPY event. The approved SPY reference ends in 2020. [2016 SPY prospectus](https://www.sec.gov/Archives/edgar/data/884394/000119312516435459/d74633d497.htm) · [2018 SPY prospectus](https://www.sec.gov/Archives/edgar/data/884394/000119312518014271/d469152d497.htm) · [2022 SPY prospectus](https://www.sec.gov/Archives/edgar/data/884394/000119312522021640/d280704d485bpos.htm) · [Historical distribution amounts](https://www.sec.gov/Archives/edgar/data/200245/000095010320015528/dp134175_424b2-us2008942.htm)

The audit independently rebuilt raw ranges and verified split-only adjusted OHLC for 675,830 archived intraday bars. Use raw execution prices with dated split rebasing of levels and quantities. An analysis that includes total return must account for each eligible distribution once, either as a verified cash entitlement on the raw basis or through a total-return series. This restricted audit uses price-only R and applies no cash adjustment or entitlement to a trade. Dividend-inclusive performance remains outside the certified use of this snapshot.

### Restricted coverage and decision

There are 18,571 complete stock-plus-SPY symbol-sessions out of 19,382. A stricter coverage benchmark uses the last 40 or 60 scheduled sessions, complete on the stock and SPY, plus a complete current candle on both. This is a data-availability measurement for the ten stocks, with SPY used as context. The intraday figures require nominal duration, while the daily figures use the actual scheduled session length. These counts are potential observations and do not represent strategy signals or trades.

| Current candle | 40 complete prior sessions | 60 complete prior sessions |
| --- | ---: | ---: |
| 15 minutes | 337,044 | 308,445 |
| 60 minutes | 77,721 | 71,125 |
| 240 minutes | 12,882 | 11,787 |
| Daily | 12,971 | 11,873 |

With the 60-session benchmark, 11,910 opening opportunities have a complete opening minute and eligible history. Of those, 181 encounter an interruption in a five-session window that fits inside the archive and 40 have a cap past the archive boundary. At 21 sessions, 709 encounter an interruption and 200 have a cap past the archive boundary. These forward-looking counts are exposure diagnostics only. An actual position may exit before an interruption. AMZN in 2021 retains no 40- or 60-session benchmarking opportunities even though 82 sessions are individually complete. Eligibility can change the stock, year and liquidity mix substantially.

Use this archive for exploratory, complete-input, price-only research on the 11 existing streams. Predeclare exact candle dependencies and history requirements. Report eligibility denominators and unresolved outcomes by symbol and year, and retain all accepted entries in sensitivity summaries. Do not interpret a complete-window result as representative performance for the original universe. Continuous replay, dividend-inclusive returns and the Stage 2 expansion remain blocked.

```sh
.venv/bin/python -B -m research.report_intraday_integrity
```

The command reads the previously saved, ignored diagnostic snapshot and reproduces the separate report and eligibility files offline. The approved archive and Stage 1 manifest are read-only inputs.

## Trading education and papers

- [Charles Schwab, Use Support and Resistance to Read Stock Charts](https://www.schwab.com/learn/story/use-support-and-resistance-to-read-stock-charts) introduces support and resistance with stock chart examples.
- [Charles Schwab, The Average True Range Indicator and Volatility](https://www.schwab.com/learn/story/average-true-range-indicator-and-volatility) explains how ATR accounts for price gaps. Use the [scanner methodology](methodology.md#pivot-and-zone-construction) for the exact averaging convention in Range Radar.
- [Lo, Mamaysky, and Wang, Foundations of Technical Analysis](https://www.nber.org/papers/w7613) studies statistical pattern recognition with historical U.S. equities. Its methods and results do not validate the Range Radar score.
- [Osler, Support for Resistance](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf) studies prepublished support and resistance levels in intraday exchange rates. It provides context on levels in a different market and timeframe.
- [Osler, Currency Orders and Exchange-Rate Dynamics](https://www.newyorkfed.org/research/staff_reports/sr125) examines order clustering and what can happen when levels break in FX. It is context for testing breakout hypotheses, not evidence that the daily equity rules work.

## Pattern library review

| Implementation | License and approach | Fit for this replay |
| --- | --- | --- |
| [trendln](https://github.com/GregoryMorse/trendln) | [MIT](https://github.com/GregoryMorse/trendln/blob/master/LICENSE). Extrema and several support/resistance line fits, with optional numerical and plotting dependencies. | A fit can use the supplied snapshot, but it does not establish when each line would have been known or implement the scanner's breakout/retest state. |
| [pytrendline](https://github.com/ednunezg/pytrendline) | [MIT](https://github.com/ednunezg/pytrendline/blob/master/LICENSE). OHLC-oriented pivot and trendline search with exhaustive cubic complexity and a Bokeh plotter. | Too much work per replayed window for the two descriptive pivot lines needed here. Its full-window fit would still need an as-of wrapper. |
| [PatternPy](https://github.com/keithorange/PatternPy) | [CC BY-NC-SA 4.0](https://github.com/keithorange/PatternPy/blob/main/LICENSE.md). Some detectors compare with the next bar via `shift(-1)`. | Noncommercial and share-alike terms plus mismatched pattern rules make it unsuitable for importing. |

The app reuses its existing pivot detector, range score and thresholds and keeps Plotly for rendering. No external pattern-library code or new chart framework is required. [Plotly shapes](https://plotly.com/python/shapes/)

## Data and library references

- [NYSE holidays and trading hours](https://www.nyse.com/trade/hours-calendars) documents regular sessions and early closes. [exchange_calendars on GitHub](https://github.com/gerrymanoim/exchange_calendars) supplies the XNYS session logic used by the app.
- The scanner reads the [public S&P 500 constituent table](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies) for symbols.
- [yfinance download documentation](https://ranaroussi.github.io/yfinance/reference/api/yfinance.download.html) describes the download parameters. [yfinance on GitHub](https://github.com/ranaroussi/yfinance) documents the distinction between the library and the market-data service.
- [Plotly candlestick documentation](https://plotly.com/python/candlestick-charts/) explains the current chart library. [Streamlit popover documentation](https://docs.streamlit.io/develop/api-reference/layout/st.popover) describes the contextual help control.
- [OpenTerminal on GitHub](https://github.com/ErTasselli/OpenTerminal) is the recommended component source for the proposed redesign. [TradingView Lightweight Charts documentation](https://tradingview.github.io/lightweight-charts/docs/5.2) covers its proposed chart library and attribution. [FastAPI static-file documentation](https://fastapi.tiangolo.com/tutorial/static-files/) covers serving the proposed local frontend.
