# Range Radar

A local, daily S&P 500 screener for repeated moves between horizontal support and resistance. The dashboard ranks qualifying ranges, displays interactive candlesticks and volume, and keeps a personal watchlist in SQLite.

## Set up and launch

Use Python 3.11 or newer. Run from this project root.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501). The server listens on the local loopback interface. On Windows, activate the environment with `.venv\Scripts\Activate.ps1`.

Click **Scan Market** in the sidebar, then select a symbol under the rankings. The first scan downloads daily history for the current index membership and can take a few minutes. Choose **Add to watchlist** in the symbol detail to save it. The watchlist survives restarts and can display cached prices before you run another scan. Use **Show statuses** to include rejected symbols and inspect their reasons.

In **Visual setup**, choose **Analyze through** to replay a completed session and use the checkboxes to control chart overlays. Open **Trade simulator** to edit a hypothetical long scenario. The selected symbol's replay uses the cached daily window and keeps the scanner ranking separate. See [Visual setup replay](docs/methodology.md#visual-setup-replay).

## Knowledge Base

Open **Learn** in the app or click an information icon beside a setting or metric. Contextual links open the relevant section in a separate tab.

- [Glossary](docs/glossary.md) and [Trading rules](docs/trading_rules.md) define the dashboard metrics and statuses.
- [Methodology](docs/methodology.md) gives the formulas, defaults and data-handling rules.
- [Research](docs/research.md) covers interpretation, limitations and sources.
- [Architecture](docs/architecture.md) describes local storage, documentation integration and the proposed frontend.
- [Changelog](docs/changelog.md) records changes. Update it and the methodology in the same change whenever trading logic changes.

## Tests

```sh
python -m unittest discover -s tests -v
```

Tests use deterministic fixtures and cover range detection, volume and price gates, NYSE early closes, cache reuse, data-quality classification, chart rendering and watchlist persistence.
