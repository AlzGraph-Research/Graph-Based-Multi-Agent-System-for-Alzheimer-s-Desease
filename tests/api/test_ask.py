from fastapi.testclient import TestClient

from alzgraph.agents import prompts
from alzgraph.agents.schemas import Plan
from alzgraph.api.app import create_app
from alzgraph.api.routes_ask import Sessions
from tests.agents.fakes import FakeLLM

SID = {"X-Session-Id": "3f2b8c1e-0000-4000-8000-000000000001"}


def _refusal_plan():
    return Plan(in_scope=False, refusal_reason="off topic", language="English",
                steps=[], focus_genes=[])


def _body(store, q="What is the capital of France?"):
    meta = store.default_version(store.runs()[0]["disease_id"])
    return {"disease_id": meta.disease_id, "version": meta.version, "question": q}


def _client(cfg, store, factory):
    return TestClient(create_app(cfg, store, llm_factory=factory))


def test_ask_unconfigured(cfg, store):
    c = _client(cfg, store, lambda: None)
    out = c.post("/api/ask", json=_body(store), headers=SID).json()
    assert out["status"] == "unconfigured"


def test_ask_ok_with_fake_llm(cfg, store):
    c = _client(cfg, store, lambda: FakeLLM({"orchestrator": [_refusal_plan()]}))
    out = c.post("/api/ask", json=_body(store), headers=SID).json()
    kb = store.kb(*[_body(store)[k] for k in ("disease_id", "version")])
    assert out["status"] == "ok"
    assert out["result"]["answer"] == prompts.for_disease(kb.disease_name, kb.disease_id).refusal


def test_ask_session_limit(cfg, store):
    c = _client(cfg, store, lambda: FakeLLM({"orchestrator": [_refusal_plan()] * 6}))
    statuses = [c.post("/api/ask", json=_body(store), headers=SID).json()["status"]
                for _ in range(6)]
    assert statuses == ["ok"] * 5 + ["session"]


def test_ask_busy_when_llm_lock_held(cfg, store):
    app = create_app(cfg, store, llm_factory=lambda: FakeLLM({}))
    with app.state.limits.llm_lock:
        out = TestClient(app).post("/api/ask", json=_body(store), headers=SID).json()
    assert out["status"] == "busy"


def test_ask_requires_session_id(cfg, store):
    r = _client(cfg, store, lambda: None).post("/api/ask", json=_body(store))
    assert r.status_code == 400 and r.json() == {"detail": "missing session id"}
    r = _client(cfg, store, lambda: None).post("/api/ask", json=_body(store),
                                               headers={"X-Session-Id": "bad id!"})
    assert r.status_code == 400


def test_ask_unknown_disease_and_version(cfg, store):
    c = _client(cfg, store, lambda: None)
    b = _body(store)
    assert c.post("/api/ask", json={**b, "disease_id": "nope"}, headers=SID).status_code == 404
    assert c.post("/api/ask", json={**b, "version": 99}, headers=SID).status_code == 404


def test_ask_non_done_version_conflicts(cfg, store):
    meta = store.new_version("MONDO_1", "X", {}, None, "user")
    c = _client(cfg, store, lambda: None)
    r = c.post("/api/ask", json={"disease_id": meta.disease_id, "version": 1,
                                 "question": "q"}, headers=SID)
    assert r.status_code == 409


def test_limits_endpoint(cfg, store):
    c = _client(cfg, store, lambda: FakeLLM({"orchestrator": [_refusal_plan()]}))
    c.post("/api/ask", json=_body(store), headers=SID)
    assert c.get("/api/limits", headers=SID).json() == {
        "session_remaining": 4, "questions_remaining": 19, "runs_remaining": 3}


def test_sessions_are_bounded():
    s = Sessions(cap=3)
    for i in range(5):
        s.get(str(i))["x"] = 1
    assert len(s._data) == 3 and "0" not in s._data and "4" in s._data
