"""Deterministic, JSON-serialisable query tools over the read-only KnowledgeBase."""
from itertools import islice

import networkx as nx
import numpy as np

from alzgraph.agents.kb import KnowledgeBase
from alzgraph.graph.build import ot_score


def resolve_gene(kb: KnowledgeBase, name: str) -> str | None:
    key = (name or "").strip().upper()
    if not key:
        return None
    index = kb.G.graph.get("_gene_index")
    if index is None:
        index = {}
        for n, d in kb.G.nodes(data=True):
            if d.get("node_type") == "gene":
                index.setdefault(str(n).upper(), n)
        kb.G.graph["_gene_index"] = index
    return index.get(key)


def _clean_keywords(keywords) -> list[str]:
    return [k.strip().lower() for k in (keywords or []) if k and k.strip()]


def search_pathways(kb: KnowledgeBase, keywords: list[str], limit: int = 20) -> dict:
    kws = _clean_keywords(keywords)
    rows = []
    for pid, genes in kb.A.members.items():
        name = kb.G.nodes[pid].get("name") or pid if pid in kb.G else pid
        if any(k in str(name).lower() for k in kws):
            rows.append({"id": pid, "name": name, "n_genes": len(genes)})
    rows.sort(key=lambda r: (-r["n_genes"], r["id"]))
    return {"pathways": rows[:limit]}


def _hub_threshold(kb: KnowledgeBase) -> float:
    degs = list(dict(kb.A.H.degree()).values())
    return float(np.percentile(degs, 90)) if degs else float("inf")


def _degree(kb: KnowledgeBase, gene: str) -> int:
    return int(kb.A.H.degree(gene)) if gene in kb.A.H else 0


def find_candidates(kb: KnowledgeBase, keywords: list[str] | None = None,
                    method: str | None = None, exclude_hubs: bool = False,
                    k: int = 10) -> dict:
    method = method or kb.A.best_gene
    if method not in kb.A.gs:
        return {"error": f"unknown method {method}; use one of {sorted(kb.A.gs)}"}
    kws = _clean_keywords(keywords)
    scores = kb.A.gs[method]
    ranked = sorted(kb.A.novel, key=scores.get, reverse=True)
    matched: list[dict] = []
    if kws:
        matched = search_pathways(kb, kws, limit=10**9)["pathways"]
        if not matched:
            return {"method": method, "matched_pathways": [], "candidates": [],
                    "empty_reason": "no pathway matched: " + ", ".join(kws)}
        allowed = set().union(*(kb.A.members[p["id"]] for p in matched))
        ranked = [g for g in ranked if g in allowed]
    thr = _hub_threshold(kb)
    out = []
    for g in ranked:
        deg = _degree(kb, g)
        is_hub = deg >= thr
        if exclude_hubs and is_hub:
            continue
        out.append({"gene": g, "name": kb.G.nodes[g].get("name"),
                    "score": float(scores[g]),
                    "rank_degnorm": kb.A.rank_dn.get(g),
                    "string_degree": deg,
                    "ot_score": float(ot_score(kb.G, g)),
                    "pubmed_comentions": kb.G.nodes[g].get("n_cooccurrence"),
                    "is_hub": bool(is_hub)})
        if len(out) >= k:
            break
    return {"method": method, "matched_pathways": matched, "candidates": out,
            "empty_reason": None if out else "no candidate passed the filters"}


def explain_gene(kb: KnowledgeBase, gene: str) -> dict:
    g = resolve_gene(kb, gene)
    if g is None:
        return {"error": f"gene {(gene or '').strip()} is not in the graph"}
    A = kb.A
    role = ("seed" if g in A.seeds else "candidate" if g in A.novel
            else "known" if g in A.known_nonseed else "other")
    rank = {}
    for m, s in A.gs.items():
        order = sorted(A.novel, key=s.get, reverse=True)
        rank[m] = order.index(g) + 1 if g in order else None
    scores = {m: (float(s[g]) if g in s else None) for m, s in A.gs.items()}
    nbrs = []
    if g in A.H:
        nbrs = sorted(((n, d["weight"]) for n, d in A.H[g].items() if n in A.seeds),
                      key=lambda t: (-t[1], t[0]))[:5]
    pws = sorted(A.gene_to_pw.get(g, []))[:10]
    papers = kb.evidence.get(g, {}).get("papers", [])
    node = kb.G.nodes[g]
    return {"gene": g, "name": node.get("name"), "role": role, "rank": rank,
            "scores": scores,
            "seed_neighbors": [{"gene": n, "string_score": round(float(w), 3)} for n, w in nbrs],
            "pathways": [{"id": p, "name": kb.G.nodes[p].get("name") if p in kb.G else None}
                         for p in pws],
            "pubmed_comentions": node.get("n_cooccurrence"),
            "papers": [{"pmid": p.get("pmid"), "year": p.get("year"), "title": p.get("title")}
                       for p in papers]}


def _resolve_node(kb: KnowledgeBase, x: str) -> str | None:
    g = resolve_gene(kb, x)
    if g is not None:
        return g
    x = (x or "").strip()
    return x if x in kb.G else None


def _node_dict(kb: KnowledgeBase, n) -> dict:
    d = kb.G.nodes[n]
    return {"id": n, "type": d.get("node_type"), "name": d.get("name") or n}


def paths_between(kb: KnowledgeBase, a: str, b: str, max_paths: int = 3,
                  cutoff: int = 4) -> dict:
    na, nb = _resolve_node(kb, a), _resolve_node(kb, b)
    for raw, n in ((a, na), (b, nb)):
        if n is None:
            return {"error": f"unknown node {(raw or '').strip()}"}
    keep = [n for n in kb.G.nodes if n != kb.disease_id or n in (na, nb)]
    S = kb.G.subgraph(keep)
    paths, edges = [], []
    if na != nb and nx.has_path(S, na, nb):
        for p in islice(nx.shortest_simple_paths(S, na, nb), max_paths + 50):
            if len(p) - 1 > cutoff or len(paths) >= max_paths:
                break
            paths.append([_node_dict(kb, n) for n in p])
            edges.append([{"type": S[u][v].get("edge_type"),
                           "score": round(float(S[u][v].get("weight", 0.0)), 3)}
                          for u, v in zip(p, p[1:])])
    if not paths:
        return {"paths": [], "edges": [], "note": f"no path within {cutoff} steps"}
    return {"paths": paths, "edges": edges}


def pathway_info(kb: KnowledgeBase, pathway_id: str) -> dict:
    pid = (pathway_id or "").strip()
    A = kb.A
    if pid not in A.members:
        return {"error": f"unknown pathway {pid}"}
    mem = A.members[pid]
    gs = A.gs[A.best_gene]
    cands = sorted(mem & set(A.novel), key=lambda g: (-gs[g], g))[:10]
    order = sorted(A.members, key=A.ps[A.best_pw].get, reverse=True)
    return {"id": pid, "name": kb.G.nodes[pid].get("name") if pid in kb.G else pid,
            "n_genes": len(mem), "seeds": sorted(mem & set(A.seeds)),
            "candidates": cands, "enrichment_p": float(A.enr[pid][0]),
            "rank": order.index(pid) + 1}


TOOLS = {"search_pathways": search_pathways, "find_candidates": find_candidates,
         "explain_gene": explain_gene, "paths_between": paths_between,
         "pathway_info": pathway_info}
