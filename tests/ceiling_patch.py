"""#3656: patch one of the wave's wait ceilings where the code under test reads it.

The ceilings (`ENDED_GRACE_S`, `FETCH_SLOW_S`, `LATER_MAX_WAIT`) live in `server/brain/ceilings.py` now; before #3656 they
lived in `chunksend` / `chunkctx`. A test patches the new home with `raising=False` and the old home only where it still
has the name: on the negative control (the production files back at the base) a missing attribute must not be an
`AttributeError` in a fixture -- that is an ERROR at setup, which proves the test did not run -- and the old engine, still
reading its own constant, must not wait the real 150 s. On the fix the old home has no such name and nothing is patched there.
"""
from __future__ import annotations


def set_ceiling(monkeypatch, name: str, value) -> None:
    from server.brain import ceilings
    from server.rounds import chunkctx, chunksend

    monkeypatch.setattr(ceilings, name, value, raising=False)
    for old_home in (chunksend, chunkctx):
        if hasattr(old_home, name):
            monkeypatch.setattr(old_home, name, value)
