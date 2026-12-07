# Architecture

## Current app

Range Radar runs locally as a React dashboard with a Streamlit fallback. A scan assembles the universe and validates daily history, then runs the pure Python range detector for each symbol with complete inputs.

| Module | Responsibility |
| --- | --- |
| [app.py](../app.py) | Streamlit fallback, settings, results display, chart selection and watchlist UI. |
| [scan_service.py](../scan_service.py) | Shared scan orchestration, ranking order, and atomic snapshot storage. |
| [api.py](../api.py) | Loopback FastAPI layer for scan jobs, results, charts, simulation, documentation and watchlist. |
| `frontend/` | Vite, React and TypeScript dashboard using selected shadcn/ui, Magic UI and Origin UI components. |
| [market_data.py](../market_data.py) | Market definitions, S&P 500 and Nifty 500 membership, NYSE and NSE sessions, Yahoo daily OHLCV ingestion, validation, caching and watchlist storage. |
| [currency.py](../currency.py) | Currency symbol for price text, set per market. |
| [range_detection.py](../range_detection.py) | Range rules, pivot/zone selection, metrics, score and status decisions. |
| [charts.py](../charts.py) | Plotly candlesticks, price zones and volume. |
| [trade_setups.py](../trade_setups.py) and [setup_ui.py](../setup_ui.py) | Selected-symbol daily replay, chart layers and setup controls. Replay consumes the chart's existing validated history. |
| [trade_simulator.py](../trade_simulator.py) | Whole-share long scenario arithmetic and input checks. |
| [backtest_execution.py](../backtest_execution.py) | Isolated Phase 3.2A execution model for supplied observations, opening eligibility, fills, and exits. |
| [support_bounce.py](../support_bounce.py) | Training-only support bounce adapter, per-symbol coverage and exploratory JSON ledgers. |
| [knowledge_base.py](../knowledge_base.py) | Framework-independent reading and indexing of the Markdown reference. |
| [knowledge_ui.py](../knowledge_ui.py) | Streamlit Learn view, metric help popovers and status legend. |

