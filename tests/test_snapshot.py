import json
import zipfile

import pytest

from alzgraph.graph.build import build_graph
from alzgraph.io import write_json
from alzgraph.ranking.analyze import analyze
from alzgraph.snapshot import SnapshotError, export_snapshot, load_snapshot

from tests.conftest import ABSTRACT, DID, tiny_kegg


def _rebuild(zpath, replace):
    with zipfile.ZipFile(zpath) as z:
        items = {n: z.read(n) for n in z.namelist()}
    items.update(replace)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in items.items():
            z.writestr(n, b)


def test_snapshot_roundtrip(tiny_work, tmp_path):
    z = export_snapshot(tiny_work, tmp_path / "out")
    assert z.name == f"snapshot-{DID}-2026-12-02.zip"
    snap = load_snapshot(z)
    G = build_graph(*[json.loads((tiny_work / f"{n}.json").read_text(encoding="utf-8"))
                      for n in ("opentargets", "string", "reactome", "pubmed_counts")])
    assert snap.graph.number_of_nodes() == G.number_of_nodes()
    assert snap.graph.number_of_edges() == G.number_of_edges()
    assert snap.graph.nodes["S3"]["ot_score"] == G.nodes["S3"]["ot_score"]
    u, v = next((u, v) for u, v, d in G.edges(data=True) if d["edge_type"] == "ppi")
    assert snap.graph.edges[u, v]["channel_scores"] == G.edges[u, v]["channel_scores"]
    assert snap.graph.graph["disease_id"] == DID
    assert snap.analysis["top_genes"] == analyze(G).top_genes
    assert snap.manifest["format"] == 2
    assert snap.manifest["counts"]["seeds"] == 12
    assert snap.manifest["counts"]["pathways"] == 2
    assert "manifest.json" not in snap.manifest["files"]
    assert set(snap.analysis["gene_scores"]) == {"rwr", "rwr_degnorm", "sp", "aa", "degree"}
    assert snap.hypotheses == {}


def test_snapshot_roundtrip_keeps_unicode(tiny_work, tmp_path):
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "out"))
    assert snap.evidence["P0"]["papers"][0]["abstract"] == ABSTRACT


def test_load_rejects_tampered_file(tiny_work, tmp_path):
    z = export_snapshot(tiny_work, tmp_path / "out")
    _rebuild(z, {"analysis.json": b'{"top_genes": []}'})
    with pytest.raises(SnapshotError, match="analysis.json"):
        load_snapshot(z)


def test_load_rejects_unknown_format(tiny_work, tmp_path):
    z = export_snapshot(tiny_work, tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        m = json.loads(zf.read("manifest.json"))
    m["format"] = 99
    _rebuild(z, {"manifest.json": json.dumps(m).encode("utf-8")})
    with pytest.raises(SnapshotError):
        load_snapshot(z)


def test_export_requires_sources(tiny_work, tmp_path):
    (tiny_work / "string.json").unlink()
    with pytest.raises(SnapshotError, match="string.json"):
        export_snapshot(tiny_work, tmp_path / "out")


def test_load_rejects_missing_file(tiny_work, tmp_path):
    z = export_snapshot(tiny_work, tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        items = {n: zf.read(n) for n in zf.namelist() if n != "graph.json"}
    with zipfile.ZipFile(z, "w") as zf:
        for n, b in items.items():
            zf.writestr(n, b)
    with pytest.raises(SnapshotError, match="graph.json"):
        load_snapshot(z)


def _zip_with(path, items):
    with zipfile.ZipFile(path, "w") as z:
        for n, b in items.items():
            z.writestr(n, b)
    return path


def test_load_snapshot_not_a_zip(tmp_path):
    p = tmp_path / "x.zip"
    p.write_text("hello")
    with pytest.raises(SnapshotError):
        load_snapshot(p)


def test_load_snapshot_bad_json_manifest(tmp_path):
    p = _zip_with(tmp_path / "x.zip", {"manifest.json": b"{not json"})
    with pytest.raises(SnapshotError):
        load_snapshot(p)


def test_load_snapshot_manifest_without_files(tmp_path):
    from alzgraph.snapshot import FORMAT
    p = _zip_with(tmp_path / "x.zip", {"manifest.json": json.dumps({"format": FORMAT}).encode()})
    with pytest.raises(SnapshotError):
        load_snapshot(p)


def test_load_snapshot_entry_too_large(tiny_work, tmp_path, monkeypatch):
    from alzgraph import snapshot
    z = export_snapshot(tiny_work, tmp_path / "out")
    monkeypatch.setattr(snapshot, "MAX_ENTRY_BYTES", 10)
    with pytest.raises(SnapshotError, match="too large"):
        load_snapshot(z)


def test_load_snapshot_corrupt_deflate_body(tiny_work, tmp_path):
    z = export_snapshot(tiny_work, tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        info = zf.getinfo("graph.json")
        offset = info.header_offset + 30 + len(info.filename) + len(info.extra)
    raw = bytearray(z.read_bytes())
    for i in range(offset, offset + 16):
        raw[i] = 0xFF
    z.write_bytes(bytes(raw))
    with pytest.raises(SnapshotError):
        load_snapshot(z)


def test_snapshot_format1_still_loads(tiny_work, tmp_path, monkeypatch):
    from alzgraph import snapshot
    monkeypatch.setattr(snapshot, "FORMAT", 1)
    z = export_snapshot(tiny_work, tmp_path / "out")
    monkeypatch.undo()
    assert snapshot.FORMAT == 2
    snap = load_snapshot(z)
    assert snap.manifest["format"] == 1
    assert snap.manifest["counts"]["pathways"] == 2
    assert "kegg" not in snap.sources


def test_snapshot_roundtrip_with_kegg(tiny_work, tmp_path):
    write_json(tiny_work / "kegg.json", tiny_kegg())
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "out", with_kegg=True))
    assert snap.sources["kegg"] == tiny_kegg()
    assert "kegg.json" in snap.manifest["files"]
    assert snap.graph.nodes["hsa04010"]["source"] == "kegg"
    assert snap.graph.nodes["R-HSA-1"]["source"] == "reactome"
    assert snap.manifest["counts"]["pathways"] == 4
    assert "hsa04010" in snap.analysis["enrichment"]


def test_release_export_leaves_kegg_out(tiny_work, tmp_path, monkeypatch):
    from alzgraph import snapshot
    write_json(tiny_work / "kegg.json", tiny_kegg())
    monkeypatch.setenv("ALZGRAPH_DATA_DIR", str(tiny_work.parent))
    snapshot.main(["export", "--disease-id", DID, "--out", str(tmp_path / "out")])
    snap = load_snapshot(next((tmp_path / "out").glob("*.zip")))
    assert "kegg" not in snap.sources and "kegg.json" not in snap.manifest["files"]
    assert not any(d.get("source") == "kegg" for _, d in snap.graph.nodes(data=True))


def test_export_leaves_kegg_out_by_default(tiny_work, tmp_path):
    write_json(tiny_work / "kegg.json", tiny_kegg())
    snap = load_snapshot(export_snapshot(tiny_work, tmp_path / "out"))
    assert "kegg" not in snap.sources and "hsa04010" not in snap.graph
