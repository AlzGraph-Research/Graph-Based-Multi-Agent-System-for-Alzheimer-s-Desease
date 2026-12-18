"""Placement policies: which queued job goes to which resource.

Two "brains" for the main (cloud) orchestrator, compared by `alzgraph.cluster.bench`:

- `RulePolicy`: a deterministic load balancer. For each queued job (priority, then FIFO)
  it takes the usable resource with the earliest expected finish, using a physical
  device only when its sleep window is long enough for the job (with a safety margin).
- `LLMPolicy`: asks an LLM (Claude or Gemini, through the free gateway) for the
  placements. Every answer is checked; invalid placements are dropped and counted, and
  a failed call falls back to the rules so jobs never stall.

Both see the same state and return a list of `Placement`s.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel

from .model import Job, Placement, Resource

logger = logging.getLogger(__name__)


class Policy(Protocol):
    name: str

    def place(self, queued: list[Job], resources: list[Resource]) -> list[Placement]: ...


def _order(queued: list[Job]) -> list[Job]:
    return sorted(queued, key=lambda j: (-j.priority, j.submitted_at))


def fits(job: Job, r: Resource, margin: float) -> bool:
    """Can `r` take `job` now? A physical device must be available, and its sleep window
    must outlast the job's expected run time on it times `margin`."""
    if job.kind not in r.labels or not r.usable():
        return False
    if r.kind == "physical" and r.window_left_s is not None:
        return r.window_left_s >= job.est / r.speed * margin
    return True


@dataclass
class RulePolicy:
    """Earliest-expected-finish load balancing with sleep-window awareness.

    `physical_bias_s` is subtracted from a physical device's expected finish: a positive
    value prefers the free laptops over the (shared, slow) cloud worker when they are
    about as fast. `window_margin` (>= 1) leaves room for a job that runs longer than its
    estimate, so it is less likely to be cut off at the end of the window.
    """
    window_margin: float = 1.3
    physical_bias_s: float = 60.0
    window_aware: bool = True
    name: str = "rules"

    def place(self, queued: list[Job], resources: list[Resource]) -> list[Placement]:
        running = {r.id: list(r.running) for r in resources}
        out: list[Placement] = []
        for job in _order(queued):
            best, best_score = None, float("inf")
            for r in resources:
                view = Resource(**{**r.__dict__, "running": running[r.id]})
                if not fits(job, view, self.window_margin if self.window_aware else 0.0):
                    continue
                score = job.est / r.speed * (1 + 0.25 * len(running[r.id]))
                if r.kind == "physical":
                    score -= self.physical_bias_s
                if score < best_score:
                    best, best_score = r, score
            if best is not None:
                running[best.id].append(job.id)
                out.append(Placement(job.id, best.id))
        return out


class CloudOnlyPolicy(RulePolicy):
    """Baseline: never use the physical devices."""

    def __init__(self):
        super().__init__()
        self.name = "cloud-only"

    def place(self, queued, resources):
        return super().place(queued, [r for r in resources if r.kind == "cloud"])


# --- the LLM brain --------------------------------------------------------------------

class Assignment(BaseModel):
    job_id: str
    resource_id: str


class PlacementDecision(BaseModel):
    assignments: list[Assignment]
    reason: str


SYSTEM = """You are the main orchestrator of a hybrid compute cluster for a biomedical \
research app. You place queued jobs on resources.

Rules you must follow:
- Only place a job on a resource listed with free_slots > 0, whose labels include the
  job's kind. Never exceed free_slots.
- A "physical" resource is a person's laptop, lent only while they sleep. Use it only if
  available is true, and only if window_left_s is at least the job's expected run time on
  it (est_s / speed) with some margin: a job still running when the window ends is killed
  and its work is lost.
- Prefer finishing jobs early: faster resources (higher speed) finish sooner. Laptops are
  free and take load off the cloud worker.
- Higher priority jobs first, then older jobs. You may leave a job queued.
Answer with the list of assignments and one short reason."""


def state_prompt(queued: list[Job], resources: list[Resource], now: float) -> str:
    jobs = [{"job_id": j.id, "kind": j.kind, "est_s": round(j.est), "priority": j.priority,
             "waiting_s": round(now - j.submitted_at)} for j in _order(queued)]
    res = [{"resource_id": r.id, "kind": r.kind, "speed": r.speed, "free_slots": r.free_slots,
            "labels": list(r.labels), "available": r.kind == "cloud" or r.available,
            "window_left_s": None if r.window_left_s is None else round(r.window_left_s)}
           for r in resources]
    return json.dumps({"queued_jobs": jobs, "resources": res}, separators=(",", ":"))


@dataclass
class LLMStats:
    calls: int = 0
    failures: int = 0
    fallbacks: int = 0
    invalid: int = 0
    latency_s: list[float] = field(default_factory=list)


@dataclass
class LLMPolicy:
    """Placement by an LLM. `llm` follows `alzgraph.agents.llm.LLM` (e.g. the OpenAI
    client pointed at the free gateway). `clock` gives "now" for the waiting times."""
    llm: object
    fallback: RulePolicy = field(default_factory=RulePolicy)
    clock: callable = time.time
    name: str = "llm"
    min_interval_s: float = 15.0  # the orchestrator asks at most this often
    stats: LLMStats = field(default_factory=LLMStats)
    last_reason: str = ""

    def place(self, queued: list[Job], resources: list[Resource]) -> list[Placement]:
        if not queued or not any(r.usable() for r in resources):
            return []
        self.stats.calls += 1
        t0 = time.perf_counter()
        try:
            decision = self.llm.structured("orchestrator", SYSTEM,
                                           state_prompt(queued, resources, self.clock()),
                                           PlacementDecision)
        except Exception as e:  # noqa: BLE001 - any LLM failure: fall back to the rules
            logger.warning("LLM placement failed (%s); using the rules", e)
            self.stats.failures += 1
            self.stats.fallbacks += 1
            return self.fallback.place(queued, resources)
        finally:
            simulated = getattr(self.llm, "simulated_latency_s", None)
            self.stats.latency_s.append(simulated if simulated is not None
                                        else time.perf_counter() - t0)
        self.last_reason = decision.reason
        return self.validate(decision, queued, resources)

    def validate(self, decision: PlacementDecision, queued: list[Job],
                 resources: list[Resource]) -> list[Placement]:
        """Keep only placements the rules allow (window check with no margin: the LLM is
        trusted to choose the margin, not to break the hard limit)."""
        jobs = {j.id: j for j in queued}
        free = {r.id: r.free_slots for r in resources}
        by_id = {r.id: r for r in resources}
        out, seen = [], set()
        for a in decision.assignments:
            job, r = jobs.get(a.job_id), by_id.get(a.resource_id)
            if job is None or r is None or a.job_id in seen or free.get(r.id, 0) <= 0 \
                    or not fits(job, r, 1.0):
                self.stats.invalid += 1
                continue
            seen.add(a.job_id)
            free[r.id] -= 1
            out.append(Placement(job.id, r.id))
        return out
