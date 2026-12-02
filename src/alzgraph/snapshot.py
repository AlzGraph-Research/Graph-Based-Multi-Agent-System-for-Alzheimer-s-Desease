"""Frozen, checksummed data snapshot: export from a work dir, load read-only from a zip."""
import argparse
import hashlib
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

import networkx as nx

from alzgraph.config import data_dir
from alzgraph.graph.build import build_graph
from alzgraph.io import now_utc
from alzgraph.ranking.analyze import analyze

FORMAT = 1
SOURCES = ["opentargets", "string", "reactome", "pubmed_counts"]
OPTIONAL = ["pubmed_evidence", "hypotheses"]


class SnapshotError(Exception):
    pass


@dataclass
class Snapshot:
    manifest: dict
    graph: nx.Graph
    analysis: dict
    evidence: dict
    hypotheses: dict


def _jsonable(x):
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (set, frozenset)):
        return sorted(_jsonable(v) for v in x)
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    return x


def _dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")


def export_snapshot(work, out_dir):
    work, out_dir = Path(work), Path(out_dir)
    for name in SOURCES:
        if not (work / f"{name}.json").exists():
            raise SnapshotError(f"missing source file: {name}.json in {work}")
    raw = {n: (work / f"{n}.json").read_bytes() for n in SOURCES}
    for n in OPTIONAL:
        if (work / f"{n}.json").exists():
            raw[n] = (work / f"{n}.json").read_bytes()
    src = {n: json.loads(raw[n].decode("utf-8")) for n in SOURCES}
    ot = src["opentargets"]

    G = build_graph(src["opentargets"], src["string"], src["reactome"], src["pubmed_counts"])
    A = analyze(G)
    analysis = _jsonable({
        "summary": A.summary, "best_gene": A.best_gene, "best_pw": A.best_pw,
        "top_genes": A.top_genes, "top_pw": A.top_pw, "rank_dn": A.rank_dn,
        "gene_scores": A.gs, "pathway_scores": A.ps, "enrichment": A.enr,
    })

    files = {f"{n}.json": b for n, b in raw.items()}
    files["graph.json"] = _dumps(nx.node_link_data(G, edges="edges"))
    files["analysis.json"] = _dumps(analysis)

    disease_id = ot["disease"]["id"]
    retrieved_at = ot["retrieved_at"]
    manifest = {
        "format": FORMAT, "disease_id": disease_id, "disease_name": ot["disease"]["name"],
        "retrieved_at": retrieved_at, "created_at": now_utc(),
        "files": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()},
        "counts": {"nodes": G.number_of_nodes(), "edges": G.number_of_edges(),
                   "seeds": len(A.seeds),
                   "pathways": sum(d["node_type"] == "pathway" for _, d in G.nodes(data=True))},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"snapshot-{disease_id}-{retrieved_at[:10]}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", _dumps(manifest))
        for n, b in files.items():
            z.writestr(n, b)
    return path


def load_snapshot(path):
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "manifest.json" not in names:
            raise SnapshotError("manifest.json is missing from the snapshot")
        manifest = json.loads(z.read("manifest.json").decode("utf-8"))
        if manifest.get("format") != FORMAT:
            raise SnapshotError(f"manifest.json: unsupported snapshot format "
                                f"{manifest.get('format')!r} (expected {FORMAT})")
        data = {}
        for name, sha in manifest["files"].items():
            if name not in names:
                raise SnapshotError(f"{name} is listed in the manifest but missing from the zip")
            b = z.read(name)
            if hashlib.sha256(b).hexdigest() != sha:
                raise SnapshotError(f"{name} does not match its checksum in the manifest")
            data[name] = json.loads(b.decode("utf-8"))
    for name in ("graph.json", "analysis.json"):
        if name not in data:
            raise SnapshotError(f"{name} is not listed in the manifest")
    return Snapshot(manifest=manifest,
                    graph=nx.node_link_graph(data["graph.json"], edges="edges"),
                    analysis=data["analysis.json"],
                    evidence=data.get("pubmed_evidence.json", {}),
                    hypotheses=data.get("hypotheses.json", {}))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="alzgraph.snapshot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="write a snapshot zip from the local cache")
    ex.add_argument("--disease-id", required=True)
    ex.add_argument("--out", default="dist")
    args = ap.parse_args(argv)
    path = export_snapshot(data_dir() / args.disease_id, Path(args.out))
    print(path)
    print(json.dumps(load_snapshot(path).manifest["counts"]))


if __name__ == "__main__":
    main()
