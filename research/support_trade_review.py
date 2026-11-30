"""Offline Plotly review of the preregistered support-bounce chart sample."""

from html import escape
import random

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from charts import ChartLayers, ENTRY_COLOR, RISK_COLOR, TARGET_COLOR, price_chart


REVIEW_SEED = 340401


def sample_review(trades, count=10):
    ordered = sorted(trades, key=lambda trade: (trade["symbol"], trade["signal_session"], trade["entry"]["session"]))
    rng = random.Random(REVIEW_SEED)
    return [
        trade for outcome in ("win", "loss")
        for trade in rng.sample([row for row in ordered if row["outcome"] == outcome], count)
    ]


def trade_chart(trade, formation, forward, metrics):
    levels = trade["frozen_levels"]
    bars = pd.concat([formation, forward])
    layers = ChartLayers(patterns=False, trade_levels=False, detailed=True)
    chart = price_chart(bars, metrics, layers=layers)
    chart.add_hrect(
        y0=float(levels["entry_low"]), y1=float(levels["entry_high"]), row=1, col=1,
        line_width=0, fillcolor="rgba(82,189,138,0.20)", layer="below", showlegend=True, name="Frozen entry band",
    )
    for label, key, color, dash in (
        ("Frozen target", "target", TARGET_COLOR, "dash"),
        ("Frozen stop", "stop", RISK_COLOR, "dash"),
        ("Close invalidation", "invalidation", RISK_COLOR, "dot"),
    ):
        chart.add_hline(y=float(levels[key]), line_color=color, line_dash=dash, line_width=1.3,
                        name=f"{label} · ${float(levels[key]):.2f}", showlegend=True, row=1, col=1)
    for name, color, zone, column in (
        ("Support pivots", "#68cabb", metrics.support, "Low"),
        ("Resistance pivots", "#a0b1cd", metrics.resistance, "High"),
    ):
        marks = formation.iloc[list(zone.touches)]
        chart.add_trace(go.Scatter(
            x=marks.index, y=marks[column], mode="markers", name=name,
            marker=dict(symbol="circle-open", color=color, size=7),
            hovertemplate=f"{name} · %{{y:$.2f}}<extra></extra>",
        ), row=1, col=1)
    signal = formation.index[-1]
    first_after_signal = signal + pd.Timedelta(hours=12)
    chart.add_vrect(
        x0=first_after_signal, x1=bars.index[-1] + pd.Timedelta(hours=12), row="all", col=1,
        fillcolor="rgba(163,185,220,0.075)", line_width=0, layer="below",
    )
    chart.add_vline(x=first_after_signal, line_color="#9baac0", line_dash="dot", row="all", col=1)
    for label, day, value, color, marker in (
        ("Signal close", signal, formation.iloc[-1]["Close"], "#efc561", "diamond"),
        ("Modeled entry", trade["entry"]["session"], trade["entry"]["price"], ENTRY_COLOR, "triangle-up"),
        ("Modeled exit", trade["exit"]["session"], trade["exit"]["price"], "#e5e7ee", "x"),
    ):
        chart.add_trace(go.Scatter(
            x=[pd.Timestamp(day)], y=[float(value)], mode="markers", name=label,
            marker=dict(symbol=marker, color=color, size=10),
            hovertemplate=f"{label} · %{{y:$.2f}}<extra></extra>",
        ), row=1, col=1)
    price_extremes = [float(bars["Low"].min()), float(bars["High"].max()), metrics.support.low, metrics.resistance.high]
    price_extremes.extend(float(levels[key]) for key in ("entry_low", "entry_high", "target", "stop", "invalidation"))
    price_extremes.extend(float(trade[key]["price"]) for key in ("entry", "exit"))
    low, high = min(price_extremes), max(price_extremes)
    pad = max(0.01, (high - low) * .06)
    chart.update_yaxes(range=[max(0, low - pad), high + pad], row=1, col=1)
    chart.update_layout(height=470, margin=dict(l=12, r=60, t=66, b=24),
                        legend=dict(orientation="h", x=0, y=1.16))
    return chart


def write_review(path, sample, frames, ranges):
    cards, links = [], []
    for i, trade in enumerate(sample, 1):
        symbol, signal = trade["symbol"], trade["signal_session"]
        formation, metrics, _ = ranges[symbol, 60, signal]
        forward = frames[symbol].loc[trade["entry"]["session"]:trade["exit"]["session"]]
        chart = trade_chart(trade, formation, forward, metrics)
        label = f"{symbol} · {signal} · {trade['outcome']}"
        links.append(f'<a href="#case-{i}">{escape(label)}</a>')
        result = float(trade["net_pnl"])
        summary = (
            f"{trade['cohort'].replace('_', ' ').title()} · {trade['support_touches']} support / "
            f"{trade['resistance_touches']} resistance pivots · {trade['touch_span_sessions']} sessions between first and last touch, inclusive · "
            f"quality {trade['range_quality']} · {trade['exit_reason'].replace('_', ' ')} · net {result:+.2f} USD per modeled share"
        )
        cards.append(
            f'<section id="case-{i}"><h2>{escape(label)}</h2><p>{escape(summary)}</p>'
            + chart.to_html(full_html=False, include_plotlyjs=False, div_id=f"price-{i}",
                            config={"responsive": True, "displaylogo": False})
            + "</section>"
        )
    path.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Range Radar · Support trade review</title><style>'
        'body{background:#101010;color:#e8ecf2;font:15px/1.55 system-ui,sans-serif;margin:auto;max-width:1200px;padding:24px}'
        'h1,h2,p{margin:0 0 10px}p{color:#b3bccb}nav{display:flex;flex-wrap:wrap;gap:8px 18px;margin:22px 0}'
        'a{color:#91bbf0}section{background:#0e131b;border:1px solid #263142;border-radius:12px;padding:18px;margin:18px 0}'
        '</style><script>' + get_plotlyjs() + '</script></head><body>'
        '<h1>Support-bounce trade review</h1><p>Opening-only baseline · 60-session formation · five-session cap · 2016–2020 training</p>'
        '<p>Ten winners and ten losers sampled without replacement after sorting by symbol and signal date. Seed 340401.</p>'
        '<p>Left of the dotted line shows the information available at the signal close. The bands and horizontal trade levels are the frozen signal-date fit. '
        'Shading to the right marks subsequent candles through the modeled exit. An opening or intraday exit can precede parts of its daily candle.</p>'
        '<nav aria-label="Sampled trades">' + ''.join(links) + '</nav>' + ''.join(cards) + '</body></html>',
        encoding="utf-8",
    )
