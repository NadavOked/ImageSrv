"""#2750: sqlite work of an `async def` runs off the event loop -- also when the handler is being cancelled.

`run_in_threadpool` is enough for a plain handler. A WebSocket handler differs in one way: its closing row
(`monitor_closed`, `vmupdate_viewer_closed`) is written in a `finally` that runs while the task is being torn
down. `anyio.to_thread.run_sync` starts with a checkpoint, so inside a cancelled scope it raises at once and the
row is never written. `off_loop` shields the call: the thread runs to the end and the row is written, exactly
as it was when the call was synchronous.
"""

from __future__ import annotations

import anyio
from starlette.concurrency import run_in_threadpool


async def off_loop(fn, *args, **kwargs):
    with anyio.CancelScope(shield=True):
        return await run_in_threadpool(fn, *args, **kwargs)
