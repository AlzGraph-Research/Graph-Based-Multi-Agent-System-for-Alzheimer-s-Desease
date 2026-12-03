import math

import networkx as nx

from alzgraph.api.serialize import clean, cytoscape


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
