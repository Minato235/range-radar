"""Selected-symbol setup replay and simulator controls for Streamlit."""

import pandas as pd
import streamlit as st

from charts import ChartLayers, price_chart
from knowledge_base import Document
from knowledge_ui import info, quality_breakdown
from market_data import BarHistory
from range_detection import RangeMetrics, RangeRules
from trade_setups import SetupRules, TradeLevels, analyze_setups
from trade_simulator import simulate_trade


def setup_settings() -> SetupRules:
    defaults = SetupRules()
    with st.expander("Setup settings"):
        left, right = st.columns(2)
        with left:
            lookback = st.number_input("Setup range lookback · sessions", 20, 252, defaults.base_lookback)
            breakout_pct = st.number_input("Breakout buffer · % of range width", 0.0, 100.0, defaults.breakout_buffer_pct, 1.0)
            volume = st.number_input("Breakout volume · multiple of prior average", 0.0, 10.0, defaults.breakout_volume_multiple, 0.05)
            window = st.number_input("Retest window · sessions", 1, 60, defaults.retest_window)
            entry_position = st.number_input(
                "Default entry · % of entry band", 0.0, 100.0, defaults.entry_band_position_pct, 1.0,
            )
        with right:
            tolerance = st.number_input("Retest tolerance · % of range width", 0.0, 50.0, defaults.retest_tolerance_pct, 1.0)
            stop_buffer = st.number_input("Stop buffer · % of range width", 0.1, 100.0, defaults.stop_buffer_pct, 1.0)
            target = st.number_input("Breakout target · multiple of range width", 0.25, 10.0, defaults.breakout_target_multiple, 0.25)
            range_target = st.number_input(
                "Range target · % through resistance band", 0.0, 100.0, defaults.range_target_zone_pct, 1.0,
            )
            min_ratio = st.number_input("Minimum reward / risk", 0.0, 10.0, defaults.min_reward_to_risk, 0.1)
        st.caption("Setup replay inherits the scanner's liquidity, support integrity and structural rules.")
    return SetupRules(
        base_lookback=lookback, breakout_buffer_pct=breakout_pct, breakout_volume_multiple=volume,
        retest_window=window, retest_tolerance_pct=tolerance, stop_buffer_pct=stop_buffer,
        breakout_target_multiple=target, entry_band_position_pct=entry_position,
        range_target_zone_pct=range_target, min_reward_to_risk=min_ratio,
    )


def chart_layers() -> ChartLayers:
    defaults = ChartLayers()
    with st.container(horizontal=True, gap="small"):
        return ChartLayers(
            patterns=st.checkbox("Patterns", value=defaults.patterns),
            zones=st.checkbox("Zones", value=defaults.zones),
            trendlines=st.checkbox("Trendlines", value=defaults.trendlines),
            pivots=st.checkbox("Pivots", value=defaults.pivots),
            trade_levels=st.checkbox("Trade levels", value=defaults.trade_levels),
            detailed=st.checkbox("Technical annotations", value=defaults.detailed),
        )


