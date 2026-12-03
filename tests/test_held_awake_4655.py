"""#4655 -- a cloner that holds its results on the failure screen (#2031) is lit, and the room says so.

Metal review 02/12 (r2528): cloner 1 sat on the failure screen waiting for "כבה", answered SSH, sent its `held` beat
every ~15 s -- and `/room` said `awake: false`. `awake` read `last_seen` and the wave's `updated_at` only, and a held
cloner writes neither (its beat goes to `held_at`, on purpose: a "seen" cloner would join no wave and would stop #1721's
re-wake from failing the round by name). The console counted it among the off machines and the pick grid promised
"יידלק ב-WoL" for a machine that WoL never reaches (`wake_group` skips a held one, #3590).

A fresh held report is positive evidence that it is lit and reporting. A stale one (`held.FRESH_SECONDS`) is not, and a
machine that never held and has an old `last_seen` is still off.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from server.agent import held as held_mod  # noqa: E402
from test_server_room import CLONER1, CLONER2, cloner_hello, room, room_server  # noqa: E402,F401

PROBLEMS = [{"disk": "sdb", "level": "r", "reason": "הכתיבה נכשלה"}]


def _held(rs, mac=CLONER1):
    r = rs["anon"].post("/api/v1/agent/progress", json={"mac": mac, "state": "held", "problems": PROBLEMS})
    assert r.status_code == 200, r.text


def _quiet(rs, mac=CLONER1, seconds=1200):
    """No hello for `seconds`: the hold sends none."""
    long_ago = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    rs["ctx"].conn.execute("UPDATE net_devices SET last_seen = ? WHERE mac = ?", (long_ago, mac))
    rs["ctx"].conn.commit()


def _awake(rs, mac=CLONER1):
    return next(m for m in room(rs["admin"])["machines"] if m["mac"] == mac)["awake"]


def test_a_held_cloner_with_an_old_last_seen_is_awake(room_server):
    cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])
    _quiet(room_server)
    _held(room_server)
    assert _awake(room_server) is True


def test_a_silent_cloner_that_is_not_held_is_still_off(room_server):
    cloner_hello(room_server["anon"], CLONER2, ["S1", "S2"])
    _quiet(room_server, CLONER2)
    assert _awake(room_server, CLONER2) is False


def test_a_stale_held_report_is_no_evidence_that_it_is_on(room_server):
    cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])
    _quiet(room_server)
    _held(room_server)
    old = (datetime.now(timezone.utc) - timedelta(seconds=held_mod.FRESH_SECONDS + 5)).isoformat(timespec="seconds")
    room_server["ctx"].conn.execute("UPDATE net_devices SET held_at = ? WHERE mac = ?", (old, CLONER1))
    room_server["ctx"].conn.commit()
    assert _awake(room_server) is False


def test_the_round_suggestion_calls_a_held_cloner_awake_too(room_server):
    cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])
    _quiet(room_server)
    _held(room_server)
    r = room_server["admin"].get("/api/console/room/suggest?target_drives=2")
    assert r.status_code == 200, r.text
    mine = next(m for m in r.json()["machines"] if m["mac"] == CLONER1)
    assert mine["awake"] is True
