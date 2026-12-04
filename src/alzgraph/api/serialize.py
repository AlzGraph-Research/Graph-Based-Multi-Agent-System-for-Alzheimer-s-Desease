"""JSON shaping for the read API: cytoscape elements, agent pages, NaN-safe output."""
import math

import networkx as nx

from alzgraph import config
from alzgraph.agents.kb import KnowledgeBase
from alzgraph.snapshot import _jsonable
from alzgraph.sources.kegg import without_any_pathway

PAGE_ROWS = 50
STRING_GRAPH_NODES = 80
STRING_GRAPH_SEEDS = 30
HIST_BINS = 20


def clean(x):
    """Make a value JSON-safe: sets become sorted lists, NaN and inf become None."""
    x = _jsonable(x)
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


def _kind(d: dict) -> str:
    t = d.get("node_type")
    if t == "gene":
        return "seed" if d.get("is_seed") else "novel" if d.get("novel") else "gene"
    return t if t in ("pathway", "disease") else "gene"


def cytoscape(g: nx.Graph) -> dict:
    nodes = [{"data": {"id": str(n), "label": d.get("label") or d.get("name") or str(n),
                       "kind": _kind(d)}} for n, d in g.nodes(data=True)]
    edges = [{"data": {"id": f"{u}--{v}", "source": str(u), "target": str(v),
                       "kind": d.get("edge_type", "ppi"), "weight": d.get("weight")}}
             for u, v, d in g.edges(data=True)]
    return clean({"nodes": nodes, "edges": edges})


def _item(label, value) -> dict:
    return {"label": label, "value": value}


def _opentargets(kb, sources, settings):
    ot = sources["opentargets"]
    recs = ot["records"]
    threshold = settings.get("seed_min_score", config.SEED_MIN_SCORE)
    top = sorted(recs, key=lambda r: (-r["score"], r["symbol"]))[:PAGE_ROWS]
    counts = [0] * HIST_BINS
    for r in recs:
        counts[min(HIST_BINS - 1, max(0, int(r["score"] * HIST_BINS)))] += 1
    return {
        "summary": [_item("Total associations", ot.get("total_associations")),
                    _item("Retrieved", len(recs)), _item("Seeds", len(kb.A.seeds)),
                    _item("Seed threshold", threshold)],
        "table": [{"gene": r["symbol"], "name": r.get("name"), "score": r["score"],
                   "datasource_scores": r.get("datasource_scores", {})} for r in top],
        "chart": {"type": "histogram", "series": [
            {"bin_start": i / HIST_BINS, "bin_end": (i + 1) / HIST_BINS, "count": c}
            for i, c in enumerate(counts)]}}


def _string_graph(kb) -> nx.Graph:
    """The STRING page figure: the most connected seeds plus their direct partners.

    Up to STRING_GRAPH_SEEDS seeds by PPI degree, then their highest-degree non-seed
    neighbours up to STRING_GRAPH_NODES nodes in all, with the induced interactions."""
    H, seeds = kb.A.H, kb.A.seeds
    by_degree = lambda g: (-H.degree(g), g)  # noqa: E731
    top = sorted((s for s in seeds if s in H), key=by_degree)[:STRING_GRAPH_SEEDS]
    partners = sorted({p for s in top for p in H[s]} - seeds, key=by_degree)
    keep = top + partners[:STRING_GRAPH_NODES - len(top)]
    novel = set(kb.A.novel)
    S = nx.Graph()
    for n in keep:
        S.add_node(n, node_type="gene", label=n, is_seed=n in seeds, novel=n in novel)
    for u, v, d in H.subgraph(keep).edges(data=True):
        S.add_edge(u, v, edge_type="ppi", weight=d.get("weight"))
    return S


def _string(kb, sources, settings):
    st = sources["string"]
    H = kb.A.H
    nodes = st["nodes"]
    n_seeds = sum(1 for n in nodes if n.get("is_seed"))
    top = sorted(H.nodes, key=lambda g: (-H.degree(g), g))[:PAGE_ROWS]
    return {
        "summary": [_item("Nodes", len(nodes)), _item("Edges", len(st["records"])),
                    _item("Seeds mapped", n_seeds), _item("Partners", len(nodes) - n_seeds)],
        "table": [{"gene": g, "degree": int(H.degree(g)), "is_seed": g in kb.A.seeds}
                  for g in top],
        "chart": None, "graph": cytoscape(_string_graph(kb))}


def _pathways(kb, sources, settings):
    rc = sources["reactome"]
    source = lambda p: kb.G.nodes[p].get("source", "reactome")  # noqa: E731
    pids = sorted(kb.A.members, key=lambda p: (-len(kb.A.members[p]), p))
    by_source: dict[str, int] = {}
    for p in kb.A.members:
        by_source[source(p)] = by_source.get(source(p), 0) + 1
    return {
        "summary": [_item(f"Pathways ({s})", n) for s, n in sorted(by_source.items())]
                   + [_item("Genes without pathways",
                            len(without_any_pathway(rc, sources.get("kegg"))))],
        "table": [{"pathway_id": p, "name": kb.G.nodes[p].get("name") or p,
                   "size": len(kb.A.members[p]), "source": source(p)}
                  for p in pids[:PAGE_ROWS]],
        "chart": None}


def _pubmed(kb, sources, settings):
    pm = sources["pubmed_counts"]
    recs = pm["records"]
    ranked = sorted(recs, key=lambda r: (-(r.get("n_cooccurrence") or 0), r["symbol"]))
    papers = [{"gene": g, "pmid": p.get("pmid"), "title": p.get("title"),
               "journal": p.get("journal"), "year": p.get("year"),
               "abstract": p.get("abstract")}
              for g, ev in sorted(kb.evidence.items()) for p in ev.get("papers", [])]
    return {
        "summary": [_item("Disease papers", pm.get("n_disease_papers")),
                    _item("Genes with co-mentions",
                          sum(1 for r in recs if r.get("n_cooccurrence"))),
                    _item("Genes with evidence",
                          sum(1 for v in kb.evidence.values() if v.get("papers")))],
        "table": [{"gene": r["symbol"], "n_cooccurrence": r.get("n_cooccurrence"),
                   "n_gene_total": r.get("n_gene_total")} for r in ranked],
        "chart": {"type": "bar", "series": [
            {"label": r["symbol"], "value": r.get("n_cooccurrence") or 0}
            for r in ranked[:30]]},
        "papers": papers}


_PAGES = {"opentargets": _opentargets, "string": _string, "pathways": _pathways,
          "pubmed": _pubmed}


def agent_page(kb: KnowledgeBase, sources: dict, agent: str, settings: dict | None = None) -> dict:
    return clean(_PAGES[agent](kb, sources, settings or {}))
