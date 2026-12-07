# Range Radar

A local, daily screener for the S&P 500 and the Nifty 500 (NSE, India) that finds repeated moves between horizontal support and resistance. Choose the market with **Market** above the scanner. The dashboard ranks qualifying ranges, displays interactive candlesticks and volume, and keeps a personal watchlist in SQLite.

## Set up and launch the React dashboard

Use Python 3.11 or newer. Run from the project root. The setup script installs a checksum-verified Node 24 LTS build under `.tooling/`. The PATH adjustment applies only to the current shell.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools
python -m pip install -r requirements.txt
sh scripts/setup-node.sh
export PATH="$PWD/.tooling/node/bin:$PATH"
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Open [http://localhost:8000](http://localhost:8000). FastAPI serves the compiled frontend, Python API, and matching Plotly.js bundle from one local origin. Node is used at build time. The Node setup script supports macOS and Linux. On Windows, use an isolated Node 24 installation.

The scanner opens on the last completed scan, including its session, price snapshot, and freshness. Click **Scan market** to update it, or open **Filters** to change the rules. The ranking stays visible while a scan runs or if a scan fails. Data coverage and provider warnings appear with the results. A new installation with an empty cache may take a few minutes on its first scan.

Search by ticker or company with **Search stocks** or **Cmd/Ctrl+K**. Search uses local S&P 500 membership, saved scan symbols, and watchlist items. Select a row to inspect it beside the results. Drag the desktop divider or focus it and use the arrow keys to resize the panels. Open **Stock Analysis** for full-width charts and **Full screen chart** to expand the chart. Use **Analyze through** to replay a completed session, **Chart overlays** to change the display, and the star to save a symbol. The inline and standalone simulators use the same Python calculations. See [Visual setup replay](docs/methodology.md#visual-setup-replay).

Theme, scan filters, status visibility, setup settings, chart overlays, and divider position are stored in the browser. The last completed scan and watchlist are stored locally in SQLite and shared with Streamlit. A running scan needs the Python process to stay open.

## Historical research dashboard

Open [Research](http://localhost:8000/#/research) for the current objective, data readiness, experiment catalog, annual results, trade explorer and journal. The workspace is read-only and can display documented findings with an empty artifacts directory. Saved studies and charts appear when their local artifacts are available.

If you already have the locally saved research reports and ledgers, publish the dashboard index from the project root:

```sh
.venv/bin/python -B -m research.publish_dashboard
```

The index is stored in `artifacts/research-dashboard.sqlite3`. Refresh the dashboard after publishing. Use [the research reproduction instructions](docs/research.md#research-dashboard) to rebuild missing inputs. Keep the retrieved price tapes, historical holdings snapshot, generated research outputs and screenshots local. Exact historical reproduction requires the saved training snapshot.

## Phase 4 research

Use **Research → Data** for dynamic stock eligibility and the SIP integrity audit. In **Results**, select Historical research for earlier fixed-horizon studies or Phase 4 dynamic selection for approved receipts. The 2016 scored pilot is blocked by unresolved data gates and requires approval. The 2023–2025 holdout remains locked. [Draft protocol](docs/phase4_protocol.md) · [Data-readiness audit](docs/phase4_data_readiness.md) · [Publication format](docs/phase4_publication.md)

## Streamlit fallback

Activate the same Python environment and run:

```sh
python -m streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501). The fallback shows the shared saved scan when a new Streamlit session starts and retains its original controls.

## Knowledge Base

Open **Learn** in the app or click an information icon beside a setting or metric. Contextual links open the relevant section in a separate tab.

- [Glossary](docs/glossary.md) and [Trading rules](docs/trading_rules.md) define the dashboard metrics and statuses.
- [Methodology](docs/methodology.md) gives the formulas, defaults and data-handling rules.
- [Research](docs/research.md) covers interpretation, limitations and sources.
- [Architecture](docs/architecture.md) describes local storage, documentation integration and both frontends.
- [Changelog](docs/changelog.md) records changes. Update it and the methodology in the same change whenever trading logic changes.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend test
npm --prefix frontend audit
python -m pip check
```

Browser tests use the compiled frontend, a temporary scanner cache and synthetic research records, with desktop Chrome and mobile Chromium emulation. A browser executable can be supplied through `RANGE_RADAR_BROWSER`. Python tests cover the scanner, calendar, data integrity, service parity, charts, watchlist, execution contracts and read-only research API. The HONA regression uses the local audited tape when available. See [third-party component notices](frontend/licenses/README.md).
