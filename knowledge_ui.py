"""Streamlit presentation of the shared Knowledge Base."""

import streamlit as st

from knowledge_base import Document, dashboard_markdown, learn_url
from range_detection import RangeMetrics


def info(documents: dict[str, Document], topic: str, label: str = "ⓘ") -> None:
    document, section_id = topic.split("/", 1)
    section = documents[document].sections[section_id]
    with st.popover(label, type="tertiary"):
        st.markdown(f"**{section.title}**")
        st.markdown(section.definition)
        st.markdown(f"[Read more in Learn]({learn_url(document, section_id)})")


def caption_with_help(documents: dict[str, Document], caption: str, topic: str) -> None:
    line = st.container(horizontal=True, vertical_alignment="center", gap="small")
    line.caption(caption)
    with line:
        info(documents, topic)


def status_legend(documents: dict[str, Document]) -> None:
    sections = documents["trading_rules"].sections
    st.markdown("**Status legend**")
    for column, status in zip(st.columns(3), ("watch", "wait", "reject")):
        entry = sections[status]
        column.caption(f"[**{entry.title}**]({learn_url('trading_rules', status)}) · {entry.definition}")


def quality_breakdown(metrics: RangeMetrics) -> None:
    points = metrics.score_breakdown
    weaker_touches = min(len(metrics.support.touches), len(metrics.resistance.touches))
    st.markdown(
        f"| Component | Observed value | Points |\n"
        f"| --- | --- | ---: |\n"
        f"| Close containment | {metrics.containment_pct:.2f}% | {points.containment:.3f} / 40 |\n"
        f"| Side changes | {metrics.alternations} | {points.alternations:.3f} / 25 |\n"
        f"| Touches on weaker side | {weaker_touches} | {points.balanced_touches:.3f} / 15 |\n"
        f"| Trend ratio | {metrics.trend_ratio:.3f} | {points.trend:.3f} / 20 |"
    )
    st.caption(f"Unrounded total {points.raw_total:.3f} · Rounded quality {metrics.quality}/100")
    st.markdown(f"[Formulas and separate qualification gates]({learn_url('methodology', 'quality-and-candidate-selection')})")


def render_learn(documents: dict[str, Document]) -> None:
    requested = st.query_params.get("learn", "")
    keys = list(documents)
    selected = st.selectbox(
        "Knowledge Base document", keys, index=keys.index(requested) if requested in keys else 0,
        format_func=lambda key: documents[key].title, key="learn_document",
    )
    document = documents[selected]
    sections = ["", *document.sections]
    requested_section = st.query_params.get("section", "") if selected == requested else ""
    section_id = st.selectbox(
        "Section", sections, index=sections.index(requested_section) if requested_section in sections else 0,
        format_func=lambda key: document.sections[key].title if key else "All sections",
        key=f"learn_section:{selected}",
    )
    st.header(document.title)
    if section_id:
        section = document.sections[section_id]
        st.subheader(section.title)
        st.markdown(dashboard_markdown(section.markdown))
    else:
        st.markdown(dashboard_markdown(document.markdown))
