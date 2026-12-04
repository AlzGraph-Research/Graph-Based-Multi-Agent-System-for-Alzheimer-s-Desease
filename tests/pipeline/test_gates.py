import dataclasses

import pytest

from alzgraph.graph.build import build_graph
from alzgraph.io import read_json
from alzgraph.pipeline.gates import sufficiency
from alzgraph.ranking.analyze import analyze

NAMES = ["enough_seeds", "ppi_density", "pathway_coverage", "literature_coverage"]


@pytest.fixture
def tiny(tiny_work):
    sources = {n: read_json(tiny_work / f"{n}.json")
               for n in ("opentargets", "string", "reactome", "pubmed_counts", "pubmed_evidence")}
    G = build_graph(sources["opentargets"], sources["string"], sources["reactome"],
                    sources["pubmed_counts"])
    return sources, G, analyze(G)


def _by_name(reports):
    return {r.name: r for r in reports}


def test_sufficiency_flags_low_seed_count(tiny):
    sources, G, A = tiny
    few = dataclasses.replace(A, seeds=set(sorted(A.seeds)[:3]))
    r = _by_name(sufficiency(sources, G, few))["enough_seeds"]
    assert not r.passed
    assert r.metrics["seeds"] == 3
    assert r.metrics["suggest"] == "opentargets"
    assert "3" in r.message


def test_gates_pass_on_tiny_kb(tiny):
    reports = sufficiency(*tiny)
    assert [r.name for r in reports] == NAMES
    by = _by_name(reports)
    assert by["enough_seeds"].passed and by["enough_seeds"].metrics["seeds"] == 12
    assert by["ppi_density"].passed
    assert by["ppi_density"].metrics["median_degree"] == 2
    assert by["pathway_coverage"].passed
    assert by["pathway_coverage"].metrics["coverage"] == pytest.approx(13 / 20)
    expected = {"enough_seeds": "opentargets", "ppi_density": "string",
                "pathway_coverage": "pathways", "literature_coverage": "pubmed"}
    assert {r.name: r.metrics["suggest"] for r in reports} == expected
    assert all(r.message for r in reports)


def test_literature_coverage_fails_without_papers(tiny):
    sources, G, A = tiny
    r = _by_name(sufficiency(sources, G, A))["literature_coverage"]
    # tiny evidence only has papers for P0 among the candidates
    assert not r.passed
    assert r.metrics["suggest"] == "pubmed"
    assert "P0" not in r.flagged and set(r.flagged) == set(A.top_genes[:10]) - {"P0"}


def test_sparse_ppi_and_low_pathway_coverage_fail(tiny):
    sources, G, A = tiny
    sources = {**sources, "pubmed_evidence": {g: {"papers": [{"pmid": "1"}], "total_papers": 1}
                                              for g in A.top_genes}}
    H = A.H.copy()
    for g in [n for n in H if n not in A.seeds]:
        for nb in list(H[g])[1:]:
            H.remove_edge(g, nb)
    thin = dataclasses.replace(A, H=H, members={"R-HSA-2": A.members["R-HSA-2"]})
    by = _by_name(sufficiency(sources, G, thin))
    assert not by["ppi_density"].passed and by["ppi_density"].metrics["median_degree"] == 1
    assert not by["pathway_coverage"].passed
    assert by["literature_coverage"].passed
