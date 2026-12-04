"""Collection endpoints: disease search, start a run, its live events, the queue."""
import logging
from functools import lru_cache

import requests
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sse_starlette.sse import EventSourceResponse

from alzgraph.pipeline.settings import CollectSettings
from alzgraph.sources import opentargets

from . import serialize
from .routes_runs import _version, valid_disease_id
from .sse import event_stream
from .worker import RunLimitReached

log = logging.getLogger(__name__)

FINAL = ("done", "failed")
SEARCH_CACHE_SIZE = 256
MAX_QUERY = 200
SEARCH_DOWN = "Open Targets could not be reached. Try the search again in a moment."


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

    @r.get("/queue")
    def queue(request: Request):
        return request.app.state.collect.rows()

    return r
