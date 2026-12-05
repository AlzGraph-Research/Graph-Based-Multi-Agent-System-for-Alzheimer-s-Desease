"""Server-sent-event helper shared by discovery and run progress streams."""
import asyncio
import json
from typing import AsyncIterator, Awaitable, Callable


async def event_stream(fetch: Callable[[int], list[dict]], is_finished: Callable[[], bool],
                       last_id: int = 0, poll_s: float = 0.5,
                       disconnected: Callable[[], Awaitable[bool]] | None = None
                       ) -> AsyncIterator[dict]:
    """Yield `{"id", "event", "data"}` for every event after `last_id`, until the job ends.

    `fetch(after)` returns the events (dicts with `seq` and `type`) with seq > after.
    The finished flag is read before the final fetch, so no event is lost between them.
    The stream stops early when `disconnected()` reports that the client is gone.
    """
    while True:
        if disconnected is not None and await disconnected():
            return
        finished = await asyncio.to_thread(is_finished)
        events = await asyncio.to_thread(fetch, last_id)
        for e in events:
            last_id = e["seq"]
            yield {"id": str(e["seq"]), "event": e["type"],
                   "data": json.dumps(e, ensure_ascii=False)}
        if finished:
            return
        await asyncio.sleep(poll_s)
