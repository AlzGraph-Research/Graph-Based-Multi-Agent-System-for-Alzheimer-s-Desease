"""Read-only JSON routes over the run store."""
import re

from fastapi import APIRouter, HTTPException, Query, Request

from alzgraph.app import queries
from alzgraph.discovery.report import version_rows

from . import serialize
from .store import AGENTS

# Open Targets ids use "_" (MONDO_0004975, EFO_0000249, Orphanet_399); "." and ":" are
# refused because they can name other paths ("." is runs/, "C:x" is a Windows drive path).
DISEASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def valid_disease_id(did: str) -> bool:
    return DISEASE_ID.fullmatch(did) is not None


def _disease(store, did: str) -> None:
    if not valid_disease_id(did) or not store.versions(did):
        raise HTTPException(404, "unknown disease")


def _version(store, did: str, n: int):
    _disease(store, did)
    meta = store.get(did, n)
    if meta is None:
        raise HTTPException(404, "unknown version")
    return meta


def _done(store, did: str, n: int):
    meta = _version(store, did, n)
    if meta.status != "done":
        raise HTTPException(409, f"version is {meta.status}")
    return meta


def _split(values: list[str]) -> list[str]:
    return [k for v in values for k in v.split(",") if k.strip()]


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/health")
    def health():
        return {"ok": True}

    @r.get("/runs")
    def runs(request: Request):
        return serialize.clean(request.app.state.store.runs())

    @r.get("/runs/{did}")
    def run(request: Request, did: str):
        store = request.app.state.store
        _disease(store, did)
        default = store.default_version(did)
        return serialize.clean({"default_version": default.version if default else None,
                                "versions": [v.to_dict() for v in store.versions(did)]})

    @r.get("/runs/{did}/versions")
    def versions(request: Request, did: str):
        store = request.app.state.store
        _disease(store, did)
        return serialize.clean(sorted(version_rows(store.versions(did)),
                                            key=lambda r: -r["version"]))

    @r.get("/runs/{did}/v/{n}")
    def version(request: Request, did: str, n: int):
        store = request.app.state.store
        meta = _version(store, did, n)
        out = meta.to_dict()
        if meta.status == "done":
            out["overview"] = queries.overview(store.kb(did, n))
        return serialize.clean(out)

    @r.get("/runs/{did}/v/{n}/agents/{agent}")
    def agent(request: Request, did: str, n: int, agent: str):
        store = request.app.state.store
        meta = _done(store, did, n)
        if agent not in AGENTS:
            raise HTTPException(404, "unknown agent")
        return serialize.agent_page(store.kb(did, n), store.sources(did, n), agent,
                                    meta.settings)

    @r.get("/runs/{did}/v/{n}/graph")
    def graph(request: Request, did: str, n: int, center: str | None = None,
              max_nodes: int = Query(60, ge=1, le=300)):
        store = request.app.state.store
        _done(store, did, n)
        kb = store.kb(did, n)
        center = center or (kb.A.top_genes[0] if kb.A.top_genes else "")
        return serialize.cytoscape(queries.subgraph(kb, center, max_nodes))

    @r.get("/runs/{did}/v/{n}/genes")
    def genes(request: Request, did: str, n: int, method: str = "rwr",
              keywords: list[str] = Query(default=[]), exclude_hubs: bool = False):
        store = request.app.state.store
        _done(store, did, n)
        try:
            return serialize.clean(queries.gene_table(
                store.kb(did, n), method, _split(keywords), exclude_hubs))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @r.get("/runs/{did}/v/{n}/genes/{gene}")
    def gene(request: Request, did: str, n: int, gene: str):
        store = request.app.state.store
        _done(store, did, n)
        out = queries.gene_detail(store.kb(did, n), gene)
        if out is None:
            raise HTTPException(404, "unknown gene")
        return serialize.clean(out)

    @r.get("/runs/{did}/v/{n}/pathways")
    def pathways(request: Request, did: str, n: int, method: str = "rwr_mass",
                 keywords: list[str] = Query(default=[])):
        store = request.app.state.store
        _done(store, did, n)
        try:
            return serialize.clean(queries.pathway_table(
                store.kb(did, n), method, _split(keywords)))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @r.get("/runs/{did}/v/{n}/pathways/{pid}")
    def pathway(request: Request, did: str, n: int, pid: str):
        store = request.app.state.store
        _done(store, did, n)
        out = queries.pathway_detail(store.kb(did, n), pid)
        if out is None:
            raise HTTPException(404, "unknown pathway")
        return serialize.clean(out)

    @r.get("/runs/{did}/v/{n}/evaluation")
    def evaluation(request: Request, did: str, n: int):
        store = request.app.state.store
        _done(store, did, n)
        kb = store.kb(did, n)
        return serialize.clean({"genes": queries.gene_evaluation(kb),
                                "pathways": queries.pathway_evaluation(kb),
                                "info": kb.A.summary.get("info")})

    return r
