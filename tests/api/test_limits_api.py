import threading
from datetime import datetime, timedelta, timezone

from alzgraph.api.limits import Limits, StoreDailyCounter
from alzgraph.api.store import RunStore


def test_counters_survive_reopen(tmp_path):
    c = StoreDailyCounter(RunStore(tmp_path), "questions", 5)
    assert c.take() and c.take()
    assert StoreDailyCounter(RunStore(tmp_path), "questions", 5).remaining() == 3


def test_counter_rolls_over_at_utc_midnight(tmp_path):
    now = [datetime(2026, 1, 1, 23, 59, tzinfo=timezone.utc)]
    c = StoreDailyCounter(RunStore(tmp_path), "q", 1, clock=lambda: now[0])
    assert c.take() and not c.take() and c.remaining() == 0
    now[0] += timedelta(minutes=2)
    assert c.remaining() == 1 and c.take()


def test_take_is_atomic_across_threads(tmp_path):
    c = StoreDailyCounter(RunStore(tmp_path), "q", 10)
    got = []
    ts = [threading.Thread(target=lambda: got.append(c.take())) for _ in range(40)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(got) == 10 and c.remaining() == 0


def test_limits_wiring(tmp_path, cfg):
    lim = Limits(RunStore(tmp_path), cfg)
    assert lim.questions.remaining() == cfg.daily_limit
    assert lim.runs.remaining() == cfg.daily_runs
    assert lim.gate._run_lock is lim.llm_lock


def test_unreadable_counters_fail_closed_and_are_never_overwritten(tmp_path, caplog):
    store = RunStore(tmp_path)
    StoreDailyCounter(store, "questions", 5).take()
    path = tmp_path / "counters.json"
    path.write_text('{"questions": {"2026-', encoding="utf-8")  # a torn write
    c = StoreDailyCounter(store, "questions", 5)
    with caplog.at_level("WARNING"):
        assert c.remaining() == 0 and c.take() is False
    assert "counters.json" in caplog.text
    assert path.read_text(encoding="utf-8") == '{"questions": {"2026-'


def test_counters_of_the_wrong_shape_fail_closed(tmp_path):
    (tmp_path / "counters.json").write_text('{"questions": 3}', encoding="utf-8")
    c = StoreDailyCounter(RunStore(tmp_path), "questions", 5)
    assert c.remaining() == 0 and c.take() is False
