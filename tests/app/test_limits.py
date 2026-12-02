from datetime import datetime, timezone

from alzgraph.app.limits import (AgentGate, DailyCounter, limits_from_env,
                                 question_problem)


def test_limits_from_env():
    assert limits_from_env({"APP_SESSION_LIMIT": "3", "APP_DAILY_LIMIT": "x"}) == (3, 100)
    assert limits_from_env({"APP_SESSION_LIMIT": "-1"}) == (5, 100)
    assert limits_from_env({}) == (5, 100)


def test_question_problem():
    assert question_problem("")
    assert question_problem("   ")
    assert question_problem("a" * 2001)
    assert question_problem("ok?") is None


def test_daily_counter_limit_and_utc_rollover():
    now = [datetime(2026, 12, 3, 23, 59, tzinfo=timezone.utc)]
    c = DailyCounter(2, clock=lambda: now[0])
    assert [c.take(), c.take(), c.take()] == [True, True, False]
    assert c.remaining() == 0
    now[0] = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)
    assert c.remaining() == 2
    assert c.take() is True


def test_admit_session_limit():
    daily = DailyCounter(10)
    gate = AgentGate(daily, session_limit=1)
    s = {}
    with gate.admit(s) as a:
        assert a.ok and a.reason == "ok"
    assert s["questions_used"] == 1 and daily.remaining() == 9
    with gate.admit(s) as a:
        assert not a.ok and a.reason == "session"
    assert daily.remaining() == 9 and s["questions_used"] == 1
    assert gate.session_remaining(s) == 0


def test_admit_daily_and_body_exception_keeps_count():
    daily = DailyCounter(1)
    gate = AgentGate(daily, session_limit=5)
    s = {}
    try:
        with gate.admit(s) as a:
            assert a.ok
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert s["questions_used"] == 1
    with gate.admit({}) as a:  # lock released, daily exhausted
        assert a.reason == "daily"


def test_admit_busy_does_not_count():
    daily = DailyCounter(10)
    gate = AgentGate(daily, session_limit=5)
    s1, s2 = {}, {}
    with gate.admit(s1) as a:
        assert a.ok
        for s in (s1, s2):
            with gate.admit(s) as b:
                assert not b.ok and b.reason == "busy"
        assert daily.remaining() == 9
    assert s1["questions_used"] == 1 and "questions_used" not in s2
