import pytest

from alzgraph.cluster.cloud import NODE_TIMEOUT_S, CloudOrchestrator
from alzgraph.cluster.model import Job, Resource
from alzgraph.cluster.policy import (Assignment, CloudOnlyPolicy, LLMPolicy, PlacementDecision,
                                     RulePolicy)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def node_state(available=True, window=8 * 3600, speed=2.0, running=()):
    return {"available": available, "window_left_s": window, "speed": speed, "slots": 1,
            "labels": ["collect", "rank"], "running": list(running)}


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def orch(clock, tmp_path):
    return CloudOrchestrator(policy=RulePolicy(), blob_dir=tmp_path, clock=clock)


def job(est=600, kind="collect", **kw):
    return Job(kind, estimate_s=est, **kw)


# -- policies -------------------------------------------------------------------------

def test_rules_prefer_a_fast_sleeping_laptop():
    res = [Resource("cloud", "cloud", speed=1.0),
           Resource("laptop", "physical", speed=2.0, window_left_s=3600)]
    assert [p.resource_id for p in RulePolicy().place([job()], res)] == ["laptop"]


def test_rules_skip_a_window_too_short_for_the_job():
    res = [Resource("cloud", "cloud"), Resource("laptop", "physical", speed=2.0,
                                                window_left_s=200)]
    assert [p.resource_id for p in RulePolicy().place([job(est=600)], res)] == ["cloud"]
    naive = RulePolicy(window_aware=False)
    assert [p.resource_id for p in naive.place([job(est=600)], res)] == ["laptop"]


def test_rules_never_use_an_awake_laptop_and_respect_slots():
    res = [Resource("cloud", "cloud"), Resource("laptop", "physical", available=False)]
    placed = RulePolicy().place([job(), job()], res)
    assert [p.resource_id for p in placed] == ["cloud"]


def test_priority_first():
    res = [Resource("cloud", "cloud")]
    low, high = job(), job(kind="rank", priority=1)
    assert RulePolicy().place([low, high], res)[0].job_id == high.id


def test_cloud_only_ignores_laptops():
    res = [Resource("cloud", "cloud", running=["x"]), Resource("laptop", "physical", speed=3)]
    assert CloudOnlyPolicy().place([job()], res) == []


class FakeLLM:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def structured(self, role, system, user, schema):
        self.calls.append((role, user))
        if self.error:
            raise self.error
        return self.answer


def test_llm_placements_are_validated():
    j1, j2, j3 = job(), job(), job(est=10_000)
    res = [Resource("cloud", "cloud"), Resource("laptop", "physical", speed=2.0,
                                                window_left_s=3600)]
    answer = PlacementDecision(reason="r", assignments=[
        Assignment(job_id=j1.id, resource_id="laptop"),
        Assignment(job_id=j2.id, resource_id="laptop"),   # laptop has one slot
        Assignment(job_id=j3.id, resource_id="cloud"),
        Assignment(job_id="nope", resource_id="cloud")])
    pol = LLMPolicy(FakeLLM(answer))
    placed = pol.place([j1, j2, j3], res)
    assert [(p.job_id, p.resource_id) for p in placed] == [(j1.id, "laptop"), (j3.id, "cloud")]
    assert pol.stats.invalid == 2


def test_llm_never_breaks_the_window_limit():
    j = job(est=7200)
    res = [Resource("laptop", "physical", speed=1.0, window_left_s=3600)]
    answer = PlacementDecision(reason="r", assignments=[Assignment(job_id=j.id,
                                                                   resource_id="laptop")])
    pol = LLMPolicy(FakeLLM(answer))
    assert pol.place([j], res) == [] and pol.stats.invalid == 1


def test_llm_failure_falls_back_to_rules():
    pol = LLMPolicy(FakeLLM(error=TimeoutError("slow")))
    placed = pol.place([job()], [Resource("cloud", "cloud")])
    assert len(placed) == 1 and pol.stats.fallbacks == 1


# -- the orchestrator -------------------------------------------------------------------

