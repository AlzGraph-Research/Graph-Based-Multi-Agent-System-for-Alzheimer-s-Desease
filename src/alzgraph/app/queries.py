"""Pure query functions over the KnowledgeBase for the explorer pages.

This module (with graphview.py) is the only app code that reads kb.G / kb.A.
"""
import networkx as nx

from alzgraph.agents.kb import KnowledgeBase
from alzgraph.agents.tools import _degree, _hub_threshold, resolve_gene, search_pathways

GENE_METHODS = ("rwr", "rwr_degnorm", "sp", "aa")
PATHWAY_METHODS = ("rwr_mass", "rwr_sqrt", "sp_mean", "aa_mean")


def _pw_name(kb: KnowledgeBase, pid: str) -> str:
    return (kb.G.nodes[pid].get("name") if pid in kb.G else None) or pid


def _clean(keywords) -> list[str]:
    return [k.strip().lower() for k in (keywords or []) if k and k.strip()]


def overview(kb: KnowledgeBase) -> dict:
    A = kb.A
    return {
        "disease_id": kb.disease_id, "disease_name": kb.disease_name,
        "retrieved_at": kb.retrieved_at, "best_gene": A.best_gene, "best_pw": A.best_pw,
        "counts": {
            "genes": len(A.universe), "seeds": len(A.seeds), "novel": len(A.novel),
            "pathways": len(A.members), "ppi_edges": A.H.number_of_edges(),
            "genes_with_papers": sum(1 for v in kb.evidence.values() if v.get("papers")),
            "papers": sum(len(v.get("papers", [])) for v in kb.evidence.values()),
        },
    }


def _evaluation(kb, auroc_key, other_key, other_name) -> list[dict]:
    summ = kb.A.summary
    rows = []
    for m, a in summ.get(auroc_key, {}).items():
        o = summ.get(other_key, {}).get(m, {})
        rows.append({"method": m, "auroc": a.get("mean"), "auroc_std": a.get("std"),
                     other_name: o.get("mean"), other_name + "_std": o.get("std"),
                     "n": a.get("n")})
    rows.sort(key=lambda r: (r["auroc"] is None or r["auroc"] != r["auroc"], -(r["auroc"] or 0)))
    return rows


def gene_evaluation(kb: KnowledgeBase) -> list[dict]:
    return _evaluation(kb, "gene_auroc", "gene_recall20", "recall20")


def pathway_evaluation(kb: KnowledgeBase) -> list[dict]:
    return _evaluation(kb, "pw_auroc", "pw_prec10", "prec10")


def _gene_pathways(kb, gene) -> list[dict]:
    return sorted(({"id": p, "name": _pw_name(kb, p)} for p in kb.A.gene_to_pw.get(gene, ())),
                  key=lambda d: (d["name"], d["id"]))


def gene_table(kb: KnowledgeBase, method: str = "rwr", keywords=None,
               hide_hubs: bool = False) -> dict:
    if method not in GENE_METHODS or method not in kb.A.gs:
        raise ValueError(f"unknown method {method}; use one of {list(GENE_METHODS)}")
    kws = _clean(keywords)
    scores = kb.A.gs[method]
    ranked = sorted(kb.A.novel, key=lambda g: (-scores[g], g))
    matched: list[dict] = []
    if kws:
        found = search_pathways(kb, kws, limit=10**9)["pathways"]
        matched = [{"id": p["id"], "name": p["name"]} for p in found]
        if not matched:
            return {"rows": [], "matched_pathways": [],
                    "empty_reason": "no pathway matched: " + ", ".join(kws)}
        allowed = set().union(*(kb.A.members[p["id"]] for p in matched))
        ranked = [g for g in ranked if g in allowed]
    thr = _hub_threshold(kb)
    rows = []
    for g in ranked:
        deg = _degree(kb, g)
        hub = deg >= thr
        if hide_hubs and hub:
            continue
        pws = [p["name"] for p in _gene_pathways(kb, g)[:3]]
        rows.append({"rank": len(rows) + 1, "gene": g, "score": float(scores[g]),
                     "degree": deg, "hub": bool(hub),
                     "n_cooccurrence": kb.G.nodes[g].get("n_cooccurrence"),
                     "n_papers": len(kb.evidence.get(g, {}).get("papers", [])),
                     "pathways": "; ".join(pws)})
    return {"rows": rows, "matched_pathways": matched,
            "empty_reason": None if rows else "no candidates"}


def _q_values(kb: KnowledgeBase) -> dict:
    """Benjamini-Hochberg over all pathways: monotone, capped at 1."""
    pids = sorted(kb.A.members, key=lambda p: (kb.A.enr[p][0], p))
    m = len(pids)
    q, running = {}, 1.0
    for i in range(m, 0, -1):
        pid = pids[i - 1]
        running = min(running, kb.A.enr[pid][0] * m / i)
        q[pid] = min(1.0, running)
    return q


