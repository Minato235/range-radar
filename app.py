"""Range Radar's local Streamlit dashboard."""

from collections import Counter
from contextlib import closing
from dataclasses import dataclass

import pandas as pd
import streamlit as st

from knowledge_base import Document, load_documents
from knowledge_ui import caption_with_help, info, quality_breakdown, render_learn, status_legend
from market_data import (
    DATA_PROVIDER, BarHistory, Member, cached_history, completed_sessions, latest_cached_download,
    load_histories, load_universe, open_store, read_watchlist, set_watched,
)
from range_detection import Assessment, RangeMetrics, RangeRules, assess_range
from setup_ui import render_setup_chart


@dataclass
class Result:
    member: Member
    history: BarHistory
    assessment: Assessment


def evaluate(member: Member, history: BarHistory, rules: RangeRules) -> Result:
    if history.status == "Complete":
        assessment = assess_range(history.bars, rules)
    else:
        assessment = Assessment("Reject", float("nan"), history.detail)
    return Result(member, history, assessment)


def scan_settings(documents: dict[str, Document]) -> tuple[RangeRules, bool, bool]:
    st.sidebar.header("Scan settings")
    defaults = RangeRules()

    def setting(widget, topic, label, *args, **kwargs):
        field, icon = st.columns([7, 1], gap=None, vertical_alignment="bottom")
        value = getattr(field, widget)(label, *args, **kwargs)
        with icon:
            info(documents, topic if "/" in topic else f"glossary/{topic}")
        return value

    with st.sidebar.form("scan_settings"):
        lookback = setting("number_input", "trading-sessions", "Range lookback · sessions", 20, 252, defaults.lookback)
        volume = setting(
            "number_input", "average-daily-volume", "Min. average daily shares · 20 sessions",
            0, value=defaults.min_average_volume, step=100_000,
        )
        min_quality = setting("slider", "range-quality", "Minimum range quality", 0, 100, defaults.min_quality)
        width = setting(
            "slider", "range-width", "Range width · %", 0.0, 100.0,
            (defaults.min_width_pct, defaults.max_width_pct), 0.5,
        )
        with st.expander("Advanced range rules"):
            min_touches = setting("number_input", "touches", "Minimum touches per zone", 1, 20, defaults.min_touches)
            alternations = setting(
                "number_input", "side-changes", "Minimum changes between zones", 1, 30, defaults.min_alternations,
            )
            gap = setting("number_input", "touch-spacing", "Minimum sessions between touches", 1, 20, defaults.min_touch_gap)
            radius = setting("number_input", "pivot-confirmation", "Pivot confirmation · bars per side", 1, 9, defaults.pivot_radius)
            tolerance = setting(
                "number_input", "zone-half-width", "Zone half-width · ATR multiple", 0.05, 3.0, defaults.zone_tolerance_atr, 0.05,
            )
            containment = setting(
                "slider", "close-containment", "Minimum closes inside range · %", 0.0, 100.0, defaults.min_containment_pct,
            )
            drift = setting("number_input", "trend-ratio", "Maximum trend · fraction of width", 0.0, 2.0, defaults.max_trend_ratio, 0.05)
            watch = setting("slider", "watch-area", "Watch at or below · % of range", 0.0, 100.0, defaults.watch_below_pct)
            support_sessions = setting(
                "number_input", "support-integrity", "Recent support review · sessions", 2, 60, defaults.support_review_sessions,
            )
            reclaim_closes = setting(
                "number_input", "reclaimed-support", "Consecutive reclaim closes", 1, 19,
                defaults.reclaim_confirmation_closes,
            )
        refresh = setting("checkbox", "methodology/refresh-cached-price-bars", "Refresh cached price bars")
        submitted = st.form_submit_button(
            "Scan Market", type="primary", width="stretch", on_click=show_market_scan,
        )
    if submitted and reclaim_closes >= support_sessions:
        st.sidebar.error("Consecutive reclaim closes must be fewer than the support review sessions.")
        submitted = False
    return RangeRules(
        lookback=lookback, min_average_volume=volume, pivot_radius=radius,
        zone_tolerance_atr=tolerance, min_touch_gap=gap, min_touches=min_touches,
        min_alternations=alternations, min_width_pct=width[0], max_width_pct=width[1],
        min_containment_pct=containment, max_trend_ratio=drift, min_quality=min_quality,
        watch_below_pct=watch, support_review_sessions=support_sessions, reclaim_confirmation_closes=reclaim_closes,
    ), submitted, refresh


