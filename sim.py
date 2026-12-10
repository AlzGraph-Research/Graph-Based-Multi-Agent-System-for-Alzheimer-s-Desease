"""A discrete-time simulator of the hybrid cluster.

It runs the REAL `CloudOrchestrator` (placement, heartbeats, preemption, requeueing) and
the REAL `IdlePolicy` (sleep windows, input idle time) on a simulated clock. Only the
devices' owners, the job arrivals and the job run times are simulated:

- each device has a sleep window; inside it the owner sometimes wakes up and uses the
  device for a while (which preempts our job there), and some devices drop off the
  network now and then (lid closed, Wi-Fi);
- jobs arrive at random, more during the day: collections (15-25 min on the reference
  machine) and ranking jobs (3-8 min, interactive, higher priority);
- a job's real run time is its estimate times a random factor, divided by the device's
  speed. A preempted job loses its work and starts over elsewhere.
"""
from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .cloud import CloudOrchestrator
from .idle import IdlePolicy, SleepSchedule
from .model import Job

START = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)  # a Monday


@dataclass
class DeviceSpec:
    id: str
    speed: float
    window: str
    wake_per_hour: float = 0.1     # owner wakes up during the window, per hour
    wake_minutes: tuple[int, int] = (5, 40)
    drop_per_hour: float = 0.0     # leaves the network for a while, per hour
    kind: str = "physical"
    slots: int = 1


DEFAULT_DEVICES = [
    DeviceSpec("cloud-space", 1.0, "00:00-24:00", wake_per_hour=0, kind="cloud"),
    DeviceSpec("lab-desktop", 2.5, "20:00-08:00; sat-sun 00:00-24:00", wake_per_hour=0.03),
    DeviceSpec("laptop-a", 1.8, "23:30-07:00", wake_per_hour=0.15),
    DeviceSpec("laptop-b", 1.5, "01:00-09:00; 12:00-13:00", wake_per_hour=0.3,
               wake_minutes=(5, 25)),
    DeviceSpec("laptop-c", 2.0, "00:00-06:30", wake_per_hour=0.05, drop_per_hour=0.25),
]


@dataclass
class Workload:
    days: float = 3.0
    collect_per_hour_day: float = 1.5
    collect_per_hour_night: float = 0.5
    rank_per_hour_day: float = 4.0
    rank_per_hour_night: float = 1.0
    runtime_sigma: float = 0.35  # lognormal spread of real vs estimated run time


@dataclass
class _Run:
    job_id: str
    started: float
    ends: float


@dataclass
class SimDevice:
    spec: DeviceSpec
    rng: random.Random
    clock: callable
    active_until: float = -1.0   # owner using the device until then
    last_input: float = -1e9
    offline_until: float = -1.0
    run: dict[str, _Run] = field(default_factory=dict)
    reports: list[dict] = field(default_factory=list)
    policy: IdlePolicy | None = None

    def __post_init__(self):
        sched = SleepSchedule.parse(self.spec.window)
        self.policy = IdlePolicy(
            sched, min_idle_s=600, return_idle_s=60,
            idle_reader=lambda: self.clock() - self.last_input,
            load_reader=lambda: None,
            clock=lambda: START + timedelta(seconds=self.clock()))

    def step(self, now: float, dt: float) -> None:
        s = self.spec
        if s.kind == "physical":
            in_window = self.policy.schedule.left(START + timedelta(seconds=now)) is not None
            if not in_window:
                self.last_input = now  # awake: the owner works on it all day
            elif now >= self.active_until and self.rng.random() < s.wake_per_hour * dt / 3600:
                self.active_until = now + 60 * self.rng.uniform(*s.wake_minutes)
            if now < self.active_until:
                self.last_input = now
            if now >= self.offline_until and self.rng.random() < s.drop_per_hour * dt / 3600:
                self.offline_until = now + 60 * self.rng.uniform(2, 20)
                self.run.clear()  # the job dies with the connection

    def finished(self, now: float) -> None:
        for jid, r in list(self.run.items()):
            if now >= r.ends:
                self.reports.append({"job": jid, "type": "done", "result": {}})
                del self.run[jid]


@dataclass
class Result:
    policy: str
    seed: int
    submitted: int
    completed: int
    failed: int
    turnaround_mean_min: float
    turnaround_p95_min: float
    wait_mean_min: float
    rank_turnaround_mean_min: float
    preemptions: int
    wasted_min: float
    physical_share: float
    cloud_busy_share: float
    policy_calls: int = 0
    invalid: int = 0
    fallbacks: int = 0
    decision_latency_s: float = 0.0


