"""Cost limits for the public app: per-session and per-UTC-day question caps."""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, MutableMapping

from alzgraph.agents.graph import MAX_QUESTION_CHARS

SESSION_LIMIT = 5
DAILY_LIMIT = 20


def _int_env(env, name: str, default: int) -> int:
    try:
        value = int(str(env.get(name, "")).strip())
    except ValueError:
        return default
    return value if value >= 0 else default


def limits_from_env(env=os.environ) -> tuple[int, int]:
    return (_int_env(env, "APP_SESSION_LIMIT", SESSION_LIMIT),
            _int_env(env, "APP_DAILY_LIMIT", DAILY_LIMIT))


def question_problem(question: str) -> str | None:
    if not question or not question.strip():
        return "Please enter a question."
    if len(question) > MAX_QUESTION_CHARS:
        return f"Questions are limited to {MAX_QUESTION_CHARS} characters."
    return None


class DailyCounter:
    def __init__(self, limit: int, clock=lambda: datetime.now(timezone.utc)):
        self._limit = limit
        self._clock = clock
        self._lock = threading.Lock()
        self._day = None
        self._used = 0

    def _roll(self) -> None:
        today = self._clock().astimezone(timezone.utc).date()
        if today != self._day:
            self._day, self._used = today, 0

    def remaining(self) -> int:
        with self._lock:
            self._roll()
            return max(0, self._limit - self._used)

    def take(self) -> bool:
        with self._lock:
            self._roll()
            if self._used >= self._limit:
                return False
            self._used += 1
            return True


@dataclass
class Admission:
    ok: bool
    reason: Literal["ok", "session", "daily", "busy"]


class AgentGate:
    def __init__(self, daily: DailyCounter, session_limit: int, lock=None):
        self.daily = daily
        self.session_limit = session_limit
        self._run_lock = lock if lock is not None else threading.Lock()

    def session_remaining(self, session: MutableMapping) -> int:
        return max(0, self.session_limit - int(session.get("questions_used", 0)))

    @contextmanager
    def admit(self, session: MutableMapping):
        if not self._run_lock.acquire(blocking=False):
            yield Admission(False, "busy")
            return
        try:
            if self.session_remaining(session) <= 0:
                yield Admission(False, "session")
            elif not self.daily.take():
                yield Admission(False, "daily")
            else:
                session["questions_used"] = int(session.get("questions_used", 0)) + 1
                yield Admission(True, "ok")
        finally:
            self._run_lock.release()
