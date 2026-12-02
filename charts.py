"""Plotly price and volume chart for the daily research view."""

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from currency import price, symbol
from range_detection import RangeMetrics
from trade_setups import SetupAnalysis


@dataclass(frozen=True)
class ChartLayers:
    patterns: bool = True
    zones: bool = True
    trendlines: bool = False
    pivots: bool = False
    trade_levels: bool = True
    detailed: bool = False


ENTRY_COLOR = "#52bd8a"
TARGET_COLOR = "#73a9ef"
RISK_COLOR = "#ef7880"


def price_chart(
    bars: pd.DataFrame,
    metrics: RangeMetrics | None,
    *,
    analysis: SetupAnalysis | None = None,
    layers: ChartLayers = ChartLayers(),
    scenario: tuple[float, float, float] | None = None,
) -> go.Figure:
    rising, falling = "#68cabb", "#ae737e"
    dates = bars.index
    chart = make_subplots(
        rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.05,
    )
    chart.add_trace(go.Candlestick(
        x=dates, open=bars["Open"], high=bars["High"], low=bars["Low"], close=bars["Close"],
        increasing_line_color=rising, decreasing_line_color=falling, name="Daily OHLC",
    ), row=1, col=1)
    chart.add_trace(go.Bar(
        x=dates, y=bars["Volume"], name="Volume",
        marker_color=[rising if up else falling for up in bars["Close"] >= bars["Open"]],
        opacity=0.65, hovertemplate="%{x|%b %d, %Y}<br>%{y:,.0f} shares<extra></extra>",
    ), row=2, col=1)
    if layers.zones:
        review = analysis.current.support_review if analysis else None
        support = review.zone if review else metrics.support if metrics else None
        for label, zone, shade in (
            ("Support", support, "rgba(126,159,149,0.11)"),
            ("Resistance", metrics.resistance if metrics else None, "rgba(160,177,205,0.11)"),
        ):
            if zone:
                chart.add_hrect(
                    y0=zone.low, y1=zone.high, line_width=0, fillcolor=shade, layer="below",
                    name=f"{label} {price(zone.low)}–{price(zone.high)}", showlegend=layers.detailed, row=1, col=1,
                )
    if analysis:
        _add_structure(chart, analysis, layers)
    if layers.trade_levels:
        _add_trade_levels(chart, analysis, scenario, layers.detailed)
    chart.update_layout(
        template="plotly_dark", paper_bgcolor="#0e131b", plot_bgcolor="#0e131b",
        font_color="#c4cfdd", height=505,
        margin=dict(l=12, r=55, b=16, t=12),
        showlegend=layers.detailed, legend=dict(orientation="h", y=1.03, yanchor="bottom"),
        dragmode="pan", hovermode="x",
    )
    chart.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])], rangeslider_visible=False)
    chart.update_yaxes(side="right", fixedrange=False, gridcolor="#25303e", zeroline=False)
    chart.update_yaxes(tickprefix=symbol(), row=1, col=1)
    chart.update_yaxes(tickformat="~s", rangemode="tozero", title_text="Volume", row=2, col=1)
    if len(dates):
        half_day = pd.Timedelta(hours=12)
        chart.update_xaxes(range=[dates[0] - half_day, dates[-1] + half_day])
        prices = [float(bars["Low"].min()), float(bars["High"].max())]
        prices.extend(float(shape[key]) for shape in chart.layout.shapes for key in ("y0", "y1"))
        low, high = min(prices), max(prices)
        padding = max((high - low) * 0.06, high * 0.001, 0.01)
        chart.update_yaxes(range=[max(0, low - padding), high + padding], row=1, col=1)
    return chart


def _add_structure(chart: go.Figure, analysis: SetupAnalysis, layers: ChartLayers) -> None:
    for side, color, marker in (("Low", "#68cabb", "triangle-up"), ("High", "#a0b1cd", "triangle-down")):
        pivots = [pivot for pivot in analysis.pivots if pivot.side == side]
        if pivots and layers.pivots:
            chart.add_trace(go.Scatter(
                x=[pivot.date for pivot in pivots], y=[pivot.price for pivot in pivots],
                mode="markers", name=f"Pivot {side.lower()}",
                marker=dict(symbol=marker, color=color, size=6, opacity=0.7),
                customdata=[pivot.confirmed_on.strftime("%Y-%m-%d") for pivot in pivots],
                hovertemplate=f"Pivot {side.lower()} · {symbol()}%{{y:.2f}}<br>Confirmed on %{{customdata}}<extra></extra>",
            ), row=1, col=1)
        if len(pivots) >= 2 and layers.trendlines:
            first, second = pivots[-2:]
            chart.add_trace(go.Scatter(
                x=[first.date, second.date], y=[first.price, second.price], mode="lines",
                name=f"Pivot {side.lower()} trendline", line=dict(color=color, dash="dash", width=1),
                hovertemplate=f"Pivot {side.lower()} trendline · known from {second.confirmed_on:%Y-%m-%d}<extra></extra>",
            ), row=1, col=1)

    events = analysis.events if layers.detailed else analysis.events[-3:]
    if events and layers.patterns:
        symbols = {
            "Range-bound": "square-open", "Breakout": "diamond",
            "Pullback": "circle-open", "Reclaimed support": "triangle-up",
        }
        chart.add_trace(go.Scatter(
            x=[event.date for event in events], y=[event.price for event in events],
            mode="markers", name="Pattern observations",
            marker=dict(
                symbol=[symbols.get(event.pattern, "x") for event in events], size=9, color="#d0b783",
                line=dict(width=1.5, color="#d0b783"),
            ),
            text=[f"{event.pattern}<br>{event.reason}" for event in events],
            hovertemplate="%{x|%Y-%m-%d}<br>%{text}<extra></extra>",
        ), row=1, col=1)


def _add_trade_levels(
    chart: go.Figure, analysis: SetupAnalysis | None, scenario: tuple[float, float, float] | None, detailed: bool,
) -> None:
    levels = analysis.current.levels if analysis else None
    if levels:
        chart.add_hrect(
            y0=levels.entry_low, y1=levels.entry_high, line_width=0,
            fillcolor="rgba(82,189,138,0.18)", layer="below",
            name=f"Hyp. entry band {price(levels.entry_low)}–{price(levels.entry_high)}",
            showlegend=detailed, row=1, col=1,
        )
    if scenario is None and levels is not None:
        scenario = (levels.entry, levels.target, levels.stop)
    if scenario is not None:
        for level, label, color in zip(scenario, ("entry", "target", "stop"), (ENTRY_COLOR, TARGET_COLOR, RISK_COLOR)):
            chart.add_hline(
                y=level, line_dash="dash", line_color=color, line_width=1,
                name=f"Hyp. {label} {price(level)}", showlegend=detailed, row=1, col=1,
            )
    boundary = levels.invalidation if levels else analysis.current.invalidation_price if analysis else None
    if boundary is not None:
        chart.add_hline(
            y=boundary, line_dash="dot", line_color=RISK_COLOR, line_width=1,
            name=f"Close invalidation {price(boundary)}", showlegend=detailed, row=1, col=1,
        )
