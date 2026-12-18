"""Job files for a collection that runs on another machine.

A payload holds what `collect_version` reads from the store: the queued version's
meta.json and, for a fetch-more, the whole parent version (raw/ source files, snapshot,
carried-forward papers). The result holds the finished version dirs (the version and the
automatic follow-up the Orchestrator may have created), without their events: those were
relayed live while the job ran.

Note on KEGG: a parent version may contain KEGG data. Payloads only travel inside your
private tailnet, to your own devices, and are deleted when the job ends; KEGG data is
never published.
"""
from __future__ import annotations

import io
import shutil
import tarfile
from pathlib import Path, PurePosixPath

from alzgraph.api.store import RunStore, VersionMeta

EVENTS = "events.jsonl"


def _add_dir(tar: tarfile.TarFile, src: Path, arc: str, skip=()) -> None:
    for p in sorted(src.rglob("*")):
        if p.is_file() and p.name not in skip:
            tar.add(p, arcname=f"{arc}/{p.relative_to(src).as_posix()}")


def pack_payload(store: RunStore, disease_id: str, version: int) -> bytes:
    meta = store.get(disease_id, version)
    if meta is None:
        raise ValueError(f"no version {version} of {disease_id}")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        if meta.parent is not None:
            _add_dir(tar, store.version_dir(disease_id, meta.parent),
                     f"runs/{disease_id}/v{meta.parent}", skip=(EVENTS,))
        tar.add(store.version_dir(disease_id, version) / "meta.json",
                arcname=f"runs/{disease_id}/v{version}/meta.json")
    return buf.getvalue()


def _safe_members(tar: tarfile.TarFile):
    for m in tar.getmembers():
        p = PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts or not (m.isfile() or m.isdir()):
            raise ValueError(f"unsafe path in job bundle: {m.name}")
        yield m


def unpack(data: bytes, root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in _safe_members(tar):
            target = root / m.name
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(m) as src, open(target, "wb") as dst:  # type: ignore[union-attr]
                shutil.copyfileobj(src, dst)


def pack_result(root: Path, disease_id: str, versions: list[int]) -> bytes:
    store = RunStore(root, sweep=False)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for v in versions:
            vdir = store.version_dir(disease_id, v)
            if vdir.exists():
                _add_dir(tar, vdir, f"runs/{disease_id}/v{v}", skip=(EVENTS,))
    return buf.getvalue()


def import_result(store: RunStore, data: bytes, disease_id: str) -> list[int]:
    """Write a result into the store. Data files first, each version's meta.json last
    (through the store, unpushed), so a version never reads as done without its snapshot.
    Returns the imported versions."""
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        metas: dict[int, dict] = {}
        for m in _safe_members(tar):
            parts = PurePosixPath(m.name).parts
            if len(parts) < 4 or parts[0] != "runs" or parts[1] != disease_id \
                    or not parts[2].startswith("v") or not m.isfile():
                continue
            v = int(parts[2][1:])
            rel = PurePosixPath(*parts[3:])
            raw = tar.extractfile(m).read()  # type: ignore[union-attr]
            if str(rel) == "meta.json":
                import json
                metas[v] = json.loads(raw)
                continue
            target = store.version_dir(disease_id, v) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".part")
            tmp.write_bytes(raw)
            tmp.replace(target)
    for v in sorted(metas):
        store.save(VersionMeta.from_dict(metas[v]), push=False)
    return sorted(metas)
