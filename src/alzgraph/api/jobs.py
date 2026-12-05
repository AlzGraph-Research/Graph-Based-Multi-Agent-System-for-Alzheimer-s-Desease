"""Background discovery jobs. Admission mirrors the chat: session, daily, then busy."""
import logging
import threading
import time
import uuid

from alzgraph.discovery.flow import discover
from alzgraph.discovery.report import build_report
from alzgraph.discovery.schemas import Focus
from alzgraph.io import now_utc

from .limits import Limits
from .store import RunStore

logger = logging.getLogger(__name__)

SAVE_EVERY_S = 0.5
# marks the startup seed's default discovery (started outside the public limits)
SEED_TRIGGER = "seed"


def _refusal(status: str, message: str) -> dict:
    return {"status": status, "message": message}


class Jobs:
    def __init__(self, store: RunStore, limits: Limits, llm_factory, run_sync: bool = False):
        self.store = store
        self.limits = limits
        self.llm_factory = llm_factory
        self.run_sync = run_sync

    def _admit(self, session: dict):
        """Return (llm, None) when admitted (llm_lock held, slot taken) or (None, refusal)."""
        llm = self.llm_factory() if self.llm_factory else None
        if llm is None:
            return None, _refusal("unconfigured", "Agent chat is not configured on this deployment.")
        gate = self.limits.gate
        if gate.session_remaining(session) <= 0:
            return None, _refusal("session",
                                  f"You have used this session's {gate.session_limit} questions.")
        if self.limits.questions.remaining() <= 0:
            return None, _refusal("daily", "Today's question limit for the public demo is "
                                           "reached. Try again after 00:00 UTC.")
        if not self.limits.llm_lock.acquire(blocking=False):
            return None, _refusal("busy", "Another question is being answered. "
                                          "Try again in a moment.")
        try:
            taken = self.limits.questions.take()
            if taken:
                session["questions_used"] = int(session.get("questions_used", 0)) + 1
        except BaseException:
            self.limits.llm_lock.release()
            raise
        if not taken:  # lost a race for the last daily slot
            self.limits.llm_lock.release()
            return None, _refusal("daily", "Today's question limit for the public demo is "
                                           "reached. Try again after 00:00 UTC.")
        return llm, None

    def start_discovery(self, disease_id: str, version: int, focus: Focus,
                        session: dict) -> dict:
        llm, refusal = self._admit(session)
        if refusal is not None:
            return refusal
        handed_off = False  # once the job body runs it owns (and releases) the lock
        try:
            doc = self._new_doc(disease_id, version, focus)
            self.store.save_discovery(doc)
            if self.run_sync:
                handed_off = True
                self._run(doc, llm, focus)
            else:
                threading.Thread(target=self._run, args=(doc, llm, focus), daemon=True).start()
                handed_off = True
        except BaseException:
            if not handed_off:
                self.limits.llm_lock.release()
            raise
        return {"status": "accepted", "discovery_id": doc["id"]}

    def start_unmetered(self, disease_id: str, version: int, focus: Focus) -> bool:
        """Start a discovery outside the public limits (the startup seed's default
        discovery): no session or daily question is spent. It waits for llm_lock (in a
        background thread, or in the caller's with run_sync) and holds it while it runs.
        Once it holds the lock it starts nothing when the version already has a discovery
        that did not fail (another start may have run one meanwhile). Returns False,
        starting nothing, when no LLM is configured."""
        try:
            llm = self.llm_factory() if self.llm_factory else None
        except Exception as e:  # noqa: BLE001 - a bad LLM config only skips this discovery
            logger.error("no LLM for the default discovery (%s)", type(e).__name__)
            llm = None
        if llm is None:
            return False

        def body() -> None:
            self.limits.llm_lock.acquire()
            try:
                if self.has_discovery(disease_id, version):
                    logger.info("%s v%s already has a discovery; the default one is skipped",
                                disease_id, version)
                    self.limits.llm_lock.release()
                    return
                doc = {**self._new_doc(disease_id, version, focus), "trigger": SEED_TRIGGER}
                self.store.save_discovery(doc)
            except BaseException:
                self.limits.llm_lock.release()
                raise
            self._run(doc, llm, focus)  # releases llm_lock

        if self.run_sync:
            body()
        else:
            threading.Thread(target=body, name="seed-discovery", daemon=True).start()
        return True

    def failed_default_discoveries(self, disease_id: str, version: int) -> int:
        """How many default (startup seed) discoveries of the version failed."""
        return sum(d.get("version") == version and d.get("status") == "failed"
                   and d.get("trigger") == SEED_TRIGGER
                   for d in self.store.discoveries(disease_id))

    def has_discovery(self, disease_id: str, version: int) -> bool:
        """The version has a discovery that did not fail (done, queued or running)."""
        return any(d.get("version") == version and d.get("status") != "failed"
                   for d in self.store.discoveries(disease_id))

    def _new_doc(self, disease_id: str, version: int, focus: Focus) -> dict:
        meta = self.store.get(disease_id, version)
        return {"id": uuid.uuid4().hex, "disease_id": disease_id,
                "disease_name": meta.disease_name, "version": version,
                "focus": focus.model_dump(), "status": "running",
                "created_at": now_utc(), "finished_at": None, "result": None,
                "report": None, "events": []}

    def _run(self, doc: dict, llm, focus: Focus) -> None:
        """Job body; owns llm_lock and releases it when finished."""
        last_save = [time.monotonic()]

        def emit(event: dict) -> None:
            doc["events"].append({**event, "type": "step", "seq": len(doc["events"]) + 1})
            # A step start is always saved: the next event may be a minute away (LLM calls).
            if event.get("status") == "running" or time.monotonic() - last_save[0] >= SAVE_EVERY_S:
                last_save[0] = time.monotonic()
                self.store.save_discovery(doc)

        error = None
        try:
            did, version = doc["disease_id"], doc["version"]
            kb = self.store.kb(did, version)
            result = discover(kb, llm, focus, emit)
            report = build_report(kb, result, focus, self.store.get(did, version),
                                  self.store.versions(did), self.store.sources(did, version))
            doc["result"] = result.model_dump(mode="json")
            doc["report"] = report.model_dump(mode="json")
            doc["status"] = "done"
            error = result.error
        except Exception as e:  # noqa: BLE001 - a job must always reach a final state
            logger.error("discovery %s failed: %s", doc["id"], type(e).__name__)
            doc["status"] = "failed"
            error = doc["error"] = f"{type(e).__name__}: discovery failed"
        finally:
            try:
                doc["events"].append({"type": "finished", "status": doc["status"],
                                      "error": error, "seq": len(doc["events"]) + 1})
                doc["finished_at"] = now_utc()
                self.store.save_discovery(doc)
            finally:
                self.limits.llm_lock.release()
