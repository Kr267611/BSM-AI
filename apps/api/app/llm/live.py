"""Runs one model call and hands out its words while they are being written.

The call gets `on_text(piece)`: words to show, or "" as a sign of life (the model is thinking or filling in a tool)."""

import asyncio
import time
from contextvars import ContextVar
from typing import Any, AsyncIterator, Awaitable, Callable

EVERY = 0.06  # seconds between two pieces: smooth to read, and the page does not redraw for every word
# Called with (model, usage) for a live answer that ended early (Stop, too slow, broke off): it is billed all the same.
LOST: ContextVar[Callable[[str, Any], None] | None] = ContextVar("lost_answer", default=None)


async def pieces(ask: Callable[[Callable[[str], None]], Awaitable[Any]], idle: float,
                 total: float) -> AsyncIterator[tuple[str, Any]]:
    """("text", words) as they come, then ("result", what the call returned). Raises asyncio.TimeoutError after `idle`
    seconds without a sign of life, or after `total` seconds; an error of the call itself comes through unchanged.
    Closing this generator (Stop) ends the call."""
    queue: asyncio.Queue[str | None] = asyncio.Queue()
    task = asyncio.ensure_future(ask(queue.put_nowait))
    task.add_done_callback(lambda _: queue.put_nowait(None))
    ends = time.monotonic() + total
    try:
        over = False
        while not over:
            piece = await asyncio.wait_for(queue.get(), timeout=max(0.0, min(idle, ends - time.monotonic())))
            text = piece or ""
            over = piece is None
            if text:
                await asyncio.sleep(EVERY)
            while not queue.empty():
                piece = queue.get_nowait()
                text += piece or ""
                over = over or piece is None
            if text:
                yield "text", text
        yield "result", task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