def _pctl(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def simulate(policy, seed: int = 0, devices: list[DeviceSpec] | None = None,
             workload: Workload | None = None, tick_s: float = 30.0,
             decision_latency=None) -> Result:
    """Run one simulation. A job placed by an LLM pass starts as much later as that call
    took (its measured latency, or the simulated LLM's simulated one)."""
    if decision_latency is None:
        def decision_latency(p):
            st = getattr(p, "stats", None)
            return st.latency_s[-1] if st and st.latency_s else 0.0
    devices = devices or DEFAULT_DEVICES
    wl = workload or Workload()
    rng = random.Random(seed)
    now = 0.0
    clock = lambda: now  # noqa: E731
    orch = CloudOrchestrator(policy=policy, clock=lambda: now)
    if hasattr(policy, "clock"):
        policy.clock = lambda: now
    devs = {d.id: SimDevice(d, random.Random(rng.random()), clock) for d in devices}
    true_runtime: dict[str, float] = {}
    attempts_started: dict[str, float] = {}
    lost = {"n": 0, "s": 0.0}
    busy = {d.id: 0.0 for d in devices}

    def on_event(job, event):  # any requeue: owner back, window over, device dropped
        if event["type"] == "job_requeued":
            lost["n"] += 1
            lost["s"] += now - attempts_started.get(job.id, now)
    orch.add_listener(on_event)
    work_on: dict[str, float] = {"physical": 0.0, "cloud": 0.0}

    def arrival_rate(kind: str, t: float) -> float:
        hour = (START + timedelta(seconds=t)).hour
        day = 8 <= hour < 20
        if kind == "collect":
            return wl.collect_per_hour_day if day else wl.collect_per_hour_night
        return wl.rank_per_hour_day if day else wl.rank_per_hour_night

    end = wl.days * 86400
    while now < end:
        for kind in ("collect", "rank"):
            if rng.random() < arrival_rate(kind, now) * tick_s / 3600:
                est = 60 * (rng.uniform(15, 25) if kind == "collect" else rng.uniform(3, 8))
                job = Job(kind, estimate_s=est, priority=1 if kind == "rank" else 0)
                job.submitted_at = now
                true_runtime[job.id] = est * rng.lognormvariate(0, wl.runtime_sigma)
                orch.submit(job)
        for d in devs.values():
            d.step(now, tick_s)
            d.finished(now)
            if now < d.offline_until:
                continue
            lending = bool(d.run)
            avail = d.policy.check(lending=lending) if d.spec.kind == "physical" else None
            if avail is not None and not avail.available and d.run:
                for jid, r in d.run.items():
                    d.reports.append({"job": jid, "type": "preempted", "reason": avail.reason})
                d.run.clear()
            state = {"kind": d.spec.kind, "slots": d.spec.slots, "speed": d.spec.speed,
                     "labels": ["collect", "rank"], "running": list(d.run),
                     "available": True if avail is None else avail.available,
                     "window_left_s": None if avail is None else avail.window_left_s}
            reports, d.reports = d.reports, []
            resp = orch.heartbeat(d.spec.id, state, reports)
            for a in resp["assignments"]:
                jid = a["job"]["id"]
                delay = decision_latency(policy)
                start = now + delay
                attempts_started[jid] = start
                d.run[jid] = _Run(jid, start, start + true_runtime[jid] / d.spec.speed)
                d.reports.append({"job": jid, "type": "started"})
            for jid in resp["cancel"]:
                d.run.pop(jid, None)
        for d in devs.values():
            if d.run:
                busy[d.spec.id] += tick_s
        orch.expire_nodes()
        now += tick_s

    jobs = list(orch.jobs.values())
    done = [j for j in jobs if j.state == "done"]
    for j in done:
        kind = orch.resources[j.resource].kind
        work_on[kind] += true_runtime[j.id]
    turn = [(j.finished_at - j.submitted_at) / 60 for j in done]
    waits = [((j.started_at or j.finished_at) - j.submitted_at) / 60 for j in done]
    rank = [(j.finished_at - j.submitted_at) / 60 for j in done if j.kind == "rank"]
    total_work = sum(work_on.values()) or 1.0
    stats = getattr(policy, "stats", None)
    cloud_ids = [d.id for d in devices if d.kind == "cloud"]
    return Result(
        policy=policy.name, seed=seed, submitted=len(jobs), completed=len(done),
        failed=sum(j.state == "failed" for j in jobs),
        turnaround_mean_min=statistics.fmean(turn) if turn else float("nan"),
        turnaround_p95_min=_pctl(turn, 0.95),
        wait_mean_min=statistics.fmean(waits) if waits else float("nan"),
        rank_turnaround_mean_min=statistics.fmean(rank) if rank else float("nan"),
        preemptions=lost["n"], wasted_min=lost["s"] / 60,
        physical_share=work_on["physical"] / total_work,
        cloud_busy_share=sum(busy[c] for c in cloud_ids) / (end * max(1, len(cloud_ids))),
        policy_calls=stats.calls if stats else 0,
        invalid=stats.invalid if stats else 0,
        fallbacks=stats.fallbacks if stats else 0,
        decision_latency_s=(statistics.fmean(stats.latency_s)
                            if stats and stats.latency_s else 0.0))

