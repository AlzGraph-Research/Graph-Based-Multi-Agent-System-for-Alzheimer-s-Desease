"""Shared data model: resources, jobs and placements."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Literal

ResourceKind = Literal["cloud", "physical"]
JobKind = Literal["collect", "rank"]
JobState = Literal["queued", "placed", "running", "done", "failed", "cancelled"]
TERMINAL: tuple[str, ...] = ("done", "failed", "cancelled")

# Typical run time of each job kind on the reference machine (speed 1.0, the free
# Hugging Face CPU), in seconds. Used when a job has no estimate of its own.
DEFAULT_ESTIMATE_S: dict[str, float] = {"collect": 15 * 60, "rank": 5 * 60}


@dataclass
class Resource:
    """One place a job can run: a cloud worker or a physical device.

    `speed` is relative to the reference machine (2.0 runs a job in half the time).
    `available` is only meaningful for physical devices: True while the owner is asleep
    (inside the sleep window and idle). `window_left_s` is how long the current sleep
    window still lasts (None: no end, e.g. a cloud worker).
    """
    id: str
    kind: ResourceKind
    slots: int = 1
    speed: float = 1.0
    labels: tuple[str, ...] = ("collect", "rank")
    available: bool = True
    window_left_s: float | None = None
    reason: str = ""
    running: list[str] = field(default_factory=list)
    last_seen: float = field(default_factory=time.time)
    address: str | None = None  # tailnet name / IP, for display

    @property
    def free_slots(self) -> int:
        return max(0, self.slots - len(self.running))

    def usable(self) -> bool:
        return self.free_slots > 0 and (self.kind == "cloud" or self.available)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["labels"] = list(self.labels)
        d["free_slots"] = self.free_slots
        return d


@dataclass
class Job:
    kind: JobKind
    payload: dict = field(default_factory=dict)
    estimate_s: float | None = None
    priority: int = 0  # higher first
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    state: JobState = "queued"
    resource: str | None = None
    attempts: int = 0
    history: list[dict] = field(default_factory=list)  # placements and their ends
    submitted_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None
    error: str | None = None
    result: dict | None = None

    @property
    def est(self) -> float:
        return self.estimate_s if self.estimate_s is not None else DEFAULT_ESTIMATE_S[self.kind]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Placement:
    job_id: str
    resource_id: str
