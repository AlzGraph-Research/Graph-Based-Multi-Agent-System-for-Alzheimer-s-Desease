"""The collection queue: one collection at a time, each in its own worker process.

Store sharing between the API and a worker process:
- The worker opens its own `RunStore` on the same root with no remote and no interrupted
  sweep (`sweep=False`), so opening it never fails the live version it is about to run.
- It writes meta.json (atomic replace) and events.jsonl (appended lines); the API reads them
  from disk, so the SSE route follows the run live.
- When the worker exits, the API process pushes the version's files (meta, events, snapshot)
  through its own remote: every write reaches the HF dataset once, from one process.
- A worker that crashes or is killed leaves the version `failed` with a readable error and a
  `finished` event.
- When the Orchestrator asks for an automatic fetch-more, the same job (and process) also
  collects that child version (trigger "auto"); it counts in the parent's run slot. The API
  settles and pushes the child together with its parent.
"""
import logging
import multiprocessing
import threading
import time
from collections import deque
from collections.abc import Callable
from enum import Enum
from pathlib import Path

from alzgraph.io import now_utc
from alzgraph.pipeline.settings import CollectSettings

from .store import INTERRUPTED, RunStore, VersionMeta

logger = logging.getLogger(__name__)

LIVE = ("queued", "running")
STOP_TIMEOUT_S = 10.0
MAX_RUN_S = 45 * 60  # wall-clock cap on one worker process
TIMED_OUT = ("The collection timed out after 45 minutes and was stopped. "
             "Try again later or with fewer genes.")
CHILD_TIMED_OUT = ("Timed out: the automatic follow-up ran past the 45-minute limit it shares "
                   "with the run it follows, and was stopped. That run's data is kept.")
JOIN_SLICE_S = 2.0  # how often the queue looks at a running worker's parent version
BUSY_TEXT = ("A collection of this disease is still running. Wait for it to finish, then "
             "ask again.")
RUN_LIMIT_TEXT = "Today's run limit for the public demo is reached. Try again after 00:00 UTC."


class ProcessMode(Enum):
    INLINE = "inline"    # run collect_version in the calling thread (tests)
    PROCESS = "process"  # run it in a multiprocessing child


class RunLimitReached(Exception):
    """No collection run is left for today."""


class NotReady(Exception):
    """A fetch-more cannot start: the disease has no done version to build on, or another
    of its versions is queued or running."""


def _build_llm(factory: Callable[[], object], store: RunStore, disease_id: str,
               version: int):
    """The Orchestrator's LLM from `factory`, or None (so no automatic round) when it cannot
    be built: a bad LLM config never stops the collection; a `note` event says why."""
    from alzgraph.agents.llm import redact_secrets
    try:
        return factory()
    except Exception as e:  # noqa: BLE001 - see the docstring
        error = redact_secrets(f"{type(e).__name__}: {str(e)[:200]}")
        logger.error("the Orchestrator's LLM could not be built (%s); no automatic round",
                     error)
        try:
            store.append_event(disease_id, version, {
                "type": "note", "message": f"The Orchestrator's language model could not be "
                                           f"set up ({error}), so this run has no automatic "
                                           f"fetch-more round."})
        except Exception:  # noqa: BLE001
            logger.exception("the LLM note of %s v%s could not be written", disease_id, version)
        return None


def run_in_child(root: str, disease_id: str, version: int, use_llm: bool = True) -> None:
    """Worker process entry point: collect one version into the store at `root`, and its
    automatic fetch-more version when the Orchestrator asks for one (never without
    `use_llm`)."""
    from alzgraph.pipeline.collect import collect_version
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from alzgraph.agents.llm import llm_from_env
    store = RunStore(Path(root), sweep=False)
    # the worker builds its own LLM from the environment: an LLM object cannot cross the
    # process boundary
    llm = _build_llm(llm_from_env, store, disease_id, version) if use_llm else None
    collect_version(store, disease_id, version,
                    lambda e: store.append_event(disease_id, version, e), llm=llm)


def _stop(proc, timeout: float = STOP_TIMEOUT_S) -> None:
    """Terminate a worker process, killing it if it does not stop."""
    if proc.is_alive():
        proc.terminate()
        proc.join(timeout)
    if proc.is_alive():
        proc.kill()
        proc.join(timeout)


def _run_inline(store: RunStore, disease_id: str, version: int, llm=None) -> None:
    from alzgraph.pipeline.collect import collect_version
    collect_version(store, disease_id, version,
                    lambda e: store.append_event(disease_id, version, e), llm=llm)


