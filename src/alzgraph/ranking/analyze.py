"""Run the graph analysis end to end: ranking, evaluation, candidate selection."""
from collections import defaultdict
from dataclasses import dataclass

import networkx as nx

from alzgraph.config import (GRAPH_GENE_METHODS, GRAPH_PATHWAY_METHODS, NOVEL_BELOW, TOP_GENES,
                             TOP_PATHWAYS)
from alzgraph.graph.build import ot_score, pathway_members, ppi_graph
from alzgraph.ranking.evaluate import best_method, evaluate
from alzgraph.ranking.methods import enrichment, gene_scores, pathway_scores


@dataclass
class Analysis:
    H: nx.Graph
    seeds: set
    universe: set
    members: dict
    known_nonseed: set
    summary: dict
    best_gene: str
    best_pw: str
    gs: dict
    ps: dict
    enr: dict
    novel: list
    top_genes: list
    rank_dn: dict
    top_pw: list
    gene_to_pw: dict


def analyze(G, summary=None):
    H = ppi_graph(G)
    seeds = {n for n in H.nodes if G.nodes[n]["is_seed"]}
    if not seeds:
        raise ValueError("No seed genes ended up in the interaction network. "
                         "Cannot rank candidates.")
    universe = set(H.nodes)
    members = pathway_members(G, universe)
    known_nonseed = {n for n in H.nodes if n not in seeds and ot_score(G, n) >= NOVEL_BELOW}

    if summary is None:
        summary = evaluate(H, members, seeds, known_nonseed)
    best_gene = best_method(summary.get("gene_auroc", {}), GRAPH_GENE_METHODS, "rwr")
    best_pw = best_method(summary.get("pw_auroc", {}), GRAPH_PATHWAY_METHODS, "rwr_sqrt")

    gs = gene_scores(H, seeds)
    ps = pathway_scores(members, gs, seeds, universe)
    enr = enrichment(members, universe, seeds)
    novel = [n for n in H.nodes if n not in seeds and ot_score(G, n) < NOVEL_BELOW]
    top_genes = sorted(novel, key=lambda n: gs[best_gene][n], reverse=True)[:TOP_GENES]
    rank_dn = {n: i for i, n in enumerate(sorted(novel, key=lambda n: gs["rwr_degnorm"][n],
                                                 reverse=True), 1)}
    top_pw = sorted(members, key=lambda pw: ps[best_pw][pw], reverse=True)[:TOP_PATHWAYS]
    gene_to_pw = defaultdict(set)
    for pw, genes in members.items():
        for g in genes:
            gene_to_pw[g].add(pw)
    return Analysis(H, seeds, universe, members, known_nonseed, summary, best_gene, best_pw,
                    gs, ps, enr, novel, top_genes, rank_dn, top_pw, gene_to_pw)
