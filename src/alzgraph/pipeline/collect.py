"""Collect one run version for a disease: four source agents, graph, ranking, evaluation,
evidence and a snapshot, reporting progress as events and data-sufficiency gates at the end."""
import json
import logging
import os
import shutil
import tempfile
import zipfile
from collections.abc import Callable

from alzgraph.api.store import AGENTS, RunStore, VersionMeta, _best_auroc
from alzgraph.graph.build import build_graph
from alzgraph.io import now_utc, read_json
from alzgraph.pipeline.gates import sufficiency
from alzgraph.pipeline.settings import CollectSettings
from alzgraph.ranking.analyze import analyze
from alzgraph.snapshot import export_snapshot
from alzgraph.sources.opentargets import step_opentargets
from alzgraph.sources.pubmed import fetch_evidence, step_pubmed
from alzgraph.sources.reactome import step_reactome
from alzgraph.sources.string_db import select_seeds, step_string

logger = logging.getLogger(__name__)

STAGES = ("graph", "ranking", "evaluation", "evidence", "snapshot")
STEPS = (*AGENTS, *STAGES)
SOURCE_FILES = {"opentargets": "opentargets.json", "string": "string.json",
                "pathways": "reactome.json", "pubmed": "pubmed_counts.json"}


def plan_steps(meta: VersionMeta, parent_meta: VersionMeta | None) -> set[str]:
    """Steps (agents and stages) that must rerun for `meta`.

    An agent not in the plan reuses its source file from the parent version's `raw/`.
    For now every step reruns. Task 18 fills this in from `meta.changed` (a change to the
    seeds or STRING reruns from `string` on, `include_kegg` from `pathways`,
    `papers_per_gene` only `evidence` and `snapshot`).
    """
    return set(STEPS)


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
        c = {"pathways": len(data["pathways"]), "memberships": len(data["records"]),
             "genes_without_pathways": len(data.get("genes_without_pathways", []))}
        return c, f"{c['pathways']} pathways, {c['memberships']} gene memberships"
    c = {"genes": len(data["records"]),
         "with_comentions": sum(r.get("n_cooccurrence", 0) > 0 for r in data["records"]),
         "disease_papers": data.get("n_disease_papers")}
    return c, (f"co-mention counts for {c['genes']} genes, {c['with_comentions']} "
               f"mentioned together with the disease")


def _run_agent(agent: str, work, settings: CollectSettings, data: dict):
    path = work / SOURCE_FILES[agent]
    path.unlink(missing_ok=True)  # rerun: rebuild the output; per-gene caches stay
    if agent == "opentargets":
        return step_opentargets(data["disease_id"], work, False)
    if agent == "string":
        return step_string(data["opentargets"], work, False, settings=settings)
    if agent == "pathways":
        return step_reactome(data["string"], work, False)
    return step_pubmed(data["opentargets"], data["string"], work, False)


def _collect(run: _Run, settings: CollectSettings, parent: VersionMeta | None) -> None:
    store, meta = run.store, run.meta
    did, work = meta.disease_id, store.work_dir(meta.disease_id)
    work.mkdir(parents=True, exist_ok=True)
    vdir = store.version_dir(did, meta.version)
    plan = plan_steps(meta, parent)

    data: dict = {"disease_id": did}
    for agent in AGENTS:
        path = work / SOURCE_FILES[agent]
        if agent in plan:
            run.agent_event(agent, "running", "collecting")
            data[agent] = _run_agent(agent, work, settings, data)
            how = None
        else:
            raw = store.version_dir(did, parent.version) / "raw" / SOURCE_FILES[agent]
            shutil.copyfile(raw, path)
            data[agent] = read_json(path)
            how = f"reused from v{parent.version}"
        counts, message = _agent_counts(agent, data[agent], settings)
        run.agent_event(agent, "done", f"{message} ({how})" if how else message, counts)

    run.stage_event("graph", "running", "merging the sources into one graph")
    G = build_graph(data["opentargets"], data["string"], data["pathways"], data["pubmed"])
    run.stage_event("graph", "done",
                    f"{G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

    run.stage_event("ranking", "running", "ranking candidate genes and pathways")
    A = analyze(G)
    run.stage_event("ranking", "done",
                    f"{len(A.seeds)} seeds, {len(A.novel)} new candidate genes; "
                    f"top: {', '.join(A.top_genes[:5]) or 'none'}")

    run.stage_event("evaluation", "running", "scoring the ranking methods")
    meta.best_auroc = _best_auroc({"summary": A.summary, "best_gene": A.best_gene})
    auroc = f"AUROC {meta.best_auroc:.3f}" if meta.best_auroc is not None else "AUROC n/a"
    run.stage_event("evaluation", "done",
                    f"best gene method {A.best_gene} ({auroc}), "
                    f"best pathway method {A.best_pw}")

    run.stage_event("evidence", "running",
                    f"fetching papers for the top {len(A.top_genes)} candidates")
    disease_name = data["opentargets"]["disease"]["name"]
    evidence = (fetch_evidence(A.top_genes, disease_name, work, k=settings.papers_per_gene)
                if A.top_genes else {})
    with_papers = sum(bool((evidence.get(g) or {}).get("papers")) for g in A.top_genes)
    run.stage_event("evidence", "done",
                    f"{with_papers} of {len(A.top_genes)} candidates have papers")

    sources = {"opentargets": data["opentargets"], "string": data["string"],
               "reactome": data["pathways"], "pubmed_counts": data["pubmed"],
               "pubmed_evidence": evidence}
    reports = sufficiency(sources, G, A)
    meta.gates = [r.to_dict() for r in reports]
    for r in reports:
        run.emit({"type": "gate", **r.to_dict()})

    run.stage_event("snapshot", "running", "writing the snapshot")
    vdir.mkdir(parents=True, exist_ok=True)
    raw = vdir / "raw"
    raw.mkdir(exist_ok=True)
    for name in SOURCE_FILES.values():
        shutil.copyfile(work / name, raw / name)
    with tempfile.TemporaryDirectory(dir=vdir) as tmp:
        zpath = export_snapshot(work, tmp, G=G, A=A)
        os.replace(zpath, store.snapshot_path(did, meta.version))
    with zipfile.ZipFile(store.snapshot_path(did, meta.version)) as z:
        meta.counts = json.loads(z.read("manifest.json"))["counts"]
    run.stage_event("snapshot", "done", "snapshot written")


def collect_version(store: RunStore, disease_id: str, version: int,
                    emit: Callable[[dict], None]) -> VersionMeta:
    """Run the collection for an existing (queued) version and return its final meta.

    Never raises for collection errors: they end as status "failed" with a short error.
    The snapshot and raw/ files are written before the meta is saved as "done".
    """
    meta = store.get(disease_id, version)
    if meta is None:
        raise ValueError(f"no version {version} for {disease_id}")
    run = _Run(store, meta, emit)
    meta.status, meta.error, meta.finished_at = "running", None, None
    store.save(meta)
    try:
        settings = CollectSettings.from_dict(meta.settings)
        parent = store.get(disease_id, meta.parent) if meta.parent is not None else None
        _collect(run, settings, parent)
        meta.status = "done"
    except Exception as e:
        logger.exception("collection of %s v%s failed", disease_id, version)
        meta.status, meta.error = "failed", _error(e)
        if run.agent:
            run.agent_event(run.agent, "failed", meta.error)
        if run.stage:
            run.stage_event(run.stage, "failed", meta.error)
    meta.finished_at = now_utc()
    store.save(meta)
    run.emit({"type": "finished", "status": meta.status, "error": meta.error})
    return meta
