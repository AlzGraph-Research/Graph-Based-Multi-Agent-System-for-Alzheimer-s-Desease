import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "legacy" / "pipeline.py"
EXPECTED = ROOT / "tests" / "fixtures" / "expected_MONDO_0004975.json"


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run_legacy_analysis(cache_dir):
    """Replay the analysis part of legacy main() on cached JSON inputs."""
    spec = importlib.util.spec_from_file_location("legacy_pipeline", LEGACY)
    p = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p)

    cache_dir = Path(cache_dir)
    ot = _read(cache_dir / "opentargets.json")
    st = _read(cache_dir / "string.json")
    rc = _read(cache_dir / "reactome.json")
    pm = _read(cache_dir / "pubmed_counts.json")

    G = p.build_graph(ot, st, rc, pm)
    H = p.ppi_graph(G)
    seeds = {n for n in H.nodes if G.nodes[n]["is_seed"]}
    universe = set(H.nodes)
    members = p.pathway_members(G, universe)
    known_nonseed = {n for n in H.nodes if n not in seeds and p.ot_score(G, n) >= p.NOVEL_BELOW}
    summary = p.evaluate(H, members, seeds, known_nonseed)
    best_gene = p.best_method(summary.get("gene_auroc", {}), p.GRAPH_GENE_METHODS, "rwr")
    best_pw = p.best_method(summary.get("pw_auroc", {}), p.GRAPH_PATHWAY_METHODS, "rwr_sqrt")
    gs = p.gene_scores(H, seeds)
    ps = p.pathway_scores(members, gs, seeds, universe)
    novel = [n for n in H.nodes if n not in seeds and p.ot_score(G, n) < p.NOVEL_BELOW]
    top_genes = sorted(novel, key=lambda n: gs[best_gene][n], reverse=True)[:p.TOP_GENES]
    top_pw = sorted(members, key=lambda pw: ps[best_pw][pw], reverse=True)[:p.TOP_PATHWAYS]
    return {
        "evaluation": summary,
        "best_gene": best_gene,
        "best_pw": best_pw,
        "top_genes": top_genes,
        "top_pathways": top_pw,
    }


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
def test_legacy_reproduces_teammate_results(alz_cache):
    assert_matches_expected(run_legacy_analysis(alz_cache))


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
