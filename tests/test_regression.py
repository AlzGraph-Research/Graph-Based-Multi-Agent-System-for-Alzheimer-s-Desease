import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / "tests" / "fixtures" / "expected_MONDO_0004975.json"


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def assert_matches_expected(got):
    exp = _read(EXPECTED)
    assert got["best_gene"] == exp["best_gene"] and got["best_pw"] == exp["best_pw"]
    assert got["top_genes"] == exp["top_genes"]
    assert got["top_pathways"] == exp["top_pathways"]
    for metric, methods in exp["evaluation"].items():
        if metric == "info":
            continue
        for m, s in methods.items():
            # Tie-breaking depends on hash order (varies with PYTHONHASHSEED); observed drift ~2e-5.
            assert got["evaluation"][metric][m]["mean"] == pytest.approx(s["mean"], abs=1e-3)


@pytest.mark.regression
def test_package_reproduces_teammate_results(alz_cache):
    from alzgraph.graph.build import build_graph
    from alzgraph.ranking.analyze import analyze

    G = build_graph(_read(alz_cache / "opentargets.json"), _read(alz_cache / "string.json"),
                    _read(alz_cache / "reactome.json"), _read(alz_cache / "pubmed_counts.json"))
    a = analyze(G)
    assert_matches_expected({
        "evaluation": a.summary,
        "best_gene": a.best_gene,
        "best_pw": a.best_pw,
        "top_genes": a.top_genes,
        "top_pathways": a.top_pw,
    })
