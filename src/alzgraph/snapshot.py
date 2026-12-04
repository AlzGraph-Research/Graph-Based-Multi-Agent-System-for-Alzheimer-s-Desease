"""Frozen, checksummed data snapshot: export from a work dir, load read-only from a zip."""
import argparse
import hashlib
import json
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx

from alzgraph.config import data_dir
from alzgraph.graph.build import build_graph
from alzgraph.io import now_utc
from alzgraph.ranking.analyze import analyze

FORMAT = 2               # 2 adds the optional kegg.json; format 1 snapshots still load
READABLE_FORMATS = (1, 2)
MAX_ENTRY_BYTES = 64 * 1024 * 1024
SOURCES = ["opentargets", "string", "reactome", "pubmed_counts"]
OPTIONAL = ["pubmed_evidence", "hypotheses", "kegg"]


class SnapshotError(Exception):
    pass


@dataclass
class Snapshot:
    manifest: dict
    graph: nx.Graph
    analysis: dict
    evidence: dict
    hypotheses: dict
    sources: dict = field(default_factory=dict)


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


def export_snapshot(work, out_dir, G=None, A=None, with_kegg=False):
    """Write a snapshot zip of `work`. G and A may be passed when the caller already built
    the graph and ran the analysis from the same source files (saves a second analysis).
    A kegg.json in `work` is left out unless `with_kegg=True` (only the web platform's
    private store may hold KEGG data; a public release never does)."""
    work, out_dir = Path(work), Path(out_dir)
    for name in SOURCES:
        if not (work / f"{name}.json").exists():
            raise SnapshotError(f"missing source file: {name}.json in {work}")
    raw = {n: (work / f"{n}.json").read_bytes() for n in SOURCES}
    for n in OPTIONAL:
        if (work / f"{n}.json").exists() and (with_kegg or n != "kegg"):
            raw[n] = (work / f"{n}.json").read_bytes()
    src = {n: json.loads(raw[n].decode("utf-8")) for n in raw if n in (*SOURCES, "kegg")}
    ot = src["opentargets"]

    if G is None:
        G = build_graph(src["opentargets"], src["string"], src["reactome"], src["pubmed_counts"],
                        kegg=src.get("kegg"))
    if A is None:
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


def _read_entry(z, name):
    try:
        info = z.getinfo(name)
    except KeyError:
        raise SnapshotError(f"{name} is missing from the zip") from None
    if info.file_size > MAX_ENTRY_BYTES:
        raise SnapshotError(f"{name} is too large ({info.file_size} bytes, "
                            f"limit {MAX_ENTRY_BYTES})")
    try:
        return z.read(name)
    except (RuntimeError, NotImplementedError, zlib.error, EOFError,
            zipfile.BadZipFile, zipfile.LargeZipFile) as e:
        raise SnapshotError(f"{name} cannot be read from the zip: {type(e).__name__}") from None


def load_snapshot(path):
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "manifest.json" not in names:
                raise SnapshotError("manifest.json is missing from the snapshot")
            try:
                manifest = json.loads(_read_entry(z, "manifest.json").decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise SnapshotError(f"manifest.json is not valid JSON: {e}") from None
            if not isinstance(manifest, dict):
                raise SnapshotError("manifest.json must be a JSON object")
            if manifest.get("format") not in READABLE_FORMATS:
                raise SnapshotError(f"manifest.json: unsupported snapshot format "
                                    f"{manifest.get('format')!r} (expected one of "
                                    f"{', '.join(map(str, READABLE_FORMATS))})")
            files = manifest.get("files")
            if not isinstance(files, dict):
                raise SnapshotError("manifest.json has no 'files' table")
            data = {}
            for name, sha in files.items():
                if name not in names:
                    raise SnapshotError(f"{name} is listed in the manifest but missing from the zip")
                b = _read_entry(z, name)
                if hashlib.sha256(b).hexdigest() != sha:
                    raise SnapshotError(f"{name} does not match its checksum in the manifest")
                try:
                    data[name] = json.loads(b.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    raise SnapshotError(f"{name} is not valid JSON: {e}") from None
    except zipfile.BadZipFile as e:
        raise SnapshotError(f"the snapshot is not a valid zip file ({e})") from None
    for name in ("graph.json", "analysis.json"):
        if name not in data:
            raise SnapshotError(f"{name} is not listed in the manifest")
    try:
        graph = nx.node_link_graph(data["graph.json"], edges="edges")
    except (KeyError, TypeError, ValueError, nx.NetworkXException) as e:
        raise SnapshotError(f"graph.json is malformed: {e}") from None
    return Snapshot(manifest=manifest,
                    graph=graph,
                    analysis=data["analysis.json"],
                    evidence=data.get("pubmed_evidence.json", {}),
                    hypotheses=data.get("hypotheses.json", {}),
                    sources={n: data[f"{n}.json"] for n in [*SOURCES, "kegg"]
                             if f"{n}.json" in data})


def main(argv=None):
    ap = argparse.ArgumentParser(prog="alzgraph.snapshot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="write a snapshot zip from the local cache "
                                       "(the public release: never with KEGG data)")
    ex.add_argument("--disease-id", required=True)
    ex.add_argument("--out", default="dist")
    args = ap.parse_args(argv)
    path = export_snapshot(data_dir() / args.disease_id, Path(args.out))
    print(path)
    print(json.dumps(load_snapshot(path).manifest["counts"]))


if __name__ == "__main__":
    main()
