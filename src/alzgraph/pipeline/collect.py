"""Collect one run version for a disease: four source agents, graph, ranking, evaluation,
evidence and a snapshot, reporting progress as events and data-sufficiency gates at the end."""
import json
import logging
import os
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

from alzgraph.api.store import (AGENTS, EXTRA_EVIDENCE, ExtraEvidenceUnreadable, RunStore,
                                VersionMeta, best_auroc)
from alzgraph.graph.build import build_graph
from alzgraph.io import now_utc, read_json, write_json
from alzgraph.pipeline.gates import sufficiency
from alzgraph.pipeline.settings import CollectSettings
from alzgraph.ranking.analyze import analyze
from alzgraph.snapshot import Snapshot, export_snapshot, load_snapshot
from alzgraph.sources.kegg import is_disease_map, step_kegg, without_any_pathway
from alzgraph.sources.opentargets import step_opentargets
from alzgraph.sources.pubmed import fetch_evidence, step_pubmed
from alzgraph.sources.reactome import step_reactome
from alzgraph.sources.string_db import select_seeds, step_string

logger = logging.getLogger(__name__)

STAGES = ("graph", "ranking", "evaluation", "evidence", "snapshot")
STEPS = (*AGENTS, *STAGES)
SOURCE_FILES = {"opentargets": "opentargets.json", "string": "string.json",
                "pathways": "reactome.json", "pubmed": "pubmed_counts.json"}
KEGG_FILE = "kegg.json"
RESTARTABLE = ("queued", "failed")

# The settings a user may ask each agent to change in a fetch-more. "refresh" is not a
# setting: it makes the pathways agent fetch Reactome and KEGG again, ignoring its caches.
REFRESH = "refresh"
FETCH_MORE: dict[str, set[str]] = {
    "opentargets": {"seed_min_score", "max_seeds"},
    "string": {"partners_per_seed", "string_min_score"},
    "pathways": {"include_kegg", REFRESH},
    "pubmed": {"papers_per_gene"},
}
# the first step a changed field affects; every later step reruns too
_RERUN_FROM = {
    "seed_min_score": "string", "max_seeds": "string",  # seeds are picked by the STRING step
    "partners_per_seed": "string", "string_min_score": "string",
    "include_kegg": "pathways", REFRESH: "pathways",
    "papers_per_gene": "evidence",
}


def rerun_plan(changed: set[str]) -> list[str]:
    """The steps to rerun, in pipeline order, when the fields in `changed` changed.

    A change reruns its first affected step and every step after it; earlier agents reuse
    the parent version's source files. A field this table does not know reruns everything.
    """
    if not changed:
        return []
    start = min(STEPS.index(_RERUN_FROM.get(f, STEPS[0])) for f in changed)
    return list(STEPS[start:])


def plan_steps(meta: VersionMeta, parent_meta: VersionMeta | None) -> set[str]:
    """Steps (agents and stages) that must rerun for `meta`.

    Without a parent, or with nothing recorded as changed, everything reruns. Otherwise
    `rerun_plan` of the changed fields: an agent not in the plan reuses its source files
    from the parent version, a stage not in the plan the parent snapshot's result.
    """
    if parent_meta is None or not meta.changed:
        return set(STEPS)
    return set(rerun_plan(set(meta.changed)))


def _refresh(meta: VersionMeta) -> bool:
    change = meta.changed.get(REFRESH)
    return isinstance(change, list) and bool(change) and change[-1] is True


def _agent_files(agent: str, settings: CollectSettings) -> list[str]:
    """The source files an agent writes; the pathways agent adds KEGG's when included."""
    if agent == "pathways" and settings.include_kegg:
        return [SOURCE_FILES[agent], KEGG_FILE]
    return [SOURCE_FILES[agent]]


def _error(e: Exception) -> str:
    return f"{type(e).__name__}: {str(e)[:200]}"


class _Run:
    def __init__(self, store: RunStore, meta: VersionMeta, emit: Callable[[dict], None]):
        self.store, self.meta, self._emit = store, meta, emit
        self.agent: str | None = None
        self.stage: str | None = None

    def emit(self, event: dict) -> None:
        try:
            self._emit(event)
        except Exception:
            logger.exception("collection event could not be emitted: %s", event.get("type"))

    def agent_event(self, agent: str, status: str, message: str, counts: dict | None = None):
        self.agent = agent if status == "running" else None
        self.meta.agents[agent] = status
        self.store.save(self.meta)
        self.emit({"type": "agent", "agent": agent, "status": status, "message": message,
                   "counts": counts or {}})

    def stage_event(self, stage: str, status: str, message: str):
        self.stage = stage if status == "running" else None
        self.emit({"type": "stage", "stage": stage, "status": status, "message": message})


