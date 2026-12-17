from datetime import datetime, timezone

import pytest

from alzgraph.cluster.idle import IdlePolicy, SleepSchedule, Window

UTC = timezone.utc


def at(day, h, m=0):  # 2026-12-07 is a Monday
    return datetime(2026, 12, 7 + day, h, m, tzinfo=UTC)


def test_overnight_window():
    s = SleepSchedule.parse("23:00-07:00")
    assert s.left(at(0, 22, 59)) is None
    assert s.left(at(0, 23, 0)) == 8 * 3600
    assert s.left(at(1, 6, 0)) == 3600
    assert s.left(at(1, 7, 0)) is None


def test_days_are_the_start_days():
    s = SleepSchedule.parse("fri 23:00-07:00")
    assert s.left(at(4, 23, 30)) is not None      # Friday night
    assert s.left(at(5, 6, 0)) is not None        # Saturday morning, same window
    assert s.left(at(5, 23, 30)) is None          # Saturday night: not listed


def test_day_ranges_wrap_and_whole_days():
    w = Window.parse("sat-mon 00:00-24:00")
    assert w.days == frozenset({5, 6, 0})
    s = SleepSchedule([w])
    assert s.left(at(6, 12)) is not None
    assert s.left(at(1, 12)) is None


def test_back_to_back_windows_chain():
    s = SleepSchedule.parse("22:00-02:00; 02:00-06:00")
    assert s.left(at(0, 23)) == 7 * 3600


def test_bad_window():
    with pytest.raises(ValueError):
        Window.parse("late at night")


def _policy(idle, load=0.0, now=at(1, 2)):
    return IdlePolicy(SleepSchedule.parse("23:00-07:00"), min_idle_s=600, return_idle_s=60,
                      idle_reader=lambda: idle, load_reader=lambda: load, clock=lambda: now)


def test_available_only_when_asleep_and_idle():
    assert _policy(idle=3600).check().available
    assert not _policy(idle=120).check().available          # used 2 minutes ago
    assert not _policy(idle=3600, now=at(1, 12)).check().available  # daytime
    assert not _policy(idle=3600, load=0.9).check().available       # something else runs


def test_lending_stops_when_owner_returns_not_before():
    assert _policy(idle=300).check(lending=True).available   # no input for 5 min: keep going
    back = _policy(idle=5).check(lending=True)
    assert not back.available and "owner is back" in back.reason


def test_unknown_idle_time_is_headless():
    assert _policy(idle=None).check().available
    p = _policy(idle=None)
    p.headless_is_idle = False
    assert not p.check().available
