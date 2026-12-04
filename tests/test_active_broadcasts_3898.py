"""#3898 (S3): `SessionStore.active_broadcasts()` and K13's "is a wave live" over ALL active waves, not the first.

Today `one_active_broadcast` lets one multicast session be active, so `active_broadcast()` (`LIMIT 1`) and "the wave" are
the same row. The PARALLEL_ROUNDS slice drops that index; from then on the oldest active wave can be a FINISHED one that
stays "running" only so its summary shows (`_spent`, #35) while a younger wave is live. K13 (`brain.services.busy_reason`:
may dnsmasq be restarted now) read only the first row and said "no live wave" -- and a restart of dnsmasq takes the DHCP
and TFTP of every machine that boots in the middle of the live wave. The test drops the index the way that slice will.

**Negative control:** see the PR body (`sessions.py` and `services.py` back to the base).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from server.brain import services
from server.db import connect
from server.rounds import sessions

NOW = "2026-12-03T10:00:00+00:00"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "bcast.db")
    c.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    c.execute("DROP INDEX one_active_broadcast")   # what the parallel-waves slice does
    c.commit()
    return c


def _wave(conn, sid, created, state="running", *, finished=False):
    conn.execute(
        "INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
        " created_at, last_join_at, kind) VALUES (?, 'g', 'img', 'p', 1, 1, ?, 'x', ?, 0, 'multicast')",
        (sid, state, created))
    conn.execute("INSERT INTO session_members (session_id, mac, state, done, updated_at) VALUES (?, 'aa:bb:cc:00:38:98', ?, ?, ?)",
                 (sid, "done" if finished else "writing", int(finished), NOW))
    conn.commit()


def _ctx(conn):
    return SimpleNamespace(conn=conn, store=sessions.SessionStore(conn))


def test_active_broadcasts_lists_every_active_wave_oldest_first(conn):
    _wave(conn, "w2", "2026-12-03T10:00:02+00:00")
    _wave(conn, "w1", "2026-12-03T10:00:01+00:00")
    _wave(conn, "w0", "2026-12-03T10:00:00+00:00", state="closed")
    store = sessions.SessionStore(conn)
    assert [r["id"] for r in store.active_broadcasts()] == ["w1", "w2"]
    assert store.active_broadcast()["id"] == "w1"


def test_no_wave_is_an_empty_list_and_none(conn):
    store = sessions.SessionStore(conn)
    assert store.active_broadcasts() == [] and store.active_broadcast() is None


def test_a_live_wave_behind_a_finished_one_still_busies_dnsmasq(conn):
    _wave(conn, "w1", "2026-12-03T10:00:01+00:00", finished=True)    # stays "running" for its summary
    _wave(conn, "w2", "2026-12-03T10:00:02+00:00")                   # writing
    assert services.busy_reason(_ctx(conn)) == "יש גל פעיל"


def test_only_finished_waves_do_not_busy_dnsmasq(conn):
    _wave(conn, "w1", "2026-12-03T10:00:01+00:00", finished=True)
    _wave(conn, "w2", "2026-12-03T10:00:02+00:00", finished=True)
    assert services.busy_reason(_ctx(conn)) is None
