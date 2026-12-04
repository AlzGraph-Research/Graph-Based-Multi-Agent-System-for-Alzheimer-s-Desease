import pytest
from fastapi.testclient import TestClient

from alzgraph.agents.schemas import Abstract
from alzgraph.api.app import create_app
from alzgraph.discovery import flow as flow_mod
from alzgraph.discovery.schemas import Focus
from tests.agents.fakes import FakeLLM

SID = {"X-Session-Id": "3f2b8c1e-0000-4000-8000-000000000001"}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(flow_mod, "search_literature", lambda *a, **k: [])


def _app(cfg, store, factory):
    app = create_app(cfg, store, llm_factory=factory)
    app.state.jobs.run_sync = True
    return app


def _body(store, **focus):
    meta = store.default_version(store.runs()[0]["disease_id"])
    return {"disease_id": meta.disease_id, "version": meta.version,
            "focus": {"n_candidates": 3, "n_cards": 0, **focus}}


def _llm():
    return FakeLLM({"orchestrator": [Abstract(text="Abstract text.", cited_pmids=[])] * 3})


def _start(c, store, **focus):
    return c.post("/api/discoveries", json=_body(store, **focus), headers=SID)


def test_discovery_unconfigured(cfg, store):
    c = TestClient(_app(cfg, store, lambda: None))
    r = _start(c, store)
    assert r.status_code == 200 and r.json()["status"] == "unconfigured"
    assert store.discoveries() == []


def test_discovery_end_to_end_saves_report(cfg, store):
    c = TestClient(_app(cfg, store, _llm))
    r = _start(c, store)
    assert r.status_code == 202
    did = r.json()["discovery_id"]
    doc = c.get(f"/api/discoveries/{did}").json()
    assert doc["status"] == "done" and doc["report"]["sections"][0]["id"] == "abstract"
    types = [e["type"] for e in doc["events"]]
    assert types[-1] == "finished" and set(types[:-1]) == {"step"}
    assert [e["seq"] for e in doc["events"]] == list(range(1, len(types) + 1))
    row = c.get("/api/discoveries", params={"disease_id": doc["disease_id"]}).json()[0]
    assert row["id"] == did and row["status"] == "done" and row["n_cards"] == 0
    assert row["focus"]["n_candidates"] == 3 and row["version"] == 1


def test_discovery_counts_against_question_limit(cfg, store):
    app = _app(cfg, store, _llm)
    before = app.state.limits.questions.remaining()
    _start(TestClient(app), store)
    assert app.state.limits.questions.remaining() == before - 1
    assert app.state.limits.gate.session_remaining(app.state.sessions.get(SID["X-Session-Id"])) == 4


def test_discovery_session_busy_and_lock_release(cfg, store):
    app = _app(cfg, store, _llm)
    c = TestClient(app)
    with app.state.limits.llm_lock:
        assert _start(c, store).json()["status"] == "busy"
    assert app.state.limits.questions.remaining() == 20  # a busy refusal costs nothing
    assert _start(c, store).status_code == 202
    assert not app.state.limits.llm_lock.locked()


def test_discovery_session_limit(cfg, store):
    c = TestClient(_app(cfg, store, _llm))
    out = [_start(c, store).json().get("status", "accepted") for _ in range(6)]
    assert out[:5] == ["accepted"] * 5 and out[5] == "session"


def test_report_md_download(cfg, store):
    c = TestClient(_app(cfg, store, _llm))
    did = _start(c, store).json()["discovery_id"]
    r = c.get(f"/api/discoveries/{did}/report.md")
    assert r.headers["content-type"].startswith("text/markdown")
    assert r.text.startswith("# Candidate mechanisms for")
    assert f"report-{store.runs()[0]['disease_id']}-{did}.md" in r.headers["content-disposition"]


def test_sse_resumes_from_last_event_id(cfg, store):
    store.save_discovery({"id": "a" * 32, "disease_id": "X", "status": "done", "events": [
        {"seq": 1, "type": "step"}, {"seq": 2, "type": "step"},
        {"seq": 3, "type": "finished", "status": "done", "error": None}]})
    c = TestClient(_app(cfg, store, _llm))
    with c.stream("GET", f"/api/discoveries/{'a' * 32}/events",
                  headers={"Last-Event-ID": "1"}) as r:
        body = "".join(r.iter_text())
    ids = [line.split(":", 1)[1].strip() for line in body.splitlines() if line.startswith("id:")]
    assert ids == ["2", "3"]


def test_discovery_failed_records_error(cfg, store):
    c = TestClient(_app(cfg, store, lambda: FakeLLM({"orchestrator": [RuntimeError("boom")]})))
    did = _start(c, store).json()["discovery_id"]
    doc = c.get(f"/api/discoveries/{did}").json()
    assert doc["status"] == "done" and doc["result"]["error"] and doc["report"]
    assert doc["events"][-1]["error"] == doc["result"]["error"]


