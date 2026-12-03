import json

import pytest

from alzgraph.agents.tools import (TOOLS, explain_gene, find_candidates, pathway_info,
                                   paths_between, resolve_gene, search_pathways)


def test_resolve_gene_case_and_unknown(tiny_kb):
    assert resolve_gene(tiny_kb, " s3 ") == "S3"
    assert resolve_gene(tiny_kb, "FOO1") is None
    assert resolve_gene(tiny_kb, "R-HSA-1") is None
    assert explain_gene(tiny_kb, "FOO1") == {"error": "gene FOO1 is not in the graph"}


def test_find_candidates_default_matches_analysis(tiny_kb):
    got = [c["gene"] for c in find_candidates(tiny_kb)["candidates"]]
    assert got == tiny_kb.A.top_genes[:10]


def test_find_candidates_topic_filters_and_empty(tiny_kb):
    r = find_candidates(tiny_kb, ["pathway r-hsa-1"])
    assert r["matched_pathways"]
    members = set().union(*(tiny_kb.A.members[p["id"]] for p in r["matched_pathways"]))
    assert all(c["gene"] in members for c in r["candidates"])
    r = find_candidates(tiny_kb, ["zzz"])
    assert r["candidates"] == [] and r["empty_reason"].startswith("no pathway matched")
    assert find_candidates(tiny_kb, ["  "])["candidates"]
    assert "error" in find_candidates(tiny_kb, method="nope")


def test_exclude_hubs(tiny_kb):
    r = find_candidates(tiny_kb, exclude_hubs=True)
    assert not any(c["is_hub"] for c in r["candidates"])


def test_paths_avoid_disease_hub(tiny_kb):
    r = paths_between(tiny_kb, "S0", "S6")
    assert r["paths"]
    assert all(n["id"] != tiny_kb.disease_id for p in r["paths"] for n in p)
    assert all(len(e) == len(p) - 1 for p, e in zip(r["paths"], r["edges"]))
    r = paths_between(tiny_kb, "s0", tiny_kb.disease_id)
    assert r["paths"] and all(p[-1]["id"] == tiny_kb.disease_id for p in r["paths"])
    assert paths_between(tiny_kb, "S0", "zz") == {"error": "unknown node zz"}


def test_explain_and_pathway_info(tiny_kb):
    e = explain_gene(tiny_kb, "p0")
    assert e["gene"] == "P0" and e["role"] in {"candidate", "known", "other"}
    assert set(e["rank"]) == set(tiny_kb.A.gs)
    assert e["pathways"] and e["papers"] == [{"pmid": "1", "year": None, "title": "t"}]
    assert explain_gene(tiny_kb, "S1")["role"] == "seed"
    p = pathway_info(tiny_kb, "R-HSA-1")
    assert p["n_genes"] == 7 and p["rank"] >= 1
    assert pathway_info(tiny_kb, "S1") == {"error": "unknown pathway S1"}
    assert [x["id"] for x in search_pathways(tiny_kb, ["pathway"])["pathways"]][0] == "R-HSA-1"


def test_tool_results_are_json(tiny_kb):
    assert set(TOOLS) == {"search_pathways", "find_candidates", "explain_gene",
                          "paths_between", "pathway_info"}
    outs = [search_pathways(tiny_kb, ["pathway"]), find_candidates(tiny_kb, ["pathway"]),
            explain_gene(tiny_kb, "P0"), explain_gene(tiny_kb, "S1"),
            paths_between(tiny_kb, "S0", "S6"), pathway_info(tiny_kb, "R-HSA-2")]
    for o in outs:
        json.dumps(o)


@pytest.mark.regression
def test_real_tools_smoke(real_kb):
    r = find_candidates(real_kb, ["inflammat", "interleukin"])
    assert r["matched_pathways"]
    assert explain_gene(real_kb, "src")["role"] == "candidate"
    json.dumps(r)


def test_resolve_gene_uses_index(tiny_kb):
    from alzgraph.agents.tools import resolve_gene
    first = resolve_gene(tiny_kb, "p3")
    assert first is not None
    assert "_gene_index" in tiny_kb.G.graph
    assert resolve_gene(tiny_kb, "P3") == first
