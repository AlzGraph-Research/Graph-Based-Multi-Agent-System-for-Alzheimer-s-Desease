"""Versioned, file-backed run store for the web platform."""
import json
import logging
import math
import os
import shutil
import threading
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Literal, Protocol

from alzgraph.agents.findings import Findings, load_findings
from alzgraph.agents.kb import KnowledgeBase
from alzgraph.io import now_utc
from alzgraph.snapshot import load_snapshot

logger = logging.getLogger(__name__)

AGENTS = ("opentargets", "string", "pathways", "pubmed")
Status = Literal["queued", "running", "done", "failed"]
INTERRUPTED = "interrupted by a server restart"
KB_CACHE_SIZE = 4
# papers a user's targeted PubMed search added to a done version, {gene: [paper, ...]}; kept
# next to the immutable snapshot and merged into the version's evidence when it is loaded
EXTRA_EVIDENCE = "evidence_extra.json"
# A collection worker process writes the store while the API reads it. On Windows a file
# that another process has open cannot be replaced for a moment, so retry briefly.
FILE_RETRIES, FILE_RETRY_S = 20, 0.05
# the settings the pinned Alzheimer release was built with (no KEGG); pinned, so a change of
# the current defaults never rewrites what the release recorded
SEED_SETTINGS = {"seed_min_score": 0.5, "max_seeds": 300, "partners_per_seed": 10,
                 "string_min_score": 700, "include_kegg": False, "papers_per_gene": 5}
DISCOVERY_SUMMARY = ("id", "disease_id", "disease_name", "version", "focus", "status",
                     "created_at", "finished_at", "error", "trigger")


class Remote(Protocol):
    def pull(self, root: Path) -> None: ...
    def push(self, paths: list[Path]) -> None: ...


@dataclass
class VersionMeta:
    disease_id: str
    disease_name: str
    version: int
    status: Status
    agents: dict
    settings: dict
    parent: int | None
    changed: dict
    trigger: Literal["seed", "user", "fetch_more", "auto"]
    created_at: str
    finished_at: str | None = None
    counts: dict | None = None
    best_auroc: float | None = None
    error: str | None = None
    gates: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "VersionMeta":
        return cls(**d)


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(data, encoding="utf-8")
    for attempt in range(FILE_RETRIES):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == FILE_RETRIES - 1:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(FILE_RETRY_S)


def _parse_events(text: str) -> list[dict]:
    """Events of an events.jsonl text. The last piece has no newline yet while another
    process is still writing it, so it is left out; an undecodable line is skipped."""
    out = []
    for line in text.split("\n")[:-1]:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("seq"), int):
            out.append(e)
    return out


class CountersUnreadable(Exception):
    """counters.json exists but cannot be read; the limits fail closed and it is never
    overwritten."""


class ExtraEvidenceUnreadable(Exception):
    """A version's evidence_extra.json exists but cannot be read; it is never overwritten."""


def _changed(settings: dict, parent: dict | None) -> dict:
    """The settings that differ from the parent's, as {field: [old, new]}."""
    if parent is None:
        return {}
    return {k: [parent.get(k), v] for k, v in settings.items() if parent.get(k) != v}


def _with_extra_evidence(evidence: dict, extra: dict) -> dict:
    """`evidence` with each gene's extra papers appended after its own, deduplicated by
    pmid. A gene the snapshot has no evidence for gets an entry of its extras."""
    out = dict(evidence)
    for gene, papers in extra.items():
        ev = out.get(gene) or {}
        have = list(ev.get("papers") or [])
        seen = {str(p.get("pmid")) for p in have}
        new = [p for p in papers if str(p.get("pmid")) not in seen]
        merged = have + new
        out[gene] = {**ev, "total_papers": max(int(ev.get("total_papers") or 0), len(merged)),
                     "papers": merged}
    return out


