import asyncio

from alzgraph.api.sse import event_stream


def _collect(fetch, finished, last=0, **kw):
    async def run():
        return [e async for e in event_stream(fetch, finished, last, poll_s=0.01, **kw)]
    return asyncio.run(run())


EVENTS = [{"seq": i, "type": "step" if i < 3 else "finished"} for i in (1, 2, 3)]


def test_stream_resumes_after_last_id_and_closes():
    out = _collect(lambda a: [e for e in EVENTS if e["seq"] > a], lambda: True, last=1)
    assert [e["id"] for e in out] == ["2", "3"]
    assert [e["event"] for e in out] == ["step", "finished"]


def test_stream_polls_until_finished():
    state = {"n": 0}

    def fetch(after):
        state["n"] += 1
        return [e for e in EVENTS if e["seq"] > after][: state["n"]]

    out = _collect(fetch, lambda: state["n"] >= 3)
    assert [e["id"] for e in out] == ["1", "2", "3"]


def test_stream_stops_on_disconnect():
    async def gone():
        return True
    assert _collect(lambda a: EVENTS, lambda: False, disconnected=gone) == []