def test_job_flows_to_a_sleeping_laptop_and_back(orch):
    orch.heartbeat("laptop", node_state(), [])
    j = orch.submit(job())
    resp = orch.heartbeat("laptop", node_state(), [])
    assert [a["job"]["id"] for a in resp["assignments"]] == [j.id]
    orch.heartbeat("laptop", node_state(running=[j.id]), [{"job": j.id, "type": "started"}])
    assert orch.jobs[j.id].state == "running"
    orch.heartbeat("laptop", node_state(), [{"job": j.id, "type": "done", "result": {"ok": 1}}])
    assert orch.jobs[j.id].state == "done"
    assert orch.resources["laptop"].running == []
    types = [t["type"] for t in orch.trace]
    assert {"submit", "place", "assign", "started", "done"} <= set(types)


def test_preempted_job_goes_elsewhere(orch):
    for n in ("a", "b"):
        orch.heartbeat(n, node_state(), [])
    j = orch.submit(job())
    first = orch.jobs[j.id].resource
    other = "b" if first == "a" else "a"
    orch.heartbeat(first, node_state(running=[j.id]), [{"job": j.id, "type": "started"}])
    orch.heartbeat(first, node_state(available=False),
                   [{"job": j.id, "type": "preempted", "reason": "owner is back"}])
    assert orch.jobs[j.id].resource == other and orch.jobs[j.id].attempts == 2
    assert orch.jobs[j.id].history[0]["error"] == "owner is back"


def test_reports_from_an_old_placement_are_ignored(orch):
    for n in ("a", "b"):
        orch.heartbeat(n, node_state(), [])
    j = orch.submit(job())
    first = orch.jobs[j.id].resource
    orch.heartbeat(first, node_state(available=False),
                   [{"job": j.id, "type": "preempted", "reason": "x"}])
    second = orch.jobs[j.id].resource
    assert second != first
    orch.heartbeat(first, node_state(available=False), [{"job": j.id, "type": "done"}])
    assert orch.jobs[j.id].state == "placed"


def test_silent_device_loses_its_job(orch, clock):
    orch.heartbeat("laptop", node_state(), [])
    j = orch.submit(job())
    orch.heartbeat("laptop", node_state(running=[j.id]), [{"job": j.id, "type": "started"}])
    clock.t += NODE_TIMEOUT_S + 1
    orch.expire_nodes()
    assert orch.jobs[j.id].state == "queued"
    assert not orch.resources["laptop"].available


def test_job_the_device_forgot_is_requeued(orch):
    orch.heartbeat("laptop", node_state(), [])
    j = orch.submit(job())
    orch.heartbeat("laptop", node_state(running=[j.id]), [{"job": j.id, "type": "started"}])
    orch.heartbeat("laptop", node_state(available=False, running=[]), [])  # rebooted
    assert orch.jobs[j.id].state == "queued"


def test_cancel_reaches_the_device(orch):
    orch.heartbeat("laptop", node_state(), [])
    j = orch.submit(job())
    orch.heartbeat("laptop", node_state(running=[j.id]), [{"job": j.id, "type": "started"}])
    orch.cancel(j.id)
    resp = orch.heartbeat("laptop", node_state(running=[j.id]), [])
    assert resp["cancel"] == [j.id] and orch.jobs[j.id].state == "cancelled"


def test_cloud_worker_runs_in_process(orch):
    ran = []
    orch.add_cloud_worker("cloud", lambda j, emit: ran.append(j.id) or {"ok": True})
    j = orch.submit(job())
    done = orch.wait(j.id, timeout=5)
    assert done.state == "done" and ran == [j.id]


def test_failing_cloud_job(orch):
    def boom(j, emit):
        raise RuntimeError("no")
    orch.add_cloud_worker("cloud", boom)
    j = orch.submit(job())
    assert orch.wait(j.id, timeout=5).state == "failed"


def test_too_many_preemptions_fail_the_job(orch):
    orch.heartbeat("a", node_state(), [])
    j = orch.submit(job())
    for _ in range(4):
        orch.heartbeat("a", node_state(), [{"job": j.id, "type": "preempted", "reason": "x"}])
    assert orch.jobs[j.id].state == "failed"
