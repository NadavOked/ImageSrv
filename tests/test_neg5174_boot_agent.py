"""#5174 (a child of #2215, wave 2): behavioural tests for the boot-menu side of `server/agent/`: bootguard,
unknown_screen, bootentries and boot_preview. Every assertion reads a returned value, a table row or a setting."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from server import db
from server.agent import boot_preview, bootentries, bootguard, unknown_screen

MAC = "aa:bb:cc:00:00:01"
SESSION_ANSWER = {"known": True, "role": "classroom", "session": {"id": "s1", "state": "open"}}
TASK_ANSWER = {"known": True, "role": "build", "task": {"id": "t1", "type": "x"}}
LOCAL_ANSWER = {"known": False}
CLONER_WAIT = {"known": True, "role": "cloner"}


@pytest.fixture
def conn(tmp_path):
    database = db.connect(tmp_path / "t.db")
    yield database
    database.close()


def _row(conn, mac=MAC):
    r = conn.execute("SELECT context, attempts, first_at, last_at FROM boot_attempts WHERE mac = ?", (mac,)).fetchone()
    return None if r is None else tuple(r)


def _put(conn, context, attempts, first="2026-01-01T00:00:00+00:00", last="2026-01-01T00:00:00+00:00", mac=MAC):
    conn.execute("INSERT OR REPLACE INTO boot_attempts (mac, context, attempts, first_at, last_at) VALUES (?,?,?,?,?)",
                 (mac, context, attempts, first, last))
    conn.commit()


def _events(conn, event):
    return [r["detail"] for r in conn.execute("SELECT event, detail FROM journal ORDER BY id") if r["event"] == event]


class Swallow:
    """The real connection, except that the boot_attempts INSERT is silently not applied -- a write that did not happen."""

    def __init__(self, real):
        self._real = real

    def execute(self, sql, *args):
        if sql.lstrip().upper().startswith("INSERT INTO BOOT_ATTEMPTS"):
            return self._real.execute("SELECT 1")
        return self._real.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._real, name)


class Broken:
    def __init__(self, real):
        self._real = real

    def execute(self, sql, *args):
        if sql.lstrip().upper().startswith("SELECT") and "boot_attempts" in sql:
            raise sqlite3.OperationalError("disk I/O error")
        return self._real.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self._real, name)


# ============================================================ bootguard

def test_the_context_is_the_task_first_then_the_session_and_none_when_there_is_neither():
    assert bootguard.context_of({"task": {"id": "t1"}, "session": {"id": "s1"}}) == "task:t1"
    assert bootguard.context_of({"session": {"id": "s1"}}) == "session:s1"
    assert bootguard.context_of({"task": {"id": ""}, "session": {"id": "s1"}}) == "session:s1"
    assert bootguard.context_of({"task": {"type": "x"}, "session": {"id": "s1"}}) == "session:s1"
    for answer in ({}, {"task": None, "session": None}, {"task": "x", "session": "y"}, {"session": {"id": ""}},
                   {"task": {}, "session": {}}):
        assert bootguard.context_of(answer) is None


def test_the_budget_constants_are_the_ones_the_menu_generator_expects():
    assert bootguard.ATTEMPT_LIMIT == 3 and bootguard.EXHAUSTED == "exhausted"


def test_the_first_three_menu_requests_for_a_job_are_served_as_they_are_and_counted(conn):
    for n in (1, 2, 3):
        assert bootguard.guard(conn, MAC, SESSION_ANSWER) == SESSION_ANSWER
        assert _row(conn)[:2] == ("session:s1", n)


def test_the_fourth_request_is_marked_exhausted_and_journalled_exactly_once(conn):
    for _ in range(3):
        bootguard.guard(conn, MAC, SESSION_ANSWER)
    fourth = bootguard.guard(conn, MAC, SESSION_ANSWER)
    assert fourth == {**SESSION_ANSWER, "boot_guard": "exhausted"} and "boot_guard" not in SESSION_ANSWER
    assert _events(conn, "boot_loop_local") == [f"{MAC} session:s1 attempts=4"]
    fifth = bootguard.guard(conn, MAC, SESSION_ANSWER)
    assert fifth["boot_guard"] == "exhausted" and _row(conn)[1] == 5
    assert len(_events(conn, "boot_loop_local")) == 1


def test_a_task_is_counted_under_the_task_and_a_new_job_starts_the_count_again(conn):
    for _ in range(4):
        bootguard.guard(conn, MAC, SESSION_ANSWER)
    again = bootguard.guard(conn, MAC, TASK_ANSWER)
    assert again == TASK_ANSWER and _row(conn)[:2] == ("task:t1", 1)


def test_a_new_job_keeps_the_time_of_the_first_request_of_the_old_one_no_longer(conn):
    _put(conn, "session:s0", 3, first="2026-01-01T00:00:00+00:00", last="2026-01-01T00:05:00+00:00")
    bootguard.guard(conn, MAC, SESSION_ANSWER)
    context, attempts, first, last = _row(conn)
    assert (context, attempts) == ("session:s1", 1) and first == last and first > "2026-01-02"


def test_the_same_job_keeps_the_first_time_and_moves_the_last(conn):
    _put(conn, "session:s1", 1, first="2026-01-01T00:00:00+00:00", last="2026-01-01T00:00:00+00:00")
    bootguard.guard(conn, MAC, SESSION_ANSWER)
    context, attempts, first, last = _row(conn)
    assert (context, attempts, first) == ("session:s1", 2, "2026-01-01T00:00:00+00:00") and last > first


def test_a_machine_that_boots_the_local_disk_anyway_is_not_counted(conn):
    assert bootguard.guard(conn, MAC, LOCAL_ANSWER) == LOCAL_ANSWER
    assert _row(conn) is None


def test_a_cloner_without_a_job_is_not_counted_at_all(conn):
    for _ in range(5):
        assert bootguard.guard(conn, MAC, CLONER_WAIT) == CLONER_WAIT
    assert _row(conn) is None


def test_a_write_that_was_not_applied_is_exhausted_and_journalled_as_unverified(conn):
    got = bootguard.guard(Swallow(conn), MAC, SESSION_ANSWER)
    assert got["boot_guard"] == "exhausted"
    assert _events(conn, "boot_loop_unverified") == [f"{MAC} session:s1"]
    assert _row(conn) is None


def test_a_row_of_another_context_after_the_write_is_not_a_count_either(conn):
    _put(conn, "session:other", 2)
    assert bootguard.guard(Swallow(conn), MAC, SESSION_ANSWER)["boot_guard"] == "exhausted"
    assert _events(conn, "boot_loop_unverified") == [f"{MAC} session:s1"]


def test_peek_of_a_job_nobody_counted_says_zero_and_writes_nothing(conn):
    assert bootguard.peek(conn, MAC, SESSION_ANSWER) == (SESSION_ANSWER, 0)
    assert _row(conn) is None and _events(conn, "boot_loop_local") == []


def test_peek_of_an_uncounted_answer_is_the_answer_and_zero():
    assert bootguard.peek(None, MAC, LOCAL_ANSWER) == (LOCAL_ANSWER, 0)
    assert bootguard.peek(None, MAC, CLONER_WAIT) == (CLONER_WAIT, 0)


@pytest.mark.parametrize("stored, exhausted, shown", [(0, False, 0), (1, False, 1), (2, False, 2), (3, True, 3), (4, True, 3),
                                                       (9, True, 3)])
def test_peek_says_what_the_next_request_will_get_and_how_many_were_sent(conn, stored, exhausted, shown):
    _put(conn, "session:s1", max(stored, 1)) if stored else None
    served, sent = bootguard.peek(conn, MAC, SESSION_ANSWER)
    assert ("boot_guard" in served and served["boot_guard"] == "exhausted") is exhausted
    assert sent == shown


def test_peek_of_another_job_starts_from_zero_and_the_old_count_does_not_apply(conn):
    _put(conn, "session:old", 9)
    assert bootguard.peek(conn, MAC, SESSION_ANSWER) == (SESSION_ANSWER, 0)


def test_peek_that_cannot_read_says_it_does_not_know(conn):
    assert bootguard.peek(Broken(conn), MAC, SESSION_ANSWER) is None


@pytest.mark.parametrize("stored", [0, 1, 2, 3, 4, 7])
def test_peek_agrees_with_what_guard_then_does(conn, stored):
    if stored:
        _put(conn, "session:s1", stored)
    peeked, _ = bootguard.peek(conn, MAC, SESSION_ANSWER)
    assert bootguard.guard(conn, MAC, SESSION_ANSWER) == peeked


def test_repeats_lists_only_machines_that_booted_twice_or_more_for_the_job(conn):
    _put(conn, "session:s1", 1, mac="aa:bb:cc:00:00:01")
    _put(conn, "session:s1", 2, mac="aa:bb:cc:00:00:02")
    _put(conn, "session:s1", 3, mac="aa:bb:cc:00:00:03")
    _put(conn, "session:s1", 4, mac="aa:bb:cc:00:00:04")
    _put(conn, "session:other", 9, mac="aa:bb:cc:00:00:05")
    assert bootguard.repeats(conn, "session:s1") == {
        "aa:bb:cc:00:00:02": {"attempts": 2, "blocked": False}, "aa:bb:cc:00:00:03": {"attempts": 3, "blocked": False},
        "aa:bb:cc:00:00:04": {"attempts": 4, "blocked": True}}
    assert list(bootguard.repeats(conn, "session:s1", minimum=4)) == ["aa:bb:cc:00:00:04"]
    assert next(iter(bootguard.repeats(conn, "session:s1", minimum=1))) == "aa:bb:cc:00:00:01"


# ============================================================ unknown_screen

@pytest.mark.parametrize("raw, value", [(0, 0), (1, 1), (600, 600), ("0", 0), ("5", 5), ("600", 600), ("120", 120)])
def test_parse_accepts_a_whole_number_from_zero_to_six_hundred(raw, value):
    assert unknown_screen.parse(raw) == value


@pytest.mark.parametrize("raw", [601, -1, "601", "-1", "010", "00", "05", "1000", "1.5", 1.5, True, False, None, "", " 5", "5 ", "٣",
                                 [], "abc", "+5"])
def test_parse_refuses_everything_else(raw):
    assert unknown_screen.parse(raw) is None


def test_the_setting_is_off_by_default_and_reads_a_valid_value(conn):
    assert unknown_screen.autoboot_seconds(conn) == 0
    db.set_setting(conn, unknown_screen.SETTING, "45")
    assert unknown_screen.autoboot_seconds(conn) == 45
    assert unknown_screen.window_seconds(conn) == 45 + unknown_screen.WINDOW_SECONDS == 645


def test_a_broken_setting_is_off_and_says_so_in_the_log(conn, caplog):
    db.set_setting(conn, unknown_screen.SETTING, "soon")
    with caplog.at_level("WARNING", logger="imagesrv.unknown_screen"):
        assert unknown_screen.autoboot_seconds(conn) == 0
    assert any(unknown_screen.SETTING in r.getMessage() and "'soon'" in r.getMessage() for r in caplog.records)


def test_the_constants_are_the_ones_the_menu_generator_reads():
    assert (unknown_screen.FLAG, unknown_screen.AUTOBOOT_FLAG, unknown_screen.CONTEXT) == (
        "unregistered_screen", "unregistered_autoboot", "unregistered-screen")
    assert (unknown_screen.WINDOW_SECONDS, unknown_screen.MAXIMUM, unknown_screen.DEFAULT) == (600, 600, 0)


BASE = datetime.fromisoformat("2026-03-01T10:00:00+00:00")


def at(seconds):
    return (BASE + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def test_the_cutoff_is_the_time_minus_the_seconds_in_the_same_format():
    assert unknown_screen._cutoff(at(0), 600) == at(-600)
    assert unknown_screen._cutoff(at(0), 0) == at(0)


def test_with_the_setting_off_the_screen_is_served_on_every_boot(conn):
    for n in range(3):
        assert unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(n * 5)) == {**LOCAL_ANSWER, "unregistered_screen": True}
    assert _row(conn) == ("unregistered-screen", 1, at(10), at(10))


def test_the_same_second_twice_with_the_setting_off_is_still_the_screen(conn):
    unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))
    assert unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0)) == {**LOCAL_ANSWER, "unregistered_screen": True}


def test_with_the_setting_on_the_first_request_is_the_screen_and_the_next_inside_the_window_is_the_autoboot(conn):
    db.set_setting(conn, unknown_screen.SETTING, "60")
    assert unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))["unregistered_screen"] is True
    second = unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(100))
    assert second == {**LOCAL_ANSWER, "unregistered_autoboot": True}
    assert _row(conn)[3] == at(0)                                   # the mark of the first serving is not overwritten


def test_the_window_is_the_setting_plus_ten_minutes_and_its_end_is_inclusive(conn):
    db.set_setting(conn, unknown_screen.SETTING, "60")
    unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))
    assert "unregistered_autoboot" in unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(660))
    assert "unregistered_screen" in unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(661))
    assert _row(conn)[:3] == ("unregistered-screen", 1, at(661))


def test_an_answer_is_never_changed_in_place_and_keeps_its_other_keys(conn):
    answer = {"known": False, "extra": 7}
    got = unknown_screen.offer(conn, MAC, answer, at(0))
    assert got == {"known": False, "extra": 7, "unregistered_screen": True} and answer == {"known": False, "extra": 7}


def test_a_machine_that_was_counted_for_a_job_is_taken_over_by_the_screen_mark(conn):
    _put(conn, "session:s1", 3, first=at(-50), last=at(-10))
    assert "unregistered_screen" in unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))
    assert _row(conn) == ("unregistered-screen", 1, at(0), at(0))


def test_a_mark_that_did_not_read_back_leaves_the_answer_as_it_is_today(conn, caplog):
    _put(conn, "session:s1", 3)
    with caplog.at_level("ERROR", logger="imagesrv.unknown_screen"):
        assert unknown_screen.offer(Swallow(conn), MAC, LOCAL_ANSWER, at(0)) == LOCAL_ANSWER
    assert any("did not read back" in r.getMessage() and MAC in r.getMessage() for r in caplog.records)


def test_a_database_error_leaves_the_answer_as_it_is_today(conn, monkeypatch, caplog):
    monkeypatch.setattr(unknown_screen, "autoboot_seconds", lambda c: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    with caplog.at_level("ERROR", logger="imagesrv.unknown_screen"):
        assert unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0)) == LOCAL_ANSWER
    assert any("was not written" in r.getMessage() for r in caplog.records)


def test_served_recently_needs_our_own_mark_inside_the_window(conn):
    assert unknown_screen.served_recently(conn, MAC, at(0)) is False
    _put(conn, "unregistered-screen", 1, first=at(0), last=at(0))
    assert unknown_screen.served_recently(conn, MAC, at(0)) is True
    assert unknown_screen.served_recently(conn, MAC, at(600)) is True          # exactly at the cutoff
    assert unknown_screen.served_recently(conn, MAC, at(601)) is False


def test_the_window_of_served_recently_grows_with_the_setting(conn):
    _put(conn, "unregistered-screen", 1, first=at(0), last=at(0))
    db.set_setting(conn, unknown_screen.SETTING, "100")
    assert unknown_screen.served_recently(conn, MAC, at(700)) is True
    assert unknown_screen.served_recently(conn, MAC, at(701)) is False


def test_a_mark_of_another_context_is_not_the_screen(conn):
    _put(conn, "session:s1", 1, first=at(0), last=at(0))
    assert unknown_screen.served_recently(conn, MAC, at(0)) is False


def test_served_recently_that_cannot_read_says_no(conn):
    assert unknown_screen.served_recently(Broken(conn), MAC, at(0)) is False


# ============================================================ bootentries

NUM = "0001"


def _entry(num="0001", dead=True, **kw):
    return {"num": num, "label": "Windows", "active": True, "kind": "disk", "partuuid": "pu", "dead": dead, **kw}


def _ok(*entries, order=("0001",)):
    return {"state": "ok", "order": list(order), "entries": list(entries)}


def test_a_report_with_an_unknown_state_is_not_a_report():
    for raw in (None, [], "x", {}, {"state": "weird"}, {"state": None}):
        assert bootentries.clean_report(raw) is None


def test_unchecked_and_skipped_reports_keep_only_the_state_and_a_cut_reason():
    assert bootentries.clean_report({"state": "unchecked"}) == {"state": "unchecked"}
    assert bootentries.clean_report({"state": "skipped", "reason": "r" * 300, "entries": [_entry()]}) == {
        "state": "skipped", "reason": "r" * 200}
    assert bootentries.clean_report({"state": "unchecked", "reason": 5}) == {"state": "unchecked"}


def test_an_ok_report_without_a_table_is_malformed_and_an_empty_nvram_is_not():
    assert bootentries.clean_report({"state": "ok"}) is None
    assert bootentries.clean_report({"state": "ok", "entries": "x"}) is None
    assert bootentries.clean_report({"state": "ok", "entries": [], "order": "x"}) is None
    assert bootentries.clean_report({"state": "ok", "entries": []}) == {"state": "ok", "order": [], "entries": []}


def test_a_good_entry_is_kept_in_the_canonical_shape_with_an_upper_case_number():
    got = bootentries.clean_report(_ok(_entry("00ab", dead=True, label="x" * 300, partuuid="p" * 50, kind="k" * 30), order=("00ab", "zz", 5)))
    assert got["order"] == ["00AB"]
    assert got["entries"] == [{"num": "00AB", "label": "x" * 200, "active": True, "kind": "k" * 20,
                               "partuuid": "p" * 40, "dead": True}]


def test_dead_is_true_false_or_not_known_and_nothing_else_becomes_a_verdict():
    got = bootentries.clean_report(_ok(_entry("0001", dead=True), _entry("0002", dead=False), _entry("0003", dead=None),
                                       _entry("0004", dead="yes"), _entry("0005", dead=1)))
    assert [e["dead"] for e in got["entries"]] == [True, False, None, None, None]


def test_defaults_for_missing_entry_fields():
    got = bootentries.clean_report(_ok({"num": "0001"}))["entries"][0]
    assert got == {"num": "0001", "label": "", "active": False, "kind": "other", "partuuid": None, "dead": None}
    assert bootentries.clean_report(_ok(_entry(active=1)))["entries"][0]["active"] is False


@pytest.mark.parametrize("item", ["x", None, {}, {"num": 1}, {"num": "xyz"}, {"num": "00001"}, {"num": "001"}, {"num": "0001\n"}, {"num": "GGGG"}])
def test_an_entry_without_a_valid_four_digit_hex_number_is_dropped_and_the_rest_stay(item):
    got = bootentries.clean_report(_ok(item, _entry("0002")))
    assert [e["num"] for e in got["entries"]] == ["0002"]


def test_at_most_forty_entries_are_kept():
    assert bootentries.MAX_NUMS == 40
    many = [_entry(f"{n:04X}") for n in range(50)]
    assert len(bootentries.clean_report(_ok(*many))["entries"]) == 40


def test_a_report_is_stored_for_the_machine_and_read_back_with_the_time_it_changed(conn):
    bootentries.note_report(conn, MAC, _ok(_entry()))
    got = bootentries.reported(conn, MAC)
    assert got["state"] == "ok" and got["entries"][0]["num"] == "0001" and isinstance(got["changed_at"], float)


def test_the_same_report_again_does_not_move_the_change_time(conn, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    bootentries.note_report(conn, MAC, _ok(_entry()))
    monkeypatch.setattr(time, "time", lambda: 2000.0)
    bootentries.note_report(conn, MAC, _ok(_entry()))
    assert bootentries.reported(conn, MAC)["changed_at"] == 1000.0
    bootentries.note_report(conn, MAC, _ok(_entry(dead=False)))
    assert bootentries.reported(conn, MAC)["changed_at"] == 2000.0


def test_a_missing_or_broken_report_leaves_the_previous_one(conn):
    bootentries.note_report(conn, MAC, _ok(_entry()))
    bootentries.note_report(conn, MAC, None)
    bootentries.note_report(conn, MAC, {"state": "weird"})
    assert bootentries.reported(conn, MAC)["entries"][0]["num"] == "0001"
    assert bootentries.reported(conn, "aa:bb:cc:00:00:09") is None


def test_a_stored_value_that_is_not_a_report_object_reads_as_not_reported(conn):
    db.set_setting(conn, bootentries.REPORT_KEY + MAC, "{broken")
    assert bootentries.reported(conn, MAC) is None
    db.set_setting(conn, bootentries.REPORT_KEY + MAC, json.dumps({"report": "x"}))
    assert bootentries.reported(conn, MAC) is None
    db.set_setting(conn, bootentries.REPORT_KEY + MAC, json.dumps([1]))
    assert bootentries.reported(conn, MAC) is None


def _report_with(conn, *entries, state="ok"):
    bootentries.note_report(conn, MAC, {"state": state, "order": [], "entries": list(entries)} if state == "ok" else {"state": state})


def _refused(conn, nums):
    with pytest.raises(bootentries.Refused) as err:
        bootentries.request_clean(conn, MAC, nums, "nadav")
    return err.value


@pytest.mark.parametrize("nums", [None, "0001", [], {}, ["0001"] * 0, [f"{n:04X}" for n in range(41)]])
def test_a_request_without_a_sensible_list_is_refused_with_400(conn, nums):
    err = _refused(conn, nums)
    assert (err.code, err.status) == ("bad_nums", 400)


@pytest.mark.parametrize("nums", [[5], ["zzzz"], ["0001", None], ["00001"]])
def test_a_number_that_is_not_an_entry_number_is_refused_with_400(conn, nums):
    _report_with(conn, _entry())
    err = _refused(conn, nums)
    assert (err.code, err.status) == ("bad_nums", 400) and err.text == "מספר רשומה אינו תקין"


def test_forty_numbers_are_the_most_a_request_may_carry(conn):
    _report_with(conn, *[_entry(f"{n:04X}") for n in range(40)])
    got = bootentries.request_clean(conn, MAC, [f"{n:04X}" for n in range(40)], "u")
    assert len(got["nums"]) == 40


def test_a_machine_that_did_not_report_or_reported_unchecked_cannot_be_cleaned(conn):
    assert _refused(conn, ["0001"]).code == "not_reported"
    _report_with(conn, state="unchecked")
    err = _refused(conn, ["0001"])
    assert (err.code, err.status) == ("not_reported", 409)


def test_only_entries_the_last_report_calls_dead_can_be_requested(conn):
    _report_with(conn, _entry("0001", dead=True), _entry("0002", dead=False), _entry("0003", dead=None))
    err = _refused(conn, ["0001", "0002", "0003", "0009"])
    assert err.code == "not_dead" and err.text.endswith("Boot0002, Boot0003, Boot0009")
    assert err.text == "רשומה שאינה מתה לפי הדיווח האחרון: Boot0002, Boot0003, Boot0009"


def test_a_request_is_recorded_with_a_ttl_the_numbers_upper_cased_and_once_each_and_journalled(conn):
    _report_with(conn, _entry("00AB"), _entry("00CD"))
    got = bootentries.request_clean(conn, MAC, ["00ab", "00AB", "00cd"], "nadav")
    assert got["nums"] == ["00AB", "00CD"] and got["ttl_s"] == 300 and got["id"].startswith("bc_") and len(got["id"]) == 11
    assert _events(conn, "boot_clean_requested") == [f"{MAC} Boot00AB, Boot00CD"]
    stored = json.loads(db.get_setting(conn, bootentries.REQ_KEY + MAC))
    assert (stored["id"], stored["nums"], stored["by"]) == (got["id"], ["00AB", "00CD"], "nadav")
    assert bootentries.REQUEST_TTL_SECONDS == 300


def test_a_second_request_while_one_waits_is_refused_and_a_stale_one_is_replaced(conn, monkeypatch):
    _report_with(conn, _entry())
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    first = bootentries.request_clean(conn, MAC, ["0001"], "u")
    assert _refused(conn, ["0001"]).code == "pending"
    monkeypatch.setattr(time, "time", lambda: 1300.0)                       # exactly the ttl: still waiting
    assert _refused(conn, ["0001"]).code == "pending"
    monkeypatch.setattr(time, "time", lambda: 1300.5)
    assert bootentries.request_clean(conn, MAC, ["0001"], "u")["id"] != first["id"]


def test_the_agent_takes_the_pending_request_on_every_hello_until_it_answers(conn):
    _report_with(conn, _entry())
    req = bootentries.request_clean(conn, MAC, ["0001"], "u")
    assert bootentries.take_clean(conn, MAC) == {"id": req["id"], "nums": ["0001"]}
    assert bootentries.take_clean(conn, MAC) == {"id": req["id"], "nums": ["0001"]}
    assert bootentries.take_clean(conn, "aa:bb:cc:00:00:09") is None


def test_an_expired_request_is_removed_and_journalled_once(conn, monkeypatch):
    _report_with(conn, _entry())
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    bootentries.request_clean(conn, MAC, ["0001"], "u")
    monkeypatch.setattr(time, "time", lambda: 1400.0)
    assert bootentries.take_clean(conn, MAC) is None
    assert bootentries.take_clean(conn, MAC) is None
    assert _events(conn, "boot_clean_expired") == [f"{MAC} Boot0001"]
    assert db.get_setting(conn, bootentries.REQ_KEY + MAC) is None


def test_a_request_without_a_valid_time_counts_as_expired(conn):
    db.set_setting(conn, bootentries.REQ_KEY + MAC, json.dumps({"id": "bc_1", "nums": ["0001"]}))
    assert bootentries.take_clean(conn, MAC) is None
    db.set_setting(conn, bootentries.REQ_KEY + MAC, json.dumps({"id": "bc_1", "nums": ["0001"], "at": "now"}))
    assert bootentries.take_clean(conn, MAC) is None


@pytest.mark.parametrize("stored", ["{broken", json.dumps({"id": "bc_1"}), json.dumps({"nums": ["0001"]}),
                                    json.dumps({"id": 5, "nums": []}), json.dumps({"id": "bc_1", "nums": "0001"}), json.dumps([1])])
def test_a_stored_request_that_is_not_a_request_is_no_request(conn, stored):
    db.set_setting(conn, bootentries.REQ_KEY + MAC, stored)
    assert bootentries.take_clean(conn, MAC) is None
    assert bootentries.view(conn, MAC)["pending"] is None


def _pending(conn):
    _report_with(conn, _entry("0001"), _entry("0002"))
    return bootentries.request_clean(conn, MAC, ["0001", "0002"], "nadav")


def test_the_result_of_the_pending_request_is_stored_once_and_clears_the_request(conn):
    req = _pending(conn)
    bootentries.note_done(conn, MAC, {"id": req["id"], "state": "partial", "deleted": ["0001", "zz"], "revived": ["0002"], "reason": "r" * 300})
    last = bootentries.view(conn, MAC)["last"]
    assert (last["id"], last["state"], last["deleted"], last["revived"], last["by"], last["nums"]) == (
        req["id"], "partial", ["0001"], ["0002"], "nadav", ["0001", "0002"])
    assert last["reason"] == "r" * 200 and isinstance(last["at"], float)
    assert bootentries.view(conn, MAC)["pending"] is None
    assert _events(conn, "boot_clean_done") == [f"{MAC} partial: Boot0001 · הוחיו: Boot0002 · {'r' * 200}"]


def test_the_journal_line_of_a_result_says_dash_when_nothing_was_deleted_and_skips_empty_parts(conn):
    req = _pending(conn)
    bootentries.note_done(conn, MAC, {"id": req["id"], "state": "none"})
    assert _events(conn, "boot_clean_done") == [f"{MAC} none: —"]


@pytest.mark.parametrize("done", [None, "x", [], {}, {"id": 5, "state": "cleaned"}, {"id": "bad id", "state": "cleaned"},
                                  {"id": "", "state": "cleaned"}, {"id": "x" * 41, "state": "cleaned"}])
def test_a_result_that_is_not_an_object_with_a_valid_id_changes_nothing(conn, done):
    _pending(conn)
    bootentries.note_done(conn, MAC, done)
    assert bootentries.view(conn, MAC)["last"] is None and bootentries.view(conn, MAC)["pending"] is not None


def test_a_result_of_another_request_or_without_a_request_or_with_an_unknown_state_changes_nothing(conn):
    bootentries.note_done(conn, MAC, {"id": "bc_1", "state": "cleaned"})
    req = _pending(conn)
    bootentries.note_done(conn, MAC, {"id": "bc_other", "state": "cleaned"})
    bootentries.note_done(conn, MAC, {"id": req["id"], "state": "weird"})
    bootentries.note_done(conn, MAC, {"id": req["id"]})
    bootentries.note_done(conn, MAC, {"id": req["id"], "state": "cleaned", "deleted": "0001"})
    bootentries.note_done(conn, MAC, {"id": req["id"], "state": "cleaned", "revived": {}})
    assert bootentries.view(conn, MAC)["last"] is None and bootentries.view(conn, MAC)["pending"]["id"] == req["id"]
    assert _events(conn, "boot_clean_done") == []


def test_every_listed_state_is_accepted(conn):
    assert bootentries.STATES == ("cleaned", "partial", "none", "refused", "failed")
    for state in bootentries.STATES:
        req = _pending(conn)
        bootentries.note_done(conn, MAC, {"id": req["id"], "state": state})
        assert bootentries.view(conn, MAC)["last"]["state"] == state


def test_a_result_repeated_by_the_next_hello_is_not_stored_twice(conn):
    req = _pending(conn)
    done = {"id": req["id"], "state": "cleaned", "deleted": ["0001"]}
    bootentries.note_done(conn, MAC, done)
    bootentries.note_done(conn, MAC, done)
    assert len(_events(conn, "boot_clean_done")) == 1


def test_the_view_of_an_unreported_machine_is_empty_but_complete(conn):
    assert bootentries.view(conn, MAC) == {"reported": False, "state": None, "reason": None, "changed_at": None, "order": [],
                                           "entries": [], "pending": None, "last": None, "dead": []}


def test_the_view_lists_the_dead_entries_and_the_reported_table(conn):
    _report_with(conn, _entry("0001", dead=True), _entry("0002", dead=False), _entry("0003", dead=True))
    view = bootentries.view(conn, MAC)
    assert view["reported"] is True and view["state"] == "ok" and view["dead"] == ["0001", "0003"]
    assert [e["num"] for e in view["entries"]] == ["0001", "0002", "0003"] and view["reason"] is None


def test_the_view_of_a_skipped_report_carries_the_reason(conn):
    bootentries.note_report(conn, MAC, {"state": "skipped", "reason": "no efi"})
    view = bootentries.view(conn, MAC)
    assert (view["state"], view["reason"], view["entries"], view["dead"]) == ("skipped", "no efi", [], [])


def test_an_expired_request_is_not_shown_as_pending(conn, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1000.0)
    _pending(conn)
    assert bootentries.view(conn, MAC)["pending"]["nums"] == ["0001", "0002"]
    monkeypatch.setattr(time, "time", lambda: 1301.0)
    assert bootentries.view(conn, MAC)["pending"] is None


def test_a_refusal_carries_code_text_and_a_default_status_of_409():
    err = bootentries.Refused("c", "t")
    assert (err.code, err.text, err.status, str(err)) == ("c", "t", 409, "t")


# ============================================================ boot_preview

def _decision(action, code, show_menu=False):
    return SimpleNamespace(action=action, code=code, show_menu=show_menu)


@pytest.fixture
def stub(monkeypatch):
    """The three steps of the preview, replaced one by one: what build_answer says, what the guard peeks."""
    state = {"answer": dict(SESSION_ANSWER), "peek": "same", "failed": False, "af_peek": None}

    def build(conn, library, store, mac, read_only=False):
        assert read_only is True
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return state["answer"]

    monkeypatch.setattr(boot_preview, "build_answer", build)
    monkeypatch.setattr(boot_preview.answer_failure, "failed", lambda answer: state["failed"])
    monkeypatch.setattr(boot_preview.answer_failure, "peek", lambda conn, mac, answer: state["af_peek"])
    monkeypatch.setattr(boot_preview.bootguard, "peek",
                        lambda conn, mac, answer: (answer, 1) if state["peek"] == "same" else state["peek"])
    return state


def test_a_machine_with_a_joinable_session_is_shown_as_going_to_the_session(stub):
    got = boot_preview.preview(None, None, None, MAC)
    assert got == {"decided": True, "kind": "session", "code": "session-joinable", "action": "agent", "role": "classroom",
                   "guard": None, "task": None, "session": {"id": "s1", "state": "open", "image_id": None}}


def test_the_task_token_never_leaves_and_only_type_and_name_are_shown(stub):
    stub["answer"] = {**TASK_ANSWER, "task": {"id": "t1", "type": "restore", "name": "x", "token": "SECRET", "image": "y"}}
    got = boot_preview.preview(None, None, None, MAC)
    assert got["kind"] == "task" and got["task"] == {"type": "restore", "name": "x"} and "SECRET" not in json.dumps(got)


def test_the_session_is_shown_by_id_state_and_image_only(stub):
    stub["answer"] = {**SESSION_ANSWER, "session": {"id": "s1", "state": "running", "image_id": "img", "roster": ["a"]}}
    assert boot_preview.preview(None, None, None, MAC)["session"] == {"id": "s1", "state": "running", "image_id": "img"}


def test_an_empty_or_non_object_task_and_session_are_none(stub):
    stub["answer"] = {"known": True, "role": "classroom", "task": {}, "session": "x"}
    got = boot_preview.preview(None, None, None, MAC)
    assert got["task"] is None and got["session"] is None and got["kind"] == "auto"


def test_a_cloner_without_a_job_waits_and_a_classroom_without_one_boots_the_agent_by_itself(stub):
    stub["answer"] = CLONER_WAIT
    assert boot_preview.preview(None, None, None, MAC)["kind"] == "wait"
    stub["answer"] = {"known": True, "role": "classroom"}
    assert boot_preview.preview(None, None, None, MAC)["kind"] == "auto"


def test_a_menu_or_the_local_disk_is_told_apart_by_show_menu(stub, monkeypatch):
    monkeypatch.setattr(boot_preview, "decide", lambda answer: _decision("local", "no-task", True))
    assert boot_preview.preview(None, None, None, MAC)["kind"] == "menu"
    monkeypatch.setattr(boot_preview, "decide", lambda answer: _decision("local", "unregistered", False))
    got = boot_preview.preview(None, None, None, MAC)
    assert (got["kind"], got["action"], got["code"]) == ("local", "local", "unregistered")


def test_a_code_the_preview_does_not_know_is_undecided_and_logged(stub, monkeypatch, caplog):
    monkeypatch.setattr(boot_preview, "decide", lambda answer: _decision("agent", "brand-new-code"))
    with caplog.at_level("WARNING", logger="imagesrv.boot_preview"):
        assert boot_preview.preview(None, None, None, MAC) == {"decided": False, "why": "unknown-code"}
    assert any("brand-new-code" in r.getMessage() for r in caplog.records)
    monkeypatch.setattr(boot_preview, "decide", lambda answer: _decision("weird", "x"))
    assert boot_preview.preview(None, None, None, MAC)["why"] == "unknown-code"


def test_an_agent_decision_of_every_known_code_maps_to_its_own_kind(stub, monkeypatch):
    kinds = {"task-assigned": "task", "session-joinable": "session", "cloner-wait": "wait", "no-task": "auto",
             "answer-failure-screen": "failure"}
    assert boot_preview._AGENT_KINDS == kinds
    for code, kind in kinds.items():
        monkeypatch.setattr(boot_preview, "decide", lambda answer, c=code: _decision("agent", c))
        assert boot_preview.preview(None, None, None, MAC)["kind"] == kind


def test_a_failed_answer_build_is_undecided_and_never_raises(stub, caplog):
    stub["answer"] = RuntimeError("boom")
    with caplog.at_level("ERROR", logger="imagesrv.boot_preview"):
        assert boot_preview.preview(None, None, None, MAC) == {"decided": False, "why": "answer-failed"}
    assert any("boot preview of" in r.getMessage() and MAC in r.getMessage() for r in caplog.records)


def test_a_machine_deleted_between_the_list_and_the_check_is_not_registered(stub):
    stub["answer"] = {"known": False}
    assert boot_preview.preview(None, None, None, MAC) == {"decided": False, "why": "not-registered"}
    stub["answer"] = {"role": "classroom"}
    assert boot_preview.preview(None, None, None, MAC)["why"] == "not-registered"


def test_a_guard_that_cannot_be_read_is_undecided_and_not_a_guess(stub):
    stub["peek"] = None
    assert boot_preview.preview(None, None, None, MAC) == {"decided": False, "why": "guard-unreadable"}


def test_an_exhausted_guard_is_shown_with_how_many_were_sent_and_the_limit(stub):
    stub["peek"] = ({**SESSION_ANSWER, "boot_guard": "exhausted"}, 3)
    got = boot_preview.preview(None, None, None, MAC)
    assert got["guard"] == {"sent": 3, "limit": 3}
    assert (got["kind"], got["code"], got["action"]) == ("menu", "boot-loop-guard", "local")


def test_a_guard_that_has_not_fired_shows_none(stub):
    stub["peek"] = (SESSION_ANSWER, 2)
    assert boot_preview.preview(None, None, None, MAC)["guard"] is None


def test_an_answer_the_generator_does_not_understand_goes_through_the_answer_failure_budget(stub):
    stub["answer"] = {"known": True, "role": "build", "schema": 99}
    stub["failed"] = True
    stub["af_peek"] = {**stub["answer"], "answer_failure": True}
    stub["peek"] = ("must not be used", 0)
    got = boot_preview.preview(None, None, None, MAC)
    assert got["decided"] is True and got["guard"] is None and got["role"] == "build"


def test_an_unreadable_answer_failure_budget_is_undecided(stub):
    stub["failed"] = True
    stub["af_peek"] = None
    assert boot_preview.preview(None, None, None, MAC) == {"decided": False, "why": "guard-unreadable"}


def test_the_failure_screen_is_shown_as_a_failure(stub, monkeypatch):
    stub["failed"] = True
    stub["af_peek"] = {"known": True}
    monkeypatch.setattr(boot_preview, "decide", lambda answer: _decision("agent", "answer-failure-screen"))
    assert boot_preview.preview(None, None, None, MAC)["kind"] == "failure"


def test_the_why_codes_are_stable_strings():
    assert (boot_preview.WHY_ANSWER_FAILED, boot_preview.WHY_GUARD_UNREADABLE, boot_preview.WHY_UNKNOWN_CODE,
            boot_preview.WHY_NOT_REGISTERED) == ("answer-failed", "guard-unreadable", "unknown-code", "not-registered")


def test_preview_all_covers_every_registered_machine_in_mac_order_and_reports_the_limit(conn, stub):
    for mac in ("aa:bb:cc:00:00:03", "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02"):
        conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, ?, 'grp_CLONERS', 'x')", (mac, mac[-2:]))
    conn.commit()
    got = boot_preview.preview_all(conn, None, None)
    assert list(got["machines"]) == ["aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02", "aa:bb:cc:00:00:03"]
    assert got["guard_limit"] == 3 and isinstance(got["checked_at"], str) and got["checked_at"].startswith("20")
    assert all(m["kind"] == "session" for m in got["machines"].values())


def test_preview_all_of_an_empty_room_is_empty(conn, stub):
    assert boot_preview.preview_all(conn, None, None)["machines"] == {}


def test_an_answer_that_boots_the_local_disk_is_not_counted_even_if_it_carries_a_session(conn):
    unregistered = {"known": False, "session": {"id": "s1", "state": "open"}}
    assert bootguard.guard(conn, MAC, unregistered) == unregistered
    assert _row(conn) is None
    assert bootguard.peek(conn, MAC, unregistered) == (unregistered, 0)


def test_an_uncounted_write_is_logged_as_an_error_with_the_machine_and_the_job(conn, caplog):
    with caplog.at_level("ERROR", logger="imagesrv.bootguard"):
        bootguard.guard(Swallow(conn), MAC, SESSION_ANSWER)
    assert any("was not recorded" in r.getMessage() and MAC in r.getMessage() and "session:s1" in r.getMessage() for r in caplog.records)


def test_a_loop_guard_that_fires_is_logged_as_a_warning(conn, caplog):
    _put(conn, "session:s1", 3)
    with caplog.at_level("WARNING", logger="imagesrv.bootguard"):
        bootguard.guard(conn, MAC, SESSION_ANSWER)
    assert any("sends" in r.getMessage() and MAC in r.getMessage() and "attempt 4" in r.getMessage() for r in caplog.records)


def test_a_peek_that_cannot_read_says_so_in_the_log(conn, caplog):
    with caplog.at_level("ERROR", logger="imagesrv.bootguard"):
        assert bootguard.peek(Broken(conn), MAC, SESSION_ANSWER) is None
    assert any("could not be read for the preview" in r.getMessage() and MAC in r.getMessage() for r in caplog.records)


def test_a_second_request_in_the_very_same_second_with_the_setting_on_is_the_autoboot(conn):
    db.set_setting(conn, unknown_screen.SETTING, "60")
    assert "unregistered_screen" in unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))
    assert "unregistered_autoboot" in unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))


def test_a_missing_setting_is_quiet_and_the_served_screen_is_logged_with_the_machine(conn, caplog):
    with caplog.at_level("INFO", logger="imagesrv.unknown_screen"):
        assert unknown_screen.autoboot_seconds(conn) == 0
        assert caplog.records == []
        unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))
    assert any(MAC in r.getMessage() and "on the deploy vlan" in r.getMessage() for r in caplog.records)


def test_an_autoboot_answer_is_logged_with_when_the_screen_was_served(conn, caplog):
    db.set_setting(conn, unknown_screen.SETTING, "60")
    unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(0))
    with caplog.at_level("INFO", logger="imagesrv.unknown_screen"):
        unknown_screen.offer(conn, MAC, LOCAL_ANSWER, at(30))
    assert any(MAC in r.getMessage() and at(0) in r.getMessage() and "60s" in r.getMessage() for r in caplog.records)


def test_a_failed_served_recently_read_is_logged(conn, caplog):
    with caplog.at_level("ERROR", logger="imagesrv.unknown_screen"):
        assert unknown_screen.served_recently(Broken(conn), MAC, at(0)) is False
    assert any("could not read the unregistered-screen mark of" in r.getMessage() and MAC in r.getMessage() for r in caplog.records)


def test_the_view_of_a_reported_machine_carries_the_boot_order_and_the_change_time(conn, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1234.5)
    bootentries.note_report(conn, MAC, _ok(_entry("0003"), _entry("0001"), order=("0003", "0001")))
    view = bootentries.view(conn, MAC)
    assert view["order"] == ["0003", "0001"] and view["changed_at"] == 1234.5
