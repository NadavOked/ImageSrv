import json
from datetime import datetime, timedelta, timezone

import pytest

from server.db import set_setting
import test_server_room
from test_server_room import CLONER1, CLONER2, cloner_hello, room_body

room_server = test_server_room.room_server     # the fixture, re-exported (an import would shadow it as F811)


def open_wave(server, targets, drives):
    opened = server["deploy"].post("/api/console/room", json=room_body(server, drives, targets))
    assert opened.status_code == 200, opened.text
    return opened.json()["wave_session_id"]


def two_chosen_one_ready_wave(server, conn):
    """Two chosen cloners (a drawer each) and a target that CLONER1's drawer alone meets: the state `room.tick` reaches when the target was
    lowered after the wave opened (`wake_check`, #1954) or a later wave of the round has less left to write. Returns the wave."""
    wave = open_wave(server, {CLONER1: ["S1"], CLONER2: ["S2"]}, 2)
    conn.execute("UPDATE room_rounds SET target_drives=1 WHERE wave_session_id=?", (wave,))
    conn.commit()
    return wave


def decision(conn, wave):
    row = conn.execute("SELECT * FROM brain_decisions WHERE rule='SCHEDULED_CAST' AND entity_key=?",
                       (wave,)).fetchone()
    assert row is not None, "missing Scheduled-Cast start comparison"
    return row


@pytest.mark.parametrize("mode,enabled", [("shadow", "true"), ("enforce", "false")])
def test_single_cloner_starts_immediately_and_records_shadow(room_server, mode, enabled):
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", mode)
    set_setting(conn, "brain_scheduled_cast", enabled)
    wave = open_wave(room_server, {CLONER1: ["S1", "S2"]}, 2)
    answer = cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])
    assert answer["session"]["state"] == "running"
    row = decision(conn, wave)
    assert (row["verdict"], row["mode"]) == ("MINIMUM", "shadow")      # #5587: one chosen cloner is the minimum of its wave
    assert "minimum=1" in json.loads(row["evidence_json"])
    started = conn.execute("SELECT started_at FROM sessions WHERE id=?", (wave,)).fetchone()[0]
    assert f"actual_start={started}" in json.loads(row["evidence_json"])


def test_a_wave_of_one_chosen_cloner_is_not_held_in_enforce(room_server):
    """#5587: nobody else is chosen, so there is nobody to wait for: the first hello starts the wave, and the row says MINIMUM."""
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", "true")
    wave = open_wave(room_server, {CLONER1: ["S1", "S2"]}, 2)
    assert cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])["session"]["state"] == "running"
    row = decision(conn, wave)
    assert (row["verdict"], row["mode"]) == ("MINIMUM", "enforce")
    assert "minimum=1" in json.loads(row["evidence_json"])


def test_enforced_hold_expires_from_open_despite_repeat_hello(room_server):
    """Two chosen cloners, a target their first cloner's drawer meets alone: the wave still waits for the second one, until the deadline."""
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", "true")
    wave = two_chosen_one_ready_wave(room_server, conn)
    for _ in range(2):
        answer = cloner_hello(room_server["anon"], CLONER1, ["S1"])
        assert answer["session"]["state"] == "open"
    old = (datetime.now(timezone.utc) - timedelta(seconds=31)).isoformat()
    conn.execute("UPDATE sessions SET created_at=? WHERE id=?", (old, wave))
    conn.commit()
    answer = cloner_hello(room_server["anon"], CLONER1, ["S1"])
    assert answer["session"]["state"] == "running"
    assert decision(conn, wave)["verdict"] == "DEADLINE"


def test_second_member_releases_before_deadline(room_server):
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", "true")
    wave = open_wave(room_server, {CLONER1: ["S1"], CLONER2: ["S2"]}, 2)
    assert cloner_hello(room_server["anon"], CLONER1, ["S1"])["session"]["state"] == "open"
    assert cloner_hello(room_server["anon"], CLONER2, ["S2"])["session"]["state"] == "running"
    assert decision(conn, wave)["verdict"] == "MINIMUM"


