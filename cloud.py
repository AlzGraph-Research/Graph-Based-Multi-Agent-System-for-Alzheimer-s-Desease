"""The orchestrator. There is one, and it runs in the cloud (the Hugging Face Space). It
decides, for every job, which resource runs it: one of the Space's own worker slots, or a
physical device (a laptop whose owner is asleep).

Communication is pull-only: each device's node agent calls `heartbeat` every few seconds
over the tailnet, reporting whether it is available and how its jobs are going, and
receiving new placements and cancellations. The cloud never opens a connection into the
tailnet, which is what a Space running Tailscale in userspace-networking mode allows
(inbound only, no TUN device). A device that stops sending heartbeats while running a
job (lid closed, Wi-Fi gone) loses the job: it is placed again elsewhere.

Every message between components is kept in `trace` (a ring buffer) for the web UI's
agent communication graph.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .model import TERMINAL, Job, Placement, Resource
from .policy import Policy, RulePolicy, fits

logger = logging.getLogger(__name__)

CloudRunner = Callable[[Job, Callable[[dict], None]], dict | None]
Listener = Callable[[Job, dict], None]
NODE_TIMEOUT_S = 45.0
MAX_ATTEMPTS = 4
TRACE_LEN = 500


@dataclass
class Mailbox:
    """What a device has still to receive: placed jobs and jobs to stop."""
    outbox: list[str] = field(default_factory=list)
    cancel: set[str] = field(default_factory=set)


class CloudOrchestrator:
    def __init__(self, policy: Policy | None = None, blob_dir: Path | None = None,
                 clock: Callable[[], float] = time.time):
        self.policy = policy or RulePolicy()
        self.clock = clock
        self.resources: dict[str, Resource] = {}
        self.jobs: dict[str, Job] = {}
        self.mail: dict[str, Mailbox] = {}
        self._runners: dict[str, CloudRunner] = {}
        self._listeners: list[Listener] = []
        self._cv = threading.Condition()
        self._sched_lock = threading.Lock()
        self.blob_dir = Path(blob_dir) if blob_dir else None
        self.trace: deque[dict] = deque(maxlen=TRACE_LEN)
        self._trace_seq = 0
        self._last_pass = float("-inf")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- tracing -------------------------------------------------------------------
    def note(self, src: str, dst: str, msg: str, job: str | None = None, **extra) -> None:
        with self._cv:
            self._trace_seq += 1
            self.trace.append({"seq": self._trace_seq, "ts": self.clock(), "from": src,
                               "to": dst, "type": msg, "job": job, **extra})

    def add_listener(self, fn: Listener) -> None:
        self._listeners.append(fn)

    def _emit(self, job: Job, event: dict) -> None:
        for fn in list(self._listeners):
            try:
                fn(job, event)
            except Exception:  # noqa: BLE001 - a listener never breaks the orchestrator
                logger.exception("cluster listener failed")

    # -- resources -----------------------------------------------------------------
    def add_cloud_worker(self, rid: str, runner: CloudRunner, slots: int = 1,
                         speed: float = 1.0, labels=("collect", "rank")) -> Resource:
        with self._cv:
            r = Resource(rid, "cloud", slots=slots, speed=speed, labels=tuple(labels),
                         reason="cloud worker")
            self.resources[rid] = r
            self._runners[rid] = runner
        self.note(rid, "cloud-orchestrator", "register")
        return r

    # -- jobs ----------------------------------------------------------------------
    def submit(self, job: Job, payload: bytes | None = None) -> Job:
        with self._cv:
            self.jobs[job.id] = job
            if payload is not None:
                self._blob(job.id, "payload").write_bytes(payload)
                job.payload = {**job.payload, "has_payload": True}
            self._cv.notify_all()
        self.note("app", "cloud-orchestrator", "submit", job.id, job_kind=job.kind)
        self.schedule()
        return job

    def cancel(self, job_id: str, reason: str = "cancelled") -> None:
        with self._cv:
            job = self.jobs.get(job_id)
            if job is None or job.state in TERMINAL:
                return
            if job.resource in self.mail:
                self.mail[job.resource].cancel.add(job_id)
            self._finish(job, "cancelled", error=reason)

    def wait(self, job_id: str, timeout: float | None = None) -> Job:
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cv:
            while self.jobs[job_id].state not in TERMINAL:
                left = None if deadline is None else deadline - time.monotonic()
                if left is not None and left <= 0:
                    break
                self._cv.wait(left if left is not None else 1.0)
            return self.jobs[job_id]

    def _blob(self, job_id: str, name: str) -> Path:
        if self.blob_dir is None:
            raise RuntimeError("this orchestrator has no blob_dir for job files")
        d = self.blob_dir / job_id
        d.mkdir(parents=True, exist_ok=True)
        return d / name

    def payload_path(self, job_id: str) -> Path:
        return self._blob(job_id, "payload")

    def result_path(self, job_id: str) -> Path:
        return self._blob(job_id, "result")

    # -- state changes (caller holds the lock) --------------------------------------
    def _release(self, job: Job) -> None:
        r = self.resources.get(job.resource or "")
        if r is not None and job.id in r.running:
            r.running.remove(job.id)

    def _finish(self, job: Job, state: str, error: str | None = None,
                result: dict | None = None) -> None:
        self._release(job)
        job.state, job.error, job.result = state, error, result
        job.finished_at = self.clock()
        job.history.append({"resource": job.resource, "end": state, "at": job.finished_at,
                            "error": error})
        self._cv.notify_all()
        self._emit(job, {"type": "job_" + state, "resource": job.resource, "error": error})

    def _requeue(self, job: Job, why: str) -> None:
        """Hand a job that lost its resource back to the queue (or fail it after too many
        tries)."""
        self._release(job)
        job.history.append({"resource": job.resource, "end": "requeued", "at": self.clock(),
                            "error": why})
        self._emit(job, {"type": "job_requeued", "resource": job.resource, "reason": why})
        if job.attempts >= MAX_ATTEMPTS:
            self._finish(job, "failed", error=f"gave up after {job.attempts} attempts ({why})")
            return
        job.state, job.resource = "queued", None
        self._cv.notify_all()

    # -- scheduling ----------------------------------------------------------------
    def schedule(self) -> list[Placement]:
        """Ask the policy for placements and apply those still valid. The policy call (an
        LLM call can take seconds) runs without the state lock."""
        gap = getattr(self.policy, "min_interval_s", 0.0)
        if gap and self.clock() - self._last_pass < gap:
            return []  # a slow policy (an LLM) decides at most every `min_interval_s`
        if not self._sched_lock.acquire(blocking=False):
            return []  # a pass is running; it will see the new state next time
        try:
            with self._cv:
                queued = [Job(**{**j.__dict__}) for j in self.jobs.values()
                          if j.state == "queued"]
                resources = [Resource(**{**r.__dict__, "running": list(r.running)})
                             for r in self.resources.values()]
            if not queued or not any(r.usable() for r in resources):
                return []
            self._last_pass = self.clock()
            placements = self.policy.place(queued, resources)
            applied = []
            with self._cv:
                for p in placements:
                    job, r = self.jobs.get(p.job_id), self.resources.get(p.resource_id)
                    if job is None or r is None or job.state != "queued" \
                            or not fits(job, r, 1.0):
                        continue
                    job.state, job.resource = "placed", r.id
                    job.attempts += 1
                    r.running.append(job.id)
                    applied.append(p)
                    if r.id not in self._runners:  # a device or a remote worker: by mail
                        self.mail.setdefault(r.id, Mailbox()).outbox.append(job.id)
                self._cv.notify_all()
            for p in applied:
                self.note("cloud-orchestrator", p.resource_id, "place", p.job_id,
                          policy=self.policy.name)
                job = self.jobs[p.job_id]
                self._emit(job, {"type": "job_placed", "resource": p.resource_id,
                                 "attempt": job.attempts})
                if p.resource_id in self._runners:
                    threading.Thread(target=self._run_cloud, args=(p.job_id, p.resource_id),
                                     name=f"cloud-{p.job_id}", daemon=True).start()
            return applied
        finally:
            self._sched_lock.release()

    def _run_cloud(self, job_id: str, rid: str) -> None:
        job = self.jobs[job_id]
        with self._cv:
            job.state, job.started_at = "running", self.clock()
        self._emit(job, {"type": "job_running", "resource": rid})
        try:
            result = self._runners[rid](job, lambda e: self._emit(job, e))
            with self._cv:
                if job.state == "running":
                    self._finish(job, "done", result=result)
        except Exception as e:  # noqa: BLE001
            logger.exception("cloud job %s failed", job_id)
            with self._cv:
                if job.state == "running":
                    self._finish(job, "failed", error=f"{type(e).__name__}: {e}"[:300])
        self.note(rid, "cloud-orchestrator", "result", job_id, state=job.state)
        self.schedule()

    # -- physical devices ------------------------------------------------------------
    def heartbeat(self, node_id: str, state: dict, reports: list[dict]) -> dict:
        """One round with a device's node agent. `state`: whether it is available (owner
        asleep), its sleep window, slots, speed, labels. `reports`: its job progress since
        the last round ({job, type: started | event | preempted | done | failed, ...}).
        Returns its new placements and the jobs it must stop."""
        now = self.clock()
        with self._cv:
            r = self.resources.get(node_id)
            if r is None:
                # "cloud": another always-on worker on the tailnet (e.g. a second free Space)
                kind = "cloud" if state.get("kind") == "cloud" else "physical"
                r = self.resources[node_id] = Resource(node_id, kind)
                logger.info("%s worker %s joined", kind, node_id)
            if node_id in self._runners:
                raise ValueError(f"{node_id} is the orchestrator's own worker")
            r.last_seen = now
            r.slots = int(state.get("slots", 1))
            r.speed = float(state.get("speed", 1.0))
            r.labels = tuple(state.get("labels", ("collect", "rank")))
            r.available = bool(state.get("available"))
            r.window_left_s = state.get("window_left_s")
            r.reason = state.get("reason", "")
            r.address = state.get("address")
            # a job we placed there that the device no longer runs nor reports: lost
            mine = set(state.get("running", [])) | {x.get("job") for x in reports}
            box = self.mail.setdefault(node_id, Mailbox())
            for jid in list(r.running):
                job = self.jobs[jid]
                if job.state == "running" and jid not in mine and jid not in box.outbox:
                    self._requeue(job, f"{node_id} no longer runs it")
        self.note(node_id, "cloud-orchestrator", "heartbeat", available=r.available,
                  reports=len(reports))
        for rep in reports:
            self._report(node_id, rep)
        self.schedule()
        with self._cv:
            out = [self.jobs[j] for j in box.outbox if self.jobs[j].state == "placed"]
            box.outbox.clear()
            cancel = sorted(box.cancel)
            box.cancel.clear()
        for j in out:
            self.note("cloud-orchestrator", node_id, "assign", j.id)
        return {"assignments": [{"job": j.to_dict(),
                                 "has_payload": bool(j.payload.get("has_payload"))}
                                for j in out],
                "cancel": cancel}

    def payload(self, job_id: str) -> bytes:
        return self.payload_path(job_id).read_bytes()

    def put_result(self, job_id: str, data: bytes) -> None:
        job = self.jobs.get(job_id)
        if job is None or job.state not in ("placed", "running"):
            raise ValueError("job is not running")
        self.result_path(job_id).write_bytes(data)

    def _report(self, node_id: str, rep: dict) -> None:
        job_id, kind = rep.get("job"), rep.get("type")
        with self._cv:
            job = self.jobs.get(job_id)
            if job is None or job.state in TERMINAL or job.resource != node_id:
                return  # unknown, finished, or a stale report from an earlier placement
            if kind == "started":
                job.state, job.started_at = "running", self.clock()
            elif kind == "preempted":
                self._requeue(job, rep.get("reason") or "preempted on its device")
            elif kind == "done":
                self._finish(job, "done", result=rep.get("result"))
            elif kind == "failed":
                self._finish(job, "failed", error=rep.get("error"))
        if kind in ("started", "preempted", "done", "failed"):
            self.note(node_id, "cloud-orchestrator", kind, job_id, reason=rep.get("reason"))
        if kind == "started":
            self._emit(job, {"type": "job_running", "resource": node_id})
        elif kind == "event":
            self._emit(job, {"type": "progress", "resource": node_id, **rep.get("data", {})})

    def expire_nodes(self) -> None:
        """Devices that stopped sending heartbeats: unavailable, their jobs placed again."""
        now = self.clock()
        with self._cv:
            for r in self.resources.values():
                if r.id in self._runners or now - r.last_seen <= NODE_TIMEOUT_S:
                    continue
                r.available, r.reason = False, "no heartbeat"
                for jid in list(r.running):
                    self._requeue(self.jobs[jid], f"{r.id} stopped responding")

    # -- background loop -----------------------------------------------------------
    def start(self, every_s: float = 5.0) -> None:
        def loop():
            while not self._stop.wait(every_s):
                try:
                    self.expire_nodes()
                    self.schedule()
                except Exception:  # noqa: BLE001
                    logger.exception("cluster scheduling pass failed")
        self._thread = threading.Thread(target=loop, name="cluster-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def snapshot(self) -> dict:
        with self._cv:
            return {"policy": self.policy.name,
                    "resources": [r.to_dict() for r in self.resources.values()],
                    "jobs": [j.to_dict() for j in sorted(self.jobs.values(),
                                                        key=lambda j: j.submitted_at)][-100:],
                    "trace": list(self.trace)}