class RunStore:
    def __init__(self, root: Path, remote: "Remote | None" = None, sweep: bool = True):
        """Open the store. `sweep` marks unfinished versions and discoveries as interrupted;
        a collection worker process opens the store with `sweep=False` (and no remote), so it
        never fails the live version it is about to run."""
        self.root = Path(root)
        self.remote = remote
        self._locks: dict[str, threading.RLock] = {}
        self._guard = threading.Lock()
        self._kb: OrderedDict = OrderedDict()
        self._sources: dict = {}
        self._kb_gen: dict = {}  # bumped when a version's extra evidence changes
        self._kb_lock = threading.Lock()
        self.root.mkdir(parents=True, exist_ok=True)
        if remote is not None:
            remote.pull(self.root)
        if sweep:
            self._mark_interrupted()

    # -- plumbing -----------------------------------------------------------------
    def _lock(self, path: Path) -> threading.RLock:
        with self._guard:
            return self._locks.setdefault(str(path), threading.RLock())

    def _push(self, *paths: Path) -> None:
        if self.remote is not None:
            self.remote.push(list(paths))

    def _write_json(self, path: Path, obj) -> None:
        with self._lock(path):
            _atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2))

    @staticmethod
    def _read_json(path: Path):
        for attempt in range(FILE_RETRIES):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except PermissionError:  # being replaced by another process
                time.sleep(FILE_RETRY_S)
            except (OSError, ValueError):
                return None
        return None

    def _mark_interrupted(self) -> None:
        for did in self._disease_ids():
            for v in self.versions(did):
                if v.status in ("queued", "running"):
                    v.status, v.error, v.finished_at = "failed", INTERRUPTED, now_utc()
                    v.agents = {a: "failed" if s in ("queued", "running") else s
                                for a, s in v.agents.items()}
                    self.save(v)
        for d in self._all_discoveries():
            if d.get("status") in ("queued", "running"):
                events = d.setdefault("events", [])
                events.append({"type": "finished", "status": "failed", "error": INTERRUPTED,
                               "seq": len(events) + 1})
                d.update(status="failed", error=INTERRUPTED, finished_at=now_utc())
                self.save_discovery(d)

    # -- paths --------------------------------------------------------------------
    def version_dir(self, disease_id: str, version: int) -> Path:
        return self.root / "runs" / disease_id / f"v{version}"

    def work_dir(self, disease_id: str) -> Path:
        return self.root / "runs" / disease_id / "work"

    def snapshot_path(self, disease_id: str, version: int) -> Path:
        return self.version_dir(disease_id, version) / "snapshot.zip"

    def _meta_path(self, disease_id: str, version: int) -> Path:
        return self.version_dir(disease_id, version) / "meta.json"

    # -- versions -----------------------------------------------------------------
    def _disease_ids(self) -> list[str]:
        base = self.root / "runs"
        return sorted(p.name for p in base.iterdir() if p.is_dir()) if base.exists() else []

    def versions(self, disease_id: str) -> list[VersionMeta]:
        base = self.root / "runs" / disease_id
        out = []
        if base.exists():
            for p in base.glob("v*/meta.json"):
                d = self._read_json(p)
                if d:
                    out.append(VersionMeta.from_dict(d))
        return sorted(out, key=lambda m: m.version)

    def get(self, disease_id: str, version: int) -> VersionMeta | None:
        d = self._read_json(self._meta_path(disease_id, version))
        return VersionMeta.from_dict(d) if d else None

    def default_version(self, disease_id: str) -> VersionMeta | None:
        done = [v for v in self.versions(disease_id) if v.status == "done"]
        return done[-1] if done else None

    def active(self, disease_id: str) -> VersionMeta | None:
        live = [v for v in self.versions(disease_id) if v.status in ("queued", "running")]
        return live[-1] if live else None

    def runs(self) -> list[dict]:
        out = []
        for did in self._disease_ids():
            vs = self.versions(did)
            if not vs:
                continue
            default = self.default_version(did)
            out.append({"disease_id": did, "disease_name": vs[-1].disease_name,
                        "default_version": default.version if default else None,
                        "versions": [v.to_dict() for v in vs]})
        return out

    def new_version(self, disease_id: str, disease_name: str, settings: dict,
                    parent: int | None, trigger: str,
                    changed: dict | None = None) -> VersionMeta:
        """Create a queued version. `changed` ({field: [old, new]}) defaults to the settings
        that differ from the parent's; a fetch-more passes its own diff."""
        with self._lock(self.root / "runs" / disease_id):
            existing = self.versions(disease_id)
            n = existing[-1].version + 1 if existing else 1
            parent_meta = self.get(disease_id, parent) if parent is not None else None
            meta = VersionMeta(
                disease_id=disease_id, disease_name=disease_name, version=n, status="queued",
                agents={a: "queued" for a in AGENTS}, settings=dict(settings), parent=parent,
                changed=(dict(changed) if changed is not None else
                         _changed(settings, parent_meta.settings if parent_meta else None)),
                trigger=trigger, created_at=now_utc())
            self.save(meta)
        return meta

    def requeue(self, disease_id: str, version: int) -> VersionMeta:
        """Make a failed version queued again for a retry in place: its meta is reset and its
        events from the failed attempt are dropped (so a follower never sees the old
        `finished` event)."""
        with self._lock(self.root / "runs" / disease_id):
            meta = self.get(disease_id, version)
            if meta is None or meta.status != "failed":
                raise ValueError(f"v{version} of {disease_id} is not a failed version")
            path = self._events_path(disease_id, version)
            with self._lock(path):
                path.unlink(missing_ok=True)
            meta.status, meta.agents = "queued", {a: "queued" for a in AGENTS}
            meta.error = meta.finished_at = meta.counts = meta.best_auroc = None
            meta.gates = []
            self.save(meta)
        return meta

    def save(self, meta: VersionMeta, push: bool = True) -> None:
        path = self._meta_path(meta.disease_id, meta.version)
        self._write_json(path, meta.to_dict())
        if not push:
            return
        if meta.status == "done":
            vdir = self.version_dir(meta.disease_id, meta.version)
            artifacts = [p for p in (vdir / "snapshot.zip", vdir / "findings.json")
                         if p.exists()]
            self._push(*artifacts, path)
        else:
            self._push(path)

    def push_meta(self, disease_id: str, version: int) -> None:
        """Push only a version's meta.json (a metadata correction of a done version)."""
        self._push(self._meta_path(disease_id, version))

    def push_version(self, disease_id: str, version: int) -> None:
        """Push a version's meta, events and (when done) snapshot and findings, e.g. after a
        worker process that has no remote of its own wrote them."""
        vdir = self.version_dir(disease_id, version)
        meta = self.get(disease_id, version)
        names = ["meta.json", "events.jsonl"]
        if meta is not None and meta.status == "done":
            names += ["snapshot.zip", "findings.json", EXTRA_EVIDENCE]
        paths = [vdir / n for n in names if (vdir / n).exists()]
        if paths:
            self._push(*paths)

    # -- events -------------------------------------------------------------------
    def _events_path(self, disease_id: str, version: int) -> Path:
        return self.version_dir(disease_id, version) / "events.jsonl"

    def events(self, disease_id: str, version: int, after: int = 0) -> list[dict]:
        path = self._events_path(disease_id, version)
        with self._lock(path):
            if not path.exists():
                return []
            text = path.read_text(encoding="utf-8", errors="replace")
        return [e for e in _parse_events(text) if e["seq"] > after]

    def append_event(self, disease_id: str, version: int, event: dict) -> int:
        path = self._events_path(disease_id, version)
        with self._lock(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            seq = 1
            if path.exists():
                raw = path.read_bytes()
                if raw and not raw.endswith(b"\n"):
                    # a writer died mid-line: drop the partial tail before appending
                    with open(path, "r+b") as f:
                        f.truncate(raw.rfind(b"\n") + 1)
                    raw = raw[:raw.rfind(b"\n") + 1]
                events = _parse_events(raw.decode("utf-8", errors="replace"))
                seq = max((e["seq"] for e in events), default=0) + 1
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps({**event, "seq": seq}, ensure_ascii=False) + "\n")
        return seq

    # -- knowledge base / findings ------------------------------------------------
    def kb(self, disease_id: str, version: int) -> KnowledgeBase:
        key = (disease_id, version)
        while True:
            with self._kb_lock:
                if key in self._kb:
                    self._kb.move_to_end(key)
                    return self._kb[key]
                gen = self._kb_gen.get(key, 0)
            snap = load_snapshot(self.snapshot_path(disease_id, version))
            kb = KnowledgeBase.from_snapshot(snap)
            try:
                extra = self.extra_evidence(disease_id, version)
            except ExtraEvidenceUnreadable:
                logger.error("%s of %s v%s cannot be read; serving the version without it",
                             EXTRA_EVIDENCE, disease_id, version)
                extra = {}
            if extra:
                kb = replace(kb, evidence=_with_extra_evidence(kb.evidence, extra))
            with self._kb_lock:
                if self._kb_gen.get(key, 0) != gen:
                    continue  # extra evidence was added while loading: load again
                kb = self._kb.setdefault(key, kb)
                self._sources.setdefault(key, snap.sources)
                self._kb.move_to_end(key)
                while len(self._kb) > KB_CACHE_SIZE:
                    self._sources.pop(self._kb.popitem(last=False)[0], None)
                return kb

    def sources(self, disease_id: str, version: int) -> dict:
        """Raw source JSON of a version's snapshot, cached alongside its KnowledgeBase."""
        key = (disease_id, version)
        self.kb(disease_id, version)
        with self._kb_lock:
            if key in self._sources:
                return self._sources[key]
        return load_snapshot(self.snapshot_path(disease_id, version)).sources

    def _extra_path(self, disease_id: str, version: int) -> Path:
        return self.version_dir(disease_id, version) / EXTRA_EVIDENCE

    def extra_evidence(self, disease_id: str, version: int) -> dict:
        """Papers added to a done version by targeted searches, {gene: [paper, ...]}.
        Raises ExtraEvidenceUnreadable for a file that exists but cannot be parsed."""
        path = self._extra_path(disease_id, version)
        if not path.exists():
            return {}
        data = self._read_json(path)
        if not isinstance(data, dict) or not all(isinstance(v, list) for v in data.values()):
            raise ExtraEvidenceUnreadable(f"{path} is not a {{gene: [paper, ...]}} JSON object")
        return data

    def set_extra_evidence(self, disease_id: str, version: int, extra: dict) -> None:
        """Write a version's extra evidence (a collection carrying its parent's forward;
        pushed with the version by push_version)."""
        self._write_json(self._extra_path(disease_id, version), extra)

    def add_evidence(self, disease_id: str, version: int, gene: str, papers: list[dict]) -> int:
        """Append papers for `gene` to a version's extra evidence and return how many were
        new (not already in the version's evidence or extras, by pmid). The snapshot and
        meta are never touched; the cached KnowledgeBase is dropped so the next load merges
        the additions. Raises ExtraEvidenceUnreadable (and writes nothing) when the existing
        file cannot be read."""
        path = self._extra_path(disease_id, version)
        with self._lock(path):
            try:
                extra = self.extra_evidence(disease_id, version)
            except ExtraEvidenceUnreadable:
                logger.error("%s cannot be read; refusing to overwrite it", path)
                raise
            known = self.kb(disease_id, version).evidence.get(gene) or {}
            seen = {str(p.get("pmid")) for p in [*(known.get("papers") or []),
                                                  *extra.get(gene, [])]}
            new = []
            for p in papers:
                pmid = str(p.get("pmid") or "")
                if pmid and pmid not in seen:
                    seen.add(pmid)
                    new.append({**p, "pmid": pmid})
            if not new:
                return 0
            extra[gene] = [*extra.get(gene, []), *new]
            self._write_json(path, extra)
            key = (disease_id, version)
            with self._kb_lock:
                self._kb_gen[key] = self._kb_gen.get(key, 0) + 1
                self._kb.pop(key, None)
                self._sources.pop(key, None)
        self._push(path)
        return len(new)

    def findings(self, disease_id: str, version: int) -> Findings | None:
        path = self.version_dir(disease_id, version) / "findings.json"
        return load_findings(path) if path.exists() else None

    # -- discoveries --------------------------------------------------------------
    def _discovery_path(self, discovery_id: str) -> Path:
        return self.root / "discoveries" / f"{discovery_id}.json"

    def save_discovery(self, doc: dict) -> None:
        path = self._discovery_path(doc["id"])
        self._write_json(path, doc)
        self._push(path)

    def discovery(self, discovery_id: str) -> dict | None:
        return self._read_json(self._discovery_path(discovery_id))

    def _all_discoveries(self) -> list[dict]:
        base = self.root / "discoveries"
        docs = [self._read_json(p) for p in base.glob("*.json")] if base.exists() else []
        return [d for d in docs if d]

    def discoveries(self, disease_id: str | None = None) -> list[dict]:
        docs = [d for d in self._all_discoveries()
                if disease_id is None or d.get("disease_id") == disease_id]
        docs.sort(key=lambda d: d.get("created_at", ""), reverse=True)
        return [{**{k: d[k] for k in DISCOVERY_SUMMARY if k in d},
                 "n_cards": len((d.get("result") or {}).get("cards", []))} for d in docs]

    # -- counters -----------------------------------------------------------------
    @property
    def _counters_path(self) -> Path:
        return self.root / "counters.json"

    def _counters(self) -> dict:
        """The counters file, {} when there is none yet. Raises CountersUnreadable for a file
        that exists but is not {name: {day: int}}: it is never overwritten."""
        path = self._counters_path
        if not path.exists():
            return {}
        data = self._read_json(path)
        if not isinstance(data, dict) or not all(
                isinstance(days, dict) and all(isinstance(n, int) for n in days.values())
                for days in data.values()):
            raise CountersUnreadable(f"{path} is not a {{name: {{day: count}}}} JSON object")
        return data

    def counter(self, name: str, day: str) -> int:
        """Raises CountersUnreadable when the counters file cannot be read."""
        return int(self._counters().get(name, {}).get(day, 0))

    def incr(self, name: str, day: str) -> int:
        """Raises CountersUnreadable (and writes nothing) when the file cannot be read."""
        path = self._counters_path
        with self._lock(path):
            data = self._counters()
            n = int(data.get(name, {}).get(day, 0)) + 1
            data.setdefault(name, {})[day] = n
            self._write_json(path, data)
        self._push(path)
        return n