def _agent_counts(agent: str, data: dict, settings: CollectSettings) -> tuple[dict, str]:
    if agent == "opentargets":
        records = data["records"]
        if not records:
            raise ValueError(f"Open Targets has no associated genes for "
                             f"{data['disease']['id']}, so there are no seed genes to start from.")
        c = {"associations": data.get("total_associations", len(records)),
             "genes": len(records), "seeds": len(select_seeds(records, settings))}
        return c, (f"{c['genes']} associated genes downloaded "
                   f"(of {c['associations']}), {c['seeds']} used as seeds")
    if agent == "string":
        seeds = sum(bool(n.get("is_seed")) for n in data["nodes"])
        c = {"nodes": len(data["nodes"]), "edges": len(data["records"]), "seeds": seeds,
             "partners": len(data["nodes"]) - seeds}
        return c, (f"{c['nodes']} proteins ({c['seeds']} seeds, {c['partners']} partners), "
                   f"{c['edges']} interactions")
    if agent == "pathways":
        rc, kegg = data["reactome"], data["kegg"]
        c = {"reactome_pathways": len(rc["pathways"]), "reactome_memberships": len(rc["records"])}
        message = (f"{c['reactome_pathways']} Reactome pathways, "
                   f"{c['reactome_memberships']} gene memberships")
        if kegg is not None:
            disease = sum(map(is_disease_map, kegg["excluded"]))
            c.update(kegg_pathways=len(kegg["pathways"]), kegg_memberships=len(kegg["records"]),
                     kegg_disease_maps_excluded=disease,
                     kegg_overview_maps_excluded=len(kegg["excluded"]) - disease)
            message += (f"; {c['kegg_pathways']} KEGG pathways, {c['kegg_memberships']} gene "
                        f"memberships ({c['kegg_disease_maps_excluded']} disease and "
                        f"{c['kegg_overview_maps_excluded']} overview maps excluded)")
        c["genes_without_pathways"] = len(without_any_pathway(rc, kegg))
        return c, message
    c = {"genes": len(data["records"]),
         "with_comentions": sum(r.get("n_cooccurrence", 0) > 0 for r in data["records"]),
         "disease_papers": data.get("n_disease_papers")}
    return c, (f"co-mention counts for {c['genes']} genes, {c['with_comentions']} "
               f"mentioned together with the disease")


def _run_agent(agent: str, work, settings: CollectSettings, data: dict,
               refresh: bool = False):
    # rerun: rebuild the output; per-gene and per-response caches stay unless the pathways
    # agent is asked to refresh, which fetches Reactome and KEGG again
    (work / SOURCE_FILES[agent]).unlink(missing_ok=True)
    if agent == "opentargets":
        return step_opentargets(data["disease_id"], work, False)
    if agent == "string":
        return step_string(data["opentargets"], work, False, settings=settings)
    if agent == "pathways":
        (work / KEGG_FILE).unlink(missing_ok=True)
        rc = step_reactome(data["string"], work, refresh)
        kegg = step_kegg(data["string"], work, refresh) if settings.include_kegg else None
        return {"reactome": rc, "kegg": kegg}
    return step_pubmed(data["opentargets"], data["string"], work, False)


class _Parent:
    """The parent version's outputs: source files from its raw/, or, when raw/ is missing
    (it is not on the remote, so it is gone after a restart), from its snapshot."""

    def __init__(self, store: RunStore, meta: VersionMeta):
        self.version = meta.version
        self.raw = store.version_dir(meta.disease_id, meta.version) / "raw"
        self._zip = store.snapshot_path(meta.disease_id, meta.version)
        self._snap: Snapshot | None = None

    @property
    def snapshot(self) -> Snapshot:
        if self._snap is None:
            self._snap = load_snapshot(self._zip)
        return self._snap

    def has(self, name: str) -> bool:
        return (self.raw / name).exists() or Path(name).stem in self.snapshot.sources

    def copy(self, name: str, dest: Path) -> None:
        if (self.raw / name).exists():
            shutil.copyfile(self.raw / name, dest)
            return
        stem = Path(name).stem
        if stem not in self.snapshot.sources:
            raise ValueError(f"v{self.version} has no {name} to reuse")
        write_json(dest, self.snapshot.sources[stem])


