import pytest

from alzgraph.agents.kb import KnowledgeBase, load_kb
from alzgraph.ranking.analyze import analyze
from alzgraph.snapshot import SnapshotError, export_snapshot, load_snapshot


def test_analyze_with_summary_skips_evaluate(tiny_kb, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("evaluate must not run")
    monkeypatch.setattr("alzgraph.ranking.analyze.evaluate", boom)
    s = tiny_kb.A.summary
    assert analyze(tiny_kb.G, summary=s).summary is s


def test_kb_from_snapshot(tiny_work, tiny_kb, tmp_path):
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "again"))
    assert tiny_kb.A.top_genes == snap.analysis["top_genes"]
    assert tiny_kb.disease_name == "Test disease"
    assert tiny_kb.disease_id == "MONDO_TEST"


def test_kb_detects_drift(tiny_work, tmp_path):
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "out"))
    snap.analysis["top_genes"] = list(reversed(snap.analysis["top_genes"])) + ["X"]
    with pytest.raises(SnapshotError, match="drift"):
        KnowledgeBase.from_snapshot(snap)


def test_load_kb_missing_file_explains(tmp_path):
    with pytest.raises(FileNotFoundError, match="alzgraph.snapshot export"):
        load_kb(tmp_path / "nope.zip")


def test_load_kb_uses_env(tiny_work, tmp_path, monkeypatch):
    z = export_snapshot(tiny_work, tmp_path / "out")
    monkeypatch.setenv("ALZGRAPH_SNAPSHOT", str(z))
    assert load_kb().disease_id == "MONDO_TEST"


@pytest.mark.regression
def test_real_kb_matches_release(real_kb):
    assert real_kb.A.top_genes[:3] == ["PRKACA", "SRC", "DLG4"]


def test_kb_reads_the_disease_query_of_its_snapshot(tiny_work, tmp_path):
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "q"))
    assert KnowledgeBase.from_snapshot(snap).disease_query == ""
    snap.sources["pubmed_counts"]["disease_query"] = '"Test disease"[Title/Abstract]'
    assert KnowledgeBase.from_snapshot(snap).disease_query == '"Test disease"[Title/Abstract]'
