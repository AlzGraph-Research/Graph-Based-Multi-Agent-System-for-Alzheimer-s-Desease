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
from alzgraph.pipeline.settings import CollectSettings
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


def test_seed_v1_settings_backfill(tmp_path, snapshot_zip):
    s = RunStore(tmp_path / "old")
    v1 = seed_alzheimer(s, snapshot_zip, None)
    assert v1.settings == {**CollectSettings().to_dict(), "include_kegg": False}
    # a v1 seeded before settings were recorded has settings {}: corrected in place
    s.save(replace(v1, settings={}))
    snap = s.snapshot_path(DID, 1).read_bytes()
    out = seed_mod.backfill_v1_settings(s, DID)
    assert out.settings == {**CollectSettings().to_dict(), "include_kegg": False}
    assert s.get(DID, 1).settings == out.settings
    assert s.snapshot_path(DID, 1).read_bytes() == snap  # never touched
    # a v1 with settings is left as it is
    s.save(replace(out, settings={**out.settings, "max_seeds": 99}))
    assert seed_mod.backfill_v1_settings(s, DID).settings["max_seeds"] == 99
