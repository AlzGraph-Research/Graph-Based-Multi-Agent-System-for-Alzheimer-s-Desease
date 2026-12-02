"""Candidate subgraph: build, draw as PNG, export as interactive HTML."""
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")                       # only save files, no window
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
from matplotlib.lines import Line2D

from alzgraph.config import COLORS, K_SEEDS, MIN_PPI, N_PW_DRAWN
from alzgraph.graph.build import ot_score
from alzgraph.io import log


def build_subgraph(G, H, score, seeds, top_genes, top_pw, members):
    S = nx.Graph()
    known = set()
    for g in top_genes:
        near = sorted((nb for nb in H[g] if nb in seeds and H[g][nb]["weight"] >= MIN_PPI),
                      key=lambda nb: H[g][nb]["weight"], reverse=True)[:K_SEEDS]
        known.update(near)

    def tip(n):
        return (f"{n}\nscore: {score[n]:.5f}\nSTRING degree: {H.degree(n)}\n"
                f"Open Targets score: {ot_score(G, n):.2f}")

    for g in top_genes:
        S.add_node(g, kind="candidate", label=g, score=score[g], title=tip(g))
    for k in known:
        S.add_node(k, kind="known", label=k, score=score[k], title=tip(k))
    shown = set(top_genes) | known
    for u, v in H.subgraph(shown).edges:
        w = H[u][v]["weight"]
        if w >= MIN_PPI:
            S.add_edge(u, v, kind="ppi", weight=w, title=f"STRING score {w:.2f}")
    for pw in top_pw[:N_PW_DRAWN]:
        here = members[pw] & shown
        if here:
            name = G.nodes[pw]["name"]
            S.add_node(pw, kind="pathway", label=name, score=0.0, title=f"{pw}\n{name}")
            for g in here:
                S.add_edge(g, pw, kind="gene_pathway", weight=1.0)
    did = G.graph["disease_id"]
    S.add_node(did, kind="disease", label=G.graph["disease_name"], score=0.0,
               title=G.graph["disease_name"])
    for k in known:
        S.add_edge(did, k, kind="disease_gene", weight=0.2,
                   title=f"Open Targets score {ot_score(G, k):.2f}")
    return S


def draw_png(S, path, title):
    pos = nx.spring_layout(S, seed=7, k=1.5 / np.sqrt(max(len(S), 1)), iterations=300)
    fig, ax = plt.subplots(figsize=(16, 11))

    def edges_of(kind):
        return [(u, v) for u, v, d in S.edges(data=True) if d["kind"] == kind]

    ppi = edges_of("ppi")
    nx.draw_networkx_edges(S, pos, edgelist=ppi, ax=ax, edge_color="#9AA0A6",
                           width=[0.6 + 3.5 * S[u][v]["weight"] for u, v in ppi])
    nx.draw_networkx_edges(S, pos, edgelist=edges_of("gene_pathway"), ax=ax,
                           style="dashed", edge_color="#E1B87F", width=1.0)
    nx.draw_networkx_edges(S, pos, edgelist=edges_of("disease_gene"), ax=ax,
                           edge_color="#C9C5F0", width=0.8, alpha=0.6)
    cand = [d["score"] for _, d in S.nodes(data=True) if d["kind"] == "candidate"]
    top = max(cand) if cand and max(cand) > 0 else 1.0
    spec = {"known": ("o", lambda n: 350), "pathway": ("s", lambda n: 1100),
            "disease": ("D", lambda n: 1500),
            "candidate": ("o", lambda n: 500 + 1800 * S.nodes[n]["score"] / top)}
    for kind, (shape, size) in spec.items():
        nodes = [n for n, d in S.nodes(data=True) if d["kind"] == kind]
        if nodes:
            nx.draw_networkx_nodes(S, pos, nodelist=nodes, node_color=COLORS[kind], node_shape=shape,
                                   node_size=[size(n) for n in nodes], edgecolors="white",
                                   linewidths=1.5, ax=ax)
    gene_labels = {n: d["label"] for n, d in S.nodes(data=True) if d["kind"] in ("candidate", "known")}
    other = {n: textwrap.fill(d["label"], 22) for n, d in S.nodes(data=True)
             if d["kind"] in ("pathway", "disease")}
    nx.draw_networkx_labels(S, pos, labels=gene_labels, font_size=9, font_weight="bold", ax=ax)
    nx.draw_networkx_labels(S, pos, labels=other, font_size=7, ax=ax,
                            bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.8))
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["candidate"], markersize=12,
               label="candidate gene (size = score)"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["known"], markersize=10,
               label="known disease gene"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor=COLORS["pathway"], markersize=11,
               label="Reactome pathway"),
        Line2D([0], [0], marker="D", color="w", markerfacecolor=COLORS["disease"], markersize=10,
               label="disease")]
    ax.legend(handles=handles, loc="lower left", frameon=False)
    ax.set_title(title, fontsize=15)
    fig.text(0.5, 0.01, "Line thickness = STRING score. Dashed = pathway membership. "
             "Shows network proximity, not causation.", ha="center", fontsize=9)
    ax.axis("off")
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def write_html(S, path):
    try:
        from pyvis.network import Network
    except ImportError:
        log("      pyvis not installed -> skipping interactive HTML (python -m pip install pyvis)")
        return None
    net = Network(height="800px", width="100%", bgcolor="#ffffff", font_color="#222222",
                  cdn_resources="in_line")
    net.barnes_hut(gravity=-6000, spring_length=150)
    shapes = {"candidate": "dot", "known": "dot", "pathway": "box", "disease": "diamond"}
    top = max([d["score"] for _, d in S.nodes(data=True) if d["kind"] == "candidate"] or [1.0]) or 1.0
    for n, d in S.nodes(data=True):
        size = 16 + 24 * d["score"] / top if d["kind"] == "candidate" else 14
        label = d["label"][:32] if d["kind"] == "pathway" else d["label"]
        net.add_node(n, label=label, title=d["title"], color=COLORS[d["kind"]],
                     shape=shapes[d["kind"]], size=size)
    for u, v, d in S.edges(data=True):
        if d["kind"] == "ppi":
            net.add_edge(u, v, width=1 + 4 * d["weight"], color="#9AA0A6", title=d["title"])
        elif d["kind"] == "gene_pathway":
            net.add_edge(u, v, dashes=True, color="#E1B87F", width=1)
        else:
            net.add_edge(u, v, color="#C9C5F0", width=1, title=d.get("title", ""))
    Path(path).write_text(net.generate_html(), encoding="utf-8")   # net.write_html uses the cp1252 default on Windows
    return path