def test_discovery_ids_and_validation(cfg, store):
    c = TestClient(_app(cfg, store, _llm))
    assert c.get("/api/discoveries/nope").status_code == 404
    assert c.get(f"/api/discoveries/{'b' * 32}/events").status_code == 404
    assert c.get("/api/discoveries/nope/report.md").status_code == 404
    b = _body(store)
    assert c.post("/api/discoveries", json=b).status_code == 400
    assert c.post("/api/discoveries", json={**b, "disease_id": "nope"},
                  headers=SID).status_code == 404
    assert c.post("/api/discoveries", json={**b, "focus": {"n_cards": 9}},
                  headers=SID).status_code == 422
    assert Focus().n_cards == 5


def test_lock_released_when_take_raises(cfg, store, monkeypatch):
    app = _app(cfg, store, _llm)

    def boom():
        raise OSError("disk")
    monkeypatch.setattr(app.state.limits.questions, "take", boom)
    with pytest.raises(OSError):
        TestClient(app).post("/api/discoveries", json=_body(store), headers=SID)
    assert not app.state.limits.llm_lock.locked()
    assert app.state.sessions.get(SID["X-Session-Id"]).get("questions_used", 0) == 0


def test_build_report_failure_marks_failed_and_releases_lock(cfg, store, monkeypatch):
    from alzgraph.api import jobs as jobs_mod

    def boom(*a, **k):
        raise RuntimeError("report")
    monkeypatch.setattr(jobs_mod, "build_report", boom)
    app = _app(cfg, store, _llm)
    c = TestClient(app)
    did = _start(c, store).json()["discovery_id"]
    doc = c.get(f"/api/discoveries/{did}").json()
    assert doc["status"] == "failed" and doc["events"][-1]["type"] == "finished"
    assert doc["events"][-1]["status"] == "failed"
    assert not app.state.limits.llm_lock.locked()


def test_final_save_failure_does_not_double_release(cfg, store, monkeypatch):
    app = _app(cfg, store, _llm)
    real = store.save_discovery
    calls = {"n": 0}

    def flaky(doc):
        calls["n"] += 1
        if doc["status"] != "running":
            raise OSError("disk")
        real(doc)
    monkeypatch.setattr(store, "save_discovery", flaky)
    with pytest.raises(OSError):
        _start(TestClient(app), store)
    assert not app.state.limits.llm_lock.locked()


def test_step_start_is_saved_so_progress_shows_live(cfg, store, monkeypatch):
    saved_last = []
    real = store.save_discovery

    def spy(doc):
        if doc["events"]:
            saved_last.append(doc["events"][-1]["seq"])
        real(doc)
    monkeypatch.setattr(store, "save_discovery", spy)
    c = TestClient(_app(cfg, store, _llm))
    did = _start(c, store).json()["discovery_id"]
    events = c.get(f"/api/discoveries/{did}").json()["events"]
    running = [e["seq"] for e in events if e.get("status") == "running"]
    assert running and all(seq in saved_last for seq in running)


def _sse_events(c, did):
    with c.stream("GET", f"/api/discoveries/{did}/events") as r:
        body = "".join(r.iter_text())
    import json
    return [json.loads(line.split(":", 1)[1]) for line in body.splitlines()
            if line.startswith("data:")]


def test_sse_ends_a_failed_discovery_without_finished_event(cfg, store):
    store.save_discovery({"id": "c" * 32, "disease_id": "X", "status": "failed",
                          "error": "interrupted by a server restart",
                          "events": [{"seq": 1, "type": "step"}]})
    c = TestClient(_app(cfg, store, _llm))
    events = _sse_events(c, "c" * 32)
    assert events[-1] == {"type": "finished", "status": "failed",
                          "error": "interrupted by a server restart", "seq": 2}


def test_sse_keeps_a_real_finished_event(cfg, store):
    store.save_discovery({"id": "d" * 32, "disease_id": "X", "status": "done", "events": [
        {"seq": 1, "type": "finished", "status": "done", "error": None}]})
    c = TestClient(_app(cfg, store, _llm))
    assert [e["seq"] for e in _sse_events(c, "d" * 32)] == [1]


@pytest.mark.parametrize("focus", [{"keywords": [f"k{i}" for i in range(11)]},
                                   {"keywords": ["x" * 61]}])
def test_discovery_focus_bounds(cfg, store, focus):
    app = _app(cfg, store, _llm)
    c = TestClient(app)
    before = app.state.limits.questions.remaining()
    assert _start(c, store, **focus).status_code == 422
    assert app.state.limits.questions.remaining() == before


def test_discovery_unknown_method_is_refused_without_spending(cfg, store):
    app = _app(cfg, store, _llm)
    c = TestClient(app)
    before = app.state.limits.questions.remaining()
    r = _start(c, store, method="nope")
    assert r.status_code == 400 and "nope" in r.json()["detail"] and "rwr" in r.json()["detail"]
    assert app.state.limits.questions.remaining() == before
    assert store.discoveries() == []
