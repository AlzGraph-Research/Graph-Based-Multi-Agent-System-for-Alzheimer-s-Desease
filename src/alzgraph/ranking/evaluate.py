"""Hide-and-recover evaluation of the ranking methods."""
import math
import random
from collections import defaultdict

import numpy as np
from scipy.stats import rankdata

from alzgraph.config import GENE_METHODS, HIDE_FRAC, N_REPEATS, PATHWAY_METHODS, RANDOM_SEED
from alzgraph.ranking.methods import enrichment, gene_scores, pathway_scores


def auroc(scores, positives):
    names = list(scores)
    y = np.array([n in positives for n in names])
    n_pos, n_neg = int(y.sum()), int((~y).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    ranks = rankdata([scores[n] for n in names])
    return float((ranks[y].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def top_k(scores, k):
    return set(sorted(scores, key=scores.get, reverse=True)[:k])


def stat(values):
    v = [x for x in values if not math.isnan(x)]
    return {"mean": float(np.mean(v)) if v else float("nan"),
            "std": float(np.std(v)) if v else float("nan"), "n": len(v)}


def evaluate(H, members, seeds, known_nonseed):
    """Hide part of the known disease genes and check whether they are found again."""
    info = {"repeats": N_REPEATS, "hide_fraction": HIDE_FRAC, "seeds": len(seeds)}
    if len(seeds) < 10:
        info["note"] = "Too few seed genes for a meaningful evaluation."
        return {"info": info}
    rng = random.Random(RANDOM_SEED)
    universe = set(H.nodes)
    res = defaultdict(lambda: defaultdict(list))
    n_truth = []
    n_hide = max(1, int(len(seeds) * HIDE_FRAC))
    for _ in range(N_REPEATS):
        hidden = set(rng.sample(sorted(seeds), n_hide))
        visible = seeds - hidden
        gs = gene_scores(H, visible)
        cands = [n for n in H.nodes if n not in visible and n not in known_nonseed]
        for m in GENE_METHODS:
            sc = {n: gs[m][n] for n in cands}
            res["gene_auroc"][m].append(auroc(sc, hidden))
            res["gene_recall20"][m].append(len(top_k(sc, 20) & hidden) / len(hidden))
        enr_hidden = enrichment(members, universe, hidden)
        truth = {pw for pw, (p, k) in enr_hidden.items() if p < 0.05 and k >= 2}
        if len(truth) < 3:
            continue
        n_truth.append(len(truth))
        ps = pathway_scores(members, gs, visible, universe)
        for m in PATHWAY_METHODS:
            res["pw_auroc"][m].append(auroc(ps[m], truth))
            res["pw_prec10"][m].append(len(top_k(ps[m], 10) & truth) / 10)
    summary = {k: {m: stat(v) for m, v in d.items()} for k, d in res.items()}
    info["usable_pathway_splits"] = len(n_truth)
    summary["info"] = info
    return summary


def best_method(part, methods, fallback):
    vals = {m: part.get(m, {}).get("mean", float("nan")) for m in methods}
    vals = {m: v for m, v in vals.items() if not math.isnan(v)}
    return max(vals, key=vals.get) if vals else fallback
