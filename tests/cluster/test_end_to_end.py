"""The web app's collection queue, through the cluster, onto a (simulated) sleeping laptop.

The node agent, the orchestrator, the executor, the payload/result bundles and the real
`collect_version` all run; only the network steps are faked (tests.pipeline fixtures) and
the collection runs in a thread instead of a child process (so the fakes apply).
"""
import threading
import time

import pytest

from alzgraph.api.store import RunStore, seed_alzheimer
from alzgraph.api.worker import CollectionQueue
from alzgraph.cluster import runners
from alzgraph.cluster.cloud import CloudOrchestrator
from alzgraph.cluster.executor import ClusterExecutor
from alzgraph.cluster.idle import Availability
from alzgraph.cluster.node import NodeAgent
from alzgraph.cluster.policy import RulePolicy
from alzgraph.cluster.runners import CollectRun, Preempted
from alzgraph.cluster.bundle import pack_result
from alzgraph.snapshot import export_snapshot
from tests.pipeline.test_collect import calls, fake_steps  # noqa: F401 - fixtures


class InThreadCollect(CollectRun):
    """CollectRun with the collection in this process (so the test's fakes apply)."""
    hold = threading.Event()

    def run(self, should_stop, poll_s=0.05, max_s=60):
        from alzgraph.pipeline.collect import collect_version
        store = RunStore(self.root, sweep=False)
        done = threading.Event()
        t = threading.Thread(target=lambda: (collect_version(
            store, self.did, self.version,
            lambda e: store.append_event(self.did, self.version, e)), done.set()))
        t.start()
        while not done.is_set() or self.hold.is_set():
            time.sleep(poll_s)
            self.relay()
            why = should_stop()
            if why:
                raise Preempted(why)
        t.join()
        self.relay()
        return pack_result(self.root, self.did, self._versions())


class SwitchPolicy:
    """An idle policy the test turns on and off."""
    def __init__(self):
        self.asleep = True

    def check(self, lending=False, own_load=0.0):
        if self.asleep:
            return Availability(True, "asleep", 8 * 3600, 3600)
        return Availability(False, "owner is back (recent input)", 8 * 3600, 1)


@pytest.fixture
def store(tmp_path, tiny_work):
    s = RunStore(tmp_path / "store")
    seed_alzheimer(s, export_snapshot(tiny_work, tmp_path / "dist"), None)
    return s


@pytest.fixture
def cluster(store, tmp_path, monkeypatch):
    monkeypatch.setitem(runners.RUNNERS, "collect", InThreadCollect)
    orch = CloudOrchestrator(policy=RulePolicy(), blob_dir=tmp_path / "jobs")
    ex = ClusterExecutor(orch, store)
    local_runs = []

    def cloud_runner(job, emit):
        local_runs.append(job.id)
        return ex.cloud_runner(job, emit)
    orch.add_cloud_worker("cloud-space", cloud_runner, speed=1.0)
    idle = SwitchPolicy()
    node = NodeAgent("laptop-1", orch, idle, speed=3.0, labels=("collect",))
    stop = threading.Event()

    def beat():
        while not stop.is_set():
            node.tick()
            stop.wait(0.05)
    t = threading.Thread(target=beat, daemon=True)
    t.start()
    while "laptop-1" not in orch.resources:
        time.sleep(0.01)
    yield orch, ex, idle, local_runs
    stop.set()
    t.join(5)


def fetch_more(store):
    v1 = store.default_version("MONDO_0004975") or store.versions(store._disease_ids()[0])[-1]
    settings = {**v1.settings, "papers_per_gene": v1.settings["papers_per_gene"] + 1}
    return store.new_version(v1.disease_id, v1.disease_name, settings, parent=v1.version,
                             trigger="fetch_more")


def test_collection_runs_on_the_sleeping_laptop(store, cluster, fake_steps):  # noqa: F811
    orch, ex, idle, local_runs = cluster
    meta = fetch_more(store)
    q = CollectionQueue(store, None, cluster=ex)
    q._pending.append((meta.disease_id, meta.version))
    final = q.run_next()
    assert final.status == "done", final.error
    assert store.snapshot_path(meta.disease_id, meta.version).exists()
    assert local_runs == []
    job = next(iter(orch.jobs.values()))
    assert job.resource == "laptop-1" and job.state == "done"
    events = store.events(meta.disease_id, meta.version)
    messages = [e.get("message", "") for e in events if e["type"] == "note"]
    assert any("sleeping device laptop-1" in m for m in messages)
    types = [e["type"] for e in events]
    assert "agent" in types or "stage" in types  # relayed live from the laptop
    assert types[-1] == "finished" and types.count("finished") == 1
    assert store.kb(meta.disease_id, meta.version) is not None


def test_owner_returns_and_the_cloud_takes_over(store, cluster, fake_steps):  # noqa: F811
    orch, ex, idle, local_runs = cluster
    meta = fetch_more(store)
    InThreadCollect.hold.set()  # keep the laptop's run going until the owner returns
    q = CollectionQueue(store, None, cluster=ex)

    def owner_comes_back():
        while not any(j.state == "running" for j in orch.jobs.values()):
            time.sleep(0.02)
        time.sleep(0.2)
        idle.asleep = False
        # keep the laptop's run going until the node agent has stopped it
        while not any(h["end"] == "requeued" for j in orch.jobs.values() for h in j.history):
            time.sleep(0.02)
        InThreadCollect.hold.clear()
    threading.Thread(target=owner_comes_back, daemon=True).start()
    # the cloud slot runs the plain local path, here in-process with the fakes
    from alzgraph.pipeline.collect import collect_version
    q._execute_process = lambda did, v, use_llm: (collect_version(
        store, did, v, lambda e: store.append_event(did, v, e)), 0)[1]
    q._pending.append((meta.disease_id, meta.version))
    final = q.run_next()
    assert final.status == "done", final.error
    job = next(iter(orch.jobs.values()))
    assert [h["end"] for h in job.history] == ["requeued", "done"]
    assert job.history[0]["resource"] == "laptop-1" and job.resource == "cloud-space"
    assert local_runs == [job.id]
    notes = [e["message"] for e in store.events(meta.disease_id, meta.version)
             if e["type"] == "note"]
    assert any("owner is back" in m for m in notes)
