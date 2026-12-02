import json
import zipfile

import networkx as nx
import pytest

from alzgraph.graph.build import build_graph
from alzgraph.io import write_json
from alzgraph.ranking.analyze import analyze
from alzgraph.snapshot import SnapshotError, export_snapshot, load_snapshot

DID = "MONDO_TEST"
ABSTRACT = "Amyloid \u2019 \u03b1 \u03b2 plaques in AD."
SEEDS = [f"S{i}" for i in range(12)]
PARTNERS = [f"P{i}" for i in range(8)]


def _head(source):
    return {"source": source, "retrieved_at": "2026-12-02T08:00:00+00:00",
            "disease": {"id": DID, "name": "Test disease"}}


@pytest.fixture
def work(tmp_path):
    w = tmp_path / DID
    sid = {g: f"9606.ENSP{i:05d}" for i, g in enumerate(SEEDS + PARTNERS)}
    ot = {**_head("opentargets"), "total_associations": 12, "records": [
        {"gene_id": f"ENSG{i:05d}", "symbol": g, "name": g.lower(), "score": 0.6 + i * 0.01,
         "datasource_scores": {"eva": 0.5}} for i, g in enumerate(SEEDS)]}
    nodes = [{"string_id": sid[g], "symbol": g, "is_seed": g in SEEDS,
              "gene_id": f"ENSG{i:05d}" if g in SEEDS else None}
             for i, g in enumerate(SEEDS + PARTNERS)]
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
                      for k, v in pw.items() for g in v],
          "genes_without_pathways": []}
    pm = {**_head("pubmed"), "n_disease_papers": 1000, "records": [
        {"symbol": g, "gene_id": None, "n_cooccurrence": 3, "n_gene_total": 50}
        for g in SEEDS + PARTNERS]}
    for name, d in [("opentargets", ot), ("string", st), ("reactome", rc),
                    ("pubmed_counts", pm)]:
        write_json(w / f"{name}.json", d)
    write_json(w / "pubmed_evidence.json", {"P0": {"total_papers": 1, "n_gene_total": 50,
               "papers": [{"pmid": "1", "title": "t", "abstract": ABSTRACT}]}})
    return w


def _rebuild(zpath, replace):
    with zipfile.ZipFile(zpath) as z:
        items = {n: z.read(n) for n in z.namelist()}
    items.update(replace)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in items.items():
            z.writestr(n, b)


def test_snapshot_roundtrip(work, tmp_path):
    z = export_snapshot(work, tmp_path / "out")
    assert z.name == f"snapshot-{DID}-2026-12-02.zip"
    snap = load_snapshot(z)
    G = build_graph(*[json.loads((work / f"{n}.json").read_text(encoding="utf-8"))
                      for n in ("opentargets", "string", "reactome", "pubmed_counts")])
    assert snap.graph.number_of_nodes() == G.number_of_nodes()
    assert snap.graph.number_of_edges() == G.number_of_edges()
    assert snap.graph.nodes["S3"]["ot_score"] == G.nodes["S3"]["ot_score"]
    u, v = next((u, v) for u, v, d in G.edges(data=True) if d["edge_type"] == "ppi")
    assert snap.graph.edges[u, v]["channel_scores"] == G.edges[u, v]["channel_scores"]
    assert snap.graph.graph["disease_id"] == DID
    assert snap.analysis["top_genes"] == analyze(G).top_genes
    assert snap.manifest["format"] == 1
    assert snap.manifest["counts"]["seeds"] == 12
    assert snap.manifest["counts"]["pathways"] == 2
    assert "manifest.json" not in snap.manifest["files"]
    assert set(snap.analysis["gene_scores"]) == {"rwr", "rwr_degnorm", "sp", "aa", "degree"}
    assert snap.hypotheses == {}


def test_snapshot_roundtrip_keeps_unicode(work, tmp_path):
    snap = load_snapshot(export_snapshot(work, tmp_path / "out"))
    assert snap.evidence["P0"]["papers"][0]["abstract"] == ABSTRACT


def test_load_rejects_tampered_file(work, tmp_path):
    z = export_snapshot(work, tmp_path / "out")
    _rebuild(z, {"analysis.json": b'{"top_genes": []}'})
    with pytest.raises(SnapshotError, match="analysis.json"):
        load_snapshot(z)


def test_load_rejects_unknown_format(work, tmp_path):
    z = export_snapshot(work, tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        m = json.loads(zf.read("manifest.json"))
    m["format"] = 2
    _rebuild(z, {"manifest.json": json.dumps(m).encode("utf-8")})
    with pytest.raises(SnapshotError):
        load_snapshot(z)


def test_export_requires_sources(work, tmp_path):
    (work / "string.json").unlink()
    with pytest.raises(SnapshotError, match="string.json"):
        export_snapshot(work, tmp_path / "out")


def test_load_rejects_missing_file(work, tmp_path):
    z = export_snapshot(work, tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        items = {n: zf.read(n) for n in zf.namelist() if n != "graph.json"}
    with zipfile.ZipFile(z, "w") as zf:
        for n, b in items.items():
            zf.writestr(n, b)
    with pytest.raises(SnapshotError, match="graph.json"):
        load_snapshot(z)
