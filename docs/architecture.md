# Architecture

## Current app

Range Radar runs locally as a Streamlit app. A scan assembles the universe and validates daily history, then runs the pure Python range detector for each symbol with complete inputs.

| Module | Responsibility |
| --- | --- |
| [app.py](../app.py) | Streamlit views, settings, scan orchestration, sort/rank display, chart selection and watchlist UI. |
| [market_data.py](../market_data.py) | S&P 500 membership, NYSE sessions, Yahoo daily OHLCV ingestion, validation, caching and watchlist storage. |
| [range_detection.py](../range_detection.py) | Range rules, pivot/zone selection, metrics, score and status decisions. |
| [charts.py](../charts.py) | Plotly candlesticks, price zones and volume. |
| [trade_setups.py](../trade_setups.py) and [setup_ui.py](../setup_ui.py) | Selected-symbol daily replay, chart layers and setup controls. Replay consumes the chart's existing validated history. |
| [trade_simulator.py](../trade_simulator.py) | Whole-share long scenario arithmetic and input checks. |
| [knowledge_base.py](../knowledge_base.py) | Framework-independent reading and indexing of the Markdown reference. |
| [knowledge_ui.py](../knowledge_ui.py) | Streamlit Learn view, metric help popovers and status legend. |

SQLite at `.range-radar/radar.sqlite3` stores the constituent snapshot, cached bars, request attempts and watchlist. Rankings and the settings used by a completed scan are held in the browser's Streamlit session. The last scan's results can be rebuilt from cached bars. Provider calls are described in [Data and cache](methodology.md#data-and-cache).

## Knowledge Base

The Markdown files in `docs/` provide Learn pages, short definitions, and the status legend. Section titles should remain stable because contextual links use their lowercase, hyphen-separated IDs.

For a section used for contextual help, put a plain-language definition in the first paragraph under its level-two heading. The same paragraph drives the information popover or legend. Additional examples and details belong below it. Cross-references use ordinary Markdown filenames and heading fragments so they work in the repository and can be routed by either UI.

The Streamlit entry point opens a section directly via `?learn=glossary&section=range-quality`, for example. It opens contextual links in a separate browser tab so the active scan and unsubmitted settings remain available. The Markdown parser and section IDs have no Streamlit dependency. An automated test checks that documented rule defaults match `RangeRules` and that internal links resolve.

## Proposed frontend

The proposed OpenTerminal-based frontend would serve the same Markdown and stable document/section IDs from the local Python app. Reuse the first-paragraph definitions for the table and settings help and the trading-rules sections for the legend. The Learn view should render the full Markdown and keep deep links to individual sections.

Use a small FastAPI layer around shared scan orchestration, the existing market-data functions and the same SQLite file. Keep completed scan results visible while a new scan runs, retain Streamlit as a standalone fallback, and treat the existing scanner and tests as the source for behavioral parity. The OpenTerminal port is a proposal at this stage.

## Documentation maintenance

When changing trading logic, thresholds or status behavior, update [Methodology](methodology.md) and [Changelog](changelog.md) in the same change. Update [Trading rules](trading_rules.md) or [Glossary](glossary.md) when behavior described there changes, and add a representative test. Move a proposed rule into the implemented sections only after its code and tests land.
