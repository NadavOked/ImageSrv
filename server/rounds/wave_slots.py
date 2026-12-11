"""#3898 (S3): the slot of a broadcast wave -- which UDP port pair of `docs/research/3898-ports.md` it owns.

`broadcast_slots` (schema 29) holds one row for each live wave. Today one index (`one_active_broadcast`) lets only one
multicast session be active, so every wave gets slot 0; the day the PARALLEL_ROUNDS slice drops that index, this is
what tells two waves apart. Nobody READS the slot yet (the engine's port is still `ChunkEngine.port`): this only keeps
the table true, so the later slice starts from rows that were always written. S4: `ports.wave_ports(slot)` is the pair
a slot owns, and a wave with no pair left is refused by name (`NoWavePort`) instead of being given a port that is taken."""

from __future__ import annotations

from server.core import ports
from server.db import now_iso, SqlConnection


class NoWavePort(ValueError):
    """Every UDP port pair of the pool is held by a live wave (`ports.WAVE_SLOTS` waves at once)."""


def allocate(conn: SqlConnection, session_id: str) -> int:
    """The lowest slot no ACTIVE wave holds, written for `session_id`; the caller's transaction commits it.

    The rows of waves that are over (closed, failed, ... ) are dropped here, in the same transaction: a slot is held
    for as long as its wave is active, and nothing else has to remember to free it. A wave that has a row keeps it."""
    conn.execute("DELETE FROM broadcast_slots WHERE session_id NOT IN"
                 " (SELECT id FROM sessions WHERE state IN ('open', 'running'))")
    row = conn.execute("SELECT slot FROM broadcast_slots WHERE session_id = ?", (session_id,)).fetchone()
    if row is not None:
        return int(row[0])
    taken = {int(r[0]) for r in conn.execute("SELECT slot FROM broadcast_slots")}
    slot = next(n for n in range(len(taken) + 1) if n not in taken)
    if slot >= ports.WAVE_SLOTS:
        raise NoWavePort(f"כבר רצים {ports.WAVE_SLOTS} גלי שידור, ואין זוג פורטים פנוי לעוד גל")
    conn.execute("INSERT INTO broadcast_slots (session_id, slot, created_at) VALUES (?, ?, ?)",
                 (session_id, slot, now_iso()))
    return slot


def slot_of(conn: SqlConnection, session_id: str) -> int | None:
    """The slot `allocate` gave the wave (#5024: the engine's port pair comes from it); None = the wave has no row."""
    row = conn.execute("SELECT slot FROM broadcast_slots WHERE session_id = ?", (session_id,)).fetchone()
    return None if row is None else int(row[0])
