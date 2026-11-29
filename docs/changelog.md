# Changelog

## November 29 2026

- Ran the 12 support-bounce configurations on an isolated Yahoo Finance training snapshot for ten stocks and SPY. Added warm-up input, cost and unresolved-trade reporting, and reproducible per-symbol results. Strategy thresholds and live scanner logic are unchanged. See [Phase 3.3A.1 real historical run](research.md#phase-3-3a-1-real-historical-run).
- Added the training-only Phase 3.3A support bounce adapter and per-symbol coverage and trade ledgers. Both formation lookbacks reuse the legacy qualification and trade plans. The execution engine accepts six time caps, with unresolved exits at unavailable caps in the support bounce study. See [Phase 3.3A support bounce study](research.md#phase-3-3a-support-bounce-study).
- Expanded the proposed fixed-horizon research from 3, 5 and 7 to 3, 5, 7, 10, 15 and 21 trading sessions. Documented the 18-test validation family and reserved adaptive holding for a separate future strategy. The historical-data pilot compared short Yahoo Finance windows with issuer, exchange and index records and found gaps around ticker changes and delistings. See [Fixed-horizon backtesting protocol](research.md#fixed-horizon-backtesting-protocol) and [Phase 3.2B historical-data pilot](research.md#phase-3-2b-historical-data-pilot).
- Added the isolated Phase 3.2A opening-only execution model and acceptance tests. The HONA replay skips entry above its price cap. Synthetic fixtures cover chronological eligibility, frozen levels, costs, gaps, entry-day protection and timed exits. The legacy strategy baseline remains tagged `v0.2.5` at `e89d0af`. See [Historical execution foundation](methodology.md#historical-execution-foundation).
- Added the Phase 2.5 React dashboard with global stock search, full-screen and resizable charts, browser preferences, and an atomic saved scan shared with Streamlit. The frontend keeps completed results visible during an update and surfaces failed refreshes. Range and setup formulas, thresholds and simulator calculations are unchanged.
- Added a configurable support review and reclaim confirmation gate to the scanner and replay. Wick-only breaches are recorded separately. Added score component details, configurable scenario levels and a minimum automatic reward-to-risk check. The Plotly chart now fits the visible session and price bounds, uses distinct trade-level colors, and offers technical annotations on demand. See [Recent support and reclaim](methodology.md#recent-support-and-reclaim).
- Added selected-symbol daily setup replay with confirmed pivots, trendlines, range, breakout and pullback observations, and a hypothetical long scenario calculator. The replay has independent configurable thresholds and shares the existing range and pivot routines. The scanner score and ranking rules are unchanged. See [Visual setup replay](methodology.md#visual-setup-replay) and [Trade simulator](methodology.md#trade-simulator).
- Added a market-data indicator for provider, latest completed exchange session, last valid price-bar download, cache use, and coverage. The indicator adds metadata without changing scanner rules or download behavior.
- Added the Markdown Knowledge Base, the Learn view, scan and settings help, and the status legend. The documentation describes the existing scanner. This update makes no trading-rule or threshold changes.
- Defined shared document and section IDs for the proposed terminal redesign. The first paragraphs supply help text and the legend in the current app.

## Phase 1 baseline

- Introduced the local S&P 500 daily scanner with configurable defaults, range-quality ranking, Watch/Wait/Reject statuses, data-quality gates, and a persistent watchlist.
- Added daily candles, volume, zone overlays, and the horizontal position indicator. The cache reuses complete windows, incrementally fills missing sessions, and delays retrying partial responses.
- [Methodology](methodology.md) describes the formulas and default rules. [Trading rules](trading_rules.md) gives their decision order and separates proposed behavior.

For every trading-logic change, record the date, affected rule or formula, old and new behavior, changes to defaults, and the supporting test. Update [Methodology](methodology.md) with the current behavior in the same change.
