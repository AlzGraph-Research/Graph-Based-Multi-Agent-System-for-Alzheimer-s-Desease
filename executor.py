"""Plugging the cluster into the web app's collection queue.

With `ALZGRAPH_CLUSTER=cloud`, the collection queue no longer starts each collection in a
local process itself: it submits a job to the main (cloud) orchestrator and waits. The
orchestrator either runs it on the Space's own worker slot (the old local process path) or
places it on a sleeping physical device. Progress from a device is written into the store
as it arrives, so the web app's live progress view works the same either way.
"""
from __future__ import annotations

import logging
import shutil
import threading
from collections.abc import Callable

from alzgraph.api.store import RunStore, VersionMeta

from .bundle import import_result, pack_payload
from .cloud import CloudOrchestrator
from .model import Job

logger = logging.getLogger(__name__)

# a collection's typical run time on the reference machine, by how much it re-runs
FULL_COLLECT_S = 20 * 60
FETCH_MORE_S = 8 * 60


class ClusterExecutor:
    def __init__(self, orch: CloudOrchestrator, store: RunStore):
        self.orch = orch
        self.store = store
        self._local: dict[str, Callable[[], int | str | None]] = {}
        self._relayed: dict[str, set[int]] = {}
        self._finished: dict[str, list[tuple[int, dict]]] = {}
        self.current: str | None = None
        self._lock = threading.Lock()
        orch.add_listener(self._on_event)

    def cloud_runner(self, job: Job, emit) -> dict:
        """The Space's own worker slot: run the collection in a local process."""
        run = self._local.get(job.id)
        if run is None:
            raise RuntimeError("this job has no local runner")
        return {"local": True, "code": run()}

    def execute(self, did: str, v: int, use_llm: bool, run_local: Callable[[], int | str | None],
                timeout_s: float) -> int | str | None:
        meta = self.store.get(did, v)
        est = FETCH_MORE_S if meta is not None and meta.parent is not None else FULL_COLLECT_S
        job = Job("collect", payload={"disease_id": did, "version": v, "use_llm": use_llm},
                  estimate_s=est)
        self._local[job.id] = run_local
        self._relayed[job.id] = set()
        with self._lock:
            self.current = job.id
        try:
            self.orch.submit(job, payload=pack_payload(self.store, did, v))
            done = self.orch.wait(job.id, timeout=timeout_s)
            if done.state not in ("done", "failed", "cancelled"):
                self.orch.cancel(job.id, "timed out")
                return "timeout"
            if done.state != "done":
                self._note(did, v, f"The cluster could not run this collection "
                                   f"({done.error or done.state}).")
                return 1
            if (done.result or {}).get("local"):
                return done.result.get("code")
            else:
                imported = import_result(self.store, self.orch.result_path(job.id).read_bytes(),
                                         did)
                logger.info("imported %s v%s from %s", did, imported, done.resource)
                for n, e in self._finished.get(job.id, []):
                    self.store.append_event(did, n, e)
            return 0
        finally:
            with self._lock:
                self.current = None
            self._local.pop(job.id, None)
            self._relayed.pop(job.id, None)
            self._finished.pop(job.id, None)
            if self.orch.blob_dir is not None:
                shutil.rmtree(self.orch.blob_dir / job.id, ignore_errors=True)

    def cancel_current(self, reason: str = "interrupted") -> None:
        with self._lock:
            jid = self.current
        if jid:
            self.orch.cancel(jid, reason)

    # -- live progress from a device -------------------------------------------------
    def _note(self, did: str, v: int, message: str) -> None:
        try:
            self.store.append_event(did, v, {"type": "note", "message": message})
        except Exception:  # noqa: BLE001
            logger.exception("note for %s v%s could not be written", did, v)

    def _on_event(self, job: Job, event: dict) -> None:
        if job.kind != "collect" or job.id not in self._relayed:
            return
        did, v = job.payload["disease_id"], int(job.payload["version"])
        kind = event.get("type")
        if kind == "job_placed":
            where = self.orch.resources.get(event.get("resource") or "")
            label = ("the cloud worker" if where is None or where.kind == "cloud"
                     else f"the sleeping device {where.id}")
            self._note(did, v, f"Running on {label} (attempt {event.get('attempt')}).")
        elif kind == "job_requeued":
            self._undo_relayed(job.id, did, v)
            self._note(did, v, f"Stopped on {event.get('resource')}: {event.get('reason')}. "
                               f"Placing it again.")
        elif kind == "progress":
            self._relay(job.id, did, event)

    def _relay(self, job_id: str, did: str, event: dict) -> None:
        n = event.get("version")
        if n is None:
            return
        n = int(n)
        if "event" in event:
            e = event["event"]
            if e.get("type") == "finished":
                # held until the result is imported: a follower that sees `finished`
                # reads the version's files next
                self._finished.setdefault(job_id, []).append((n, e))
            else:
                self.store.append_event(did, n, e)
        if "meta" in event:
            meta = VersionMeta.from_dict(event["meta"])
            if meta.disease_id != did:
                return
            if meta.status == "done":
                # its snapshot arrives with the result: until then it is still running
                meta.status, meta.finished_at = "running", None
            self.store.save(meta, push=False)
            self._relayed[job_id].add(n)

    def _undo_relayed(self, job_id: str, did: str, v: int) -> None:
        """A device was preempted: drop the automatic follow-up versions it had started,
        so the next attempt can create them again; reset the version itself."""
        for n in sorted(self._relayed.get(job_id, ())):
            if n == v:
                meta = self.store.get(did, v)
                if meta is not None and meta.status in ("running", "queued"):
                    meta.status = "queued"
                    self.store.save(meta, push=False)
                continue
            shutil.rmtree(self.store.version_dir(did, n), ignore_errors=True)
        self._relayed[job_id] = set()
        self._finished[job_id] = []
