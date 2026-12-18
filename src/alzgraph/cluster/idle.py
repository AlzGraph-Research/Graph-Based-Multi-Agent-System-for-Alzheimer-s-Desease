"""When may a physical device be used? Only while its owner is "asleep".

A device is available when BOTH hold:

1. the local time is inside one of its sleep windows (e.g. "23:00-07:00" every day, or
   "mon-fri 12:00-13:00"), and
2. nobody has touched the keyboard or mouse for at least `min_idle_s` (default 10 min).

A running job is preempted (stopped and handed back to the cloud) as soon as either stops
holding: the owner touched the device (input idle time dropped below `return_idle_s`), or
the window ended.

Input idle time is read from the OS: `xprintidle` (X11), GNOME Mutter's IdleMonitor (Wayland),
`loginctl` (systemd), `ioreg` (macOS) or `GetLastInputInfo` (Windows). A machine without a
display (a lab server) has no input and counts as idle, unless `headless_is_idle` is off.
"""
from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from datetime import time as dtime
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_WINDOW = re.compile(r"^(?:(?P<days>[a-z,\-]+)\s+)?(?P<start>\d{1,2}:\d{2})\s*-\s*(?P<end>\d{1,2}:\d{2})$")


def _parse_days(spec: str | None) -> frozenset[int]:
    if not spec:
        return frozenset(range(7))
    out: set[int] = set()
    for part in spec.split(","):
        if "-" in part:
            a, b = (DAYS.index(x) for x in part.split("-"))
            i = a
            while True:
                out.add(i)
                if i == b:
                    break
                i = (i + 1) % 7
        else:
            out.add(DAYS.index(part))
    return frozenset(out)


def _hm(s: str) -> dtime:
    h, m = (int(x) for x in s.split(":"))
    if h == 24 and m == 0:
        return dtime(23, 59, 59)
    return dtime(h, m)


@dataclass(frozen=True)
class Window:
    """One sleep window. `days` are the days the window STARTS on (a window over midnight
    that starts on Friday ends on Saturday morning)."""
    start: dtime
    end: dtime
    days: frozenset[int] = frozenset(range(7))

    @classmethod
    def parse(cls, spec: str) -> "Window":
        m = _WINDOW.match(spec.strip().lower())
        if not m:
            raise ValueError(f"bad sleep window {spec!r}; expected e.g. '23:00-07:00' or "
                             f"'mon-fri 12:00-13:00'")
        return cls(_hm(m["start"]), _hm(m["end"]), _parse_days(m["days"]))

    def _spans(self, now: datetime):
        """Occurrences of this window that could contain `now` (started today or yesterday)."""
        for back in (1, 0):
            day = (now - timedelta(days=back)).date()
            if day.weekday() not in self.days:
                continue
            start = datetime.combine(day, self.start, now.tzinfo)
            end = datetime.combine(day, self.end, now.tzinfo)
            if end <= start:
                end += timedelta(days=1)
            yield start, end

    def left(self, now: datetime) -> float | None:
        """Seconds left in this window at `now`, or None when `now` is outside it."""
        for start, end in self._spans(now):
            if start <= now < end:
                return (end - now).total_seconds()
        return None


@dataclass
class SleepSchedule:
    windows: list[Window]
    tz: ZoneInfo | None = None

    @classmethod
    def parse(cls, spec: str, tz: str | None = None) -> "SleepSchedule":
        """`spec`: windows separated by ';', e.g. "23:00-07:00; sat-sun 13:00-15:00"."""
        windows = [Window.parse(p) for p in spec.split(";") if p.strip()]
        return cls(windows, ZoneInfo(tz) if tz else None)

    def now(self) -> datetime:
        return datetime.now(self.tz) if self.tz else datetime.now().astimezone()

    def left(self, now: datetime | None = None) -> float | None:
        """Seconds until the sleep period ends (overlapping windows are chained), or None
        when `now` is outside every window."""
        now = now or self.now()
        total, t = 0.0, now
        for _ in range(8):  # chain at most a few back-to-back windows
            best = max((w.left(t) or 0.0 for w in self.windows), default=0.0)
            if best <= 0:
                break
            total += best
            t = t + timedelta(seconds=best)
        return total or None


# --- input idle time ----------------------------------------------------------------

def _run(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3,
                              check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return None


def _linux_idle_s() -> float | None:
    if os.environ.get("DISPLAY"):
        out = _run(["xprintidle"])
        if out and out.strip().isdigit():
            return int(out.strip()) / 1000
    out = _run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"])
    if out:
        m = re.search(r"(\d+)", out)
        if m:
            return int(m[1]) / 1000
    session = os.environ.get("XDG_SESSION_ID")
    if session:
        out = _run(["loginctl", "show-session", session, "-p", "IdleHint",
                    "-p", "IdleSinceHint"])
        if out:
            vals = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
            if vals.get("IdleHint") == "no":
                return 0.0
            since = int(vals.get("IdleSinceHint") or 0)
            if since:
                return max(0.0, time.time() - since / 1e6)
    return None


def _mac_idle_s() -> float | None:
    out = _run(["ioreg", "-c", "IOHIDSystem"])
    if out:
        m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
        if m:
            return int(m[1]) / 1e9
    return None


def _windows_idle_s() -> float | None:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    try:
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32  # type: ignore[attr-defined]
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        now = kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - info.dwTime) & 0xFFFFFFFF) / 1000
    except Exception:  # noqa: BLE001
        return None


def input_idle_seconds() -> float | None:
    """Seconds since the last keyboard/mouse input, or None when it cannot be read."""
    if sys.platform.startswith("linux"):
        return _linux_idle_s()
    if sys.platform == "darwin":
        return _mac_idle_s()
    if sys.platform.startswith("win"):
        return _windows_idle_s()
    return None


def cpu_busy_fraction() -> float | None:
    """1-minute load average divided by the CPU count (None where unknown, e.g. Windows)."""
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (AttributeError, OSError):
        return None


# --- the policy -----------------------------------------------------------------------

@dataclass
class Availability:
    available: bool
    reason: str
    window_left_s: float | None = None
    idle_s: float | None = None


@dataclass
class IdlePolicy:
    schedule: SleepSchedule
    min_idle_s: float = 600.0      # idle this long before the device is lent out
    return_idle_s: float = 60.0    # input more recent than this while lending = owner is back
    max_foreign_load: float = 0.5  # CPU busy fraction (outside our own job) above which we wait
    headless_is_idle: bool = True
    idle_reader: callable = field(default=input_idle_seconds, repr=False)
    load_reader: callable = field(default=cpu_busy_fraction, repr=False)
    clock: callable = field(default=None, repr=False)

    def check(self, lending: bool = False, own_load: float = 0.0) -> Availability:
        """Is the device available? With `lending` (a job of ours is running), the stricter
        test is whether the owner has come BACK, and our own CPU use is not held against
        the device."""
        now = self.clock() if self.clock else self.schedule.now()
        left = self.schedule.left(now)
        if left is None:
            return Availability(False, "outside the sleep window")
        idle = self.idle_reader()
        if idle is None:
            if not self.headless_is_idle:
                return Availability(False, "input idle time unknown", left)
            idle = float("inf")
        if lending:
            if idle < self.return_idle_s:
                return Availability(False, "owner is back (recent input)", left, idle)
        elif idle < self.min_idle_s:
            return Availability(False, f"owner active {idle:.0f}s ago", left, idle)
        load = self.load_reader()
        if not lending and load is not None and load - own_load > self.max_foreign_load:
            return Availability(False, f"device busy (load {load:.2f})", left, idle)
        return Availability(True, "asleep", left, idle)
