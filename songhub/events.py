import asyncio
from collections.abc import AsyncIterator
from typing import Any


STREAM_TICK_SECONDS = 1.0


class Broadcaster:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._closed = False

    def publish(self, event: dict[str, Any]) -> None:
        for queue in self._subscribers:
            queue.put_nowait(event)

    def close(self) -> None:
        """Stop every open stream.

        An SSE response never ends by itself, and uvicorn's graceful shutdown
        waits for in-flight responses before it will exit — so a single open
        browser tab would keep the process alive after Ctrl+C. This runs from a
        signal handler, so it only sets a flag; streams notice on their next tick.
        """
        self._closed = True

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.add(queue)
        try:
            while not self._closed:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=STREAM_TICK_SECONDS)
                except TimeoutError:
                    continue  # nothing published; loop so `_closed` is seen
                yield event
        finally:
            self._subscribers.discard(queue)
