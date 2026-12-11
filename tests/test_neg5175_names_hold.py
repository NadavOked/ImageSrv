"""#5175 (a child of #2215, wave 2): behavioural tests for `server/rounds/room_names.py` and `server/rounds/prompt_hold.py`.

Values read back, never source text: the parsed number, the stored setting, the refusal sentence, the row a release wrote,
the MACs the sender is told to wait for.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from server.db import connect, set_setting
from server.rounds import prompt_hold, room_names

MAC_A = "aa:bb:cc:00:00:01"
MAC_B = "aa:bb:cc:00:00:02"


@pytest.fixture()
def conn(tmp_path):
    return connect(tmp_path / "imagesrv.db")


# ---------------------------------------------------------------- room_names: the settings

@pytest.mark.parametrize("raw, want", [("1", 1), ("2", 2), (" 3 ", 3), (4, 4), ("4", 4),
                                       ("0", None), ("5", None), ("-1", None), ("2.5", None), ("x", None), ("", None), (None, None)])
def test_parse_pad_takes_one_to_four_digits_and_nothing_else(raw, want):
    assert room_names.parse_pad(raw) == want


@pytest.mark.parametrize("raw, want", [("INS", "INS"), ("a", "a"), ("A1b2", "A1b2"), ("ABCDEFGH", "ABCDEFGH"),
                                       ("ABCDEFGHI", None), ("", None), ("A-B", None), ("א", None), (" INS", None), (5, None), (None, None)])
def test_parse_instructor_takes_one_to_eight_ascii_letters_or_digits(raw, want):
    assert room_names.parse_instructor(raw) == want


def test_pad_and_instructor_default_when_unset(conn):
    assert room_names.pad(conn) == room_names.PAD_DEFAULT == 2
    assert room_names.instructor(conn) == room_names.INSTRUCTOR_DEFAULT == "INS"


def test_pad_and_instructor_read_what_the_operator_saved(conn):
    set_setting(conn, room_names.PAD_SETTING, "3")
    set_setting(conn, room_names.INSTRUCTOR_SETTING, "LEC7")
    assert (room_names.pad(conn), room_names.instructor(conn)) == (3, "LEC7")


def test_pad_and_instructor_fall_back_when_the_saved_value_is_corrupt(conn):
    set_setting(conn, room_names.PAD_SETTING, "9")
    set_setting(conn, room_names.INSTRUCTOR_SETTING, "bad-name")
    assert (room_names.pad(conn), room_names.instructor(conn)) == (2, "INS")


def test_settings_view_carries_the_three_numbers_the_console_needs(conn):
    set_setting(conn, room_names.PAD_SETTING, "4")
    assert room_names.settings_view(conn) == {"pad": 4, "instructor": "INS", "max_len": 15}


@pytest.mark.parametrize("partitions, want", [
    ([{"role": "windows"}, {"role": "linux"}], True),
    ([{"role": "linux"}, {"role": "windows"}, {"role": "data"}], True),
    ([{"role": "windows"}], False),
    ([{"role": "linux"}], False),
    ([{"role": "windows"}, "junk", None, {"role": "efi"}], False),
    ([], False),
    (None, False)])
def test_dual_os_needs_both_a_windows_and_a_linux_partition(partitions, want):
    assert room_names.dual_os({"partitions": partitions}) is want
    assert room_names.dual_os({}) is False


# ---------------------------------------------------------------- room_names.validate

SELECTED = [{"mac": MAC_A, "ports": [1, 2]}, {"mac": MAC_B, "ports": [1]}]
DUAL = {"partitions": [{"role": "windows"}, {"role": "linux"}]}
WIN_ONLY = {"partitions": [{"role": "windows"}]}


def _names(*triples) -> dict:
    return {"names": [{"mac": m, "port": p, "name": n} for m, p, n in triples]}


FULL = _names((MAC_A, 1, "PC-01"), (MAC_A, 2, "PC-02"), (MAC_B, 1, "PC-03"))


def test_validate_without_names_is_none():
    assert room_names.validate(None, SELECTED, 3, WIN_ONLY) is None


@pytest.mark.parametrize("raw", ["x", [], 5, {}, {"names": "x"}, {"names": None}])
def test_validate_refuses_a_value_that_is_not_an_object_with_a_names_list(raw):
    with pytest.raises(ValueError, match="אינה תקינה"):
        room_names.validate(raw, SELECTED, 3, WIN_ONLY)


def test_validate_returns_the_canonical_choice_sorted_with_os_none():
    raw = _names(("AA:BB:CC:00:00:02", 1, "PC-03"), (MAC_A, 2, "PC-02"), (MAC_A, 1, "PC-01"))
    assert room_names.validate(raw, SELECTED, 3, WIN_ONLY) == {
        "names": [{"mac": MAC_A, "port": 1, "name": "PC-01"}, {"mac": MAC_A, "port": 2, "name": "PC-02"},
                  {"mac": MAC_B, "port": 1, "name": "PC-03"}], "os": None}


def test_validate_refuses_a_round_with_more_disks_than_were_selected():
    with pytest.raises(ValueError) as err:
        room_names.validate(FULL, SELECTED, 4, WIN_ONLY)
    assert str(err.value) == room_names.MULTI_WAVE_HE
    room_names.validate(FULL, SELECTED, 3, WIN_ONLY)      # exactly the selected count is fine
    assert room_names.validate(FULL, SELECTED, 2, WIN_ONLY) is not None     # fewer disks than the selection is fine too


@pytest.mark.parametrize("item", ["x", None, {"port": 1, "name": "PC-01"}, {"mac": "nope", "port": 1, "name": "PC-01"},
                                  {"mac": MAC_A, "port": True, "name": "PC-01"}, {"mac": MAC_A, "port": "1", "name": "PC-01"},
                                  {"mac": MAC_A, "name": "PC-01"}])
def test_validate_refuses_an_item_without_a_good_mac_and_integer_port(item):
    with pytest.raises(ValueError, match="אינה תקינה"):
        room_names.validate({"names": [item]}, SELECTED, 3, WIN_ONLY)


def test_validate_says_which_sata_disk_got_two_names():
    raw = _names((MAC_A, 2, "PC-01"), ("AA-BB-CC-00-00-01", 2, "PC-02"))
    with pytest.raises(ValueError, match=f"לדיסק SATA 1 ב־{MAC_A} נשלחו שני שמות"):
        room_names.validate(raw, SELECTED, 3, WIN_ONLY)


def test_validate_says_which_sata_disk_is_not_a_target():
    with pytest.raises(ValueError, match=f"לדיסק SATA 2 ב־{MAC_B}, שאינו בין דיסקי היעד"):
        room_names.validate(_names((MAC_B, 3, "PC-01")), SELECTED, 3, WIN_ONLY)
    with pytest.raises(ValueError, match="שאינו בין דיסקי היעד"):
        room_names.validate(_names(("aa:bb:cc:00:00:99", 1, "PC-01")), SELECTED, 3, WIN_ONLY)


@pytest.mark.parametrize("name", [None, 5, "", "has space", "-lead", "a" * 16, "12345"])
def test_validate_refuses_a_name_the_hostname_rule_refuses_and_says_the_rule(name):
    from server.core import hostname_rule
    raw = _names((MAC_A, 1, name), (MAC_A, 2, "PC-02"), (MAC_B, 1, "PC-03"))
    with pytest.raises(ValueError) as err:
        room_names.validate(raw, SELECTED, 3, WIN_ONLY)
    assert str(err.value) == hostname_rule.computer_name_refusal(name)


def test_validate_counts_the_disks_that_got_no_name_and_names_the_first():
    with pytest.raises(ValueError, match=f"חסר שם מחשב ל-2 דיסקים \\(הראשון: SATA 1 ב־{MAC_A}\\)"):
        room_names.validate(_names((MAC_A, 1, "PC-01")), SELECTED, 3, WIN_ONLY)
    with pytest.raises(ValueError, match="חסר שם מחשב ל-3 דיסקים"):
        room_names.validate({"names": []}, SELECTED, 3, WIN_ONLY)


def test_validate_os_only_for_an_image_with_both_systems():
    raw = {**FULL, "os": ["linux"]}
    with pytest.raises(ValueError, match="רק לאימג' עם Windows ולינוקס"):
        room_names.validate(raw, SELECTED, 3, WIN_ONLY)
    assert room_names.validate(raw, SELECTED, 3, DUAL)["os"] == ["linux"]


@pytest.mark.parametrize("os_raw", ["linux", [], ["bsd"], ["linux", "linux"], ["linux", "bsd"], ("linux",)])
def test_validate_refuses_an_os_choice_that_is_not_a_set_of_known_systems(os_raw):
    with pytest.raises(ValueError, match="סמנו לפחות מערכת הפעלה אחת"):
        room_names.validate({**FULL, "os": os_raw}, SELECTED, 3, DUAL)


def test_validate_os_comes_back_in_the_canonical_order_and_both_means_null():
    assert room_names.validate({**FULL, "os": ["linux", "windows"]}, SELECTED, 3, DUAL)["os"] is None
    assert room_names.validate({**FULL, "os": ["windows"]}, SELECTED, 3, DUAL)["os"] == ["windows"]
    assert room_names.validate({**FULL, "os": None}, SELECTED, 3, DUAL)["os"] is None


# ---------------------------------------------------------------- room_names: reading the stored choice

def _stored(value):
    return {"hostnames_json": None if value is None else json.dumps(value)}


STORED = {"names": [{"mac": MAC_A, "port": 2, "name": "PC-02"}, {"mac": MAC_A, "port": 1, "name": "PC-01"},
                    {"mac": MAC_B, "port": 1, "name": "PC-03"}], "os": ["windows"]}


def test_view_for_mac_and_os_for_read_the_stored_choice():
    row = _stored(STORED)
    assert room_names.view(row) == STORED
    assert room_names.for_mac(row, MAC_A) == {"1": "PC-01", "2": "PC-02"}
    assert room_names.for_mac(row, MAC_B) == {"1": "PC-03"}
    assert room_names.for_mac(row, "aa:bb:cc:00:00:77") == {}
    assert room_names.os_for(row) == ["windows"]
    assert room_names.os_for(_stored({"names": [], "os": None})) is None


def test_a_round_without_names_reads_none_not_an_empty_choice():
    for row in (_stored(None), None):
        assert room_names.for_mac(row, MAC_A) is None
        assert room_names.os_for(row) is None
    assert room_names.view(_stored(None)) is None


# ================================================================ prompt_hold

NOW = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)


def _stamp(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


def _wave(conn, *, started_ago: float | None = 100, wave_id: str = "ses_1", state: str = "running") -> str:
    conn.execute(
        "INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
        " created_at, last_join_at, started_at) VALUES (?, 'grp_CLONERS', 'img', 'p', 2, 60, ?, 'u', 'x', 0, ?)",
        (wave_id, state, None if started_ago is None else _stamp(started_ago)))
    conn.commit()
    return wave_id


def _member(conn, mac: str, *, state: str = "waiting", prompt: str | None = "Disk 1: share question",
            heard_ago: float | None = 10, last_seen: str | None = None, wave_id: str = "ses_1") -> None:
    conn.execute("INSERT INTO session_members (session_id, mac, state, updated_at) VALUES (?, ?, ?, 'x')", (wave_id, mac, state))
    seen = last_seen if last_seen is not None else (None if heard_ago is None else _stamp(heard_ago))
    conn.execute("INSERT INTO net_devices (mac, last_seen, prompt) VALUES (?, ?, ?)", (mac, seen, prompt))
    conn.commit()


def _state(conn, mac: str, wave_id: str = "ses_1"):
    return conn.execute("SELECT state, error FROM session_members WHERE session_id = ? AND mac = ?", (wave_id, mac)).fetchone()


def test_the_ceilings_are_the_ones_the_agent_waits_under():
    assert prompt_hold.ASK_HOLD_ALIVE_SECONDS == 60
    assert prompt_hold.ASK_HOLD_MAX_SECONDS == 2100


def test_a_member_on_an_operator_question_that_is_heard_holds_the_sender(conn):
    wave = _wave(conn)
    _member(conn, MAC_B)
    _member(conn, MAC_A)
    assert prompt_hold.open_in_wave(conn, wave, NOW) == [MAC_A, MAC_B]          # ordered by MAC


@pytest.mark.parametrize("heard_ago, held", [(0, True), (60, True), (61, False), (3600, False),
                                             (-5, True), (-6, False)])
def test_a_member_holds_only_while_it_was_heard_within_a_minute(conn, heard_ago, held):
    wave = _wave(conn)
    _member(conn, MAC_A, heard_ago=heard_ago)
    assert prompt_hold.open_in_wave(conn, wave, NOW) == ([MAC_A] if held else [])


@pytest.mark.parametrize("started_ago, held", [(2099, True), (2100, True), (2101, False)])
def test_a_member_holds_only_up_to_the_ceiling_counted_from_the_wave_start(conn, started_ago, held):
    wave = _wave(conn, started_ago=started_ago)
    _member(conn, MAC_A)
    assert prompt_hold.open_in_wave(conn, wave, NOW) == ([MAC_A] if held else [])


@pytest.mark.parametrize("state", ["done", "failed", "partial", "lost"])
def test_a_member_in_a_final_state_never_holds(conn, state):
    wave = _wave(conn)
    _member(conn, MAC_A, state=state)
    assert prompt_hold.open_in_wave(conn, wave, NOW) == []


@pytest.mark.parametrize("state", ["waiting", "joined", "writing", "verifying"])
def test_a_member_in_a_live_state_holds(conn, state):
    wave = _wave(conn)
    _member(conn, MAC_A, state=state)
    assert prompt_hold.open_in_wave(conn, wave, NOW) == [MAC_A]


def test_no_question_means_no_hold(conn):
    wave = _wave(conn)
    _member(conn, MAC_A, prompt=None)
    assert prompt_hold.open_in_wave(conn, wave, NOW) == []


def test_no_proof_the_machine_is_alive_means_no_hold(conn):
    """Missing, unreadable or timezone-less stamps are "no evidence", not "assume alive" (principle 5)."""
    wave = _wave(conn)
    _member(conn, MAC_A, heard_ago=None)                                         # never heard
    _member(conn, MAC_B, last_seen="yesterday")                                  # unreadable
    _member(conn, "aa:bb:cc:00:00:03", last_seen="2026-06-01T11:59:55")          # no timezone: cannot be compared
    assert prompt_hold.open_in_wave(conn, wave, NOW) == []
    unstarted = _wave(conn, started_ago=None, wave_id="ses_2", state="closed")
    _member(conn, "aa:bb:cc:00:00:04", wave_id="ses_2")
    assert prompt_hold.open_in_wave(conn, unstarted, NOW) == []                  # a wave with no start time


def test_open_in_wave_only_sees_its_own_wave(conn):
    one, two = _wave(conn), _wave(conn, wave_id="ses_2", state="closed")
    _member(conn, MAC_A, wave_id=one)
    _member(conn, MAC_B, wave_id=two)
    assert prompt_hold.open_in_wave(conn, one, NOW) == [MAC_A]
    assert prompt_hold.open_in_wave(conn, two, NOW) == [MAC_B]


def test_open_in_wave_uses_the_real_clock_when_not_given_one(conn):
    wave = _wave(conn, started_ago=0)
    conn.execute("UPDATE sessions SET started_at = ? WHERE id = ?", (datetime.now(timezone.utc).isoformat(), wave))
    conn.commit()
    _member(conn, MAC_A, last_seen=datetime.now(timezone.utc).isoformat())
    assert prompt_hold.open_in_wave(conn, wave) == [MAC_A]


def test_release_overdue_fails_only_members_past_the_ceiling_and_says_why(conn):
    wave = _wave(conn, started_ago=2101)
    _member(conn, MAC_A)
    _member(conn, MAC_B, state="done")
    _member(conn, "aa:bb:cc:00:00:03", prompt=None)
    assert prompt_hold.release_overdue(conn, wave, NOW) == [MAC_A]
    failed = _state(conn, MAC_A)
    assert failed["state"] == "failed"
    assert "35 דקות" in failed["error"] and "שוחררה מהגל" in failed["error"]
    assert _state(conn, MAC_B)["state"] == "done"
    assert _state(conn, "aa:bb:cc:00:00:03")["state"] == "waiting"
    event = conn.execute("SELECT event, machine, round_id FROM journal WHERE event = 'prompt_hold_expired'").fetchall()
    assert [(r["machine"], r["round_id"]) for r in event] == [(MAC_A, wave)]


def test_release_overdue_keeps_a_member_exactly_at_the_ceiling(conn):
    wave = _wave(conn, started_ago=2100)
    _member(conn, MAC_A)
    assert prompt_hold.release_overdue(conn, wave, NOW) == []
    assert _state(conn, MAC_A)["state"] == "waiting"
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'prompt_hold_expired'").fetchone()[0] == 0


def test_release_overdue_does_not_judge_a_wave_with_no_start_time(conn):
    wave = _wave(conn, started_ago=None)
    _member(conn, MAC_A)
    assert prompt_hold.release_overdue(conn, wave, NOW) == []
    assert _state(conn, MAC_A)["state"] == "waiting"


def test_release_overdue_does_not_overwrite_a_report_that_changed_the_state_in_between(conn, monkeypatch):
    """The UPDATE is conditional on the state that was read: a report that arrived meanwhile wins."""
    wave = _wave(conn, started_ago=3000)
    _member(conn, MAC_A, state="writing")
    real = prompt_hold.update_one

    def late_report(c, sql, args):
        c.execute("UPDATE session_members SET state = 'done' WHERE mac = ?", (MAC_A,))
        c.commit()                                              # the report is a separate, committed write
        return real(c, sql, args)

    monkeypatch.setattr(prompt_hold, "update_one", late_report)
    assert prompt_hold.release_overdue(conn, wave, NOW) == []
    assert _state(conn, MAC_A)["state"] == "done"
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'prompt_hold_expired'").fetchone()[0] == 0


def test_release_overdue_uses_the_real_clock_when_not_given_one(conn):
    wave = _wave(conn, started_ago=5000)
    conn.execute("UPDATE sessions SET started_at = ? WHERE id = ?",
                 ((datetime.now(timezone.utc) - timedelta(seconds=5000)).isoformat(), wave))
    conn.commit()
    _member(conn, MAC_A, last_seen=datetime.now(timezone.utc).isoformat())
    assert prompt_hold.release_overdue(conn, wave) == [MAC_A]


def test_waiting_in_wave_releases_the_overdue_first_so_they_no_longer_hold(conn):
    wave = _wave(conn, started_ago=2500)
    _member(conn, MAC_A)
    assert prompt_hold.waiting_in_wave(conn, wave, NOW) == []
    assert _state(conn, MAC_A)["state"] == "failed"


def test_waiting_in_wave_returns_those_still_inside_the_ceiling(conn):
    wave = _wave(conn, started_ago=100)
    _member(conn, MAC_A)
    assert prompt_hold.waiting_in_wave(conn, wave, NOW) == [MAC_A]
    assert _state(conn, MAC_A)["state"] == "waiting"
