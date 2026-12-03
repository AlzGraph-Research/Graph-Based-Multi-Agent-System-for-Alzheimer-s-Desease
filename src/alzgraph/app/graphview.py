"""Interactive graph HTML via pyvis (in memory only, nothing touches disk)."""

from __future__ import annotations

import html

import networkx as nx
from pyvis.network import Network

COLORS = {"seed": "#d62728", "novel": "#1f77b4", "pathway": "#2ca02c", "other": "#9e9e9e"}


def _kind(attrs: dict) -> str:
    if attrs.get("is_seed"):
        return "seed"
    if attrs.get("node_type") == "pathway":
        return "pathway"
    if attrs.get("novel"):
        return "novel"
    return "other"


def to_html(g: nx.Graph, height: str = "520px") -> str:
    net = Network(height=height, width="100%", cdn_resources="in_line", notebook=False)
    for n, attrs in g.nodes(data=True):
        kind = _kind(attrs)
        label = html.escape(str(attrs.get("label") or n))
        net.add_node(str(n), label=label, title=label, color=COLORS[kind])
    for u, v in g.edges():
        net.add_edge(str(u), str(v))
    return net.generate_html()
