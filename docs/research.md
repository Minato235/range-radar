# Research and references

## Interpreting results

Use the scan to narrow a review list. Check data coverage first, then inspect the candles, both zones, the sequence of touches and the latest close. A structural score summarizes the window it was calculated from. It does not predict a profitable trade.

A dense cluster of touches may be sensitive to the chosen lookback, pivot spacing, or zone width. Try plausible neighboring settings and check whether the range persists. Keep the rule settings and scan date with any notes so you can distinguish a change in the data from a change in the rules.

## Limitations

- A daily bar records extrema but cannot reveal execution order, spread, liquidity near a particular level, or the path within that session.
- Zones are reconstructed from the selected window and can move as the window rolls. A pivot needs later completed bars for confirmation. Testing historical decisions with pivots or zones assembled from future data would introduce look-ahead bias.
- Current S&P 500 membership is not a point-in-time historical universe. Using it to evaluate earlier signals can omit past constituents and introduce survivorship or selection bias.
- Yahoo bars can arrive late, have gaps, or be revised. Splits, dividends, and other events can alter how a historical price series should be interpreted. Reported share volume is not a measure of execution quality.
- Phase 1 has no measured trading performance. Before testing a strategy, define entries, exits, costs, and gap behavior in advance, and reserve time-ordered out-of-sample data. Keep transaction costs and unfilled setups visible in the analysis.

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