def _reuse_agent(agent: str, work, settings: CollectSettings, parent: _Parent):
    """Copy an agent's source files from the parent version into the work dir."""
    if agent == "pathways":
        (work / KEGG_FILE).unlink(missing_ok=True)
    for name in _agent_files(agent, settings):
        parent.copy(name, work / name)
    if agent == "pathways":
        return {"reactome": read_json(work / SOURCE_FILES[agent]),
                "kegg": read_json(work / KEGG_FILE) if settings.include_kegg else None}
    return read_json(work / SOURCE_FILES[agent])


def _version_evidence(evidence: dict, genes: list, k: int) -> dict:
    """The evidence of `genes` only, with at most `k` papers each."""
    return {g: {**evidence[g], "papers": list(evidence[g].get("papers") or [])[:k]}
            for g in genes if evidence.get(g)}


def _carry_extra_evidence(store: RunStore, meta: VersionMeta, parent_version: int, G) -> None:
    """Papers users added to the parent by targeted searches stay with the new version, for
    the genes still in its graph (loading the version merges them, deduplicated by pmid)."""
    try:
        extra = store.extra_evidence(meta.disease_id, parent_version)
    except ExtraEvidenceUnreadable:
        logger.error("added papers of %s v%s cannot be read; they are not carried forward",
                     meta.disease_id, parent_version)
        return
    kept = {g: papers for g, papers in extra.items()
            if g in G and G.nodes[g].get("node_type") == "gene"}
    if kept:
        store.set_extra_evidence(meta.disease_id, meta.version, kept)


def _discard_outputs(store: RunStore, meta: VersionMeta) -> None:
    """A failed version never keeps a snapshot, raw/ files or carried-forward papers."""
    vdir = store.version_dir(meta.disease_id, meta.version)
    store.snapshot_path(meta.disease_id, meta.version).unlink(missing_ok=True)
    (vdir / EXTRA_EVIDENCE).unlink(missing_ok=True)
    shutil.rmtree(vdir / "raw", ignore_errors=True)


