"""The agent on every physical device (laptop, lab desktop).

Every few seconds it checks whether its owner is asleep (`IdlePolicy`), sends that
straight to the cloud orchestrator over the tailnet with the progress of its jobs, and
receives placements. A job
runs only while the device stays available: when the owner comes back or the sleep
window ends, the job is stopped at once and reported as preempted, so the cloud places
it again.
"""
from __future__ import annotations

import logging
import os
import platform
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .idle import IdlePolicy
from .runners import RUNNERS, Preempted

logger = logging.getLogger(__name__)


class CloudLink(Protocol):
    def heartbeat(self, node_id: str, state: dict, reports: list[dict]) -> dict: ...
    def payload(self, job_id: str) -> bytes: ...
    def put_result(self, job_id: str, data: bytes) -> None: ...


def estimate_speed(reference_s: float = 0.55) -> float:
    """Speed on a fixed workload like the ranking step (a random-walk-with-restart style
    sparse power iteration): `reference_s` divided by the time it took. The Space measures
    its own speed the same way at start-up, so only the ratio between devices matters,
    not `reference_s`."""
    import numpy as np
    from scipy import sparse
    rng = np.random.default_rng(0)
    n = 20000
    m = sparse.random(n, n, density=0.0008, random_state=rng, format="csr")
    v = np.ones(n) / n
    t0 = time.perf_counter()
    for _ in range(200):
        v = 0.85 * (m @ v) + 0.15 / n
    return round(max(0.1, reference_s / (time.perf_counter() - t0)), 2)


@dataclass
class _Running:
    job: dict
    thread: threading.Thread
    stop_reason: str | None = None


@dataclass
class NodeAgent:
    node_id: str
    link: CloudLink
    policy: IdlePolicy
    slots: int = 1
    speed: float = 1.0
    labels: tuple[str, ...] = ("collect",)
    workdir: Path | None = None
    address: str | None = None
    running: dict[str, _Running] = field(default_factory=dict)
    _reports: list[dict] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _stop: threading.Event = field(default_factory=threading.Event)

    def _report(self, r: dict) -> None:
        with self._lock:
            self._reports.append(r)

    def tick(self) -> dict:
        avail = self.policy.check(lending=bool(self.running),
                                  own_load=len(self.running) / (os.cpu_count() or 1))
        with self._lock:
            if not avail.available:
                for r in self.running.values():
                    r.stop_reason = r.stop_reason or avail.reason
            # snapshot the running jobs BEFORE draining the reports, in one go: a job
            # that ends in between is then in one or the other, never in neither
            running = list(self.running)
            reports, self._reports = self._reports, []
        # total slots and plain availability: the cloud subtracts its own placements
        state = {"available": avail.available, "reason": avail.reason,
                 "window_left_s": avail.window_left_s, "idle_s": avail.idle_s,
                 "slots": self.slots, "speed": self.speed, "labels": list(self.labels),
                 "address": self.address or platform.node(), "running": running}
        try:
            resp = self.link.heartbeat(self.node_id, state, reports)
        except Exception as e:  # noqa: BLE001 - try again next tick, reports kept
            logger.warning("heartbeat failed: %s", e)
            with self._lock:
                self._reports = reports + self._reports
            return {}
        for jid in resp.get("cancel", []):
            with self._lock:
                if jid in self.running:
                    self.running[jid].stop_reason = "cancelled by the orchestrator"
        for a in resp.get("assignments", []):
            self._start(a["job"], bool(a.get("has_payload")))
        return resp

    def _start(self, job: dict, has_payload: bool) -> None:
        jid = job["id"]
        with self._lock:
            if jid in self.running:
                return
            if not self.policy.check(lending=bool(self.running)).available:
                self._reports.append({"job": jid, "type": "preempted",
                                      "reason": "device no longer available"})
                return
            t = threading.Thread(target=self._run, args=(job, has_payload),
                                 name=f"job-{jid}", daemon=True)
            self.running[jid] = _Running(job, t)
        t.start()

    def _run(self, job: dict, has_payload: bool) -> None:
        jid = job["id"]
        run = None
        try:
            runner = RUNNERS.get(job["kind"])
            if runner is None:
                raise RuntimeError(f"this device cannot run {job['kind']} jobs")
            self._report({"job": jid, "type": "started"})
            payload = self.link.payload(jid) if has_payload else b""
            run = runner(job, payload, lambda d: self._report({"job": jid, "type": "event",
                                                               "data": d}),
                         workdir=self.workdir)
            result = run.run(lambda: self.running[jid].stop_reason)
            self.link.put_result(jid, result)
            self._report({"job": jid, "type": "done", "result": {"node": self.node_id}})
        except Preempted as p:
            logger.info("job %s preempted: %s", jid, p)
            self._report({"job": jid, "type": "preempted", "reason": str(p)})
        except Exception as e:  # noqa: BLE001
            logger.exception("job %s failed", jid)
            self._report({"job": jid, "type": "failed", "error": f"{type(e).__name__}: {e}"[:300]})
        finally:
            if run is not None:
                run.cleanup()
            with self._lock:
                self.running.pop(jid, None)

    def run(self, every_s: float = 5.0) -> None:
        while not self._stop.is_set():
            self.tick()
            self._stop.wait(every_s)

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            for r in self.running.values():
                r.stop_reason = "node agent stopped"