class CollectionQueue:
    def __init__(self, store: RunStore, limits, mode: ProcessMode = ProcessMode.PROCESS,
                 start_method: str = "spawn", llm_factory: Callable[[], object] | None = None,
                 cluster=None):
        """`llm_factory` gives the Orchestrator's LLM in INLINE mode; a worker process
        builds its own from the environment. With `cluster` (an
        `alzgraph.cluster.executor.ClusterExecutor`), PROCESS mode hands each collection to
        the cluster's main orchestrator, which runs it on the cloud worker slot (this
        process path) or on a sleeping physical device."""
        self.cluster = cluster
        self.store = store
        self.limits = limits
        self.mode = mode
        self.start_method = start_method
        self.llm_factory = llm_factory
        self._target: Callable[[str, str, int], None] = run_in_child
        self.max_run_s: float = MAX_RUN_S
        self.join_slice_s: float = JOIN_SLICE_S
        self._cv = threading.Condition()
        self._pending: deque[tuple[str, int]] = deque()
        self._no_llm: set[tuple[str, int]] = set()  # seed jobs: no Orchestrator round
        self._then: dict[tuple[str, int], Callable[[VersionMeta], None]] = {}
        self._current: tuple[str, int] | None = None
        self._proc = None
        self._stopping = False
        self._thread: threading.Thread | None = None

    # -- submitting ---------------------------------------------------------------
    def enqueue(self, disease_id: str, disease_name: str, settings: CollectSettings,
                parent: int | None, trigger: str,
                reuse_done: bool = False) -> tuple[VersionMeta, bool]:
        """Return `(meta, created)`. An active (queued or running) version of the disease is
        returned as is; with `reuse_done`, so is its latest done version. Otherwise a run
        slot is taken (RunLimitReached when none is left) and a new queued version is
        created and appended to the queue."""
        with self._cv:
            if reuse_done:
                done = self.store.default_version(disease_id)
                if done is not None:
                    return done, False
            active = self.store.active(disease_id) or self._running(disease_id)
            if active is not None:
                return active, False
            return self._create(disease_id, disease_name, settings, parent, trigger), True

    def _create(self, disease_id: str, disease_name: str, settings: CollectSettings,
                parent: int | None, trigger: str, changed: dict | None = None) -> VersionMeta:
        """Take a run slot, create the queued version and queue it (caller holds the lock)."""
        # take the slot before creating the version: a refusal leaves nothing behind
        if self.limits is not None and not self.limits.runs.take():
            raise RunLimitReached(RUN_LIMIT_TEXT)
        meta = self.store.new_version(disease_id, disease_name, settings.to_dict(),
                                      parent, trigger, changed=changed)
        self._pending.append((disease_id, meta.version))
        self._cv.notify_all()
        return meta

    def fetch_more(self, disease_id: str,
                   plan: Callable[[VersionMeta], tuple[CollectSettings, dict]]) -> VersionMeta:
        """Queue a fetch-more version built on the disease's default (latest done) version.

        `plan(parent)` returns the new settings and the `changed` diff, or raises ValueError
        for a request that is not valid on that parent. Raises NotReady when the disease has
        no done version or another version is active (a fetch-more never retries a version
        in place: it always makes a new one), RunLimitReached when no run is left today.
        All checks and the run slot are taken under the queue's one admission lock."""
        with self._cv:
            active = self.store.active(disease_id)
            if active is not None:
                raise NotReady(f"v{active.version} of this disease is still {active.status}. "
                               f"Wait for it to finish, then ask again.")
            if self._running(disease_id) is not None:
                # its job is still on (an automatic follow-up may be about to start)
                raise NotReady(BUSY_TEXT)
            parent = self.store.default_version(disease_id)
            if parent is None:
                raise NotReady("This disease has no finished version to fetch more for yet.")
            settings, changed = plan(parent)
            return self._create(disease_id, parent.disease_name, settings, parent.version,
                                "fetch_more", changed=changed)

    def enqueue_seed(self, disease_id: str, make: Callable[[], VersionMeta],
                     then: Callable[[VersionMeta], None] | None = None) -> VersionMeta | None:
        """Queue a startup seed job. `make()` creates (or requeues) its queued version under
        the admission lock. The job takes no run slot and runs without the Orchestrator's LLM
        (so no automatic round). `then(meta)` is called with the final meta once the job has
        settled, in the queue's thread. Returns None, queueing nothing, when another version
        of the disease is active."""
        with self._cv:
            if self.store.active(disease_id) is not None or self._running(disease_id):
                return None
            meta = make()
            item = (disease_id, meta.version)
            self._no_llm.add(item)
            if then is not None:
                self._then[item] = then
            self._pending.append(item)
            self._cv.notify_all()
            return meta

    def submit(self, disease_id: str, disease_name: str, settings: CollectSettings,
               parent: int | None, trigger: str) -> VersionMeta:
        return self.enqueue(disease_id, disease_name, settings, parent, trigger)[0]

    def _running(self, disease_id: str) -> VersionMeta | None:
        """The live version of the job running for `disease_id` (its automatic child once
        that exists), or None when no job of the disease runs (caller holds the lock)."""
        current = self._running_item()
        if current is None or current[0] != disease_id:
            return None
        return self.store.get(*current)

    def _running_item(self) -> tuple[str, int] | None:
        """`_current`, or its automatic child once the job has created one: the version the
        job is collecting now."""
        if self._current is None:
            return None
        did, v = self._current
        children = self._auto_children(did, v)
        return (did, children[-1]) if children else self._current

    # -- queue view ---------------------------------------------------------------
    def queue_position(self, disease_id: str, version: int) -> int:
        """0 while running, 1.. while waiting, -1 when not in the queue."""
        with self._cv:
            if self._running_item() == (disease_id, version):
                return 0
            try:
                return list(self._pending).index((disease_id, version)) + 1
            except ValueError:
                return -1

    def rows(self) -> list[dict]:
        with self._cv:
            running = self._running_item()
            items = ([running] if running else []) + list(self._pending)
            first = 0 if running else 1
        out = []
        for pos, (did, v) in enumerate(items, start=first):
            meta = self.store.get(did, v)
            out.append({"disease_id": did, "version": v, "position": pos,
                        "status": meta.status if meta else "queued"})
        return out

    # -- running ------------------------------------------------------------------
    def start(self) -> None:
        with self._cv:
            if self._thread is not None:
                return
            self._stopping = False
            self._thread = threading.Thread(target=self._loop, name="collection-queue",
                                            daemon=True)
            self._thread.start()

    def close(self, timeout: float = STOP_TIMEOUT_S) -> None:
        """Stop the consumer and terminate a running worker (its version ends failed as
        interrupted). Versions still waiting stay queued; the next start marks them
        interrupted."""
        with self._cv:
            self._stopping = True
            proc, thread = self._proc, self._thread
            self._cv.notify_all()
        if self.cluster is not None:
            self.cluster.cancel_current(INTERRUPTED)
        if proc is not None:
            _stop(proc, timeout)
        if thread is not None:
            thread.join(timeout)
        with self._cv:
            self._thread = None

    def _loop(self) -> None:
        while True:
            with self._cv:
                # wait for work, and for a run started elsewhere (run_next) to end
                while (not self._pending or self._current is not None) and not self._stopping:
                    self._cv.wait()
                if self._stopping:
                    return
            try:
                self.run_next()
            except Exception:  # noqa: BLE001 - the queue must outlive any one job
                logger.exception("collection queue job crashed; the queue continues")

    def run_next(self) -> VersionMeta | None:
        """Run the oldest queued version now (in this thread) and return its final meta."""
        with self._cv:
            if not self._pending or self._current is not None:
                return None
            did, v = self._current = self._pending.popleft()
        started, reason, error = True, None, None
        try:
            exitcode = self._execute(did, v)
            if exitcode is None:
                started = False
            elif exitcode == "timeout":
                error = TIMED_OUT
            elif exitcode != 0:
                reason = f"exit code {exitcode}"
        except Exception as e:
            logger.exception("collection of %s v%s could not be run", did, v)
            reason = f"{type(e).__name__}: {str(e)[:200]}"
        finally:
            with self._cv:
                self._current = None
                self._cv.notify_all()
        if not started:
            return self.store.get(did, v)
        # the job also ran the version's automatic fetch-more child, if the Orchestrator
        # asked for one: settle and push it with the version itself
        for n in [v, *self._auto_children(did, v)]:
            try:
                self._settle(did, n, reason, error if n == v or error is None
                             else CHILD_TIMED_OUT)
            except Exception:
                logger.exception("collection of %s v%s could not be settled", did, n)
                self._fail_quietly(did, n)
            try:
                self.store.push_version(did, n)
            except Exception:
                logger.exception("collection of %s v%s could not be pushed", did, n)
        final = self.store.get(did, v)
        with self._cv:
            self._no_llm.discard((did, v))
            then = self._then.pop((did, v), None)
        if then is not None and final is not None:
            try:
                then(final)
            except Exception:  # noqa: BLE001 - a follow-up never stops the queue
                logger.exception("the follow-up of %s v%s failed", did, v)
        return final

    def _auto_children(self, did: str, v: int) -> list[int]:
        try:
            return [m.version for m in self.store.versions(did)
                    if m.parent == v and m.trigger == "auto"]
        except Exception:
            logger.exception("automatic versions of %s v%s could not be listed", did, v)
            return []

    def _fail_quietly(self, did: str, v: int) -> None:
        """Best effort: never leave a version live after its job ended."""
        try:
            meta = self.store.get(did, v)
            if meta is not None and meta.status in LIVE:
                meta.status, meta.finished_at = "failed", now_utc()
                meta.error = "The collection worker stopped unexpectedly."
                self.store.save(meta, push=False)
        except Exception:
            logger.exception("collection of %s v%s could not be marked failed", did, v)

    def _execute(self, did: str, v: int) -> int | str | None:
        """Run the collection; return the worker's exit code (0 inline), "timeout" when it
        ran past `max_run_s` and was stopped, or None when the queue is stopping and the
        worker was not started."""
        use_llm = (did, v) not in self._no_llm
        if self.mode is ProcessMode.INLINE:
            llm = (_build_llm(self.llm_factory, self.store, did, v)
                   if self.llm_factory is not None and use_llm else None)
            _run_inline(self.store, did, v, llm)
            return 0
        if self.cluster is not None:
            with self._cv:
                if self._stopping:
                    return None
            return self.cluster.execute(did, v, use_llm,
                                        lambda: self._execute_process(did, v, use_llm),
                                        self.max_run_s)
        return self._execute_process(did, v, use_llm)

    def _execute_process(self, did: str, v: int, use_llm: bool) -> int | str | None:
        """Run the collection in a local worker process (see `_execute`)."""
        ctx = multiprocessing.get_context(self.start_method)
        proc = ctx.Process(target=self._target, args=(str(self.store.root), did, v),
                           kwargs={} if use_llm else {"use_llm": False},
                           name=f"collect-{did}-v{v}", daemon=True)
        with self._cv:
            if self._stopping:
                return None  # shutting down: leave it queued for the restart sweep
            self._proc = proc
            proc.start()
        timed_out = False
        try:
            self._join(proc, did, v)
            if proc.is_alive():
                timed_out = True
                logger.error("collection of %s v%s ran past %.0f s; stopping it",
                             did, v, self.max_run_s)
                _stop(proc)
        finally:
            with self._cv:
                self._proc = None
        return "timeout" if timed_out else proc.exitcode

    def _join(self, proc, did: str, v: int) -> None:
        """Wait for the worker for at most `max_run_s`, in slices. As soon as the version
        itself is done, push it once: the worker may go on with its automatic child for a
        long time, and a restart meanwhile must not lose a finished version."""
        deadline = time.monotonic() + self.max_run_s
        pushed = False
        while proc.is_alive():
            left = deadline - time.monotonic()
            if left <= 0:
                return
            proc.join(min(self.join_slice_s, left))
            if not pushed and proc.is_alive():
                pushed = self._push_if_done(did, v)

    def _push_if_done(self, did: str, v: int) -> bool:
        """Push a done version early, but only once the worker has gone on to its automatic
        child (the long wait this is for); a plain run is pushed once, by run_next."""
        try:
            meta = self.store.get(did, v)
            if meta is None or meta.status != "done" or not self._auto_children(did, v):
                return False
            self.store.push_version(did, v)
        except Exception:
            logger.exception("finished %s v%s could not be pushed early", did, v)
        return True

    def _settle(self, did: str, v: int, reason: str | None,
                error: str | None = None) -> None:
        """Make sure a version that left the worker is final and has a `finished` event."""
        meta = self.store.get(did, v)
        if meta is None:
            return
        if meta.status in LIVE:
            if self._stopping:
                meta.error = INTERRUPTED
            elif error:
                meta.error = error
            else:
                meta.error = ("The collection worker stopped unexpectedly"
                              + (f" ({reason})." if reason else "."))
            meta.status, meta.finished_at = "failed", now_utc()
            meta.agents = {a: "failed" if s == "running" else s for a, s in meta.agents.items()}
            self.store.save(meta, push=False)  # pushed once by push_version
        events = self.store.events(did, v)
        if meta.status in ("done", "failed") and not any(e["type"] == "finished"
                                                         for e in events):
            self.store.append_event(did, v, {"type": "finished", "status": meta.status,
                                             "error": meta.error})
