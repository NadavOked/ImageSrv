"""#2750: sqlite work of an `async def` runs off the event loop -- also when the handler is being cancelled.

`run_in_threadpool` is enough for a plain handler. A WebSocket handler differs in one way: its closing row
(`monitor_closed`, `vmupdate_viewer_closed`) is written in a `finally` that runs while the task is being torn
down. `anyio.to_thread.run_sync` starts with a checkpoint, so inside a cancelled scope it raises at once and the
row is never written. `off_loop` shields the call: the thread runs to the end and the row is written, exactly
as it was when the call was synchronous.
"""

from __future__ import annotations

import asyncio

from starlette.concurrency import run_in_threadpool


async def off_loop(fn, *args, **kwargs):
    """`run_in_threadpool` that finishes when the caller is cancelled. No `anyio` import here (SECURITY.md, the pinned-deps test: our own
    code does not reach anyio): the call runs in a task of its own, outside the caller's cancel scope, and the caller waits for it with
    `asyncio.wait` -- which does not cancel what it waits for. A cancellation that arrived meanwhile is raised once the work is done, so
    it is delayed, never swallowed: the closing row is written, and the caller's `finally` then sees the cancellation."""
    work = asyncio.ensure_future(run_in_threadpool(fn, *args, **kwargs))
    cancelled = False
    while not work.done():
        try:
            await asyncio.wait({work})
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        work.exception()             # retrieved: the cancellation wins, and asyncio must not warn about an unread one
        raise asyncio.CancelledError
    return work.result()
