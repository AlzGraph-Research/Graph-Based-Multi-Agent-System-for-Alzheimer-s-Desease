"""Startup seeding: v1 from the pinned release, then v2 with KEGG and one default discovery."""
import logging
from dataclasses import replace

import pytest

from alzgraph.agents.schemas import Abstract
from alzgraph.api.jobs import Jobs
from alzgraph.api.limits import Limits
from alzgraph.api import seed as seed_mod
from alzgraph.api.seed import ensure_seeded
from alzgraph.api.store import RunStore, seed_alzheimer
from alzgraph.api.worker import CollectionQueue, ProcessMode
from alzgraph.discovery import flow as flow_mod
from tests.agents.fakes import FakeLLM
from tests.conftest import DID
from tests.pipeline.test_collect import calls, fake_steps  # noqa: F401 - fixtures


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(flow_mod, "search_literature", lambda *a, **k: [])
    monkeypatch.setenv("ALZGRAPH_APP_CACHE", str(tmp_path / "cache"))


@pytest.fixture
def no_fetch(snapshot_zip):
    """The pinned download, standing in with the tiny snapshot (whose v1 the store has)."""
    def fetch(url, sha256, dest):
        return snapshot_zip
    return fetch


def _llm():
    return FakeLLM({"orchestrator": [Abstract(text="Abstract text.", cited_pmids=[])] * 3})


def _parts(store, cfg, llm_factory=_llm):
    limits = Limits(store, cfg)
    queue = CollectionQueue(store, limits, mode=ProcessMode.INLINE)
    jobs = Jobs(store, limits, llm_factory, run_sync=True)
    return limits, queue, jobs


def _seed(store, queue, jobs, fetch):
    ensure_seeded(store, fetch=fetch, queue=queue, jobs=jobs)
    while queue.run_next() is not None:
        pass


def test_seed_creates_kegg_v2_and_default_discovery(store, cfg, no_fetch, fake_steps, calls,
                                                    caplog):
    caplog.set_level(logging.INFO)
    limits, queue, jobs = _parts(store, cfg)
    runs, questions = limits.runs.remaining(), limits.questions.remaining()
    _seed(store, queue, jobs, no_fetch)

    v2 = store.get(DID, 2)
    assert v2 is not None and v2.status == "done", v2 and v2.error
    assert v2.trigger == "seed" and v2.parent == 1
    assert v2.settings["include_kegg"] is True
    assert v2.changed == {"include_kegg": [False, True]}
    assert "kegg" in calls  # the KEGG step ran
    assert "opentargets" not in calls and "string" not in calls  # reused from v1
    assert store.default_version(DID).version == 2
    found = store.discoveries(DID)
    assert [(d["version"], d["status"]) for d in found] == [(2, "done")]
    # the seed jobs take no public run or question
    assert limits.runs.remaining() == runs and limits.questions.remaining() == questions
    assert not limits.llm_lock.locked()
    assert "default discovery" in caplog.text

    # a second start adds nothing
    _, queue2, jobs2 = _parts(store, cfg)
    _seed(store, queue2, jobs2, no_fetch)
    assert [v.version for v in store.versions(DID)] == [1, 2]
    assert len(store.discoveries(DID)) == 1


def test_seed_without_llm_makes_v2_but_no_discovery(store, cfg, no_fetch, fake_steps):
    _, queue, jobs = _parts(store, cfg, llm_factory=lambda: None)
    _seed(store, queue, jobs, no_fetch)
    assert store.get(DID, 2).status == "done"
    assert store.discoveries(DID) == []


def test_seed_v2_failure_keeps_v1_default_and_retries_once_per_start(
        store, cfg, no_fetch, fake_steps, monkeypatch):
    from alzgraph.pipeline import collect

    def offline_kegg(st, work, refresh):
        raise ConnectionError("KEGG could not be reached")

    real_kegg = collect.step_kegg
    monkeypatch.setattr(collect, "step_kegg", offline_kegg)
    _, queue, jobs = _parts(store, cfg)
    _seed(store, queue, jobs, no_fetch)
    v2 = store.get(DID, 2)
    assert v2.status == "failed" and "KEGG could not be reached" in v2.error
    assert store.default_version(DID).version == 1
    assert store.discoveries(DID) == []

    # the next start retries the same version (no new failed versions pile up)
    monkeypatch.setattr(collect, "step_kegg", real_kegg)
    _, queue2, jobs2 = _parts(store, cfg)
    _seed(store, queue2, jobs2, no_fetch)
    assert [v.version for v in store.versions(DID)] == [1, 2]
    assert store.get(DID, 2).status == "done"
    assert sum(e["type"] == "finished" for e in store.events(DID, 2)) == 1
    assert len(store.discoveries(DID)) == 1


