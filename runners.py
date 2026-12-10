"""Running a job on a physical device: unpack the payload into a scratch store, run the
collection in a child process, relay progress, pack the result.

The collection runs in its own process so the node agent can stop it at once when the
device's owner comes back.
"""
from __future__ import annotations

import json
import logging
import multiprocessing
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from .bundle import pack_result, unpack

logger = logging.getLogger(__name__)


class Preempted(Exception):
    pass


def _collect_child(root: str, disease_id: str, version: int, use_llm: bool) -> None:
    from alzgraph.api.worker import run_in_child
    run_in_child(root, disease_id, version, use_llm=use_llm)


class CollectRun:
    """One collection on this device. `report(data)` gets progress dicts:
    {"version": n, "event": {...}} and {"version": n, "meta": {...}}."""

    def __init__(self, job: dict, payload: bytes, report: Callable[[dict], None],
                 workdir: Path | None = None):
        self.job = job
        self.did = job["payload"]["disease_id"]
        self.version = int(job["payload"]["version"])
        self.use_llm = bool(job["payload"].get("use_llm", True))
        self.report = report
        self.root = Path(tempfile.mkdtemp(prefix=f"alzgraph-{job['id']}-", dir=workdir))
        unpack(payload, self.root)
        self._sent: dict[int, int] = {}  # version -> last event seq relayed
        self._meta_seen: dict[int, str] = {}
        self.proc = None

    def _versions(self) -> list[int]:
        base = self.root / "runs" / self.did
        return sorted(int(p.name[1:]) for p in base.glob("v*") if p.name[1:].isdigit()
                      and int(p.name[1:]) >= self.version)

    def relay(self) -> None:
        for v in self._versions():
            vdir = self.root / "runs" / self.did / f"v{v}"
            meta = vdir / "meta.json"
            if meta.exists():
                text = meta.read_text(encoding="utf-8", errors="replace")
                if text and text != self._meta_seen.get(v):
                    try:
                        self.report({"version": v, "meta": json.loads(text)})
                        self._meta_seen[v] = text
                    except json.JSONDecodeError:
                        pass  # caught mid-write; next pass
            ev = vdir / "events.jsonl"
            if ev.exists():
                for line in ev.read_text(encoding="utf-8", errors="replace").splitlines():
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if e.get("seq", 0) > self._sent.get(v, 0):
                        self._sent[v] = e["seq"]
                        self.report({"version": v,
                                     "event": {k: x for k, x in e.items() if k != "seq"}})

    def run(self, should_stop: Callable[[], str | None], poll_s: float = 2.0,
            max_s: float = 45 * 60) -> bytes:
        """Run to the end and return the packed result. Raises Preempted (with the
        reason) when `should_stop()` returns one, RuntimeError when the collection
        failed."""
        ctx = multiprocessing.get_context("spawn")
        self.proc = ctx.Process(target=_collect_child,
                                args=(str(self.root), self.did, self.version, self.use_llm),
                                daemon=True)
        self.proc.start()
        deadline = time.monotonic() + max_s
        try:
            while self.proc.is_alive():
                self.proc.join(poll_s)
                self.relay()
                why = should_stop()
                if why:
                    raise Preempted(why)
                if time.monotonic() > deadline:
                    raise RuntimeError("timed out after 45 minutes")
            self.relay()
            if self.proc.exitcode != 0:
                raise RuntimeError(f"collection worker exit code {self.proc.exitcode}")
            from alzgraph.api.store import RunStore
            meta = RunStore(self.root, sweep=False).get(self.did, self.version)
            if meta is None or meta.status != "done":
                raise RuntimeError((meta.error if meta else None) or "collection failed")
            return pack_result(self.root, self.did, self._versions())
        finally:
            self.stop()

    def stop(self) -> None:
        if self.proc is not None and self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(10)
            if self.proc.is_alive():
                self.proc.kill()

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


RUNNERS = {"collect": CollectRun}
