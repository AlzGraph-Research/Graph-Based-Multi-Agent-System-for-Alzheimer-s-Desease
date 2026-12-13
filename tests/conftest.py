from pathlib import Path

import pytest

from alzgraph.agents.kb import KnowledgeBase
from alzgraph.io import write_json
from alzgraph.snapshot import export_snapshot, load_snapshot

ALZ_CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "MONDO_0004975"


@pytest.fixture(autouse=True)
def no_disease_synonyms(request, monkeypatch):
    if request.node.get_closest_marker("network") is None:
        from alzgraph.sources import opentargets
        monkeypatch.setattr(opentargets, "disease_synonyms", lambda efo_id: ([], []))


@pytest.fixture
def alz_cache():
    if not (ALZ_CACHE / "opentargets.json").exists():
        pytest.skip(f"Alzheimer cache not found at {ALZ_CACHE}")
    return ALZ_CACHE


DID = "MONDO_TEST"
ABSTRACT = "Amyloid \u2019 \u03b1 \u03b2 plaques in AD."
SEEDS = [f"S{i}" for i in range(12)]
PARTNERS = [f"P{i}" for i in range(8)]
LONE = "Q0"  # in STRING's node list but with no interactions: in G, not in the PPI graph H


def _head(source):
    return {"source": source, "retrieved_at": "2026-12-02T08:00:00+00:00",
            "disease": {"id": DID, "name": "Test disease"}}


@pytest.fixture
def tiny_work(tmp_path):
    w = tmp_path / DID
    sid = {g: f"9606.ENSP{i:05d}" for i, g in enumerate(SEEDS + PARTNERS + [LONE])}
    ot = {**_head("opentargets"), "total_associations": 12, "records": [
        {"gene_id": f"ENSG{i:05d}", "symbol": g, "name": g.lower(), "score": 0.6 + i * 0.01,
         "datasource_scores": {"eva": 0.5}} for i, g in enumerate(SEEDS)]}
    nodes = [{"string_id": sid[g], "symbol": g, "is_seed": g in SEEDS,
              "gene_id": f"ENSG{i:05d}" if g in SEEDS else None}
             for i, g in enumerate(SEEDS + PARTNERS + [LONE])]
    pairs = [(SEEDS[i], SEEDS[(i + 1) % 12]) for i in range(12)]
    pairs += [(SEEDS[i], SEEDS[(i + 3) % 12]) for i in range(0, 12, 2)]
    pairs += [(p, SEEDS[i % 12]) for i, p in enumerate(PARTNERS)]
    pairs += [(p, SEEDS[(i + 5) % 12]) for i, p in enumerate(PARTNERS)]
    ch = {"neighborhood": 0.0, "experiments": 0.9, "textmining": 0.4}
    st = {**_head("string"), "nodes": nodes, "records": [
        {"string_id_a": sid[a], "string_id_b": sid[b], "symbol_a": a, "symbol_b": b,
         "score": 0.8, "channel_scores": ch} for a, b in pairs]}
    pw = {"R-HSA-1": SEEDS[:5] + ["P0", "P1"], "R-HSA-2": SEEDS[5:10] + ["P2"]}
    rc = {**_head("reactome"),
          "pathways": [{"pathway_id": k, "name": f"Pathway {k}", "in_disease": True,
                        "n_genes": len(v)} for k, v in pw.items()],
          "records": [{"symbol": g, "gene_id": None, "pathway_id": k, "pathway_name": k}
                      for k, v in pw.items() for g in v]
                     + [{"symbol": LONE, "gene_id": None, "pathway_id": "R-HSA-1",
                         "pathway_name": "R-HSA-1"}],
          "genes_without_pathways": []}
    pm = {**_head("pubmed"), "n_disease_papers": 1000, "records": [
        {"symbol": g, "gene_id": None, "n_cooccurrence": 3, "n_gene_total": 50}
        for g in SEEDS + PARTNERS + [LONE]]}
    for name, d in [("opentargets", ot), ("string", st), ("reactome", rc),
                    ("pubmed_counts", pm)]:
        write_json(w / f"{name}.json", d)
    write_json(w / "pubmed_evidence.json", {"P0": {"total_papers": 1, "n_gene_total": 50,
               "papers": [{"pmid": "1", "title": "t", "abstract": ABSTRACT}]},
               LONE: {"total_papers": 1, "n_gene_total": 50,
                      "papers": [{"pmid": "2", "title": "lone", "abstract": "Q0 in AD."}]}})
    return w


def tiny_kegg() -> dict:
    """A KEGG step output for tiny_work: one pathway with 4 network genes, one too small to
    rank, one excluded global map and one excluded Human Diseases map."""
    pw = {"hsa04010": SEEDS[10:12] + ["P3", "P4"], "hsa04020": ["P5", "P6"]}
    return {**_head("kegg"),
            "pathways": [{"pathway_id": k, "name": f"KEGG {k}", "category": "cellular_and_organismal",
                          "n_genes": len(v)} for k, v in pw.items()],
            "records": [{"symbol": g, "pathway_id": k} for k, v in pw.items() for g in v],
            "excluded": ["hsa01100", "hsa05010"]}


@pytest.fixture
def tiny_kb(tiny_work, tmp_path):
    return KnowledgeBase.from_snapshot(load_snapshot(export_snapshot(tiny_work, tmp_path / "kb")))


REAL_ZIP = Path(__file__).resolve().parents[1] / "dist" / "snapshot-MONDO_0004975-2026-12-02.zip"


@pytest.fixture(scope="session")
def real_kb():
    """Real Alzheimer snapshot; use with tests marked `regression`."""
    if not REAL_ZIP.exists():
        pytest.skip(f"real snapshot not found at {REAL_ZIP}")
    return KnowledgeBase.from_snapshot(load_snapshot(REAL_ZIP))
