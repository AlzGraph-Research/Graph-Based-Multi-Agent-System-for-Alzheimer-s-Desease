"""Collection endpoints: disease search, start a run, fetch more, live events, the queue."""
import logging
from functools import lru_cache

import requests
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sse_starlette.sse import EventSourceResponse

from alzgraph.agents.evidence import search_literature
from alzgraph.pipeline.collect import (FETCH_MORE, check_fetch_more_params, fetch_more_settings,
                                      rerun_plan)
from alzgraph.pipeline.settings import RANGES, CollectSettings
from alzgraph.sources import opentargets

from . import serialize
from .routes_ask import _session_id
from .routes_runs import _disease, _version, valid_disease_id
from .sse import event_stream
from .store import ExtraEvidenceUnreadable
from .worker import NotReady, RunLimitReached

log = logging.getLogger(__name__)

FINAL = ("done", "failed")
SEARCH_CACHE_SIZE = 256
MAX_QUERY = 200
SEARCH_DOWN = "Open Targets could not be reached. Try the search again in a moment."
PUBMED_DOWN = "PubMed could not be reached. Try the search again in a moment."
EXTRA_UNREADABLE = ("The papers added to this version earlier cannot be read right now, so "
                    "no more can be added. Try again later.")
# a targeted search asks PubMed for the gene's papers it already has plus this many more
TARGETED_MORE, TARGETED_MAX = 5, 40


