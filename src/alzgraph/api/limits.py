"""Persistent cost limits shared by chat and discovery."""
import logging
import threading
from datetime import datetime, timezone

from alzgraph.app.limits import AgentGate

from .config import ApiConfig
from .store import CountersUnreadable, RunStore

logger = logging.getLogger(__name__)


class StoreDailyCounter:
    """A per-UTC-day counter persisted in the run store (same interface as DailyCounter)."""

    def __init__(self, store: RunStore, name: str, limit: int,
                 clock=lambda: datetime.now(timezone.utc)):
        self._store = store
        self._name = name
        self._limit = limit
        self._clock = clock
        self._lock = threading.Lock()

    def _day(self) -> str:
        return self._clock().astimezone(timezone.utc).date().isoformat()

    def _used(self, day: str) -> int:
        """Today's count; the limit (so nothing is left) when the counters cannot be read:
        an unreadable file must never reset the limits."""
        try:
            return self._store.counter(self._name, day)
        except CountersUnreadable as e:
            logger.warning("%s; the %s limit counts as reached", e, self._name)
            return self._limit

    def remaining(self) -> int:
        with self._lock:
            return max(0, self._limit - self._used(self._day()))

    def take(self) -> bool:
        with self._lock:  # check and increment as one step
            day = self._day()
            if self._used(day) >= self._limit:
                return False
            try:
                self._store.incr(self._name, day)
            except CountersUnreadable as e:  # became unreadable since the check
                logger.warning("%s; the %s limit counts as reached", e, self._name)
                return False
            return True


class Limits:
    def __init__(self, store: RunStore, config: ApiConfig):
        self.questions = StoreDailyCounter(store, "questions", config.daily_limit)
        self.runs = StoreDailyCounter(store, "runs", config.daily_runs)
        self.llm_lock = threading.Lock()
        self.gate = AgentGate(self.questions, config.session_limit, lock=self.llm_lock)