RELEASE_SETTINGS = {"seed_min_score": 0.5, "max_seeds": 300, "partners_per_seed": 10,
                    "string_min_score": 700, "include_kegg": False, "papers_per_gene": 5}


class RecordingRemote:
    def __init__(self):
        self.pushed = []

    def pull(self, root):
        pass

    def push(self, paths):
        self.pushed.extend(paths)


def test_seed_v1_settings_backfill(tmp_path, snapshot_zip):
    remote = RecordingRemote()
    s = RunStore(tmp_path / "old", remote=remote)
    v1 = seed_alzheimer(s, snapshot_zip, None)
    assert v1.settings == RELEASE_SETTINGS
    # a v1 seeded before settings were recorded has settings {}: corrected in place
    s.save(replace(v1, settings={}), push=False)
    snap = s.snapshot_path(DID, 1).read_bytes()
    remote.pushed.clear()
    out = seed_mod.backfill_v1_settings(s, DID)
    assert out.settings == RELEASE_SETTINGS
    assert s.get(DID, 1).settings == out.settings
    assert s.snapshot_path(DID, 1).read_bytes() == snap  # never touched
    assert remote.pushed == [s.version_dir(DID, 1) / "meta.json"]  # only the meta is pushed
    # a v1 with settings is left as it is
    remote.pushed.clear()
    s.save(replace(out, settings={**out.settings, "max_seeds": 99}), push=False)
    assert seed_mod.backfill_v1_settings(s, DID).settings["max_seeds"] == 99
    assert remote.pushed == []


def test_seed_discovery_skips_when_one_appeared_meanwhile(store, cfg, fake_steps):
    limits, _, jobs = _parts(store, cfg)
    meta = store.default_version(DID)
    store.save_discovery({"id": "x", "disease_id": DID, "disease_name": "Test disease",
                          "version": meta.version, "status": "done", "created_at": "z"})
    # called directly (as a second start racing the first would): nothing new is started
    assert jobs.start_unmetered(DID, meta.version, seed_mod.Focus()) is True
    assert [d["id"] for d in store.discoveries(DID)] == ["x"]
    assert not limits.llm_lock.locked()


def test_startup_reports_a_failed_kegg_seed_step(cfg, tmp_path, snapshot_zip, monkeypatch, caplog):
    from alzgraph.api import __main__ as main_mod

    def broken(*a, **k):
        raise RuntimeError("queue is broken")

    monkeypatch.setattr(main_mod, "seed_kegg_version", broken)
    app, _ = main_mod.build_app(replace(cfg, data_root=tmp_path / "fresh"),
                                fetch=lambda url, sha, dest: snapshot_zip)
    assert "Alzheimer KEGG v2 seeding failed" in caplog.text
    assert "starting without the Alzheimer run" not in caplog.text
    assert app.state.store.get(DID, 1).status == "done"


def _failed_seed_discovery(store, i):
    store.save_discovery({"id": f"f{i}", "disease_id": DID, "disease_name": "Test disease",
                          "version": 2, "status": "failed", "trigger": "seed",
                          "created_at": f"2026-12-0{i}", "events": []})


@pytest.mark.parametrize("failed, started", [(1, True), (2, False)])
def test_default_discovery_gives_up_after_two_failures(store, cfg, no_fetch, fake_steps,
                                                       failed, started):
    _, queue, jobs = _parts(store, cfg, llm_factory=lambda: None)
    _seed(store, queue, jobs, no_fetch)  # v2 done, no LLM: no discovery
    for i in range(failed):
        _failed_seed_discovery(store, i + 1)
    _, queue2, jobs2 = _parts(store, cfg)
    _seed(store, queue2, jobs2, no_fetch)
    done = [d for d in store.discoveries(DID) if d["status"] == "done"]
    assert bool(done) is started
    if started:
        assert done[0]["trigger"] == "seed"


def test_failed_user_discoveries_do_not_stop_the_default_one(store, cfg, no_fetch, fake_steps):
    _, queue, jobs = _parts(store, cfg, llm_factory=lambda: None)
    _seed(store, queue, jobs, no_fetch)
    for i in (1, 2):
        store.save_discovery({"id": f"u{i}", "disease_id": DID, "disease_name": "Test disease",
                              "version": 2, "status": "failed", "created_at": f"2026-12-0{i}"})
    _, queue2, jobs2 = _parts(store, cfg)
    _seed(store, queue2, jobs2, no_fetch)
    assert any(d["status"] == "done" for d in store.discoveries(DID))