class RunBody(BaseModel):
    disease_id: str
    disease_name: str = Field(min_length=1, max_length=200)

    @field_validator("disease_name", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("disease_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not valid_disease_id(v):
            raise ValueError("disease_id must be 1-64 letters, digits, '_' or '-', "
                             "starting with a letter or digit")
        return v


class FetchMoreBody(BaseModel):
    agent: str
    params: dict = Field(default_factory=dict)
    gene: str | None = None  # pubmed only: search more papers for this gene


def _refusal(status: str, message: str) -> dict:
    """The shape /api/ask refuses with."""
    return {"status": status, "message": message, "result": None}


DAILY_TEXT = "Today's question limit for the public demo is reached. Try again after 00:00 UTC."


def _question_refusal(limits, session: dict) -> dict | None:
    """The refusal when no question is left (session, then daily); None when one is."""
    if limits.gate.session_remaining(session) <= 0:
        return _refusal("session",
                        f"You have used this session's {limits.gate.session_limit} questions.")
    if limits.questions.remaining() <= 0:
        return _refusal("daily", DAILY_TEXT)
    return None


def _take_question(limits, session: dict) -> dict | None:
    """Spend the question after the work succeeded; the daily refusal when the last slot
    went to another request meanwhile."""
    if not limits.questions.take():
        return _refusal("daily", DAILY_TEXT)
    session["questions_used"] = int(session.get("questions_used", 0)) + 1
    return None


def _settings_plan(agent: str, params: dict):
    """The fetch-more plan for `params`: parent version -> (new settings, changed diff)."""
    try:  # checked before the admission lock: a bad request never waits for it
        check_fetch_more_params(agent, params)
    except ValueError as e:
        raise HTTPException(400, str(e))

    def plan(parent):
        return fetch_more_settings(CollectSettings.from_dict(parent.settings), agent, params)

    return plan


@lru_cache(maxsize=SEARCH_CACHE_SIZE)
def cached_search(q: str) -> tuple[dict, ...]:
    """Open Targets disease search, cached per (normalized) query for the process lifetime.
    Errors are not cached."""
    return tuple(opentargets.search_diseases(q))


def _with_finished(events: list[dict], meta) -> list[dict]:
    """A final version always ends with a `finished` event. One restored by the restart
    sweep has none, so it gets a synthetic one from its meta."""
    if meta is not None and meta.status in FINAL and \
            not any(e["type"] == "finished" for e in events):
        seq = events[-1]["seq"] + 1 if events else 1
        events = [*events, {"type": "finished", "status": meta.status, "error": meta.error,
                            "seq": seq}]
    return events


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/diseases/search")
    def search(q: str = ""):
        q = " ".join(q.split()).lower()
        if not 2 <= len(q) <= MAX_QUERY:
            raise HTTPException(400, f"The search needs 2 to {MAX_QUERY} characters.")
        try:
            return [dict(h) for h in cached_search(q)]
        except (requests.RequestException, RuntimeError, KeyError, TypeError, ValueError) as e:
            log.warning("disease search failed: %s: %s", type(e).__name__, e)
            raise HTTPException(502, SEARCH_DOWN)

    @r.post("/runs")
    def start(request: Request, body: RunBody):
        try:
            meta, created = request.app.state.collect.enqueue(
                body.disease_id, body.disease_name, CollectSettings(), None, "user",
                reuse_done=True)
        except RunLimitReached as e:
            raise HTTPException(429, str(e))
        return JSONResponse(serialize.clean(meta.to_dict()), status_code=202 if created else 200)

    @r.get("/settings/schema")
    def settings_schema():
        """What the fetch-more forms need: each agent's fields, the numeric ranges, the
        defaults and the steps a fetch-more of each agent reruns (in pipeline order)."""
        return {"fetch_more": {a: sorted(f) for a, f in FETCH_MORE.items()},
                "ranges": {k: {"min": lo, "max": hi, "type": typ.__name__}
                           for k, (lo, hi, typ) in RANGES.items()},
                "defaults": CollectSettings().to_dict(),
                "reruns": {a: rerun_plan(set(f)) for a, f in FETCH_MORE.items()}}

    @r.post("/runs/{did}/fetch-more")
    def fetch_more(request: Request, did: str, body: FetchMoreBody,
                   x_session_id: str | None = Header(None)):
        """Ask one agent to collect more: a new version built on the default version that
        reruns only the steps the change affects (202). With `gene` (pubmed only), a
        targeted PubMed search adds papers to the default version's evidence instead."""
        state = request.app.state
        _disease(state.store, did)
        if body.agent not in FETCH_MORE:
            raise HTTPException(400, f"Unknown agent {body.agent!r}; choose one of "
                                     f"{', '.join(FETCH_MORE)}.")
        if body.gene is not None:
            if body.agent != "pubmed" or body.params:
                raise HTTPException(400, "A gene search is for the pubmed agent and takes "
                                         "no params.")
            return _targeted_search(state, did, body.gene, x_session_id)
        try:
            meta = state.collect.fetch_more(did, _settings_plan(body.agent, body.params))
        except ValueError as e:
            raise HTTPException(400, str(e))
        except NotReady as e:
            raise HTTPException(409, str(e))
        except RunLimitReached as e:
            raise HTTPException(429, str(e))
        return JSONResponse(serialize.clean(meta.to_dict()), status_code=202)

    def _targeted_search(state, did: str, gene: str, x_session_id: str | None):
        sid = _session_id(x_session_id)
        store = state.store
        meta = store.default_version(did)
        if meta is None:
            raise HTTPException(409, "This disease has no finished version to add papers to.")
        kb = store.kb(did, meta.version)
        if gene not in kb.G or kb.G.nodes[gene].get("node_type") != "gene":
            raise HTTPException(400, f"{gene[:64]!r} is not a gene in v{meta.version}.")
        have = len((kb.evidence.get(gene) or {}).get("papers") or [])
        if have >= TARGETED_MAX:
            raise HTTPException(400, f"{gene} already has {have} papers, the most a search "
                                     f"can add up to.")
        try:
            store.extra_evidence(did, meta.version)  # readable, so the add cannot fail late
        except ExtraEvidenceUnreadable:
            raise HTTPException(503, EXTRA_UNREADABLE)
        session = state.sessions.get(sid)
        refusal = _question_refusal(state.limits, session)
        if refusal is not None:
            return refusal
        try:
            papers = search_literature(gene, None, kb.disease_name,
                                       k=min(have + TARGETED_MORE, TARGETED_MAX), strict=True,
                                       disease_query=kb.disease_query)
        except Exception as e:  # noqa: BLE001 - any PubMed failure is an outage to the user
            log.warning("targeted PubMed search failed: %s: %s", type(e).__name__, e)
            raise HTTPException(502, PUBMED_DOWN)  # no question is spent
        refusal = _take_question(state.limits, session)
        if refusal is not None:
            return refusal
        try:
            return {"added": store.add_evidence(did, meta.version, gene, papers)}
        except ExtraEvidenceUnreadable:
            raise HTTPException(503, EXTRA_UNREADABLE)

    @r.get("/runs/{did}/v/{n}/events")
    def events(request: Request, did: str, n: int, last_event_id: str | None = Header(None)):
        store = request.app.state.store
        _version(store, did, n)
        try:
            last = max(0, int(last_event_id)) if last_event_id else 0
        except ValueError:
            last = 0

        def fetch(after: int) -> list[dict]:
            evs = _with_finished(store.events(did, n), store.get(did, n))
            return [e for e in evs if e["seq"] > after]

        def finished() -> bool:
            meta = store.get(did, n)
            return meta is None or meta.status in FINAL

        return EventSourceResponse(event_stream(fetch, finished, last,
                                                disconnected=request.is_disconnected))

    @r.get("/runs/{did}/v/{n}/trace")
    def trace(request: Request, did: str, n: int):
        """A version's stored events as one JSON list (not a stream): how a finished
        version was built, the Orchestrator's decisions included."""
        store = request.app.state.store
        meta = _version(store, did, n)
        return serialize.clean(_with_finished(store.events(did, n), meta))

    @r.get("/queue")
    def queue(request: Request):
        return request.app.state.collect.rows()

    return r
