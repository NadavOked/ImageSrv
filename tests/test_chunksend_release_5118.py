"""#5118: the next wave of a room starts while the old wave's thread writes its closing bookkeeping.

`ChunkEngine.stop` only tells the sender thread to stop; the thread ends a moment later, and its last act is
`fecrule.record` (a DB write). `start` used to wait for the thread to be dead, up to a fixed ceiling
(`STOP_TERM_WAIT + STOP_KILL_WAIT + 1.0`): a write that took longer failed wave 2 by name ("the engine is still
sending") and the hello answered `session: null` -- though the engine had long finished. `start` now waits for the
engine to be done with the shared state (`_released`, set before the bookkeeping), not for the bookkeeping.

Breaks when (test 1): `_run` sets `released` after `fecrule.record` again, or `start` goes back to `thread.is_alive()`.
Breaks when (test 2): `released` is set before the engine is done (e.g. at the top of `_run`) -- a wave whose
`chunkcast send` still lives would be replaced under it.
"""

from __future__ import annotations

import threading

from server.rounds import chunkctx, chunksend

from fakesend import Recorder
from test_chunksend_2533 import SID, Runner, rig, wait_for  # noqa: F401 -- `rig` is a fixture


def _listening(rig) -> None:
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.processes) == 1), rig.engine.status()


def test_wave_2_starts_while_the_old_thread_is_still_writing_its_closing_bookkeeping(rig, monkeypatch):
    """The ceiling is cut to its 1 s floor; the old thread is held in `fecrule.record` past it, as a loaded
    machine held it once in 5712 runs (#4981). Wave 2 must start: the engine of wave 1 is done."""
    monkeypatch.setattr(chunkctx, "STOP_TERM_WAIT", 0.0)
    monkeypatch.setattr(chunkctx, "STOP_KILL_WAIT", 0.0)
    entered, release, real = threading.Event(), threading.Event(), chunksend.fecrule.record

    def held(*args, **kwargs):
        entered.set()
        release.wait(30)
        return real(*args, **kwargs)

    monkeypatch.setattr(chunksend.fecrule, "record", held)
    rig.runner = Runner(block=True)
    engine = rig.make()
    _listening(rig)
    try:
        assert engine.stop(SID) is None
        assert entered.wait(5), "the old thread never reached its closing bookkeeping"
        refused = engine.start({"id": "S-2", "image_id": "img_1"})
        assert refused is None, refused
        assert engine.status()["session_id"] == "S-2"
        assert rig.named("send_failed") == []
    finally:
        release.set()


def test_wave_2_is_still_refused_while_the_old_engine_itself_is_alive(rig, monkeypatch):
    """The other side: a `chunkcast send` that survives SIGKILL is the engine still sending. The wait ends at its
    ceiling and the next wave is refused by name, as before -- the release is not a way around the guard."""
    monkeypatch.setattr(chunkctx, "STOP_TERM_WAIT", 0.0)
    monkeypatch.setattr(chunkctx, "STOP_KILL_WAIT", 0.0)
    rig.runner = Recorder(block=True, ignore_term=True, ignore_kill=True)
    engine = rig.make()
    _listening(rig)
    process = rig.runner.processes[0]
    try:
        assert engine.stop(SID) == process.pid
        refused = engine.start({"id": "S-2", "image_id": "img_1"})
        assert refused and SID in refused and "S-2" in refused, refused
        assert engine.status()["session_id"] == SID
    finally:
        process.release()
