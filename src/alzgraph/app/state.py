"""Streamlit glue: cached resources shared by all pages, and readable load errors."""
from __future__ import annotations

import csv
import io
import os
from typing import NoReturn

import streamlit as st

from alzgraph.agents.findings import Findings, FindingsError, load_findings
from alzgraph.agents.graph import _redact
from alzgraph.agents.kb import KnowledgeBase, load_kb
from alzgraph.app import queries
from alzgraph.app.data import (
    SNAPSHOT_SHA256,
    DownloadError,
    findings_match_snapshot,
    findings_path,
    snapshot_path,
)
from alzgraph.app.graphview import to_html
from alzgraph.app.limits import AgentGate, DailyCounter, limits_from_env
from alzgraph.app.render import md_escape
from alzgraph.snapshot import SnapshotError

LOAD_ERRORS = (DownloadError, SnapshotError, FindingsError, FileNotFoundError)


@st.cache_resource(show_spinner="Loading the knowledge graph...")
def get_kb() -> KnowledgeBase:
    return load_kb(snapshot_path())


@st.cache_resource(show_spinner="Loading agent findings...")
def get_findings() -> Findings | None:
    path = findings_path()
    return None if path is None else load_findings(path)


@st.cache_resource
def get_gate() -> AgentGate:
    """One gate (one daily counter, one busy lock) per server process."""
    session_limit, daily_limit = limits_from_env()
    return AgentGate(DailyCounter(daily_limit), session_limit)


@st.cache_resource
def get_llm():
    if not os.environ.get("LLM_API_KEY"):
        return None
    from alzgraph.agents.llm import OpenAILLM
    try:
        return OpenAILLM()
    except RuntimeError:  # e.g. LLM_MODEL missing: treat as not configured
        return None


def fail_page(e: BaseException) -> NoReturn:
    if isinstance(e, DownloadError):
        what = "The data snapshot could not be downloaded."
    elif isinstance(e, FindingsError):
        what = "The agent findings library could not be loaded."
    else:
        what = "The data snapshot could not be loaded."
    st.error(f"{what} Details: {md_escape(_redact(str(e)))}")
    st.stop()


def kb_or_stop() -> KnowledgeBase:
    try:
        return get_kb()
    except LOAD_ERRORS as e:
        fail_page(e)


def findings_match_pinned_snapshot(findings) -> bool:
    """True unless we run on the pinned snapshot and the findings came from another one."""
    if os.environ.get("ALZGRAPH_SNAPSHOT"):
        return True
    return findings_match_snapshot(findings, SNAPSHOT_SHA256)


def findings_or_stop() -> Findings | None:
    try:
        return get_findings()
    except LOAD_ERRORS as e:
        fail_page(e)


# Query results are cached per input; the kb comes from the cached resource, not an argument.
@st.cache_data(show_spinner=False, max_entries=64)
def gene_table(method: str, keywords: tuple[str, ...], hide_hubs: bool) -> dict:
    return queries.gene_table(get_kb(), method, list(keywords), hide_hubs)


@st.cache_data(show_spinner=False, max_entries=64)
def pathway_table(method: str, keywords: tuple[str, ...]) -> dict:
    return queries.pathway_table(get_kb(), method, list(keywords))


@st.cache_data(show_spinner=False, max_entries=256)
def gene_detail(name: str) -> dict | None:
    return queries.gene_detail(get_kb(), name)


@st.cache_data(show_spinner=False, max_entries=256)
def pathway_detail(pathway_id: str) -> dict | None:
    return queries.pathway_detail(get_kb(), pathway_id)


@st.cache_data(show_spinner=False, max_entries=64)
def graph_html(center: str, max_nodes: int) -> str:
    return to_html(queries.subgraph(get_kb(), center, max_nodes))


def show_graph(center: str, max_nodes: int, height: int = 540) -> None:
    """Embed the pyvis page; labels are html-escaped by graphview.to_html."""
    page = graph_html(center, max_nodes)
    if hasattr(st, "iframe"):  # st.components.v1.html is deprecated in newer Streamlit
        st.iframe(page, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(page, height=height)


def to_csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def keywords(text: str) -> tuple[str, ...]:
    return tuple(k.strip() for k in (text or "").split(",") if k.strip())