def backdate(conn, wave, seconds=31):
    old = (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()
    conn.execute("UPDATE sessions SET created_at=? WHERE id=?", (old, wave))
    conn.commit()


def legacy_round(conn, wave):
    """A round with no stored selection (roster None): every cloner of the group may join, as before #1410."""
    conn.execute("UPDATE room_rounds SET target_slots_json=NULL WHERE wave_session_id=?", (wave,))
    conn.execute("UPDATE sessions SET roster_json=NULL WHERE id=?", (wave,))
    conn.commit()


def test_new_mac_joining_at_the_deadline_pulse_joins_the_wave(room_server):
    """The pulse that crosses the deadline runs before the hello's own join is recorded: the joiner must not be dropped."""
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", "true")
    wave = open_wave(room_server, {CLONER1: ["S1", "S2"]}, 2)
    legacy_round(conn, wave)
    assert cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])["session"]["state"] == "open"
    backdate(conn, wave)
    answer = cloner_hello(room_server["anon"], CLONER2, ["S3", "S4"])
    assert answer["session"] is not None and answer["session"]["state"] == "running"
    assert conn.execute("SELECT COUNT(*) FROM session_members WHERE session_id=?", (wave,)).fetchone()[0] == 2
    assert decision(conn, wave)["verdict"] == "BOTH"


def test_joiner_outside_the_roster_does_not_hold_the_deadline(room_server):
    """A hello that cannot join must not postpone the start: the wave goes out at the deadline."""
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", "true")
    wave = open_wave(room_server, {CLONER1: ["S1", "S2"]}, 2)
    # a second chosen cloner that never comes (#5587: a wave of one chosen cloner is not held at all); CLONER2 is outside the selection
    conn.execute("UPDATE sessions SET roster_json=? WHERE id=?", (json.dumps([CLONER1, "aa:bb:cc:00:00:99"]), wave))
    conn.commit()
    assert cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])["session"]["state"] == "open"
    backdate(conn, wave)
    cloner_hello(room_server["anon"], CLONER2, ["S3", "S4"])
    assert conn.execute("SELECT state FROM sessions WHERE id=?", (wave,)).fetchone()[0] == "running"
    assert decision(conn, wave)["verdict"] == "DEADLINE"


def test_switch_off_new_mac_at_the_deadline_is_unchanged(room_server):
    """Switch off: the wave starts as before this feature -- on the first pulse, with whoever joined."""
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", "false")
    wave = open_wave(room_server, {CLONER1: ["S1", "S2"]}, 2)
    legacy_round(conn, wave)
    backdate(conn, wave)
    cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])
    assert conn.execute("SELECT state FROM sessions WHERE id=?", (wave,)).fetchone()[0] == "running"
    assert not cloner_hello(room_server["anon"], CLONER2, ["S3", "S4"]).get("session")


@pytest.mark.parametrize("raw,expected", [
    (None, 2), ("", 2), ("[]", 2),                        # no stored selection (an old round): as before #5587
    ('["a"]', 1), ('["a", "b"]', 2), ('["a", "b", "c"]', 2),
])
def test_required_is_the_smaller_of_the_minimum_and_the_chosen_cloners(raw, expected):
    from server.brain import scheduled_cast
    assert scheduled_cast.required(raw) == expected


def test_required_does_not_guess_from_a_selection_it_cannot_read():
    """Principle 5: an unreadable selection raises (`hold` records UNDECIDED), it is not read as "one is enough"."""
    from server.brain import scheduled_cast
    with pytest.raises(ValueError):
        scheduled_cast.required("{not json")
    assert scheduled_cast.required('"a-string"') == 2          # not a list: no selection to count


def test_judge_takes_the_minimum_of_the_wave():
    from server.brain import scheduled_cast
    opened = datetime.now(timezone.utc)
    assert scheduled_cast.judge(opened.isoformat(), opened + timedelta(seconds=1), 1, 1)[0] == "MINIMUM"
    assert scheduled_cast.judge(opened.isoformat(), opened + timedelta(seconds=1), 1)[0] == "WAIT"
    assert scheduled_cast.judge(opened.isoformat(), opened + timedelta(seconds=1), 1, 2)[0] == "WAIT"
