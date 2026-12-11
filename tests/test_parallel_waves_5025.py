"""#5025 (#3898, S3b): `one_active_broadcast` is gone -- two multicast waves can be active together, each with a slot of its own.

What is proved on the real `SessionStore.open` and the real database:

* With `room.PARALLEL_ROUNDS` ON two waves open at once and hold different slots (0 and 1, the pairs of `ports.wave_ports`);
  the seventh is refused by name (`NoWavePort`, #5011) and leaves no session and no slot row.
* With it OFF (the default) the second wave is still refused, by the same words, even when the pre-check is skipped (the
  race: both openers saw "no wave"): the decision is in the transaction of the INSERT, no longer in an index.
* A finished wave ("running" only for its summary) is closed by the next open and frees its slot, in both modes.
* `active_for_group(group, mac)` gives a machine the wave it was invited to, not the oldest one; without a roster, the oldest.
* A pull (unicast) never takes a slot and never counts as a wave.

Negative control (#439): `server/rounds/sessions.py`, `server/db.py` and `server/agent/hello.py` returned to the base.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from server.core import ports
from server.db import connect
from server.rounds import room, wave_slots
from server.rounds.sessions import TAKEN, SessionError, SessionStore, _parallel_rounds

GROUP = "grp_LAB1"
IMAGE = "img_7f3a91"
M1, M2 = "aa:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:02"


@pytest.fixture()
def store(tmp_path: Path):
    db = connect(tmp_path / "waves.db")
    db.execute("INSERT INTO groups (id, label, role) VALUES (?, ?, 'classroom')", (GROUP, "כיתה"))
    for mac, suffix in ((M1, "01"), (M2, "02")):
        db.execute("INSERT INTO machines (mac, group_id, suffix, added_at) VALUES (?, ?, ?, 'x')", (mac, GROUP, suffix))
    db.commit()
    yield SessionStore(db)
    db.close()


@pytest.fixture()
def parallel(monkeypatch):
    monkeypatch.setattr(room, "PARALLEL_ROUNDS", True)


def _open(store, roster=None) -> str:
    return store.open(GROUP, IMAGE, "LAB", expected_clients=1, opened_by="noc", roster=roster)


def _slots(store) -> dict[str, int]:
    return {r["session_id"]: r["slot"] for r in store.conn.execute("SELECT session_id, slot FROM broadcast_slots")}


def test_the_flag_is_off_by_default():
    assert _parallel_rounds() is False


def test_the_index_is_gone_from_a_fresh_database(store):
    names = {r[0] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert "one_active_broadcast" not in names and "one_active_pull_per_station" in names


def test_two_waves_open_together_and_each_has_a_slot_of_its_own(store, parallel):
    first, second = _open(store, [M1]), _open(store, [M2])
    assert [r["id"] for r in store.active_broadcasts()] == [first, second]
    assert _slots(store) == {first: 0, second: 1}
    assert ports.wave_ports(0) != ports.wave_ports(1)


def test_the_seventh_wave_is_refused_by_name_and_leaves_nothing(store, parallel):
    waves = [_open(store) for _ in range(ports.WAVE_SLOTS)]
    assert sorted(_slots(store).values()) == list(range(ports.WAVE_SLOTS))
    with pytest.raises(SessionError, match=f"כבר רצים {ports.WAVE_SLOTS} גלי שידור"):
        _open(store)
    assert [r["id"] for r in store.active_broadcasts()] == waves
    assert len(_slots(store)) == ports.WAVE_SLOTS


def test_with_the_flag_off_a_second_wave_is_refused_by_name(store):
    first = _open(store)
    with pytest.raises(SessionError) as refused:
        _open(store)
    assert refused.value.message == TAKEN["multicast"]
    assert [r["id"] for r in store.active_broadcasts()] == [first]


def test_with_the_flag_off_the_transaction_decides_even_when_the_precheck_saw_no_wave(store, monkeypatch):
    """The race of #103: both openers read "no wave" before either wrote. The pre-check is skipped here, so only the
    INSERT's own transaction can refuse the loser."""
    first = _open(store)
    monkeypatch.setattr(SessionStore, "_free_spent_broadcasts", lambda self, opened_by: None)
    with pytest.raises(SessionError) as refused:
        _open(store)
    assert refused.value.message == TAKEN["multicast"]
    assert [r["id"] for r in store.active_broadcasts()] == [first] and len(_slots(store)) == 1


def test_a_replacing_open_with_the_flag_off_does_not_leave_two_waves(store):
    first = _open(store)
    second = store.open(GROUP, IMAGE, "LAB", expected_clients=1, opened_by="noc", replaces=first)
    assert [r["id"] for r in store.active_broadcasts()] == [second] and _slots(store) == {second: 0}


@pytest.mark.parametrize("flag", [False, True])
def test_a_finished_wave_is_closed_by_the_next_open_and_frees_its_slot(store, monkeypatch, flag):
    monkeypatch.setattr(room, "PARALLEL_ROUNDS", flag)
    first = _open(store)
    monkeypatch.setattr(SessionStore, "_spent", lambda self, row: row["id"] == first)
    second = _open(store)
    assert store.conn.execute("SELECT state FROM sessions WHERE id = ?", (first,)).fetchone()[0] == "closed"
    assert _slots(store) == {second: 0}


def test_a_live_wave_is_not_closed_by_an_open_in_parallel_mode(store, parallel):
    first, second = _open(store, [M1]), _open(store, [M2])
    assert store.conn.execute("SELECT COUNT(*) FROM sessions WHERE state = 'open'").fetchone()[0] == 2
    assert {first, second} == set(_slots(store))


def test_a_machine_gets_the_wave_it_was_invited_to(store, parallel):
    first, second = _open(store, [M1]), _open(store, [M2])
    assert store.active_for_group(GROUP, M2)["id"] == second
    assert store.active_for_group(GROUP, M1)["id"] == first
    assert store.active_for_group(GROUP)["id"] == first                 # no machine: the oldest, as before
    assert store.active_for_group("grp_OTHER", M1) is None


def test_a_machine_not_in_any_roster_gets_the_oldest_wave_as_before(store, parallel):
    first = _open(store, [M1])
    _open(store, [M2])
    assert store.active_for_group(GROUP, "aa:bb:cc:dd:ee:99")["id"] == first


def test_a_pull_takes_no_slot_and_is_not_a_wave(store, parallel):
    _open(store)
    store.open(GROUP, IMAGE, "LAB", expected_clients=1, opened_by="noc", kind="unicast", roster=[M1])
    assert len(store.active_broadcasts()) == 1 and len(_slots(store)) == 1