SQLite at `.range-radar/radar.sqlite3` stores the constituent snapshot, cached bars, request attempts, watchlist and last completed scan. The saved scan is one compressed, atomically replaced record with the result metrics, settings, provenance and exact bar windows used. A new browser or Python process can reopen the saved scan without rebuilding the ranking or requesting prices. Provider calls are described in [Data and cache](methodology.md#data-and-cache).

## Knowledge Base

The Markdown files in `docs/` provide Learn pages, short definitions, and the status legend. Section titles should remain stable because contextual links use their lowercase, hyphen-separated IDs.

For a section used for contextual help, put a plain-language definition in the first paragraph under its level-two heading. The same paragraph drives the information popover or legend. Additional examples and details belong below it. Cross-references use ordinary Markdown filenames and heading fragments so they work in the repository and can be routed by either UI.

The Streamlit entry point opens a section directly via `?learn=glossary&section=range-quality`, for example. It opens contextual links in a separate browser tab so the active scan and unsubmitted settings remain available. The Markdown parser and section IDs have no Streamlit dependency. An automated test checks that documented rule defaults match `RangeRules` and that internal links resolve.

## React dashboard

FastAPI serves the Vite bundle and the API on the same loopback origin. The browser loads the saved scan, cached symbol index, settings defaults and watchlist from `/api/bootstrap`. It polls `/api/scan` for a running job. Completed results become visible only after successful publication. A failed job leaves the saved result intact.

Stock Analysis requests the same Plotly figures and setup replay used by Streamlit. Figure requests use the saved scan window or the existing cached prices, and the browser fetches the Plotly.js bundle from the installed Python package once per page load. Scenario edits call the Python decimal simulator. Local browser preferences store display and filter choices. The Markdown index supplies help popovers, the scanner status legend, and the Learn section links. New Streamlit sessions load the same saved scan.

## Research workspace

The React workspace at `/#/research` opens on Overview, with Data, Experiments, Results and Journal alongside it. The router resolves previous `/#/backtesting/...` and `/#/research-lab/...` addresses into corresponding workspace views, including archived reports and visual cases. The Results scope keeps earlier fixed-horizon experiments and approved Phase 4 research distinct. Browser preferences retain result filters across related views. Table pages use read-only filters and sorting.

`research_lab.py` owns the phase IDs, evidence status, approved artifact references and saved-study catalog. `GET /api/research-lab/workspace` joins that catalog with the validated Phase 4 receipt summaries. The UI uses the same phase IDs and receipt identities in the experiment list, result links and journal. Newly approved receipt files in training or validation appear on a workspace reload without a frontend change. `research/publication.py` validates publication location, scope, date bounds, accounting basis and trade evidence before returning any records. The loader enumerates only training and previously examined validation locations. [Phase 4 publication](phase4_publication.md)

Historical annual summaries use the original exported signal-year rows, for the named experiment, baseline scenario, 60-session formation, five-session cap and selected execution policy. The latest UI adds outcome counts and holding duration only when the matching scored trade export reconciles to the published count, win rate and expectancy. Stock and outcome filters apply to trade exploration. Stocks evaluated, qualifying stocks, costs and other missing annual fields remain unavailable wherever no equivalent annual measure is recorded. Approved Phase 4 entry-year and calendar-year figures retain separate columns. Capital utilization and portfolio drawdown require a named model in the receipt.

`python -m research.publish_dashboard` indexes approved artifacts into a separate, ignored SQLite file under `artifacts/`. The publisher projects stored metrics, skipped-entry and exit records, case metadata and figure JSON, and links the saved reports to Learn. It stages the new database in a temporary sibling file and publishes it atomically. Plotly data and layout are parsed as JSON from the saved visual review. The app renders Markdown and Plotly data through existing components.

`research_dashboard.py` serves read-only `/api/research` routes for the summary, named metric tables, reports, paged trade records and individual figures. The trade chart uses the corresponding local training tape after a digest check. It draws a single formation and the saved trade levels and markers, with any later movement distinguished visually. The twenty diagnostic figures are served as saved. Research navigation and filters read local evidence. They do not start a scan, historical download or study replay. The routes handle absent or incompatible local indexes with an availability message. Summaries and stored diagnostic charts can still be viewed when individual historical price tapes are missing.

## Backtesting execution foundation

The Phase 3.2A runner sits outside the scanner, chart replay, and API. It accepts one security's bars and precomputed observations. The [execution contract](methodology.md#historical-execution-foundation) describes eligibility, timing, fill assumptions, and open-position handling. The HONA regression reads the existing SQLite cache in read-only mode when the audited window is available. Synthetic cases exercise the same engine on a clean checkout.

Backtrader's broker is GPL-3.0-or-later. Its standard bracket queues child activation for the next broker cycle, which leaves a next-open entry without its bracket stop for that daily bar. Matching this contract would require custom order execution beyond the standard bracket wrapper. Phase 3.2A uses an independent local module and existing dependencies. Before distributing a combined Backtrader integration, review GPL notices and source-distribution obligations and settle Range Radar's project-wide licensing. A public repository and an optional import are insufficient grounds to assume compatibility. [Backtrader broker source](https://github.com/mementum/backtrader/blob/master/backtrader/brokers/bbroker.py#L592) · [GPLv3 terms](https://www.gnu.org/licenses/gpl-3.0.en.html) · [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

## Documentation maintenance

When changing trading logic, thresholds or status behavior, update [Methodology](methodology.md) and [Changelog](changelog.md) in the same change. Update [Trading rules](trading_rules.md) or [Glossary](glossary.md) when behavior described there changes, and add a representative test. Move a proposed rule into the implemented sections only after its code and tests land.