def show_market_scan() -> None:
    st.session_state["dashboard_view"] = "Market scan"


def run_scan(rules: RangeRules, refresh: bool) -> None:
    progress = st.progress(0.0, "Loading S&P 500 membership")
    try:
        sessions = completed_sessions(rules.lookback)
        with closing(open_store()) as db:
            members, note = load_universe(db)
            by_symbol = {member.symbol: member for member in members}

            def update(done: int, total: int) -> None:
                progress.progress(done / total, f"Checked {done} of {total} symbols")

            results = [
                evaluate(by_symbol[symbol], history, rules)
                for symbol, history in load_histories(db, list(by_symbol), sessions, refresh, update)
            ]
    except (RuntimeError, OSError) as error:
        st.error(str(error))
        return
    finally:
        progress.empty()
    st.session_state["scan"] = (results, sessions[-1], rules, note)


def range_indicator(metrics: RangeMetrics, close: float, documents: dict[str, Document]) -> None:
    position = metrics.position_pct
    marker = max(0, min(position, 100))
    side = " · below support midpoint" if position < 0 else " · above resistance midpoint" if position > 100 else ""
    caption_with_help(documents, f"LAST CLOSE ${close:,.2f} · RANGE POSITION {position:.1f}%{side}", "glossary/range-position")
    st.html(f"""
        <div role="img" aria-label="Close at {position:.1f}% of the range between zone midpoints"
             style="position:relative;height:8px;margin:9px 4px 10px;border-radius:4px;background:#273646">
          <span style="display:block;height:100%;width:{marker:.2f}%;background:#477c79;border-radius:4px"></span>
          <span style="position:absolute;top:50%;left:{marker:.2f}%;transform:translate(-50%,-50%);
                       width:11px;height:11px;border-radius:50%;background:#d9eee9"></span>
        </div>
        <div style="display:flex;justify-content:space-between;color:#a7b4c5;font-size:0.83rem">
          <span>Support · ${metrics.support.center:,.2f}</span>
          <span>Resistance · ${metrics.resistance.center:,.2f}</span>
        </div>
    """)


def render_detail(
    result: Result, watched: dict[str, Member], documents: dict[str, Document], scan_rules: RangeRules,
) -> None:
    member, history, result_data = result.member, result.history, result.assessment
    main, actions = st.columns([5, 1], vertical_alignment="center")
    main.subheader(member.symbol)
    main.caption(member.name)
    is_watched = member.symbol in watched
    if actions.button("Remove from watchlist" if is_watched else "Add to watchlist", key=f"watch:{member.symbol}"):
        set_watched(member, not is_watched)
        st.rerun()

    metrics = result_data.metrics
    st.markdown(f"**Scanner · {result_data.status}** · {result_data.reason}")
    review = result_data.support_review
    if review and review.summary not in result_data.reason:
        caption_with_help(documents, review.summary, "glossary/support-integrity")
    if history.bars.empty:
        return
    if history.status != "Complete":
        st.caption(f"{history.status} data · chart shows available bars only")
    if metrics:
        low, high = metrics.support, metrics.resistance
        metric_line = st.container(horizontal=True, gap="small")
        with metric_line:
            for caption, topic in (
                (f"Quality {metrics.quality}/100", "range-quality"),
                (f"Width {metrics.width_pct:.1f}%", "range-width"),
                (f"Touches {len(low.touches)} / {len(high.touches)}", "touches"),
                (f"{metrics.alternations} side changes", "side-changes"),
                (f"{metrics.containment_pct:.0f}% closes contained", "close-containment"),
                (f"Avg vol {result_data.average_volume / 1e6:.2f}M", "average-daily-volume"),
            ):
                info(documents, f"glossary/{topic}", f"{caption} ⓘ")
        range_indicator(metrics, float(history.bars["Close"].iloc[-1]), documents)
        with st.expander("Scanner quality breakdown"):
            quality_breakdown(metrics)
    chart_help = st.container(horizontal=True, gap="small")
    with chart_help:
        info(documents, "glossary/daily-ohlcv", "Daily candles and volume ⓘ")
        if metrics:
            info(documents, "glossary/support-and-resistance", "Price zones ⓘ")
    render_setup_chart(member.symbol, history, metrics, scan_rules, documents)


