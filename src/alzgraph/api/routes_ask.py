"""Chat endpoint and limits."""
import re
import threading
from collections import OrderedDict

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from alzgraph.app.chat import handle_question

from .routes_runs import _done

SESSION_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
MAX_SESSIONS = 10_000


class AskBody(BaseModel):
    disease_id: str
    version: int
    question: str


class Sessions:
    """Bounded in-memory session dicts; the oldest is evicted past the cap."""

    def __init__(self, cap: int = MAX_SESSIONS):
        self._cap = cap
        self._data: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sid: str) -> dict:
        with self._lock:
            if sid in self._data:
                self._data.move_to_end(sid)
            else:
                self._data[sid] = {}
                while len(self._data) > self._cap:
                    self._data.popitem(last=False)
            return self._data[sid]


def _session_id(value: str | None) -> str:
    if not value or not SESSION_ID.match(value):
        raise HTTPException(400, "missing session id")
    return value


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/ask")
    def ask(request: Request, body: AskBody, x_session_id: str | None = Header(None)):
        sid = _session_id(x_session_id)
        state = request.app.state
        _done(state.store, body.disease_id, body.version)
        llm = state.llm_factory() if state.llm_factory else None
        kb = state.store.kb(body.disease_id, body.version)
        return handle_question(body.question, state.sessions.get(sid), state.limits.gate,
                               kb, llm)

    @r.get("/limits")
    def limits(request: Request, x_session_id: str | None = Header(None)):
        sid = _session_id(x_session_id)
        state = request.app.state
        lim = state.limits
        return {"session_remaining": lim.gate.session_remaining(state.sessions.get(sid)),
                "questions_remaining": lim.questions.remaining(),
                "runs_remaining": lim.runs.remaining()}

    return r