def pathway_table(kb: KnowledgeBase, method: str = "rwr_mass", keywords=None) -> dict:
    A = kb.A
    if method not in PATHWAY_METHODS or method not in A.ps:
        raise ValueError(f"unknown method {method}; use one of {list(PATHWAY_METHODS)}")
    kws = _clean(keywords)
    pids = sorted(A.members, key=lambda p: (-A.ps[method][p], p))
    if kws:
        keep = {p["id"] for p in search_pathways(kb, kws, limit=10**9)["pathways"]}
        if not keep:
            return {"rows": [], "empty_reason": "no pathway matched: " + ", ".join(kws)}
        pids = [p for p in pids if p in keep]
    qv = _q_values(kb)
    novel = set(A.novel)
    rows = [{"rank": i, "pathway_id": p, "name": _pw_name(kb, p),
             "score": float(A.ps[method][p]), "size": len(A.members[p]),
             "n_seeds": len(A.members[p] & A.seeds), "n_novel": len(A.members[p] & novel),
             "p_value": float(A.enr[p][0]), "q_value": float(qv[p])}
            for i, p in enumerate(pids, 1)]
    return {"rows": rows, "empty_reason": None if rows else "no pathways"}


def _seed_paths(kb, gene, n=3) -> list[list[str]]:
    H = kb.A.H
    if gene not in H:
        return []
    paths = nx.single_source_shortest_path(H, gene)
    targets = sorted((s for s in kb.A.seeds if s in paths and s != gene),
                     key=lambda s: (len(paths[s]), s))[:n]
    return [list(paths[s]) for s in targets]


def gene_detail(kb: KnowledgeBase, name: str) -> dict | None:
    g = resolve_gene(kb, name)
    if g is None:
        return None
    A = kb.A
    node = kb.G.nodes[g]
    novel = set(A.novel)
    scores = {}
    for m in GENE_METHODS:
        s = A.gs.get(m, {})
        rank = None
        if g in novel and g in s:
            rank = 1 + sum(1 for x in novel if (s[x], g) > (s[g], x))
        scores[m] = {"score": float(s[g]) if g in s else None, "rank": rank}
    papers = [{"pmid": p.get("pmid"), "title": p.get("title"), "journal": p.get("journal"),
               "year": p.get("year"), "abstract": p.get("abstract")}
              for p in kb.evidence.get(g, {}).get("papers", [])]
    return {"gene": g, "name": node.get("name"), "gene_id": node.get("gene_id"),
            "is_seed": bool(node.get("is_seed")), "degree": _degree(kb, g),
            "hub": _degree(kb, g) >= _hub_threshold(kb), "scores": scores,
            "pathways": _gene_pathways(kb, g), "seed_paths": _seed_paths(kb, g),
            "papers": papers}


def pathway_detail(kb: KnowledgeBase, pathway_id: str) -> dict | None:
    pid = (pathway_id or "").strip()
    A = kb.A
    if pid not in A.members:
        return None
    mem = A.members[pid]
    gs = A.gs[A.best_gene]
    cands = sorted(mem & set(A.novel), key=lambda g: (-gs[g], g))
    return {"id": pid, "name": _pw_name(kb, pid), "size": len(mem),
            "seeds": sorted(mem & A.seeds), "p_value": float(A.enr[pid][0]),
            "q_value": float(_q_values(kb)[pid]),
            "novel": [{"gene": g, "score": float(gs[g]), "rank": i}
                      for i, g in enumerate(cands, 1)],
            "scores": {m: float(A.ps[m][pid]) for m in PATHWAY_METHODS if m in A.ps}}


def _add_gene(kb, g, S) -> None:
    S.add_node(g, node_type="gene", label=g, is_seed=g in kb.A.seeds, novel=g in set(kb.A.novel))


def _add_pathway(kb, p, S) -> None:
    S.add_node(p, node_type="pathway", label=_pw_name(kb, p), is_seed=False, novel=False)


def subgraph(kb: KnowledgeBase, center: str, max_nodes: int = 60) -> nx.Graph:
    A = kb.A
    S = nx.Graph()
    if max_nodes < 1:
        return S
    gs = A.gs[A.best_gene]

    def order(genes):
        return sorted(genes, key=lambda g: (g not in A.seeds, -gs.get(g, 0.0), g))

    g = resolve_gene(kb, center)
    if g is not None:
        _add_gene(kb, g, S)
        pws = sorted(A.gene_to_pw.get(g, ()), key=lambda p: (_pw_name(kb, p), p))
        nbrs = order(A.H[g]) if g in A.H else []
        n_pw = min(len(pws), max_nodes // 4)
        for n in nbrs[:max(0, max_nodes - 1 - n_pw)]:
            _add_gene(kb, n, S)
            S.add_edge(g, n, edge_type="ppi")
        for p in pws[:max_nodes - S.number_of_nodes()]:
            _add_pathway(kb, p, S)
            S.add_edge(g, p, edge_type="membership")
        genes = [n for n in S if S.nodes[n]["node_type"] == "gene"]
    else:
        p = (center or "").strip()
        if p not in A.members:
            return S
        _add_pathway(kb, p, S)
        genes = order(A.members[p])[:max_nodes - 1]
        for n in genes:
            _add_gene(kb, n, S)
            S.add_edge(p, n, edge_type="membership")
    for i, a in enumerate(genes):
        for b in genes[i + 1:]:
            if A.H.has_edge(a, b):
                S.add_edge(a, b, edge_type="ppi")
    return S
