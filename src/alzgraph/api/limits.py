"""Persistent cost limits shared by chat and discovery."""
import threading
from datetime import datetime, timezone

from alzgraph.app.limits import AgentGate

from .config import ApiConfig
from .store import RunStore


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

    def remaining(self) -> int:
        with self._lock:
            return max(0, self._limit - self._store.counter(self._name, self._day()))

    def take(self) -> bool:
        with self._lock:  # check and increment as one step
            day = self._day()
            if self._store.counter(self._name, day) >= self._limit:
                return False
            self._store.incr(self._name, day)
            return True


class Limits:
    def __init__(self, store: RunStore, config: ApiConfig):
        self.questions = StoreDailyCounter(store, "questions", config.daily_limit)
        self.runs = StoreDailyCounter(store, "runs", config.daily_runs)
        self.llm_lock = threading.Lock()
        self.gate = AgentGate(self.questions, config.session_limit, lock=self.llm_lock)
