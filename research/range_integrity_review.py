"""Create offline Plotly reference charts for Phase 3.4A.2."""

from argparse import ArgumentParser
from dataclasses import replace
from hashlib import sha256
from html import escape
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from charts import ChartLayers, RISK_COLOR, TARGET_COLOR, price_chart
from range_detection import RangeRules, assess_range
from support_bounce import PRICE_COLUMNS, _read_csv


REFERENCES = (
    ("BMY", "2018-02-05", 60, "Trader-reviewed active BMY range"),
    ("BMY", "2018-02-06", 60, "Trader-reviewed active BMY range and preferred entry area"),
    ("SLB", "2019-03-11", 60, "Trader-reviewed stabilization window"),
    ("SLB", "2019-03-12", 60, "Trader-reviewed stabilization window"),
    ("SLB", "2019-03-19", 60, "Trader-reviewed stabilization window"),
    ("SLB", "2019-03-20", 60, "Trader-reviewed stabilization window"),
    ("SLB", "2019-03-25", 60, "Trader-reviewed stabilization window"),
    ("SLB", "2019-03-26", 60, "Trader-reviewed stabilization window"),
    ("SLB", "2019-04-30", 60, "Trader-rejected aggressive-selling setup"),
)


def load_frames(manifest):
    spec = json.loads(manifest.read_bytes())
    wanted = {row[0] for row in REFERENCES}
    frames = {}
    for source in spec["securities"]:
        if source["symbol"] not in wanted:
            continue
        path = manifest.parent / source["bars_csv"]
        if sha256(path.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError(f"{source['symbol']}: source tape digest changed.")
        bars, issues = _read_csv(path, pd.Timestamp(spec["warmup_start"]).date(), pd.Timestamp(spec["end"]).date())
        if issues:
            raise ValueError(f"{source['symbol']}: malformed cached bars.")
        invalid = set(source["invalid_sessions"])
        bars = [bar for bar in bars if bar.volume > 0 and bar.session.isoformat() not in invalid]
        frames[source["symbol"]] = pd.DataFrame(
            [[float(getattr(bar, column.lower())) for column in PRICE_COLUMNS] for bar in bars],
            index=pd.DatetimeIndex([bar.session for bar in bars]), columns=PRICE_COLUMNS,
        )
    return frames


def build_chart(frame, session, formation, signal):
    location = frame.index.get_loc(pd.Timestamp(session))
    window = frame.iloc[location - formation + 1:location + 1]
    assessment = assess_range(window, replace(RangeRules(), lookback=formation))
    metrics = assessment.metrics
    shown = frame.iloc[location - formation + 1:min(len(frame), location + 11)]
    chart = price_chart(shown, metrics, layers=ChartLayers(patterns=False, trade_levels=False, detailed=True))
    boundary = pd.Timestamp(session) + pd.Timedelta(hours=12)
    if shown.index[-1] > pd.Timestamp(session):
        chart.add_vrect(x0=boundary, x1=shown.index[-1] + pd.Timedelta(hours=12), row="all", col=1,
                        fillcolor="rgba(163,185,220,0.08)", line_width=0, layer="below")
        chart.add_vline(x=boundary, line_color="#9baac0", line_dash="dot", row="all", col=1)
    chart.add_trace(go.Scatter(
        x=[pd.Timestamp(session)], y=[frame.loc[pd.Timestamp(session), "Close"]], mode="markers", name="Review close",
        marker=dict(symbol="diamond", color="#efc561", size=10),
    ), row=1, col=1)
    if signal:
        levels = signal["levels"]["baseline"]
        chart.add_hrect(y0=float(levels["entry_low"]), y1=float(levels["entry_high"]), row=1, col=1,
                        fillcolor="rgba(82,189,138,0.20)", line_width=0, name="Approved entry band", showlegend=True)
        for name, key, color in (("Approved target", "target", TARGET_COLOR), ("Approved stop", "stop", RISK_COLOR)):
            chart.add_hline(y=float(levels[key]), row=1, col=1, line_color=color, line_dash="dash",
                            name=name, showlegend=True)
    chart.update_layout(height=480, margin=dict(l=12, r=60, t=20, b=30),
                        legend=dict(orientation="h", x=0, y=1.15))
    return chart, assessment


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ledger = json.loads(args.ledger.read_bytes())
    frames = load_frames(args.manifest)
    signals = {
        (record["symbol"], comparison["formation"], signal["session"]): signal
        for record in ledger["symbols"] for comparison in record["comparisons"] for signal in comparison["signals"]
    }
    cards = []
    links = []
    for index, (symbol, session, formation, note) in enumerate(REFERENCES, 1):
        signal = signals.get((symbol, formation, session))
        chart, assessment = build_chart(frames[symbol], session, formation, signal)
        if signal:
            accepted = [name for name, value in signal["accepted"].items() if value]
            rejected = {name: reason for name, reason in signal["rejections"].items() if reason}
            features = signal["features"]
            detail = (
                f"Approved baseline signal. Accepted arms: {', '.join(accepted)}. Rejections: "
                f"{', '.join(f'{name} ({reason})' for name, reason in rejected.items()) or 'none'}. "
                f"10-session drawdown {features['drawdown_10_widths']:.2f} widths; largest recent bearish body "
                f"{features['max_bear_body_3_to_atr']:.2f} ATR; resistance age {features['resistance_touch_age']} sessions; "
                f"small bullish={features['small_bullish_recovery']}; hammer={features['hammer_rejection']}; "
                f"relative volume={features['relative_volume']:.2f}."
            )
        else:
            detail = (
                f"No approved {formation}-session support-bounce signal on this date. The rolling range assessment was "
                f"{assessment.status}: {assessment.reason} This chart is diagnostic and did not enter the experiment."
            )
        label = f"{symbol} · {session}"
        links.append(f'<a href="#case-{index}">{escape(label)}</a>')
        cards.append(
            f'<section id="case-{index}"><h2>{escape(label)}</h2><p>{escape(note)}</p><p>{escape(detail)}</p>'
            + chart.to_html(full_html=False, include_plotlyjs=False, div_id=f"range-integrity-{index}",
                            config={"responsive": True, "displaylogo": False}) + "</section>"
        )
    args.output.write_text(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Range Radar · Phase 3.4A.2 review</title><style>'
        'body{background:#101010;color:#e8ecf2;font:15px/1.55 system-ui,sans-serif;margin:auto;max-width:1200px;padding:24px}'
        'h1,h2,p{margin:0 0 10px}p{color:#b3bccb}nav{display:flex;flex-wrap:wrap;gap:8px 18px;margin:22px 0}'
        'a{color:#91bbf0}section{background:#0e131b;border:1px solid #263142;border-radius:12px;padding:18px;margin:18px 0}'
        '</style><script>' + get_plotlyjs() + '</script></head><body>'
        '<h1>Phase 3.4A.2 trader-feedback review</h1><p>Frozen 2016–2020 training tapes. The dotted boundary separates '
        'the completed review candle from ten later sessions. Later candles never affect classification.</p>'
        '<nav aria-label="Reference charts">' + ''.join(links) + '</nav>' + ''.join(cards) + '</body></html>',
        encoding="utf-8",
    )
    print(f"Wrote {len(REFERENCES)} reference charts.")


if __name__ == "__main__":
    main()