def render_rankings(
    results: list[Result], watched: dict[str, Member], documents: dict[str, Document], scan_rules: RangeRules,
) -> None:
    qualified = sorted(
        (item for item in results if item.assessment.status != "Reject"),
        key=lambda item: (-item.assessment.metrics.quality, item.member.symbol),
    )
    rank = {item.member.symbol: i for i, item in enumerate(qualified, start=1)}
    rejects = [item for item in results if item.assessment.status == "Reject"]
    filter_field, filter_help = st.columns([12, 1], vertical_alignment="bottom")
    statuses = filter_field.multiselect("Show statuses", ["Watch", "Wait", "Reject"], default=["Watch", "Wait"])
    with filter_help:
        info(documents, "glossary/result-visibility")
    visible = [item for item in qualified + rejects if item.assessment.status in statuses]
    if not visible:
        st.info("No symbols match the selected statuses and scan rules.")
        status_legend(documents)
        return

    rows = []
    for item in visible:
        metrics = item.assessment.metrics
        volume = item.assessment.average_volume
        rows.append({
            "Rank": rank.get(item.member.symbol), "Symbol": item.member.symbol,
            "Status": item.assessment.status, "Quality": metrics.quality if metrics else None,
            "Support": item.assessment.support_review.state if item.assessment.support_review else None,
            "Width %": metrics.width_pct if metrics else None,
            "Touches S / R": f"{len(metrics.support.touches)} / {len(metrics.resistance.touches)}" if metrics else None,
            "Position %": metrics.position_pct if metrics else None,
            "Avg vol · M": volume / 1e6 if pd.notna(volume) else None,
            "Data": item.history.status,
        })
    number_formats = {"Rank": "%d", "Width %": "%.1f", "Position %": "%.1f", "Avg vol · M": "%.2f"}
    table_topics = {
        "Rank": "rank", "Symbol": "symbol", "Status": "setup-status", "Quality": "range-quality",
        "Support": "support-integrity",
        "Width %": "range-width", "Touches S / R": "touches", "Position %": "range-position",
        "Avg vol · M": "average-daily-volume", "Data": "data-coverage",
    }
    column_config = {}
    for label, topic in table_topics.items():
        definition = documents["glossary"].sections[topic].definition
        if label in number_formats:
            column_config[label] = st.column_config.NumberColumn(help=definition, format=number_formats[label])
        else:
            column_config[label] = st.column_config.Column(help=definition)
    st.dataframe(
        rows, hide_index=True, width="stretch", height=320,
        column_config=column_config,
    )
    status_legend(documents)
    with st.expander("Table column help"):
        with st.container(horizontal=True, gap="small"):
            for label, topic in table_topics.items():
                info(documents, f"glossary/{topic}", f"{label} ⓘ")
    newest = {item.member.symbol: item for item in visible}
    symbol = st.selectbox("Inspect symbol", list(newest))
    if symbol:
        render_detail(newest[symbol], watched, documents, scan_rules)


