# Phase 3.4A.4 market regime diagnosis protocol

Frozen November 30, 2026 before producing regime-stratified results. This diagnosis uses the saved Phase 3.4A.2 and 3.4A.3 ledgers and their digest-matched local price snapshots. The training period is 2016–2020. The reused 2021–2022 validation period is a separate exploratory sample. The analysis ends in 2022.

## Classification clock and market proxy

Assign both market and stock conditions at the completed signal-session close. That is before any modeled next-session entry, including a resting-limit fill. Use observations through that close and keep the label fixed throughout the trade and across cost scenarios. The same signal and formation have the same labels in both arms. A missing observation stays missing.

Construct one broad market proxy consistently for both periods from the frozen expanded equity universe. SPY has a saved training tape, while the validation snapshot contains equity tapes only. For each XNYS session, take the arithmetic mean of the adjacent-session adjusted-close returns across all frozen equities with valid bars on both dates. Equal weights apply among available names and at least 50 names must report. A pair of bars straddling a missing session supplies no return. Each partition uses its own saved warm-up and price scale. This is a large-cap-biased sample proxy with changing daily coverage.

Market direction uses the compounded proxy return over the latest 60 completed sessions. A return of at least +3% is **bullish**, a return of −3% or below is **bearish**, and the interval between is **sideways**. Market volatility is a separate field. Calculate sample standard deviation of the latest 20 completed proxy returns and annualize it by multiplying by the square root of 252. A value of at least 25% is **high volatility**. All other measurable values are **normal volatility**. Require a full window for each label and retain unknown labels explicitly.

## Individual-stock condition

Every examined signal already qualified for a support-bounce plan. Within that population, fit an ordinary least-squares line to the latest 20 completed split-normalized closes. Multiply the slope by 19 to estimate fitted drift across the window, and divide by the signal-time frozen center-to-center range width from the ledger. Drift of at least +0.50 widths is an **uptrend**, and drift of −0.50 widths or below is a **downtrend**. Drift between those thresholds is an **active sideways range**. This measures recent direction inside the population of qualifying setups.

Stock volatility is measured separately using the sample standard deviation of the latest 20 adjacent adjusted-close returns, annualized by the square root of 252. A value of at least 40% is **high volatility**. Other measurable values are **normal volatility**. Require full windows and retain unknown labels. These rounded direction and volatility boundaries are descriptive and fixed across periods and strategies.

## Comparisons and reporting

Use the previous phase's reference combination of 60-session formation, five-session cap and opening-only fills for the main tables. Report all saved 40- and 60-session formations, six holding caps, opening and resting-limit execution, and cost scenarios in supporting tables. The base scenario uses 5 bps slippage and zero commission. Sensitivities use 10 bps slippage, 20 bps with 5 bps commission per fill, and base-cost limits re-run with intraday fills excluded.

Count scored trades using the existing ledger convention, and show closed but unscored trades separately. Report each signal year from 2016 through 2022, each market direction and volatility category, and each stock direction and volatility category within its own partition. The categories within each axis are mutually exclusive. Direction and volatility overlap across axes. Show both regimes together in a separate market cross-tab. Include trade count, distinct exit dates and contributing stocks, win rate, mean net realized R, one-share dollar expectancy, and profit factor. Show empty rows explicitly. Treat cells with fewer than 30 trades or fewer than 20 distinct exit dates as sparse. All comparisons are descriptive. Differences in which signals fill, overlaps across configurations, dependence across stocks and dates, and reused training and validation samples limit inference.

Rank positive contributors by total net trade dollars within each arm and cell, with alphabetical tie breaks. Report the fraction of positive symbol-level net dollars and the results excluding the top one and top five. For reference comparisons also remove the candidate's leading contributor from both arms. Retain negative years and regimes in every summary. Regime labels are annotations and have no effect on order eligibility or the saved exits.
