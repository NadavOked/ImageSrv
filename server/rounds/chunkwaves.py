"""#5024 (S3a of #3898): one chunk engine per live wave.

`ChunkEngine` (`chunksend.py`) holds one wave: one `_wave`, one send process, one thread. `ctx.chunk` is read as that single
engine in the 25 places of the server (`status`, `stop`, `report`, `session_fields`, `sending_bps`, `stream_view`, ...). Rather
than turn every one of the engine's 40 helpers into a per-wave lookup, a wave that is NOT in slot 0 runs in a *sibling* -- a
`ChunkEngine` of its own (own lock, wave, process, thread and stop flag), built from the primary and listening on the port pair
that `ports.wave_ports(slot)` gives its slot. The primary (`ctx.chunk`) keeps the public API and routes by the session id:

* `start(session)`: the slot of the session (`slot_of`, `broadcast_slots`) picks the engine; slot 0 -- every wave today -- is the
  primary itself, the code path that was always there.
* `stop`, `report`, `session_fields`, `rate_outcome`, `stream_view`: the engine that holds the wave (`_owner`). A session no
  engine holds is the primary's, as before (`stop` of an unknown id is remembered in `_closed_early`, `report` answers "not mine").
* `status()` without an id is the newest live wave (the console's "sender" card); `status(sid)` and `statuses()` name the waves.
  `sending_bps()` is the sum: the network budget is for all the waves together. `close()` ends all.

What the siblings share with the primary (by reference): the settings and hooks that were wired on it, the hello's `_capable` set,
the `_ended` set, `_closed_early`, the pass log, the nonce. They are refreshed from the primary every time an idle sibling gets a
wave, so a hook wired late still reaches the second wave. `PARALLEL_ROUNDS` (`room.py`) stays off: until it is switched on no
session gets a slot other than 0 and no sibling is ever built."""

from __future__ import annotations

import copy
import threading
from typing import Any, cast

from server.core import ports

#: #3891: `chunksend.ChunkEngine`, named by its shape only -- importing it here (even under TYPE_CHECKING) is a cyclic import
#: (`chunksend` inherits `WaveSet` from this module), which CodeQL's py/unsafe-cyclic-import reads as a module-level one
Engine = Any

#: the per-wave state of an engine -- what a sibling never takes from the primary
_OWN = frozenset({"_lock", "_wave", "_process", "_stop", "_thread", "_siblings", "_primary", "slot", "port"})
#: states in which a wave is over (`ChunkEngine.status`)
OVER = ("done", "failed", "stopped")


def port_of(primary_port: int, slot: int) -> int:
    """The data port of `slot`: `ports.wave_ports(slot)`, moved by the same offset the primary's port is from Trident's (a test
    server with `--sender-portbase` moves the pair; production does not). ValueError = no pair for that slot."""
    return primary_port + (ports.wave_ports(slot)[0] - ports.TRIDENT_DATA)


def status_for(engine, session_id: str) -> dict | None:
    """The status of the wave `session_id` -- of the engine that holds it. An engine that is not a `WaveSet` (a test's fake) has one
    wave: its status when it is that wave's, else None."""
    if isinstance(engine, WaveSet):
        return cast("Engine", engine).status(session_id)
    got = engine.status()
    return got if got and got.get("session_id") == session_id else None


class WaveSet:
    """The routing half of `ChunkEngine`; the engine inherits it and sets `_siblings`, `_primary`, `slot`, `slot_of`."""

    _siblings: dict[int, "Engine"]
    _primary: "Engine | None"
    slot: int
    #: session id -> its slot (`wave_slots.slot_of`); None = not wired: every wave is slot 0, the engine of before #5024
    slot_of: "object | None"

    def _engines(self) -> "list[Engine]":
        """This engine and its siblings, by slot. A sibling is never asked: it has no siblings."""
        if self._primary is not None:
            return [cast("Engine", self)]
        return [cast("Engine", self)] + [e for _, e in sorted(self._siblings.items())]

    def _owner(self, session_id: str) -> "Engine":
        """The engine that holds the wave `session_id`; the primary when none does."""
        if self._primary is not None:
            return cast("Engine", self)
        for engine in self._engines():
            with engine._lock:
                w = engine._wave
            if w is not None and w.session_id == session_id:
                return engine
        return cast("Engine", self)

    def _slot(self, session_id: str) -> int:
        """The slot of the wave: 0 without `slot_of` or without a row (a wave that was never given one). A read that fails raises."""
        if self.slot_of is None:
            return 0
        got = self.slot_of(session_id)    # type: ignore[operator]
        return 0 if got is None else int(got)

    def _sibling(self, slot: int) -> "Engine":
        """The engine of `slot` (built on first use), brought up to date with the primary when it is idle. ValueError = no such slot."""
        if slot == 0:
            return self   # type: ignore[return-value]
        port = port_of(self.port, slot)     # type: ignore[attr-defined]
        engine = self._siblings.get(slot)
        if engine is None:
            engine = cast("Engine", copy.copy(self))
            engine._lock, engine._wave, engine._process = threading.Lock(), None, None
            engine._stop, engine._thread = threading.Event(), None
            engine._siblings, engine._primary, engine.slot = {}, self, slot   # type: ignore[assignment]
            self._siblings[slot] = engine   # type: ignore[assignment]
        elif engine._thread is None or not engine._thread.is_alive():
            for name, value in vars(self).items():     # a hook or a setting wired on the primary since the sibling was built
                if name not in _OWN:
                    setattr(engine, name, value)
        engine.port = port
        return engine

    def _engine_for_start(self, session_id: str) -> "Engine | str":
        """The engine a wave starts in, or the reason it cannot (the round fails by that name)."""
        if self._primary is not None or self.slot_of is None:
            return self   # type: ignore[return-value]
        try:
            return self._sibling(self._slot(session_id))
        except ValueError as exc:
            return f"השידור של {session_id} לא הופעל: {exc}"
        except Exception as exc:    # noqa: BLE001 -- the slot was not read: not "slot 0", which another wave may hold (principle 5)
            return f"השידור של {session_id} לא הופעל: לא הצלחנו לקרוא את החריץ שלו ({exc})"

    def _owner_for_fields(self, session_id: str) -> "Engine":
        """For hello: the engine that holds the wave, else the engine its slot will use, so that a machine that said hello before
        `start` already gets the right port. Unreadable = the primary's answer, as before."""
        owner = self._owner(session_id)
        if owner is not self or self._primary is not None or self.slot_of is None:
            return owner
        try:
            return self._sibling(self._slot(session_id))
        except Exception:    # noqa: BLE001 -- nothing is started by a hello; the primary answers as it always did
            return self   # type: ignore[return-value]

    def statuses(self) -> list[dict]:
        """The status of every wave an engine holds (live ones first, by slot)."""
        got = [s for s in (e._status_own() for e in self._engines()) if s is not None]
        return [s for s in got if s["state"] not in OVER] + [s for s in got if s["state"] in OVER]