def _collect(run: _Run, settings: CollectSettings, parent_meta: VersionMeta | None) -> None:
    """Run the planned steps. The evidence and snapshot stages always run: they make the
    version's own snapshot."""
    store, meta = run.store, run.meta
    did, work = meta.disease_id, store.work_dir(meta.disease_id)
    work.mkdir(parents=True, exist_ok=True)
    vdir = store.version_dir(did, meta.version)
    plan = plan_steps(meta, parent_meta)
    if parent_meta is None and plan != set(STEPS):
        raise ValueError(f"steps {sorted(set(STEPS) - plan)} were left out of the plan, "
                         f"but v{meta.version} has no parent version to reuse them from")
    parent = _Parent(store, parent_meta) if parent_meta is not None else None
    if parent is not None and "pathways" not in plan and settings.include_kegg \
            and not parent.has(KEGG_FILE):
        # KEGG is wanted but the parent has none to reuse: fetch it
        plan |= set(rerun_plan({"include_kegg"}))

    def reused(message: str, step: str) -> str:
        return message if step in plan else f"{message} (reused from v{parent.version})"

    data: dict = {"disease_id": did}
    for agent in AGENTS:
        if agent in plan:
            run.agent_event(agent, "running", "collecting")
            data[agent] = _run_agent(agent, work, settings, data, refresh=_refresh(meta))
        else:
            data[agent] = _reuse_agent(agent, work, settings, parent)
        counts, message = _agent_counts(agent, data[agent], settings)
        run.agent_event(agent, "done", reused(message, agent), counts)

    run.stage_event("graph", "running", "merging the sources into one graph")
    rc, kegg = data["pathways"]["reactome"], data["pathways"]["kegg"]
    if "graph" in plan:
        G = build_graph(data["opentargets"], data["string"], rc, data["pubmed"], kegg=kegg)
    else:  # same source files as the parent: same graph
        G = parent.snapshot.graph
    run.stage_event("graph", "done",
                    reused(f"{G.number_of_nodes()} nodes, {G.number_of_edges()} edges", "graph"))

    run.stage_event("ranking", "running", "ranking candidate genes and pathways")
    # with the parent's evaluation summary, analyze ranks without scoring the methods again
    summary = None if "evaluation" in plan else parent.snapshot.analysis["summary"]
    A = analyze(G, summary=summary)
    run.stage_event("ranking", "done",
                    reused(f"{len(A.seeds)} seeds, {len(A.novel)} new candidate genes; "
                           f"top: {', '.join(A.top_genes[:5]) or 'none'}", "ranking"))

    run.stage_event("evaluation", "running", "scoring the ranking methods")
    meta.best_auroc = best_auroc({"summary": A.summary, "best_gene": A.best_gene})
    auroc = f"AUROC {meta.best_auroc:.3f}" if meta.best_auroc is not None else "AUROC n/a"
    run.stage_event("evaluation", "done",
                    reused(f"best gene method {A.best_gene} ({auroc}), "
                           f"best pathway method {A.best_pw}", "evaluation"))

    run.stage_event("evidence", "running",
                    f"fetching papers for the top {len(A.top_genes)} candidates")
    disease_name = data["opentargets"]["disease"]["name"]
    evidence = (fetch_evidence(A.top_genes, disease_name, work, k=settings.papers_per_gene)
                if A.top_genes else {})
    evidence = _version_evidence(evidence, A.top_genes, settings.papers_per_gene)
    with_papers = sum(bool(evidence[g]["papers"]) for g in evidence)
    # the sufficiency gates run inside the evidence stage (the literature gate needs the
    # papers), so a gate error is reported as a failed "evidence" stage
    sources = {"opentargets": data["opentargets"], "string": data["string"],
               "reactome": rc, "pubmed_counts": data["pubmed"],
               "pubmed_evidence": evidence, **({"kegg": kegg} if kegg is not None else {})}
    reports = sufficiency(sources, G, A)
    meta.gates = [r.to_dict() for r in reports]
    for r in reports:
        run.emit({"type": "gate", **r.to_dict()})
    run.stage_event("evidence", "done",
                    f"{with_papers} of {len(A.top_genes)} candidates have papers; "
                    f"{sum(r.passed for r in reports)} of {len(reports)} data gates pass")

    run.stage_event("snapshot", "running", "writing the snapshot")
    vdir.mkdir(parents=True, exist_ok=True)
    if parent is not None:
        _carry_extra_evidence(store, meta, parent.version, G)
    raw = vdir / "raw"
    raw.mkdir(exist_ok=True)
    files = [name for agent in AGENTS for name in _agent_files(agent, settings)]
    for name in files:
        shutil.copyfile(work / name, raw / name)
    with tempfile.TemporaryDirectory(dir=vdir) as tmp:
        # export from a copy holding only this version's files: the shared work dir also has
        # evidence for earlier versions' genes and may have a CLI hypotheses.json
        src = Path(tmp) / "work"
        src.mkdir()
        for name in files:
            shutil.copyfile(work / name, src / name)
        write_json(src / "pubmed_evidence.json", evidence)
        zpath = export_snapshot(src, Path(tmp) / "out", G=G, A=A,
                                with_kegg=settings.include_kegg)
        os.replace(zpath, store.snapshot_path(did, meta.version))
    with zipfile.ZipFile(store.snapshot_path(did, meta.version)) as z:
        meta.counts = json.loads(z.read("manifest.json"))["counts"]
    run.stage_event("snapshot", "done", "snapshot written")


def collect_version(store: RunStore, disease_id: str, version: int,
                    emit: Callable[[dict], None]) -> VersionMeta:
    """Run the collection for a queued (or, as a retry, failed) version and return its
    final meta.

    Raises ValueError for a missing version or one that is running or done: a finished
    version is immutable. Never raises for collection errors: they end as status "failed"
    with a short error. The snapshot and raw/ files are written before the meta is saved as
    "done".
    """
    meta = store.get(disease_id, version)
    if meta is None:
        raise ValueError(f"no version {version} for {disease_id}")
    if meta.status not in RESTARTABLE:
        raise ValueError(f"v{version} of {disease_id} is {meta.status}; only a queued or "
                         f"failed version can be collected")
    run = _Run(store, meta, emit)
    meta.status, meta.agents = "running", {a: "queued" for a in AGENTS}
    meta.counts, meta.best_auroc, meta.gates = None, None, []
    meta.error, meta.finished_at = None, None
    store.save(meta)
    try:
        settings = CollectSettings.from_dict(meta.settings)
        parent = store.get(disease_id, meta.parent) if meta.parent is not None else None
        _collect(run, settings, parent)
        meta.status = "done"
    except Exception as e:
        logger.exception("collection of %s v%s failed", disease_id, version)
        meta.status, meta.error = "failed", _error(e)
        meta.counts, meta.best_auroc = None, None
        try:
            _discard_outputs(store, meta)
        except OSError:
            logger.exception("outputs of failed %s v%s could not be removed", disease_id, version)
        if run.agent:
            run.agent_event(run.agent, "failed", meta.error)
        if run.stage:
            run.stage_event(run.stage, "failed", meta.error)
    meta.finished_at = now_utc()
    store.save(meta)
    run.emit({"type": "finished", "status": meta.status, "error": meta.error})
    return meta