def render_simulator(
    symbol: str, as_of: pd.Timestamp, levels: TradeLevels | None, documents: dict[str, Document],
) -> tuple[float, float, float] | None:
    prices = (levels.entry, levels.target, levels.stop) if levels else (None, None, None)
    key = f"scenario:{symbol}:{as_of.isoformat()}:{prices}"
    with st.expander("Trade simulator"):
        info(documents, "methodology/trade-simulator", "Calculation and assumptions ⓘ")
        st.caption("Hypothetical long scenario · whole shares · target and stop shown as alternative exits")
        columns = st.columns(4)
        entry, target, stop = (
            column.number_input(label, min_value=0.0, value=price, step=0.01, format="%.4f", key=f"{key}:{label}")
            for column, label, price in zip(columns, ("Entry ($)", "Target ($)", "Stop-loss ($)"), prices)
        )
        budget = columns[-1].number_input("Position budget ($)", min_value=0.0, value=1000.0, step=100.0)
        if None in (entry, target, stop):
            st.caption("Enter all three prices to run a manual scenario.")
            return None
        try:
            result = simulate_trade(entry, target, stop, budget)
        except ValueError as error:
            st.warning(str(error))
            if levels:
                st.caption("The chart shows the setup defaults until the scenario inputs are valid.")
            return None

        shares, reward, risk, ratio = st.columns(4)
        shares.metric("Whole shares", f"{result.shares:,}")
        reward.metric("Potential price return", f"{result.return_pct:.2f}%")
        risk.metric("Planned position risk", f"${-result.stop_pnl:,.2f}")
        ratio.metric("Reward / risk", f"{result.reward_to_risk:.2f}×")
        st.caption(
            f"Capital used ${result.capital_used:,.2f} · Stop distance ${result.risk_per_share:,.2f}/share "
            f"({result.risk_pct:.2f}%) · Target P/L ${result.target_pnl:,.2f} · Stop P/L −${-result.stop_pnl:,.2f}"
        )
        if not result.shares:
            st.info("The budget does not cover one share at the entered price.")
        return entry, target, stop


@st.cache_data(show_spinner=False, max_entries=32)
def setup_snapshot(bars: pd.DataFrame, scan_rules: RangeRules, rules: SetupRules):
    return analyze_setups(bars, scan_rules, rules)


def render_setup_chart(
    symbol: str, history: BarHistory, scanner_metrics: RangeMetrics | None, scan_rules: RangeRules,
    documents: dict[str, Document],
) -> None:
    bars = history.bars
    st.subheader("Visual setup")
    if history.status == "Complete":
        as_of = st.select_slider(
            "Analyze through", options=list(bars.index), value=bars.index[-1],
            format_func=lambda date: date.strftime("%Y-%m-%d"), key=f"setup-replay:{symbol}:{bars.index[-1].isoformat()}",
            help="Uses only completed bars through this session.",
        )
        rules = setup_settings()
        bars = bars.loc[:as_of]
        analysis = setup_snapshot(bars, scan_rules, rules)
        setup = analysis.current
        st.markdown(f"**{setup.status} · {setup.pattern}** · {setup.reason}")
        st.caption(f"Confirmation · {setup.confirmation}")
        st.caption(f"Invalidation · {setup.invalidation}")
        if setup.support_review and setup.support_review.summary not in setup.reason:
            st.caption(setup.support_review.summary)
        metrics = setup.metrics
        if metrics is None and as_of == history.bars.index[-1] and scanner_metrics is not None:
            metrics = scanner_metrics
            st.caption("The visible zones are from the latest scanner assessment.")
    else:
        as_of = bars.index[-1]
        analysis = None
        metrics = None
        st.caption("Reject · Complete data is required for setup replay.")

    layers = chart_layers()
    chart = st.empty()
    overlay_labels = st.empty()
    if layers.detailed and metrics:
        with st.expander("Setup quality breakdown", expanded=True):
            quality_breakdown(metrics)
    info(documents, "methodology/visual-setup-replay", "How the setup is evaluated ⓘ")
    levels = analysis.current.levels if analysis else None
    scenario = render_simulator(symbol, as_of, levels, documents)
    if layers.trade_levels:
        prices = scenario or ((levels.entry, levels.target, levels.stop) if levels else None)
        if prices:
            entry, target, stop = prices
            overlay_labels.caption(
                f"Hypothetical · Green entry ${entry:,.2f} · Blue target ${target:,.2f} · "
                f"Red dashed stop ${stop:,.2f} · Dotted red marks close invalidation"
            )
        elif analysis and analysis.current.invalidation_price is not None:
            overlay_labels.caption("Red dotted line marks the setup's close invalidation boundary.")
    chart.plotly_chart(
        price_chart(bars, metrics, analysis=analysis, layers=layers, scenario=scenario),
        width="stretch", theme=None, config={"scrollZoom": True, "displaylogo": False},
        key=f"setup-chart:{symbol}:{as_of.isoformat()}",
    )
