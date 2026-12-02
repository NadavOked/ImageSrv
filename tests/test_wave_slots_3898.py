"""#3898 (S3): a multicast wave owns a slot in `broadcast_slots` from the moment it opens, and frees it when it is over.

One active broadcast is still all the DB allows (`one_active_broadcast`), so the slot of a real wave is 0; the table is
tested with several waves because that is what the PARALLEL_ROUNDS slice builds on."""

from __future__ import annotations

from pathlib import Path

import pytest

from server.db import connect
from server.rounds import wave_slots
from server.rounds.sessions import SessionStore

GROUP = "grp_LAB1"
IMAGE = "img_7f3a91"


@pytest.fixture()
def store(tmp_path: Path):
    db = connect(tmp_path / "slots.db")
    db.execute("INSERT INTO groups (id, label, role) VALUES (?, ?, 'classroom')", (GROUP, "כיתה"))
    db.commit()
    yield SessionStore(db)
    db.close()


def _slots(store: SessionStore) -> dict[str, int]:
    return {r["session_id"]: r["slot"] for r in store.conn.execute("SELECT session_id, slot FROM broadcast_slots")}


def _open(store: SessionStore) -> str:
    return store.open(GROUP, IMAGE, "LAB", expected_clients=2, opened_by="noc")


def test_an_opened_wave_has_slot_zero(store):
    sid = _open(store)
    assert _slots(store) == {sid: 0}


def test_the_slot_is_free_again_once_the_wave_is_over(store):
    first = _open(store)
    store.close(first, "noc")
    second = _open(store)
    assert _slots(store) == {second: 0}                 # the closed wave's row is gone, and its slot is reused


def test_a_unicast_pull_has_no_slot(store):
    store.conn.execute("INSERT INTO machines (mac, group_id, suffix, added_at) VALUES ('aa:bb:cc:dd:ee:01', ?, '01', 'x')", (GROUP,))
    store.conn.commit()
    store.open(GROUP, IMAGE, "LAB", expected_clients=1, opened_by="noc", kind="unicast", roster=["aa:bb:cc:dd:ee:01"])
    assert _slots(store) == {}


def test_two_live_waves_get_two_slots_and_a_freed_slot_is_the_lowest_next(store):
    conn = store.conn
    for sid, state in (("ses_a", "running"), ("ses_b", "running"), ("ses_c", "closed")):
        conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
                     " opened_by, created_at, last_join_at, kind) VALUES (?, ?, ?, 'LAB', 1, 1, ?, 'noc', 'x', 0, 'unicast')",
                     (sid, GROUP, IMAGE, state))
    assert [wave_slots.allocate(conn, s) for s in ("ses_a", "ses_b")] == [0, 1]
    conn.execute("UPDATE sessions SET state = 'closed' WHERE id = 'ses_a'")
    conn.execute("UPDATE sessions SET state = 'running' WHERE id = 'ses_c'")
    assert wave_slots.allocate(conn, "ses_c") == 0      # a's row went with its wave; b still holds 1
    assert wave_slots.allocate(conn, "ses_b") == 1      # a wave that has a row keeps it
    assert _slots(store) == {"ses_b": 1, "ses_c": 0}
