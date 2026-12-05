"""#4697 -- a cloner the server marked `lost` is not `awake` just because the server stamped the row.

Metal 022 (03/12): the cloner was switched off mid-repair; `/room` said `awake: true, state: lost`. `_mark_lost` writes
`session_members.updated_at = now` (the server's own write), and `awake` accepted the member's `updated_at` as proof
that the machine spoke. Only the machine's own reports (`last_seen`, a fresh `held`) may say it is lit.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from test_server_room import CLONER1, cloner_hello, room, room_body, room_server  # noqa: E402,F401


def _machine(rs):
    return next(m for m in room(rs["admin"])["machines"] if m["mac"] == CLONER1)


def test_a_member_the_server_just_marked_lost_is_not_awake(room_server):
    rs, ctx = room_server, room_server["ctx"]
    rs["deploy"].post("/api/console/room", json=room_body(rs, 2, {CLONER1: ["S1", "S2"]}))
    wave = cloner_hello(rs["anon"], CLONER1, ["S1", "S2"])["session"]["id"]
    assert rs["anon"].post("/api/v1/agent/progress", json={
        "session_id": wave, "mac": CLONER1, "state": "writing",
        "targets": [{"dev": "sda", "bytes_written": 5, "bytes_total": 100, "state": "writing"}],
    }).status_code == 200
    assert _machine(rs)["awake"] is True          # writing and talking: the control

    now = datetime.now(timezone.utc)
    old = (now - timedelta(minutes=3)).isoformat(timespec="seconds")
    ctx.conn.execute("UPDATE net_devices SET last_seen = ? WHERE mac = ?", (old, CLONER1))
    # what `_mark_lost` does: state -> lost and `updated_at` -> now, written by the server
    ctx.conn.execute("UPDATE session_members SET state = 'lost', updated_at = ? WHERE session_id = ? AND mac = ?",
                     (now.isoformat(timespec="seconds"), wave, CLONER1))
    ctx.conn.commit()

    m = _machine(rs)
    assert m["state"] == "lost"
    assert m["awake"] is False
