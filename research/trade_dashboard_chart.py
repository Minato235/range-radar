"""Build a single local trade figure on demand from a verified saved price tape."""

from dataclasses import replace
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

from charts import ChartLayers, ENTRY_COLOR, RISK_COLOR, TARGET_COLOR, price_chart
from range_detection import RangeRules, assess_range
from support_bounce import PRICE_COLUMNS, _read_csv


CACHE = Path(__file__).resolve().parent / ".cache"


def historical_figure(record, tape):
    path = (CACHE / tape["path"]).resolve()
    if not path.is_relative_to(CACHE.resolve()) or path.suffix != ".csv" or not path.is_file():
        return None
    try:
        if sha256(path.read_bytes()).hexdigest() != tape["sha256"]:
            return None
    except OSError:
        return None
    signal = date.fromisoformat(record["signal"])
    anchor = date.fromisoformat(record.get("anchor") or record["signal"])
    last_observation = record.get("exit_date") or record.get("entry_date") or record.get("scheduled") or record["signal"]
    through = min(date.fromisoformat(last_observation), date(2020, 12, 31))
    if not date(2015, 8, 1) <= anchor <= signal <= through <= date(2020, 12, 31):
        return None
    bars, issues = _read_csv(path, date(2015, 8, 1), through)
    invalid = set(tape["invalid_sessions"])
    bars = [bar for bar in bars if bar.volume and bar.session.isoformat() not in invalid]
    if not bars or issues:
        return None
    frame = pd.DataFrame(
        [[float(getattr(bar, name.lower())) for name in PRICE_COLUMNS] for bar in bars],
        index=pd.DatetimeIndex([bar.session for bar in bars]), columns=PRICE_COLUMNS,
    )
    if pd.Timestamp(signal) not in frame.index:
        return None
    lookback = record["formation"] or 60
    known = frame.loc[:anchor.isoformat()].tail(lookback)
    if known.empty:
        return None
    metrics = (
        assess_range(known, replace(RangeRules(), lookback=lookback)).metrics
        if len(known) == lookback and record["outcome"] != "rejected" else None
    )
    shown = frame.loc[known.index[0]:]
    chart = price_chart(shown, metrics, layers=ChartLayers(trade_levels=False, detailed=True))
    boundary = pd.Timestamp(signal) + pd.Timedelta(hours=12)
    if shown.index[-1] > pd.Timestamp(signal):
        chart.add_vrect(x0=boundary, x1=shown.index[-1] + pd.Timedelta(hours=12), row="all", col=1,
                        fillcolor="rgba(163,185,220,0.09)", line_width=0, layer="below")
        chart.add_vline(x=boundary, line_color="#9baac0", line_dash="dot", row="all", col=1)
    prices = [float(shown.Low.min()), float(shown.High.max())]
    for name, key, color in (("Frozen target", "target", TARGET_COLOR), ("Frozen stop", "stop", RISK_COLOR)):
        if (value := record.get(key)) is not None:
            prices.append(float(value))
            chart.add_hline(y=float(value), name=name, line_color=color, line_dash="dash", showlegend=True, row=1, col=1)
    if record.get("entry_low") is not None and record.get("entry_high") is not None:
        prices.extend(float(record[key]) for key in ("entry_low", "entry_high"))
        chart.add_hrect(y0=float(record["entry_low"]), y1=float(record["entry_high"]), name="Frozen entry band", line_width=0,
                        fillcolor="rgba(82,189,138,0.20)", layer="below", showlegend=True, row=1, col=1)
    for name, when, price, color, glyph in (
        ("Signal close", record["signal"], frame.loc[pd.Timestamp(signal), "Close"], "#efc561", "diamond"),
        ("Modeled entry", record.get("entry_date"), record.get("entry"), ENTRY_COLOR, "triangle-up"),
        ("Modeled exit", record.get("exit_date"), record.get("exit"), "#9b8fc9", "x"),
    ):
        if when and price is not None:
            prices.append(float(price))
            chart.add_trace(go.Scatter(x=[pd.Timestamp(when)], y=[float(price)], mode="markers", name=name,
                                       marker=dict(color=color, symbol=glyph, size=10)), row=1, col=1)
    pad = max(0.01, (max(prices) - min(prices)) * .06)
    chart.update_yaxes(range=[max(0, min(prices) - pad), max(prices) + pad], row=1, col=1)
    chart.update_layout(legend=dict(orientation="h", y=-.15), margin=dict(l=12, r=60, t=16, b=78))
    return {"figure": json.loads(chart.to_json()), "symbol": record["symbol"], "signal": record["signal"]}