def best_auroc(analysis: dict) -> float | None:
    """Mean AUROC of the best gene method in an analysis dict, or None when missing/NaN."""
    entry = analysis.get("summary", {}).get("gene_auroc", {}).get(analysis.get("best_gene"))
    mean = entry.get("mean") if isinstance(entry, dict) else None
    if mean is None or math.isnan(float(mean)):
        return None
    return float(mean)


def seed_alzheimer(store: RunStore, snapshot_zip: Path, findings_json: Path | None) -> VersionMeta:
    snap = load_snapshot(snapshot_zip)
    did = snap.manifest["disease_id"]
    with store._lock(store.root / "runs" / did):
        existing = store.get(did, 1)
        if existing is not None:
            return existing
        vdir = store.version_dir(did, 1)
        vdir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(snapshot_zip, store.snapshot_path(did, 1))
        if findings_json is not None:
            shutil.copyfile(findings_json, vdir / "findings.json")
        now = now_utc()
        meta = VersionMeta(
            disease_id=did, disease_name=snap.manifest["disease_name"], version=1,
            status="done", agents={a: "done" for a in AGENTS}, settings=dict(SEED_SETTINGS),
            parent=None,
            changed={}, trigger="seed", created_at=now, finished_at=now,
            counts=snap.manifest.get("counts"), best_auroc=best_auroc(snap.analysis))
        store.save(meta)
    return meta
