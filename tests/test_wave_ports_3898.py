"""#3898 (S4): the UDP port pair of a wave, from the shared pool 7720-7729 (Nadav's decision, 20/11 and #3871).

Slot 0 is Trident's own pair (as always; the numbers are pinned in the first test); slot n takes the n-th pair of
the pool. A wave with no pair left is refused by name."""

from __future__ import annotations

from pathlib import Path

import pytest

from server.core import ports
from server.db import connect
from server.rounds import wave_slots
from server.rounds.sessions import SessionError, SessionStore

GROUP = "grp_LAB1"
IMAGE = "img_7f3a91"


def test_slot_zero_is_the_trident_pair_of_today():
    assert ports.wave_ports(0) == (ports.TRIDENT_DATA, ports.TRIDENT_CONTROL) == (7713, 7714)   # פורט-הפצה-מכוון


def test_the_other_slots_are_disjoint_pairs_inside_the_shared_pool():
    pairs = [ports.wave_ports(n) for n in range(1, ports.WAVE_SLOTS)]
    assert pairs == [(7720, 7721), (7722, 7723), (7724, 7725), (7726, 7727), (7728, 7729)]
    flat = [p for pair in pairs for p in pair]
    assert len(set(flat)) == len(flat)                                   # no port is two waves'
    assert all(ports.DIRECT_FIRST <= p < ports.DIRECT_FIRST + ports.DIRECT_COUNT for p in flat)
    assert all(control == data + 1 for data, control in [ports.wave_ports(n) for n in range(ports.WAVE_SLOTS)])


@pytest.mark.parametrize("slot", [-1, 6, 10])
def test_a_slot_outside_the_pool_has_no_ports(slot):
    with pytest.raises(ValueError, match="אין זוג פורטים"):
        ports.wave_ports(slot)


@pytest.fixture()
def store(tmp_path: Path):
    db = connect(tmp_path / "ports.db")
    db.execute("INSERT INTO groups (id, label, role) VALUES (?, ?, 'classroom')", (GROUP, "כיתה"))
    db.commit()
    yield SessionStore(db)
    db.close()


def _live(conn, sid: str) -> None:
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
                 " opened_by, created_at, last_join_at, kind) VALUES (?, ?, ?, 'LAB', 1, 1, 'running', 'noc', 'x', 0,"
                 " 'unicast')", (sid, GROUP, IMAGE))


def test_the_seventh_live_wave_gets_no_slot_and_nothing_is_written(store):
    conn = store.conn
    for n in range(ports.WAVE_SLOTS + 1):
        _live(conn, f"ses_{n}")
    assert [wave_slots.allocate(conn, f"ses_{n}") for n in range(ports.WAVE_SLOTS)] == list(range(ports.WAVE_SLOTS))
    with pytest.raises(wave_slots.NoWavePort, match="6 גלי שידור"):
        wave_slots.allocate(conn, f"ses_{ports.WAVE_SLOTS}")
    assert conn.execute("SELECT COUNT(*) FROM broadcast_slots WHERE session_id = ?",
                        (f"ses_{ports.WAVE_SLOTS}",)).fetchone()[0] == 0


def test_opening_a_wave_with_no_pair_left_is_a_session_error_and_leaves_no_session(store, monkeypatch):
    def full(conn, session_id):
        raise wave_slots.NoWavePort("כבר רצים 6 גלי שידור, ואין זוג פורטים פנוי לעוד גל")
    monkeypatch.setattr(wave_slots, "allocate", full)
    with pytest.raises(SessionError, match="אין זוג פורטים פנוי"):
        store.open(GROUP, IMAGE, "LAB", expected_clients=2, opened_by="noc")
    assert store.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
