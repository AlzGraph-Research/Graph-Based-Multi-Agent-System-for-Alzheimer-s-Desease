"""Discovery endpoints: start a job, list, read, live events, report download."""
import re

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from alzgraph.discovery.report import ReportDoc, report_markdown
from alzgraph.discovery.schemas import Focus

from .routes_ask import _session_id
from .routes_runs import _done, valid_disease_id
from .sse import event_stream

DISCOVERY_ID = re.compile(r"^[a-f0-9]{32}$")
FINAL = ("done", "failed")


class DiscoverBody(BaseModel):
    disease_id: str
    version: int
    focus: Focus = Focus()


def _doc(request: Request, discovery_id: str) -> dict:
    doc = DISCOVERY_ID.match(discovery_id) and request.app.state.store.discovery(discovery_id)
    if not doc:
        raise HTTPException(404, "unknown discovery")
    return doc


def _with_finished(doc: dict) -> list[dict]:
    """A final discovery's events always end with a `finished` event; one that lacks it (an
    older doc failed by the restart sweep) gets a synthetic one from the doc."""
    events = list(doc.get("events") or [])
    if doc.get("status") in FINAL and not any(e.get("type") == "finished" for e in events):
        seq = events[-1]["seq"] + 1 if events else 1
        events.append({"type": "finished", "status": doc["status"], "error": doc.get("error"),
                       "seq": seq})
    return events


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/discoveries")
    def start(request: Request, body: DiscoverBody, x_session_id: str | None = Header(None)):
        sid = _session_id(x_session_id)
        state = request.app.state
        _done(state.store, body.disease_id, body.version)
        methods = state.store.kb(body.disease_id, body.version).A.gs
        if body.focus.method is not None and body.focus.method not in methods:
            # refused before admission: no question is spent on a run that cannot start
            raise HTTPException(400, f"Unknown ranking method {body.focus.method[:40]!r}; "
                                     f"choose one of {', '.join(sorted(methods))}.")
        out = state.jobs.start_discovery(body.disease_id, body.version, body.focus,
                                         state.sessions.get(sid))
        if out["status"] == "accepted":
            return JSONResponse({"discovery_id": out["discovery_id"]}, status_code=202)
        return out

    @r.get("/discoveries")
    def listing(request: Request, disease_id: str | None = None):
        if disease_id is not None and not valid_disease_id(disease_id):
            raise HTTPException(404, "unknown disease")
        return request.app.state.store.discoveries(disease_id)

    @r.get("/discoveries/{discovery_id}")
    def one(request: Request, discovery_id: str):
        return _doc(request, discovery_id)

    @r.get("/discoveries/{discovery_id}/events")
    def events(request: Request, discovery_id: str, last_event_id: str | None = Header(None)):
        _doc(request, discovery_id)
        store = request.app.state.store
        try:
            last = max(0, int(last_event_id)) if last_event_id else 0
        except ValueError:
            last = 0

        def fetch(after: int) -> list[dict]:
            doc = store.discovery(discovery_id) or {}
            return [e for e in _with_finished(doc) if e["seq"] > after]

        def finished() -> bool:
            return (store.discovery(discovery_id) or {}).get("status") in FINAL

        return EventSourceResponse(event_stream(fetch, finished, last,
                                                disconnected=request.is_disconnected))

    @r.get("/discoveries/{discovery_id}/report.md")
    def report(request: Request, discovery_id: str):
        doc = _doc(request, discovery_id)
        if not doc.get("report"):
            raise HTTPException(409, f"discovery is {doc.get('status')}")
        md = report_markdown(ReportDoc.model_validate(doc["report"]))
        name = f"report-{doc['disease_id']}-{discovery_id}.md"
        return Response(md, media_type="text/markdown",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return r
