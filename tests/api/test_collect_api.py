import json
import multiprocessing
import os
import time

import pytest
import requests
from fastapi.testclient import TestClient

from alzgraph.api import routes_collect, worker
from alzgraph.api.app import create_app
from alzgraph.api.store import INTERRUPTED, RunStore
from alzgraph.api.worker import TIMED_OUT, CollectionQueue, ProcessMode
from alzgraph.pipeline.settings import CollectSettings
from alzgraph.sources import opentargets
from tests.conftest import DID
from tests.pipeline.test_collect import calls, fake_steps  # noqa: F401 - fixtures

NEW = "MONDO_0007739"
BODY = {"disease_id": NEW, "disease_name": "Huntington disease"}
LIMIT_TEXT = "Today's run limit for the public demo is reached. Try again after 00:00 UTC."


@pytest.fixture
def app(cfg, store):
    queue = CollectionQueue(store, None, mode=ProcessMode.INLINE)
    app = create_app(cfg, store, collect_queue=queue)
    queue.limits = app.state.limits
    return app


@pytest.fixture
def c(app):
    return TestClient(app)  # no lifespan: the consumer thread is not started


def _events(c, did, n, headers=None):
    r = c.get(f"/api/runs/{did}/v/{n}/events", headers=headers or {})
    assert r.status_code == 200
    out = []
    for block in r.text.split("\r\n\r\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "data" in lines:
            out.append((lines["id"], lines["event"], json.loads(lines["data"])))
    return out


# -- POST /api/runs ---------------------------------------------------------------------
def test_post_run_is_idempotent_while_active(app, c):
    before = app.state.limits.runs.remaining()
    r1 = c.post("/api/runs", json=BODY)
    r2 = c.post("/api/runs", json=BODY)
    assert r1.status_code == 202 and r2.status_code == 200
    assert r1.json()["version"] == r2.json()["version"] == 1
    assert r1.json()["status"] == "queued" and r1.json()["trigger"] == "user"
    assert r1.json()["settings"] == CollectSettings().to_dict()
    assert app.state.limits.runs.remaining() == before - 1
    assert len(app.state.store.versions(NEW)) == 1


def test_post_run_existing_done_returns_200(app, c):
    before = app.state.limits.runs.remaining()
    r = c.post("/api/runs", json={"disease_id": DID, "disease_name": "Test disease"})
    assert r.status_code == 200
    assert r.json()["version"] == 1 and r.json()["status"] == "done"
    assert app.state.limits.runs.remaining() == before
    assert len(app.state.store.versions(DID)) == 1


def test_post_run_daily_limit_429(app, c):
    for _ in range(3):
        assert app.state.limits.runs.take()
    r = c.post("/api/runs", json=BODY)
    assert r.status_code == 429
    assert r.json() == {"detail": LIMIT_TEXT}
    assert app.state.store.versions(NEW) == []


def test_post_run_validates_body(c):
    assert c.post("/api/runs", json={**BODY, "disease_id": "../etc"}).status_code == 422
    assert c.post("/api/runs", json={**BODY, "disease_id": "a" * 65}).status_code == 422
    for bad in (".", "a.b", "C:x", "_x", "MONDO_1\n"):
        assert c.post("/api/runs", json={**BODY, "disease_id": bad}).status_code == 422, bad
    assert c.post("/api/runs", json={**BODY, "disease_name": "x" * 201}).status_code == 422
    assert c.post("/api/runs", json={**BODY, "disease_name": ""}).status_code == 422
    assert c.post("/api/runs", json={**BODY, "disease_name": "  	 "}).status_code == 422


def test_post_run_strips_disease_name(c):
    r = c.post("/api/runs", json={**BODY, "disease_name": "  Huntington disease "})
    assert r.status_code == 202 and r.json()["disease_name"] == "Huntington disease"


# -- events -----------------------------------------------------------------------------
def test_run_events_stream_ends_with_finished(app, c, fake_steps):
    v = c.post("/api/runs", json=BODY).json()["version"]
    done = app.state.collect.run_next()
    assert done.status == "done", done.error
    events = _events(c, NEW, v)
    assert events[-1][1] == "finished" and events[-1][2]["status"] == "done"
    assert [int(i) for i, _, _ in events] == list(range(1, len(events) + 1))
    assert {"agent", "stage", "gate"} <= {t for _, t, _ in events}
    # resume after Last-Event-ID
    tail = _events(c, NEW, v, headers={"Last-Event-ID": str(len(events) - 1)})
    assert [t for _, t, _ in tail] == ["finished"]
    assert app.state.collect.run_next() is None


def test_events_stream_ends_for_interrupted_version(store, c):
    meta = store.new_version(NEW, "Huntington disease", {}, None, "user")
    store.append_event(NEW, meta.version, {"type": "agent", "agent": "opentargets",
                                           "status": "running", "message": "collecting",
                                           "counts": {}})
    meta.status, meta.error = "failed", INTERRUPTED
    store.save(meta)
    events = _events(c, NEW, meta.version)
    assert [t for _, t, _ in events] == ["agent", "finished"]
    assert events[-1][0] == "2"
    assert events[-1][2] == {"type": "finished", "status": "failed", "error": INTERRUPTED,
                             "seq": 2}


def test_trace_returns_a_finished_versions_stored_events(store, c):
    meta = store.new_version(NEW, "Huntington disease", {}, None, "user")
    decision = {"type": "decision", "action": "fetch_more", "agent": "string",
                "params": {"partners_per_seed": 20}, "reason": "sparse", "accepted": True}
    store.append_event(NEW, meta.version, decision)
    store.append_event(NEW, meta.version, {"type": "child", "version": 2})
    store.append_event(NEW, meta.version, {"type": "finished", "status": "done", "error": None})
    meta.status = "done"
    store.save(meta)
    r = c.get(f"/api/runs/{NEW}/v/{meta.version}/trace")
    assert r.status_code == 200
    assert r.json() == [{**decision, "seq": 1}, {"type": "child", "version": 2, "seq": 2},
                        {"type": "finished", "status": "done", "error": None, "seq": 3}]
    assert c.get(f"/api/runs/{NEW}/v/9/trace").status_code == 404


def test_events_unknown_version_404(c):
    assert c.get(f"/api/runs/{DID}/v/9/events").status_code == 404


# -- queue ------------------------------------------------------------------------------
def test_queue_lists_positions_fifo(app, c, store):
    c.post("/api/runs", json=BODY)
    c.post("/api/runs", json={"disease_id": "MONDO_0004975", "disease_name": "X"})
    rows = c.get("/api/queue").json()
    assert rows == [
        {"disease_id": NEW, "version": 1, "position": 1, "status": "queued"},
        {"disease_id": "MONDO_0004975", "version": 1, "position": 2, "status": "queued"}]
    assert app.state.collect.queue_position("MONDO_0004975", 1) == 2


def test_consumer_thread_runs_queued_versions(app, store, fake_steps):
    with TestClient(app) as c:  # lifespan starts and stops the consumer thread
        v = c.post("/api/runs", json=BODY).json()["version"]
        events = _events(c, NEW, v)
    assert events[-1][2]["status"] == "done"
    assert store.get(NEW, v).status == "done"
    assert app.state.collect._thread is None or not app.state.collect._thread.is_alive()


# -- process mode -----------------------------------------------------------------------
class RecordingRemote:
    def __init__(self):
        self.pushed = []

    def pull(self, root):
        pass

    def push(self, paths):
        self.pushed.extend(paths)


def _child_done(root, did, version):
    s = RunStore(root, sweep=False)
    meta = s.get(did, version)
    meta.status = "running"
    s.save(meta)
    s.append_event(did, version, {"type": "finished", "status": "done", "error": None})
    meta.status = "done"
    s.save(meta)


def _child_sleep(root, did, version):
    s = RunStore(root, sweep=False)
    meta = s.get(did, version)
    meta.status, meta.agents["opentargets"] = "running", "running"
    s.save(meta)
    time.sleep(120)


def _child_crash(root, did, version):
    s = RunStore(root, sweep=False)
    meta = s.get(did, version)
    meta.status, meta.agents["opentargets"] = "running", "running"
    s.save(meta)
    os._exit(3)


def _process_queue(tmp_path, target):
    remote = RecordingRemote()
    store = RunStore(tmp_path / "pstore", remote=remote)
    q = CollectionQueue(store, None, mode=ProcessMode.PROCESS)
    q._target = target
    meta, created = q.enqueue(NEW, "Huntington disease", CollectSettings(), None, "user")
    assert created
    remote.pushed.clear()
    return store, remote, q, meta


def test_process_child_writes_are_pushed_once(tmp_path):
    store, remote, q, meta = _process_queue(tmp_path, _child_done)
    out = q.run_next()
    assert out.status == "done"
    vdir = store.version_dir(NEW, meta.version)
    assert sorted(p.name for p in remote.pushed) == ["events.jsonl", "meta.json"]
    assert all(p.parent == vdir for p in remote.pushed)


def test_process_crash_leaves_version_failed(tmp_path):
    store, remote, q, meta = _process_queue(tmp_path, _child_crash)
    out = q.run_next()
    assert out.status == "failed"
    assert "exit code 3" in out.error and out.finished_at
    assert out.agents["opentargets"] == "failed"
    events = store.events(NEW, meta.version)
    assert events[-1]["type"] == "finished" and events[-1]["status"] == "failed"
    assert store.get(NEW, meta.version).status == "failed"


def _wait(cond, timeout=60.0):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out waiting"
        time.sleep(0.05)


def test_process_close_interrupts_a_running_child(tmp_path):
    store, remote, q, meta = _process_queue(tmp_path, _child_sleep)
    q.start()
    _wait(lambda: store.get(NEW, meta.version).status == "running")
    q.close()
    out = store.get(NEW, meta.version)
    assert out.status == "failed" and out.error == INTERRUPTED
    assert out.agents["opentargets"] == "failed"
    assert store.events(NEW, meta.version)[-1]["type"] == "finished"
    assert multiprocessing.active_children() == []


def test_process_child_is_stopped_after_the_time_cap(tmp_path):
    store, remote, q, meta = _process_queue(tmp_path, _child_sleep)
    q.max_run_s = 1.0
    out = q.run_next()
    assert out.status == "failed" and out.error == TIMED_OUT
    assert "timed out" in out.error
    assert store.events(NEW, meta.version)[-1]["status"] == "failed"
    assert multiprocessing.active_children() == []


def _child_with_auto_crash(root, did, version):
    """The parent ends done, then its automatic child is created and the worker dies."""
    _child_done(root, did, version)
    s = RunStore(root, sweep=False)
    child = s.new_version(did, "Huntington disease", CollectSettings().to_dict(), version,
                          "auto", changed={"papers_per_gene": [5, 6]})
    child.status = "running"
    s.save(child)
    os._exit(3)


def test_process_auto_child_is_settled_and_pushed(tmp_path):
    store, remote, q, meta = _process_queue(tmp_path, _child_with_auto_crash)
    out = q.run_next()
    assert out.status == "done"
    child = store.get(NEW, meta.version + 1)
    assert child.status == "failed" and "exit code 3" in child.error
    assert store.events(NEW, child.version)[-1]["type"] == "finished"
    assert {p.parent.name for p in remote.pushed} == {f"v{meta.version}", f"v{child.version}"}


def _child_with_slow_auto(root, did, version):
    """The parent ends done, then its automatic child runs (much) longer than allowed."""
    _child_done(root, did, version)
    s = RunStore(root, sweep=False)
    child = s.new_version(did, "Huntington disease", CollectSettings().to_dict(), version,
                          "auto", changed={"papers_per_gene": [5, 6]})
    child.status = "running"
    s.save(child)
    time.sleep(120)


class ProcRemote(RecordingRemote):
    """Records, per pushed path, whether the worker process was still running."""
    def __init__(self):
        super().__init__()
        self.queue = None
        self.while_running = []

    def push(self, paths):
        super().push(paths)
        self.while_running.extend((p, self.queue._proc is not None) for p in paths)


def test_process_parent_is_pushed_before_its_child_ends_and_child_times_out(tmp_path):
    remote = ProcRemote()
    store = RunStore(tmp_path / "pstore", remote=remote)
    q = CollectionQueue(store, None, mode=ProcessMode.PROCESS)
    remote.queue = q
    q._target, q.max_run_s, q.join_slice_s = _child_with_slow_auto, 8.0, 0.1
    meta, _ = q.enqueue(NEW, "Huntington disease", CollectSettings(), None, "user")
    remote.pushed.clear()
    out = q.run_next()

    assert out.status == "done"  # the timeout during the child leaves the parent done
    early = [p for p, running in remote.while_running if running]
    vdir = store.version_dir(NEW, meta.version)
    assert vdir / "meta.json" in early  # pushed while the child was still running
    child = store.get(NEW, meta.version + 1)
    assert child.status == "failed" and child.error == worker.CHILD_TIMED_OUT
    assert "45-minute limit" in child.error
    assert store.events(NEW, child.version)[-1]["status"] == "failed"
    assert store.default_version(NEW).version == meta.version
    assert multiprocessing.active_children() == []


def test_running_auto_child_is_shown_and_blocks_admission(store):
    q = CollectionQueue(store, None, mode=ProcessMode.INLINE)
    parent = store.new_version(NEW, "Huntington disease", CollectSettings().to_dict(), None,
                               "user")
    parent.status = "done"
    store.save(parent)
    q._current = (NEW, parent.version)
    # the job's version is done, its child not created yet: no new version is admitted
    meta, created = q.enqueue(NEW, "Huntington disease", CollectSettings(), None, "user")
    assert not created and meta.version == parent.version
    with pytest.raises(worker.NotReady):
        q.fetch_more(NEW, lambda p: (CollectSettings(papers_per_gene=6),
                                     {"papers_per_gene": [5, 6]}))
    child = store.new_version(NEW, "Huntington disease", CollectSettings().to_dict(),
                              parent.version, "auto")
    child.status = "running"
    store.save(child)
    assert q.rows() == [{"disease_id": NEW, "version": child.version, "position": 0,
                         "status": "running"}]
    assert q.queue_position(NEW, child.version) == 0
    assert q.enqueue(NEW, "Huntington disease", CollectSettings(), None,
                     "user")[0].version == child.version
    assert len(store.versions(NEW)) == 2


def test_inline_broken_llm_config_does_not_fail_the_collection(store, fake_steps):
    def broken():
        raise RuntimeError("missing required environment variable LLM_MODEL")
    q = CollectionQueue(store, None, mode=ProcessMode.INLINE, llm_factory=broken)
    meta, _ = q.enqueue(NEW, "Huntington disease", CollectSettings(), None, "user")
    assert q.run_next().status == "done"
    notes = [e for e in store.events(NEW, meta.version) if e["type"] == "note"]
    assert "could not be set up" in notes[0]["message"] and "LLM_MODEL" in notes[0]["message"]
    assert len(store.versions(NEW)) == 1


def test_inline_auto_round_uses_the_llm_factory(store, fake_steps):
    from alzgraph.agents.schemas import CollectDecision
    from tests.agents.fakes import FakeLLM
    remote = RecordingRemote()
    store.remote = remote
    llm = FakeLLM({"orchestrator": [CollectDecision(
        action="fetch_more", agent="string", params={"partners_per_seed": 20}, reason="r")]})
    q = CollectionQueue(store, None, mode=ProcessMode.INLINE, llm_factory=lambda: llm)
    meta, _ = q.enqueue(NEW, "Huntington disease", CollectSettings(), None, "user")
    remote.pushed.clear()
    assert q.run_next().status == "done"
    child = store.get(NEW, meta.version + 1)
    assert child.status == "done" and child.trigger == "auto" and len(llm.calls) == 1
    assert store.default_version(NEW).version == child.version
    pushed = {(p.parent.name, p.name) for p in remote.pushed}
    assert (f"v{child.version}", "snapshot.zip") in pushed
    assert (f"v{meta.version}", "events.jsonl") in pushed


def test_worker_llm_is_built_from_env(monkeypatch):
    from alzgraph.agents.llm import OpenAILLM, llm_from_env
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert llm_from_env() is None
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    assert isinstance(llm_from_env(), OpenAILLM)


@pytest.mark.parametrize("broken", ["_settle", "push"])
def test_queue_keeps_running_after_a_failed_job(store, fake_steps, monkeypatch, broken):
    q = CollectionQueue(store, None, mode=ProcessMode.INLINE)
    first, _ = q.enqueue(NEW, "Huntington disease", CollectSettings(), None, "user")
    second, _ = q.enqueue("MONDO_0004975", "X", CollectSettings(), None, "user")
    calls = []
    real = q._settle if broken == "_settle" else store.push_version

    def once(*a, **k):
        calls.append(a)
        if len(calls) == 1:
            raise OSError("disk hiccup")
        return real(*a, **k)

    monkeypatch.setattr(q if broken == "_settle" else store,
                        "_settle" if broken == "_settle" else "push_version", once)
    q.start()
    try:
        _wait(lambda: store.get("MONDO_0004975", second.version).status in ("done", "failed"))
    finally:
        q.close()
    assert store.get("MONDO_0004975", second.version).status == "done"
    assert store.get(NEW, first.version).status in ("done", "failed")


# -- search -----------------------------------------------------------------------------
def test_search_rejects_short_query(c):
    assert c.get("/api/diseases/search", params={"q": " a "}).status_code == 400
    assert c.get("/api/diseases/search").status_code in (400, 422)


def test_search_returns_hits_and_caches(c, monkeypatch):
    routes_collect.cached_search.cache_clear()
    seen = []

    def fake(q, size=8):
        seen.append(q)
        return [{"id": "MONDO_0007739", "name": "Huntington disease", "description": "d"}]

    monkeypatch.setattr(opentargets, "search_diseases", fake)
    for _ in range(2):
        r = c.get("/api/diseases/search", params={"q": "Huntington"})
        assert r.status_code == 200 and r.json()[0]["id"] == "MONDO_0007739"
    assert seen == ["huntington"]


def test_search_network_error_502(c, monkeypatch):
    routes_collect.cached_search.cache_clear()

    def down(q, size=8):
        raise requests.ConnectionError("no route")

    monkeypatch.setattr(opentargets, "search_diseases", down)
    r = c.get("/api/diseases/search", params={"q": "Huntington"})
    assert r.status_code == 502 and "Open Targets" in r.json()["detail"]
    assert "no route" not in r.json()["detail"]


def test_search_diseases_parses_hits(monkeypatch):
    def gql(query, variables, timeout=60):
        assert variables == {"q": "hunt", "size": 3}
        assert timeout == opentargets.SEARCH_TIMEOUT_S == 10
        return {"search": {"hits": [{"id": "A", "name": "a", "description": None}]}}

    monkeypatch.setattr(opentargets, "ot_gql", gql)
    assert opentargets.search_diseases("hunt", size=3) == [
        {"id": "A", "name": "a", "description": ""}]
