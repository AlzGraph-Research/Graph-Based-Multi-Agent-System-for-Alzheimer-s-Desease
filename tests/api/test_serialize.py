import math
from types import SimpleNamespace

import networkx as nx

from alzgraph.api.serialize import STRING_GRAPH_NODES, STRING_GRAPH_SEEDS, _string_graph, clean, cytoscape


def test_cytoscape_kinds():
    g = nx.Graph()
    g.add_node("S", node_type="gene", label="S", is_seed=True, novel=False)
    g.add_node("N", node_type="gene", label="N", is_seed=False, novel=True)
    g.add_node("G", node_type="gene", label="G", is_seed=False, novel=False)
    g.add_node("P", node_type="pathway", label="Path")
    g.add_node("D", node_type="disease", name="Dis")
    g.add_edge("S", "N", edge_type="ppi", weight=0.9)
    g.add_edge("N", "P", edge_type="membership")
    out = cytoscape(g)
    kinds = {n["data"]["id"]: n["data"]["kind"] for n in out["nodes"]}
    assert kinds == {"S": "seed", "N": "novel", "G": "gene", "P": "pathway", "D": "disease"}
    labels = {n["data"]["id"]: n["data"]["label"] for n in out["nodes"]}
    assert labels["P"] == "Path" and labels["D"] == "Dis"
    e = {x["data"]["id"]: x["data"] for x in out["edges"]}
    assert len(e) == 2 and all(d["kind"] in ("ppi", "membership") for d in e.values())


def test_clean_turns_nan_into_none_and_sets_into_lists():
    out = clean({"a": float("nan"), "b": [math.inf, 1.5], "c": {"y", "x"}})
    assert out == {"a": None, "b": [None, 1.5], "c": ["x", "y"]}


def _check_string_graph(g: dict) -> tuple[set, set]:
    kinds = {n["data"]["id"]: n["data"]["kind"] for n in g["nodes"]}
    seeds = {n for n, k in kinds.items() if k == "seed"}
    others = set(kinds) - seeds
    adjacent = {(e["data"]["source"], e["data"]["target"]) for e in g["edges"]}
    for n in others:
        assert any((n, s) in adjacent or (s, n) in adjacent for s in seeds), n
    assert len(kinds) <= STRING_GRAPH_NODES
    return seeds, others


def test_string_graph_on_tiny_kb_has_partners_next_to_seeds(tiny_kb):
    g = cytoscape(_string_graph(tiny_kb))
    seeds, others = _check_string_graph(g)
    assert seeds and others


def test_string_graph_caps_seeds_and_fills_with_their_partners():
    # 60 seeds in a ring, each with 3 private non-seed partners (one novel); partners are
    # also linked to each other, which must not pull in partners of unselected seeds.
    H = nx.Graph()
    seeds = {f"S{i:02d}" for i in range(60)}
    for i in range(60):
        H.add_edge(f"S{i:02d}", f"S{(i + 1) % 60:02d}")
        for j in range(3 + (i < 10)):  # the first 10 seeds have one more partner: higher degree
            H.add_edge(f"S{i:02d}", f"P{i:02d}_{j}")
    H.add_edge("P00_0", "P59_0")
    kb = SimpleNamespace(A=SimpleNamespace(H=H, seeds=seeds, novel=["P00_1"]))
    g = cytoscape(_string_graph(kb))
    seeds_in, others = _check_string_graph(g)
    assert len(seeds_in) == STRING_GRAPH_SEEDS
    assert {f"S{i:02d}" for i in range(10)} <= seeds_in  # highest degree first
    assert len(g["nodes"]) == STRING_GRAPH_NODES
    kinds = {n["data"]["id"]: n["data"]["kind"] for n in g["nodes"]}
    assert kinds["P00_1"] == "novel"


def test_pathways_page_shows_source_per_pathway(tiny_work, tmp_path):
    from alzgraph.agents.kb import KnowledgeBase
    from alzgraph.api.serialize import agent_page
    from alzgraph.io import read_json, write_json
    from alzgraph.snapshot import export_snapshot, load_snapshot
    from tests.conftest import tiny_kegg

    kegg = tiny_kegg()
    kegg["records"].append({"symbol": "Z9", "pathway_id": "hsa04010"})  # not in the network
    write_json(tiny_work / "kegg.json", kegg)
    rc = read_json(tiny_work / "reactome.json")
    rc["genes_without_pathways"] = ["P3", "P7"]  # P3 is in a KEGG pathway
    write_json(tiny_work / "reactome.json", rc)
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "out", with_kegg=True))
    page = agent_page(KnowledgeBase.from_snapshot(snap), snap.sources, "pathways")
    sources = {r["pathway_id"]: r["source"] for r in page["table"]}
    assert sources == {"R-HSA-1": "reactome", "R-HSA-2": "reactome", "hsa04010": "kegg"}
    summary = {s["label"]: s["value"] for s in page["summary"]}
    assert summary == {"Pathways (kegg)": 1, "Pathways (reactome)": 2,
                       "Genes without pathways": 1}
