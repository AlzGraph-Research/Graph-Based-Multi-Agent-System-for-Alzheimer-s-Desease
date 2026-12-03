import pytest

from alzgraph.app import queries as q


def test_overview_counts(tiny_kb):
    o = q.overview(tiny_kb)
    assert o["counts"]["seeds"] == 12
    assert o["counts"]["pathways"] == 2
    assert o["counts"]["papers"] == 2
    assert o["retrieved_at"].startswith("2026-12-02")


def test_gene_evaluation_includes_degree_baseline(tiny_kb):
    rows = q.gene_evaluation(tiny_kb)
    assert "degree" in {r["method"] for r in rows}
    aurocs = [r["auroc"] for r in rows]
    assert aurocs == sorted(aurocs, reverse=True)


def test_gene_table_only_novel_and_ranked(tiny_kb):
    rows = q.gene_table(tiny_kb)["rows"]
    assert rows and not any(r["gene"].startswith("S") for r in rows)
    scores = [r["score"] for r in rows]
    assert scores == sorted(scores, reverse=True)
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))


def test_gene_table_unknown_method(tiny_kb):
    with pytest.raises(ValueError):
        q.gene_table(tiny_kb, method="nope")


def test_gene_table_keyword_without_match_is_empty(tiny_kb):
    r = q.gene_table(tiny_kb, keywords=["zzz"])
    assert r["rows"] == [] and "zzz" in r["empty_reason"]


def test_gene_table_hide_hubs(tiny_kb):
    assert not any(r["hub"] for r in q.gene_table(tiny_kb, hide_hubs=True)["rows"])


def test_pathway_table_q_values(tiny_kb):
    rows = q.pathway_table(tiny_kb)["rows"]
    assert rows
    for r in rows:
        assert r["p_value"] <= r["q_value"] <= 1


def test_gene_detail_case_and_space_insensitive(tiny_kb):
    d = q.gene_detail(tiny_kb, " p0 ")
    assert d["gene"] == "P0"
    assert d["papers"][0]["pmid"] == "1"


def test_gene_detail_gene_outside_ppi(tiny_kb):
    assert q.gene_detail(tiny_kb, "Q0")["seed_paths"] == []


def test_gene_detail_unknown(tiny_kb):
    assert q.gene_detail(tiny_kb, "nope") is None


def test_pathway_detail(tiny_kb):
    d = q.pathway_detail(tiny_kb, "R-HSA-1")
    assert d["seeds"] == [f"S{i}" for i in range(5)]
    assert {"P0", "P1"} <= {n["gene"] for n in d["novel"]}


def test_subgraph_cap_and_attrs(tiny_kb):
    g = q.subgraph(tiny_kb, "S0", max_nodes=5)
    assert 0 < g.number_of_nodes() <= 5
    for _, d in g.nodes(data=True):
        assert {"node_type", "label", "is_seed", "novel"} <= set(d)


def test_subgraph_unknown_center(tiny_kb):
    assert q.subgraph(tiny_kb, "nope").number_of_nodes() == 0
