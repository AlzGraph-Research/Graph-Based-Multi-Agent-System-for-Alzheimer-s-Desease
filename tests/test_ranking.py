import json
import math
import os
import subprocess
import sys
from pathlib import Path

import networkx as nx
import pytest

from alzgraph.ranking.evaluate import auroc
from alzgraph.ranking.methods import adamic_adar, enrichment, rwr

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def H():
    g = nx.Graph()
    for u, v in [("A", "C"), ("B", "C"), ("B", "D"), ("D", "E")]:
        g.add_edge(u, v, weight=1.0)
    return g


def test_rwr_is_a_distribution(H):
    p = rwr(H, {"A", "B"})
    assert sum(p.values()) == pytest.approx(1.0)
    assert p["C"] > p["E"]


def test_adamic_adar_by_hand(H):
    aa = adamic_adar(H, {"A", "B"})
    assert aa["C"] == pytest.approx(1 / math.log(2) + 1 / math.log(3))
    assert aa["D"] == pytest.approx(1 / math.log(3))
    assert "E" not in aa


def test_auroc():
    s = {"x": 3, "y": 2, "z": 1}
    assert auroc(s, {"x"}) == 1.0
    assert auroc(s, {"z"}) == 0.0
    assert auroc({"x": 1, "y": 1}, {"x"}) == 0.5
    assert math.isnan(auroc(s, set()))


def test_enrichment():
    universe = {f"g{i}" for i in range(1, 11)}
    members = {"pw1": {"g1", "g2", "g3"}, "pw2": {"g4", "g5", "g6"}}
    out = enrichment(members, universe, {"g1", "g2"})
    assert out["pw1"] == (pytest.approx(3 / 45), 2)
    assert out["pw2"] == (1.0, 0)


_CHILD = """
import json, sys
from pathlib import Path
from alzgraph.graph.build import build_graph
from alzgraph.ranking.analyze import analyze

d = Path(sys.argv[1])
def rd(n):
    with open(d / n, encoding="utf-8") as f:
        return json.load(f)
a = analyze(build_graph(rd("opentargets.json"), rd("string.json"), rd("reactome.json"),
                        rd("pubmed_counts.json")))
print(json.dumps({"top_genes": a.top_genes, "top_pw": a.top_pw}))
"""


@pytest.mark.regression
def test_top_genes_stable_across_hash_seeds(alz_cache):
    outs = []
    for seed in ("1", "2"):
        r = subprocess.run([sys.executable, "-c", _CHILD, str(alz_cache)],
                           env={**os.environ, "PYTHONHASHSEED": seed}, cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", check=True)
        outs.append(json.loads(r.stdout.strip().splitlines()[-1]))
    assert outs[0] == outs[1]


def _tiny_graph(tiny_work):
    from alzgraph.graph.build import build_graph
    return build_graph(*[json.loads((tiny_work / f"{n}.json").read_text(encoding="utf-8"))
                         for n in ("opentargets", "string", "reactome", "pubmed_counts")])


def test_gene_scores_keys(tiny_work):
    from alzgraph.graph.build import ppi_graph
    from alzgraph.ranking.methods import gene_scores
    G = _tiny_graph(tiny_work)
    H = ppi_graph(G)
    seeds = {n for n in H.nodes if G.nodes[n]["is_seed"]}
    gs = gene_scores(H, seeds)
    assert set(gs) == {"rwr", "rwr_degnorm", "sp", "aa", "degree"}
    for scores in gs.values():
        assert set(scores) == set(H.nodes)


def test_evaluate_runs_on_tiny(tiny_work):
    from alzgraph.ranking.analyze import analyze
    A = analyze(_tiny_graph(tiny_work))
    assert set(A.summary["gene_auroc"]) == {"rwr", "rwr_degnorm", "sp", "aa", "degree"}
    assert A.summary["info"]["seeds"] == len(A.seeds)


def test_analyze_without_seeds_raises(tiny_work):
    from alzgraph.ranking.analyze import analyze
    G = _tiny_graph(tiny_work)
    for n in G.nodes:
        G.nodes[n]["is_seed"] = False
    with pytest.raises(ValueError):
        analyze(G)