def render_data_source(
    documents: dict[str, Document],
    latest_session: pd.Timestamp,
    histories: list[BarHistory] | None = None,
    scan_session: pd.Timestamp | None = None,
) -> None:
    if histories is None:
        with closing(open_store()) as db:
            last_download = latest_cached_download(db)
    else:
        last_download = max(
            (item.last_download_at for item in histories if item.last_download_at is not None),
            default=None,
        )
    download_label = "None recorded" if last_download is None else (
        pd.Timestamp(last_download, unit="s", tz="UTC").tz_convert("America/New_York").strftime("%Y-%m-%d %H:%M %Z")
    )
    bar_count = sum(len(history.bars) for history in histories or [])
    fresh_count = sum(history.downloaded_sessions for history in histories or [])
    if not bar_count:
        source = "No bars in view"
    elif not fresh_count:
        source = "Cached"
    elif fresh_count == bar_count:
        source = "Freshly downloaded"
    else:
        source = "Mixed (fresh + cached)"
    coverage = {history.status for history in histories or []}
    if scan_session is not None and scan_session != latest_session:
        freshness = "Stale scan"
    elif not coverage:
        freshness = "Not checked"
    elif len(coverage) > 1:
        freshness = "Partial coverage"
    else:
        status = next(iter(coverage))
        freshness = "Current" if status == "Complete" else status
    caption_with_help(
        documents,
        f"{DATA_PROVIDER} · Latest market session {latest_session:%Y-%m-%d} · "
        f"Last successful download {download_label} · {source} · Freshness {freshness}",
        "glossary/data-source",
    )


def main() -> None:
    st.set_page_config(page_title="Range Radar", page_icon="◈", layout="wide")
    documents = load_documents()
    st.title("Range Radar")
    st.caption("S&P 500 · Daily range research")
    view = st.radio(
        "Dashboard view", ["Market scan", "Watchlist", "Learn"],
        index=2 if "learn" in st.query_params else 0, horizontal=True,
        label_visibility="collapsed", key="dashboard_view",
    )
    rules, submitted, refresh = scan_settings(documents)
    if submitted:
        run_scan(rules, refresh)
    if view == "Learn":
        render_learn(documents)
        return

    watched = {member.symbol: member for member in read_watchlist()}
    scan = st.session_state.get("scan")
    latest_session = completed_sessions(1)[0]
    if view == "Watchlist":
        st.subheader("Watchlist")
        info(documents, "glossary/personal-watchlist", "About the watchlist ⓘ")
        if not watched:
            render_data_source(documents, latest_session)
            st.caption("Save a symbol from its detail view to find it here.")
            return
        symbol = st.selectbox("Saved symbols", list(watched))
        current_rules = scan[2] if scan else RangeRules()
        with closing(open_store()) as db:
            history = cached_history(db, symbol, completed_sessions(current_rules.lookback))
        render_data_source(documents, latest_session, [history])
        render_detail(evaluate(watched[symbol], history, current_rules), watched, documents, current_rules)
        return
    if scan is None:
        st.markdown("### Market scan")
        render_data_source(documents, latest_session)
        st.write("Scan completed daily sessions for liquid stocks repeatedly moving between support and resistance.")
        return

    results, session, scan_rules, note = scan
    render_data_source(documents, latest_session, [item.history for item in results], session)
    if note:
        st.warning(note)
    health = Counter(item.history.status for item in results)
    statuses = Counter(item.assessment.status for item in results)
    st.subheader("Ranked opportunities")
    caption_with_help(
        documents,
        f"Session {session:%b %d, %Y} · {scan_rules.lookback} sessions · {len(results)} screened · "
        f"{statuses['Watch']} Watch / {statuses['Wait']} Wait / {statuses['Reject']} Reject",
        "glossary/scan-summary",
    )
    if session != latest_session:
        st.warning("The displayed scan is from an older session. Run Scan Market to refresh.")
    if health["Complete"] < len(results):
        st.warning(
            f"Data coverage: {health['Complete']} complete · {health['Stale']} stale · "
            f"{health['Missing']} missing · {health['Incomplete']} incomplete"
        )
        with st.expander("Data quality details"):
            st.dataframe([
                {"Symbol": item.member.symbol, "Data": item.history.status, "Details": item.history.detail}
                for item in results if item.history.status != "Complete"
            ], hide_index=True, width="stretch")
    render_rankings(results, watched, documents, scan_rules)


if __name__ == "__main__":
    main()
