"""Build the knowledge graph from the four data-source outputs."""
from collections import defaultdict

import networkx as nx

from alzgraph.config import MIN_PATHWAY_GENES
from alzgraph.io import now_utc


def ot_score(G, n):
    return G.nodes[n].get("ot_score") or 0.0


def build_graph(ot, st, rc, pm, kegg=None):
    """`kegg` (optional) adds KEGG pathways next to Reactome's; every pathway node and
    gene-pathway edge carries its `source`."""
    disease_id, disease_name = ot["disease"]["id"], ot["disease"]["name"]
    G = nx.Graph(disease_id=disease_id, disease_name=disease_name, built_at=now_utc(),
                 n_disease_papers=pm["n_disease_papers"])
    G.add_node(disease_id, node_type="disease", name=disease_name)

    ensg_to_symbol = {}
    for r in ot["records"]:
        ensg_to_symbol[r["gene_id"]] = r["symbol"]
        G.add_node(r["symbol"], node_type="gene", gene_id=r["gene_id"], name=r["name"],
                   in_opentargets=True, ot_score=r["score"])
        G.add_edge(disease_id, r["symbol"], edge_type="disease_gene", source="opentargets",
                   weight=r["score"], datasource_scores=r["datasource_scores"])

    string_id_to_gene, alias = {}, {}
    for n in st["nodes"]:
        canon = ensg_to_symbol.get(n["gene_id"]) if n.get("gene_id") else None
        canon = canon or n.get("symbol")
        if canon is None:
            continue
        if n.get("symbol") and n["symbol"] != canon:
            alias[n["symbol"]] = canon
        string_id_to_gene[n["string_id"]] = canon
        if canon not in G:
            G.add_node(canon, node_type="gene", gene_id=n.get("gene_id"), name=None,
                       in_opentargets=False, ot_score=None)
        G.nodes[canon].update(in_string=True, is_seed=bool(n["is_seed"]), string_id=n["string_id"])

    for e in st["records"]:
        a, b = string_id_to_gene.get(e["string_id_a"]), string_id_to_gene.get(e["string_id_b"])
        if a is None or b is None or a == b:
            continue
        G.add_edge(a, b, edge_type="ppi", source="string", weight=e["score"],
                   channel_scores=e["channel_scores"])

    for p in rc["pathways"]:
        G.add_node(p["pathway_id"], node_type="pathway", source="reactome", name=p["name"],
                   in_disease=p["in_disease"], n_network_genes=p["n_genes"])
    if kegg is not None:
        for p in kegg["pathways"]:
            G.add_node(p["pathway_id"], node_type="pathway", source="kegg", name=p["name"],
                       category=p.get("category"), n_network_genes=p["n_genes"])
    for src, recs in (("reactome", rc["records"]), ("kegg", (kegg or {}).get("records", []))):
        for r in recs:
            gene = alias.get(r["symbol"], r["symbol"])
            if gene in G and r["pathway_id"] in G:
                G.add_edge(gene, r["pathway_id"], edge_type="gene_pathway", source=src,
                           weight=1.0)

    for r in pm["records"]:
        gene = alias.get(r["symbol"], r["symbol"])
        if gene in G:
            G.nodes[gene].update(n_cooccurrence=r["n_cooccurrence"], n_gene_total=r["n_gene_total"])

    for _, d in G.nodes(data=True):
        if d["node_type"] == "gene":
            d.setdefault("in_string", False)
            d.setdefault("is_seed", False)
            d.setdefault("string_id", None)
    return G


def ppi_graph(G):
    H = nx.Graph()
    for u, v, d in G.edges(data=True):
        if d["edge_type"] == "ppi":
            H.add_edge(u, v, weight=d["weight"], length=max(1 - d["weight"], 1e-3))
    return H


def pathway_members(G, universe):
    members = defaultdict(set)
    for u, v, d in G.edges(data=True):
        if d["edge_type"] != "gene_pathway":
            continue
        gene, pw = (u, v) if G.nodes[u]["node_type"] == "gene" else (v, u)
        if gene in universe:
            members[pw].add(gene)
    return {pw: g for pw, g in members.items() if len(g) >= MIN_PATHWAY_GENES}
