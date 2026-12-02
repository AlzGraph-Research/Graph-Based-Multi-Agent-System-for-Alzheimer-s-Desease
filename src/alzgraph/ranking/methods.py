"""Gene and pathway ranking methods."""
import math
from collections import defaultdict

import networkx as nx
import numpy as np
from scipy import sparse
from scipy.stats import hypergeom

from alzgraph.config import RESTART


def rwr(H, seeds, restart=RESTART, tol=1e-9, max_iter=500):
    """Random walk with restart: node -> visiting probability."""
    nodes = list(H.nodes)
    idx = {n: i for i, n in enumerate(nodes)}
    A = sparse.csr_matrix(nx.to_scipy_sparse_array(H, nodelist=nodes, weight="weight"))
    deg = np.asarray(A.sum(axis=1)).ravel()
    W = (sparse.diags(1.0 / np.where(deg == 0, 1, deg)) @ A).T.tocsr()
    start = [idx[s] for s in seeds if s in idx]
    p0 = np.zeros(len(nodes))
    p0[start] = 1.0 / len(start)
    p = p0.copy()
    for _ in range(max_iter):
        p_next = (1 - restart) * (W @ p) + restart * p0
        done = np.abs(p_next - p).sum() < tol
        p = p_next
        if done:
            break
    return dict(zip(nodes, p))


def adamic_adar(H, seeds):
    score = defaultdict(float)
    for z in seeds:
        if z not in H:
            continue
        w = 1.0 / math.log(H.degree(z) + 1)
        for g in H[z]:
            if g not in seeds:
                score[g] += w
    return score


def gene_scores(H, visible):
    nodes = list(H.nodes)
    p = rwr(H, visible)
    deg = dict(H.degree(weight="weight"))
    dist = nx.multi_source_dijkstra_path_length(H, {s for s in visible if s in H}, weight="length")
    aa = adamic_adar(H, visible)
    return {
        "rwr": p,
        "rwr_degnorm": {n: (p[n] / math.sqrt(deg[n]) if deg[n] > 0 else 0.0) for n in nodes},
        "sp": {n: (1.0 / (1.0 + dist[n]) if n in dist else 0.0) for n in nodes},
        "aa": {n: aa.get(n, 0.0) for n in nodes},
        "degree": deg,
    }


def enrichment(members, universe, hits):
    """Hypergeometric test per pathway: pathway_id -> (p_value, hits_in_pathway)."""
    N, K = len(universe), len(hits & universe)
    out = {}
    for pw, genes in members.items():
        n, k = len(genes), len(genes & hits)
        out[pw] = (float(hypergeom.sf(k - 1, N, n, K)) if k > 0 else 1.0, k)
    return out


def pathway_scores(members, gs, hits, universe):
    enr = enrichment(members, universe, hits)
    out = defaultdict(dict)
    for pw, genes in members.items():
        mass = sum(gs["rwr"][g] for g in genes)
        out["rwr_mass"][pw] = mass
        out["rwr_sqrt"][pw] = mass / math.sqrt(len(genes))
        out["sp_mean"][pw] = float(np.mean([gs["sp"][g] for g in genes]))
        out["aa_mean"][pw] = float(np.mean([gs["aa"][g] for g in genes]))
        out["enrichment"][pw] = -math.log10(max(enr[pw][0], 1e-300))
        out["size"][pw] = len(genes)
    return out
