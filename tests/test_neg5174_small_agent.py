"""#5174 (a child of #2215, wave 2): behavioural tests for six small `server/agent/` modules that had no negative
control: local_clone_report, beeps, reportorder, cloner_cpu, db_update_log, restore_stages. Every assertion reads a
returned value, a journal row or a table row -- nothing greps the source."""

from __future__ import annotations

import json

import pytest

from server import db
from server.agent import (
    beeps,
    cloner_cpu,
    db_update_log,
    local_clone_report,
    reportorder,
    restore_stages,
)

MAC = "aa:bb:cc:00:00:01"
SID = "ses_1"


@pytest.fixture
def conn(tmp_path):
    database = db.connect(tmp_path / "t.db")
    yield database
    database.close()


def _events(conn, event=None):
    rows = conn.execute("SELECT event, detail, machine, round_id FROM journal ORDER BY id").fetchall()
    return [tuple(r) for r in rows if event is None or r["event"] == event]


def _member(conn, **cols):
    sid = cols.pop("session_id", SID)
    conn.execute("INSERT OR IGNORE INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
                 " opened_by, created_at, last_join_at) VALUES (?, 'grp_CLONERS', 'img', 'p', 1, 1, 'closed', 'u', 'x', 0)",
                 (sid,))
    cols["session_id"] = sid
    cols.setdefault("mac", MAC)
    cols.setdefault("updated_at", "2026-01-01T00:00:00")
    conn.execute(f"INSERT INTO session_members ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))
    conn.commit()


# ============================================================ local_clone_report

def _body(**kw):
    body = {"source": {"port": 1}, "targets": [{"port": 2, "state": "done"}]}
    body.update(kw)
    return body


def test_a_drawer_is_named_by_its_port_or_by_a_short_device_name():
    assert local_clone_report._drawer({"port": 3}) == "דיסק 3"
    assert local_clone_report._drawer({"port": 99}) == "דיסק 99"
    assert local_clone_report._drawer({"dev": "sda1"}) == "sda1"
    assert local_clone_report._drawer({"dev": "x" * 16}) == "x" * 16
    assert local_clone_report._drawer({"port": 3, "dev": "sda"}) == "דיסק 3"          # the port wins


@pytest.mark.parametrize("item", ["x", None, [], {}, {"port": 0}, {"port": 100}, {"port": True}, {"port": "3"}, {"dev": "a b"},
                                  {"dev": "x" * 17}, {"dev": 5}, {"dev": ""}, {"dev": "a/b"}])
def test_a_drawer_with_no_usable_port_or_device_is_refused(item):
    with pytest.raises(local_clone_report.BadReport):
        local_clone_report._drawer(item)


def test_a_refusal_carries_its_own_message_field():
    with pytest.raises(local_clone_report.BadReport) as err:
        local_clone_report.journal_line({"source": "x", "targets": []})
    assert err.value.message == "a drawer is not an object"
    assert local_clone_report.BadReport().message == ""


def test_the_amount_is_gigabytes_with_one_decimal_or_says_it_was_not_measured():
    assert local_clone_report._amount(0) == "0.0 GB"
    assert local_clone_report._amount(1_500_000_000) == "1.5 GB"
    for bad in (-1, True, False, 1.5, "7", None):
        assert local_clone_report._amount(bad) == "כמות לא נמדדה"


def test_stages_come_in_journal_order_and_only_measured_integers_count():
    got = local_clone_report._stages({"restore_s": 6, "verify_s": 5, "copy_s": 4, "relocations_mb": 3, "resize_s": 2, "info_s": 1})
    assert got == "מדידה 1ש', כיווץ 2ש', הועברו 3MB, העתקה 4ש', אימות 5ש', סיום 6ש'"
    assert local_clone_report._stages({"info_s": 0}) == "מדידה 0ש'"
    assert local_clone_report._stages({"info_s": -1, "resize_s": True, "copy_s": 1.5, "verify_s": "3"}) == ""


def test_a_note_is_one_line_cut_at_the_error_limit_and_only_from_an_object():
    assert local_clone_report._note({"ntfs_note": "a  b\n c"}) == "a b c"
    assert local_clone_report._note({"ntfs_note": "x" * 250}) == "x" * local_clone_report.ERROR_MAX
    assert local_clone_report.ERROR_MAX == 200
    assert local_clone_report._note({"ntfs_note": 5}) == "" and local_clone_report._note("x") == ""


def test_has_note_needs_a_done_drawer_that_carries_a_note():
    done = {"port": 2, "state": "done", "ntfs_note": "n"}
    assert local_clone_report.has_note({"targets": [done]}) is True
    assert local_clone_report.has_note({"targets": [{"port": 1, "state": "done"}, done]}) is True
    assert local_clone_report.has_note({"targets": [{**done, "state": "failed"}]}) is False
    assert local_clone_report.has_note({"targets": [{"port": 2, "state": "done", "ntfs_note": " "}]}) is False
    assert local_clone_report.has_note({"targets": "x"}) is False and local_clone_report.has_note({}) is False
    assert local_clone_report.has_note({"targets": ["x"]}) is False


def test_the_simplest_report_is_one_line_with_the_source_the_drawer_the_amount_and_the_time():
    line = local_clone_report.journal_line(_body(bytes=2_000_000_000, elapsed_s=125))
    assert line == "מקור דיסק 1 → דיסק 2 הצליח · 2.0 GB · 2:05 (דיווח המחשב — השיכפול לא עבר דרך השרת)"


def test_a_missing_elapsed_time_or_amount_is_said_not_guessed():
    line = local_clone_report.journal_line(_body(elapsed_s=-1))
    assert "כמות לא נמדדה · זמן לא נמדד" in line
    assert "זמן לא נמדד" in local_clone_report.journal_line(_body(elapsed_s=True))
    assert " · 0:00 " in local_clone_report.journal_line(_body(bytes=0, elapsed_s=0))
    assert " · 1:01 " in local_clone_report.journal_line(_body(bytes=0, elapsed_s=61))


def test_a_done_drawer_with_a_note_and_a_failed_drawer_with_an_error():
    line = local_clone_report.journal_line(_body(targets=[
        {"port": 2, "state": "done", "ntfs_note": "dirty"},
        {"port": 3, "state": "failed", "error": "no   space\nleft"},
        {"dev": "sdb", "state": "failed"}, {"port": 4, "state": "failed", "error": 5}]))
    assert "דיסק 2 הושלם — dirty, דיסק 3 נכשל (no space left), sdb נכשל, דיסק 4 נכשל ·" in line


def test_a_failed_error_is_cut_at_two_hundred_characters():
    line = local_clone_report.journal_line(_body(targets=[{"port": 2, "state": "failed", "error": "e" * 300}]))
    assert f"({'e' * 200})" in line and "e" * 201 not in line


@pytest.mark.parametrize("targets", [None, "x", [], [{"port": 2, "state": "done"}] * 9, [{"port": 2, "state": "weird"}],
                                     [{"port": 2}], ["x"], [{"state": "done"}]])
def test_a_report_with_bad_targets_is_refused(targets):
    with pytest.raises(local_clone_report.BadReport):
        local_clone_report.journal_line(_body(targets=targets))


def test_eight_targets_are_accepted_and_nine_are_not():
    eight = [{"port": n, "state": "done"} for n in range(1, 9)]
    assert local_clone_report.journal_line(_body(targets=eight)).count("הצליח") == 8
    with pytest.raises(local_clone_report.BadReport):
        local_clone_report.journal_line(_body(targets=eight + [{"port": 9, "state": "done"}]))


def test_a_report_without_a_source_object_is_refused():
    with pytest.raises(local_clone_report.BadReport):
        local_clone_report.journal_line({"targets": [{"port": 2, "state": "done"}]})


def test_stopped_is_said_only_for_true():
    assert local_clone_report.journal_line(_body(stopped=True)).count("נעצר באמצע") == 1
    for v in (False, 1, "true", None):
        assert "נעצר באמצע" not in local_clone_report.journal_line(_body(stopped=v))


def test_a_shrunk_source_says_whether_it_was_given_back_its_size():
    assert "המקור כווץ זמנית והוחזר לגודלו" in local_clone_report.journal_line(_body(shrunk=True, source_restore="ok"))
    assert "המקור כווץ זמנית ולא הוחזר לגודלו — לבדוק את המקור" in local_clone_report.journal_line(
        _body(shrunk=True, source_restore="failed"))
    assert "המקור כווץ זמנית ולא הוחזר" in local_clone_report.journal_line(_body(shrunk=True))
    assert "כווץ זמנית" not in local_clone_report.journal_line(_body(shrunk=False, source_restore="ok"))


def test_the_snapshot_shrink_path_says_the_source_was_only_read():
    line = local_clone_report.journal_line(_body(shrink_path="snapshot"))
    assert "כיווץ על עותק בזיכרון — המקור נקרא בלבד ולא נכתב" in line and "לא שוחרר" not in line
    for ok in ("", "ok", None, 5):
        assert "לא שוחרר" not in local_clone_report.journal_line(_body(shrink_path="snapshot", snapshot_teardown=ok))
    bad = local_clone_report.journal_line(_body(shrink_path="snapshot", snapshot_teardown="dmsetup   busy\nx"))
    assert "העותק בזיכרון לא שוחרר (dmsetup busy x) — לאתחל את המחשב לפני שיכפול נוסף" in bad
    long = local_clone_report.journal_line(_body(shrink_path="snapshot", snapshot_teardown="t" * 300))
    assert f"({'t' * 200})" in long and "t" * 201 not in long


def test_a_refused_shrink_says_the_source_was_not_written_and_any_other_path_says_nothing():
    assert "יעד קטן סורב: לא היה עותק בזיכרון (device-mapper או מקום) — המקור לא נכתב" in local_clone_report.journal_line(
        _body(shrink_path="refused"))
    for other in ("none", "", None, 1):
        line = local_clone_report.journal_line(_body(shrink_path=other))
        assert "סורב" not in line and "עותק בזיכרון" not in line


def test_the_stage_timers_are_appended_only_when_something_was_measured():
    assert " · שלבים: מדידה 3ש', העתקה 4ש' ·" not in local_clone_report.journal_line(_body())
    assert "שלבים" not in local_clone_report.journal_line(_body(info_s=-4))
    assert " · שלבים: מדידה 3ש', העתקה 4ש' (דיווח" in local_clone_report.journal_line(_body(info_s=3, copy_s=4))


def test_a_late_report_says_how_long_after_the_clone_it_was_sent():
    assert " · דוח מאוחר: השרת לא ענה בסוף השיכפול, והדוח נשלח 2:05 אחריו" in local_clone_report.journal_line(_body(late_s=125))
    assert "0:00 אחריו" in local_clone_report.journal_line(_body(late_s=0))
    for bad in (-1, True, 1.5, "5", None):
        assert "דוח מאוחר" not in local_clone_report.journal_line(_body(late_s=bad))


def test_the_parts_of_a_report_come_in_a_fixed_order():
    line = local_clone_report.journal_line(_body(stopped=True, shrunk=True, source_restore="ok", shrink_path="refused",
                                                 info_s=1, late_s=5))
    order = [line.index(w) for w in ("נעצר באמצע", "המקור כווץ", "יעד קטן סורב", "שלבים:", "דוח מאוחר", "(דיווח המחשב")]
    assert order == sorted(order)


# ============================================================ beeps

def _beep(at=1, kind="success", outcome="played", **kw):
    return {"at": at, "kind": kind, "outcome": outcome, **kw}


def test_only_a_list_is_a_beeps_field():
    for raw in (None, {}, "x", 5, ()):
        assert beeps.well_formed(raw) is None
    assert beeps.well_formed([]) == []


def test_beep_constants_are_the_ones_the_agent_plays_and_the_caps_are_exact():
    assert beeps.KINDS == {"success", "failure", "failmid", "netlost", "netback", "pulled", "diskhold"}
    assert beeps.OUTCOMES == {"requested", "played", "unheard"}
    assert (beeps.MAX_ITEMS, beeps.MAX_WHY) == (100, 200)


def test_a_good_item_is_kept_and_extra_keys_are_dropped():
    assert beeps.well_formed([{**_beep(7), "extra": 1}]) == [{"at": 7, "kind": "success", "outcome": "played"}]


@pytest.mark.parametrize("item", ["x", None, 5, [], {}, _beep(at=0), _beep(at=-1), _beep(at=True), _beep(at=1.5), _beep(at="1"),
                                  _beep(kind="boo"), _beep(kind=None), _beep(outcome="heard"), _beep(outcome=None)])
def test_a_broken_item_is_dropped_and_not_repaired(item):
    assert beeps.well_formed([item]) == []


def test_a_broken_item_does_not_take_the_good_ones_around_it_down():
    got = beeps.well_formed([_beep(1), "junk", _beep(2, "failure"), _beep(at=0), _beep(3, "pulled", "requested")])
    assert [(b["at"], b["kind"]) for b in got] == [(1, "success"), (2, "failure"), (3, "pulled")]


def test_every_known_kind_and_outcome_is_accepted():
    assert len(beeps.well_formed([_beep(1, k) for k in sorted(beeps.KINDS)])) == 7
    assert len(beeps.well_formed([_beep(1, outcome=o) for o in sorted(beeps.OUTCOMES)])) == 3


def test_only_the_last_hundred_items_are_kept():
    got = beeps.well_formed([_beep(n) for n in range(1, 151)])
    assert len(got) == 100 and (got[0]["at"], got[-1]["at"]) == (51, 150)
    assert len(beeps.well_formed([_beep(n) for n in range(1, 101)])) == 100


def test_why_is_kept_only_for_an_unheard_beep_and_cut_at_two_hundred():
    unheard = beeps.well_formed([_beep(outcome="unheard", why="w" * 300)])[0]
    assert unheard["why"] == "w" * 200
    assert beeps.well_formed([_beep(outcome="unheard", why=5)])[0]["why"] is None
    assert beeps.well_formed([_beep(outcome="unheard")])[0]["why"] is None
    assert "why" not in beeps.well_formed([_beep(outcome="played", why="no")])[0]
    assert "why" not in beeps.well_formed([_beep(outcome="requested", why="no")])[0]


def test_the_summary_of_nothing_is_empty():
    assert beeps.summary(None) == "" and beeps.summary([]) == ""


def test_the_summary_groups_played_unheard_and_asked_in_that_order():
    got = beeps.summary([_beep(1, "success", "requested"), _beep(2, "success", "played"),
                         _beep(3, "failure", "requested"), _beep(4, "failure", "unheard", why="no speaker"),
                         _beep(5, "netlost", "requested")])
    assert got == "played: success · not heard: failure (no speaker) · asked, outcome not known: netlost"


def test_an_unheard_beep_without_a_reason_says_question_mark():
    assert beeps.summary([_beep(1, "pulled", "unheard", why=None)]) == "not heard: pulled (?)"
    assert beeps.summary([_beep(1, "pulled", "unheard", why="")]) == "not heard: pulled (?)"


def test_a_request_without_a_result_is_asked_and_never_counted_as_heard():
    assert beeps.summary([_beep(1, "success", "requested")]) == "asked, outcome not known: success"
    assert beeps.summary([_beep(1, "success", "requested"), _beep(2, "success", "requested")]) == \
        "asked, outcome not known: success, success"


def test_a_result_closes_exactly_one_request_of_its_kind():
    got = beeps.summary([_beep(1, "success", "requested"), _beep(2, "success", "requested"), _beep(3, "success", "played"),
                         _beep(4, "failure", "requested"), _beep(5, "success", "played")])
    assert got == "played: success, success · asked, outcome not known: success, failure" or \
        got == "played: success, success · asked, outcome not known: failure"
    assert got.endswith("asked, outcome not known: failure") and got.count("success") == 2


def test_a_result_without_a_request_is_counted_and_leaves_no_phantom_ask():
    assert beeps.summary([_beep(1, "success", "played")]) == "played: success"
    assert beeps.summary([_beep(1, "success", "played"), _beep(2, "success", "requested")]) == \
        "played: success · asked, outcome not known: success"


def test_a_round_that_carried_beeps_leaves_one_journal_row_for_the_machine_and_round(conn):
    beeps.note_final(conn, MAC, SID, [_beep(1, "success", "played")])
    assert _events(conn, "round_beeps") == [("round_beeps", f"{MAC} in {SID}: played: success", MAC, SID)]


def test_a_round_without_beeps_leaves_no_journal_row(conn):
    beeps.note_final(conn, MAC, SID, None)
    beeps.note_final(conn, MAC, SID, [])
    assert _events(conn, "round_beeps") == []


def test_a_failing_journal_never_raises_out_of_note_final(conn, monkeypatch, caplog):
    monkeypatch.setattr(beeps, "journal", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level("ERROR", logger="imagesrv.beeps"):
        assert beeps.note_final(conn, MAC, SID, [_beep()]) is None
    assert any("beep note of" in r.getMessage() and MAC in r.getMessage() for r in caplog.records)


# ============================================================ reportorder

def _uid(n):
    return f"00000000-0000-0000-0001-{n:012d}"


A, B, C = (f"00000000-0000-0000-0000-00000000000{c}" for c in "abc")


def _b(boot, seq):
    return {"boot_id": boot, "seq": seq}


def test_fields_of_reads_a_boot_id_and_a_positive_bounded_int_seq():
    assert reportorder.fields_of(_b(A, 5)) == (A, 5)
    assert reportorder.fields_of(_b(A, 1)) == (A, 1)
    assert reportorder.fields_of(_b(A, reportorder.MAX_SEQ)) == (A, 10**10)
    assert reportorder.fields_of({}) is None and reportorder.fields_of({"x": 1}) is None


@pytest.mark.parametrize("body", [_b(A, 0), _b(A, -3), _b(A, 10**10 + 1), _b(A, True),
                                  _b(A, 1.0), _b(A, "1"), _b(A, None), _b(None, 3), _b("", 3), _b(5, 3),
                                  {"seq": 3}, {"boot_id": A}])
def test_a_field_that_cannot_be_read_is_invalid_not_missing(body):
    assert reportorder.fields_of(body) is False


def test_the_first_report_of_a_machine_is_ordered_and_check_never_moves_the_base():
    order = reportorder.ReportOrder()
    assert order.check(MAC, _b(A, 5)) == reportorder.ORDERED
    assert order.check(MAC, _b(A, 1)) == reportorder.ORDERED          # nothing was noted yet
    assert order.dropped == {}


def test_a_report_older_than_the_noted_one_of_the_same_boot_is_stale_and_counted():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    assert order.check(MAC, _b(A, 4)) == reportorder.STALE
    assert order.check(MAC, _b(A, 3)) == reportorder.STALE
    assert order.dropped == {MAC: 2}


def test_an_equal_seq_is_a_resend_not_stale_and_a_newer_one_is_ordered():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    assert order.check(MAC, _b(A, 5)) == reportorder.ORDERED
    assert order.check(MAC, _b(A, 6)) == reportorder.ORDERED
    assert order.dropped == {}


def test_note_keeps_the_highest_seq_of_the_boot_and_never_goes_back():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    order.note(MAC, _b(A, 3))
    assert order.check(MAC, _b(A, 4)) == reportorder.STALE
    order.note(MAC, _b(A, 9))
    assert order.check(MAC, _b(A, 8)) == reportorder.STALE and order.check(MAC, _b(A, 9)) == reportorder.ORDERED


def test_a_new_boot_is_accepted_and_retires_the_one_before_even_for_a_big_seq():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    assert order.check(MAC, _b(B, 1)) == reportorder.ORDERED
    order.note(MAC, _b(B, 1))
    assert order.check(MAC, _b(A, 999)) == reportorder.STALE
    assert order.check(MAC, _b(B, 1)) == reportorder.ORDERED
    assert order.check(MAC, _b(C, 1)) == reportorder.ORDERED


def test_the_new_boot_starts_its_own_sequence_from_what_it_reported():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 50))
    order.note(MAC, _b(B, 2))
    assert order.check(MAC, _b(B, 1)) == reportorder.STALE
    assert order.check(MAC, _b(B, 2)) == reportorder.ORDERED


def test_only_the_last_eight_retired_boots_are_remembered():
    assert reportorder.RETIRED == 8
    order = reportorder.ReportOrder()
    for n in range(10):
        order.note(MAC, _b(_uid(n), 1))                  # boot-0 .. boot-8 retired, boot-9 current
    assert order.check(MAC, _b(_uid(1), 1)) == reportorder.STALE      # the 8th retired one: still remembered
    assert order.check(MAC, _b(_uid(0), 1)) == reportorder.ORDERED    # the 9th back: forgotten, looks like a new boot


def test_a_retired_boot_that_comes_back_does_not_become_current_again():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    order.note(MAC, _b(B, 2))
    order.note(MAC, _b(A, 9))                          # a note of a retired boot changes nothing
    assert order.check(MAC, _b(B, 3)) == reportorder.ORDERED
    assert order.check(MAC, _b(A, 9)) == reportorder.STALE


def test_each_machine_has_its_own_base():
    order = reportorder.ReportOrder()
    order.note("m1", _b(A, 5))
    assert order.check("m2", _b(A, 1)) == reportorder.ORDERED
    assert order.check("m1", _b(A, 1)) == reportorder.STALE
    assert order.dropped == {"m1": 1}


def test_a_report_without_fields_is_accepted_unordered_and_never_moves_the_base():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    assert order.check(MAC, {}) == reportorder.UNORDERED
    order.note(MAC, {})
    assert order.check(MAC, _b(A, 4)) == reportorder.STALE


def test_a_report_with_unreadable_fields_is_invalid_and_not_trusted_as_new():
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    assert order.check(MAC, _b(A, 0)) == reportorder.INVALID
    order.note(MAC, _b(B, -1))
    assert order.check(MAC, _b(A, 4)) == reportorder.STALE and order.dropped == {MAC: 1}


def test_the_stale_reply_says_ok_and_stale():
    assert reportorder.STALE_REPLY == {"ok": True, "stale": True}
    assert (reportorder.ORDERED, reportorder.STALE, reportorder.UNORDERED, reportorder.INVALID) == \
        ("ordered", "stale", "unordered", "invalid")


def test_a_machine_without_fields_is_logged_once_per_kind(caplog):
    order = reportorder.ReportOrder()
    with caplog.at_level("INFO", logger="imagesrv.reportorder"):
        order.check(MAC, {})
        order.check(MAC, {})
        order.check(MAC, _b(A, 0))
        order.check(MAC, _b(A, 0))
        order.check("other", {})
    texts = [r.getMessage() for r in caplog.records]
    assert sum("has no (boot_id, seq)" in t and MAC in t for t in texts) == 1
    assert sum("cannot be read" in t and MAC in t for t in texts) == 1
    assert sum("has no (boot_id, seq)" in t and "other" in t for t in texts) == 1


def test_a_dropped_report_is_logged_with_the_reason(caplog):
    order = reportorder.ReportOrder()
    order.note(MAC, _b(A, 5))
    order.note(MAC, _b(B, 5))
    with caplog.at_level("WARNING", logger="imagesrv.reportorder"):
        order.check(MAC, _b(A, 7))
        order.check(MAC, _b(B, 1))
    texts = [r.getMessage() for r in caplog.records]
    assert any(MAC in t and f"dropped as stale: the boot {A} that ended before {B}" in t for t in texts)
    assert any(MAC in t and f"dropped as stale: seq 1 < 5 of boot {B}" in t for t in texts)


# ============================================================ cloner_cpu

def test_a_cpu_object_keeps_whole_numbers_in_range_and_nulls_the_rest():
    got = cloner_cpu.well_formed({"busy_pct": 100, "iowait_pct": 0, "throttle_delta": 10**9, "temp_max_c": 150, "seconds": 10**7})
    assert got == {"busy_pct": 100, "iowait_pct": 0, "throttle_delta": 10**9, "temp_max_c": 150, "seconds": 10**7}
    over = cloner_cpu.well_formed({"busy_pct": 101, "iowait_pct": 101, "throttle_delta": 10**9 + 1, "temp_max_c": 151,
                                   "seconds": 10**7 + 1})
    assert over == {"busy_pct": None, "iowait_pct": None, "throttle_delta": None, "temp_max_c": None, "seconds": None}


@pytest.mark.parametrize("value", [-1, True, False, 1.5, "5", None, [5]])
def test_a_cpu_value_that_is_not_a_whole_non_negative_number_is_null(value):
    assert cloner_cpu.well_formed({"busy_pct": value})["busy_pct"] is None


def test_a_missing_key_is_null_and_not_zero_and_a_non_object_is_none():
    assert cloner_cpu.well_formed({}) == {k: None for k, _ in cloner_cpu.FIELDS}
    assert cloner_cpu.well_formed({"extra": 1}) == {k: None for k, _ in cloner_cpu.FIELDS}
    for raw in (None, [], "x", 5):
        assert cloner_cpu.well_formed(raw) is None


def test_throttled_only_on_a_positive_counter():
    assert cloner_cpu.throttled({"throttle_delta": 1}) is True
    assert cloner_cpu.throttled({"throttle_delta": 0}) is False
    for cpu in ({"throttle_delta": None}, {"throttle_delta": -1}, {"throttle_delta": 1.5}, {}, None, [], "x"):
        assert cloner_cpu.throttled(cpu) is False
    assert cloner_cpu.throttled({"throttle_delta": True}) is True            # bool is an int: the counter reads 1 -- pinned as is


def test_a_throttled_round_is_journalled_with_the_numbers(conn):
    cloner_cpu.note_final(conn, MAC, SID, {"throttle_delta": 3, "temp_max_c": 91, "busy_pct": 88})
    [(_event, detail, machine, round_id)] = _events(conn, "cloner_throttled")
    assert (machine, round_id) == (MAC, SID)
    assert detail.startswith(f"{MAC} in {SID}: throttle +3, max 91°C, busy 88% — ")
    assert "המשכפל התחמם/הואט (throttle) — בדקו אוורור;" in detail and detail.endswith("הגל לא נכנס ללמידת הקצב")


def test_an_unmeasured_temperature_is_said_so_and_zero_is_still_a_temperature(conn):
    cloner_cpu.note_final(conn, MAC, SID, {"throttle_delta": 1, "temp_max_c": None, "busy_pct": None})
    cloner_cpu.note_final(conn, MAC, "ses_2", {"throttle_delta": 1, "temp_max_c": 0, "busy_pct": 5})
    first, second = [d for _, d, *_ in _events(conn, "cloner_throttled")]
    assert "max לא נמדדה, busy None%" in first and "max 0°C, busy 5%" in second


def test_a_round_that_did_not_throttle_leaves_no_row(conn):
    for cpu in (None, {}, {"throttle_delta": 0}, {"throttle_delta": None}):
        cloner_cpu.note_final(conn, MAC, SID, cpu)
    assert _events(conn, "cloner_throttled") == []


def test_a_failing_cpu_journal_never_raises(conn, monkeypatch, caplog):
    monkeypatch.setattr(cloner_cpu, "journal", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level("ERROR", logger="imagesrv.cloner_cpu"):
        assert cloner_cpu.note_final(conn, MAC, SID, {"throttle_delta": 1}) is None
    assert any("cpu note of" in r.getMessage() for r in caplog.records)


def test_history_is_the_machines_latest_waves_that_carried_cpu_newest_first(conn):
    _member(conn, session_id="s1", updated_at="2026-01-01T00:00:01", cpu_json=json.dumps({"busy_pct": 10, "throttle_delta": 0}))
    _member(conn, session_id="s2", updated_at="2026-01-01T00:00:02", cpu_json=json.dumps({"busy_pct": 20, "throttle_delta": 4}))
    _member(conn, session_id="s3", updated_at="2026-01-01T00:00:03")                      # no cpu
    _member(conn, session_id="s4", mac="aa:bb:cc:00:00:02", updated_at="2026-01-01T00:00:04", cpu_json=json.dumps({"busy_pct": 99}))
    got = cloner_cpu.history(conn, MAC)
    assert [(h["session_id"], h["at"], h["busy_pct"], h["throttled"]) for h in got] == \
        [("s2", "2026-01-01T00:00:02", 20, True), ("s1", "2026-01-01T00:00:01", 10, False)]


def test_history_honours_the_limit_and_defaults_to_five(conn):
    for n in range(7):
        _member(conn, session_id=f"s{n}", updated_at=f"2026-01-01T00:00:0{n}", cpu_json=json.dumps({"busy_pct": n}))
    assert len(cloner_cpu.history(conn, MAC)) == 5
    assert [h["session_id"] for h in cloner_cpu.history(conn, MAC, limit=2)] == ["s6", "s5"]


def test_history_skips_a_row_whose_json_is_broken_and_keeps_the_others(conn):
    _member(conn, session_id="s1", updated_at="2026-01-01T00:00:01", cpu_json="{not json")
    _member(conn, session_id="s2", updated_at="2026-01-01T00:00:02", cpu_json=json.dumps({"busy_pct": 5}))
    assert [h["session_id"] for h in cloner_cpu.history(conn, MAC)] == ["s2"]
    _member(conn, session_id="s3", updated_at="2026-01-01T00:00:03", cpu_json="null")
    assert [h["session_id"] for h in cloner_cpu.history(conn, MAC)] == ["s3", "s2"]
    assert cloner_cpu.history(conn, MAC)[0]["throttled"] is False


# ============================================================ db_update_log

def _t(dev="sda", state="applied", reason="ok", before=None, after=None):
    return {"dev": dev, "db_update": {"state": state, "reason": reason, "before": before if before is not None else ["A"],
                                      "after": after if after is not None else ["A", "B"]}}


def test_each_state_has_its_own_event_name():
    assert db_update_log.EVENTS == {"applied": "db_update_applied", "refused": "db_update_refused", "failed": "db_update_failed"}


def test_a_new_applied_update_is_journalled_with_the_reason_and_both_lists(conn):
    db_update_log.journal_new(conn, SID, MAC, None, [_t(reason="added  the   cert")])
    assert _events(conn) == [("db_update_applied", f"{MAC} sda in {SID} — added the cert | db before: A | db after: A; B", MAC, SID)]


def test_refused_and_failed_are_journalled_too_under_their_own_events(conn):
    db_update_log.journal_new(conn, SID, MAC, None, [_t("sda", "refused"), _t("sdb", "failed")])
    assert [e[0] for e in _events(conn)] == ["db_update_refused", "db_update_failed"]


def test_a_state_already_reported_for_the_same_dev_is_not_journalled_again(conn):
    previous = json.dumps([_t("sda", "applied")])
    db_update_log.journal_new(conn, SID, MAC, previous, [_t("sda", "applied")])
    assert _events(conn) == []


def test_a_changed_state_or_another_dev_is_journalled(conn):
    previous = json.dumps([_t("sda", "refused")])
    db_update_log.journal_new(conn, SID, MAC, previous, [_t("sda", "applied"), _t("sdb", "refused")])
    assert [(e[0], e[1].split(" ")[1]) for e in _events(conn)] == [("db_update_applied", "sda"), ("db_update_refused", "sdb")]


def test_a_broken_previous_report_means_nothing_was_seen_so_a_duplicate_row_is_preferred(conn):
    for previous in ("{not json", None, ""):
        db_update_log.journal_new(conn, SID, MAC, previous, [_t("sda")])
    assert len(_events(conn)) == 3


def test_the_previous_report_counts_only_targets_that_carry_a_known_state(conn):
    previous = json.dumps(["x", {"dev": 5, "db_update": {"state": "applied"}}, {"dev": "sda"},
                           {"dev": "sda", "db_update": {"state": "weird"}}, {"dev": "sdb", "db_update": {"state": "applied"}}])
    db_update_log.journal_new(conn, SID, MAC, previous, [_t("sda", "applied"), _t("sdb", "applied")])
    assert [e[1].split(" ")[1] for e in _events(conn)] == ["sda"]


@pytest.mark.parametrize("target", ["x", None, {}, {"dev": "sda"}, {"dev": "sda", "db_update": "x"},
                                    {"dev": "sda", "db_update": {"state": "weird"}}, {"dev": 5, "db_update": {"state": "applied"}},
                                    {"db_update": {"state": "applied"}}])
def test_a_target_without_a_dev_and_a_known_update_state_is_ignored(conn, target):
    db_update_log.journal_new(conn, SID, MAC, None, [target])
    assert _events(conn) == []


def test_a_missing_reason_is_a_question_mark_and_a_long_one_is_cut(conn):
    db_update_log.journal_new(conn, SID, MAC, None, [_t(reason=None), _t("sdb", reason="r" * 300)])
    first, second = [e[1] for e in _events(conn)]
    assert f"sda in {SID} — ? | " in first
    assert f"— {'r' * 200} | " in second and "r" * 201 not in second


def test_the_certificate_lists_say_question_mark_when_unread_dash_when_empty_and_are_capped(conn):
    unread = {"dev": "sda", "db_update": {"state": "applied", "reason": "x", "before": "oops"}}
    empty = {"dev": "sdb", "db_update": {"state": "applied", "reason": "x", "before": [], "after": [5, None]}}
    many = {"dev": "sdc", "db_update": {"state": "applied", "reason": "x", "before": [f"c{n}" for n in range(20)],
                                        "after": ["y" * 300]}}
    db_update_log.journal_new(conn, SID, MAC, None, [unread, empty, many])
    first, second, third = [e[1] for e in _events(conn)]
    assert first.endswith("db before: ? | db after: ?")
    assert second.endswith("db before: - | db after: -")
    assert "c15" in third and "c16" not in third and f"db after: {'y' * 200}" in third and "y" * 201 not in third


def test_a_failing_journal_does_not_stop_the_report(conn, monkeypatch, caplog):
    monkeypatch.setattr(db_update_log, "journal", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level("ERROR", logger="imagesrv.db_update_log"):
        assert db_update_log.journal_new(conn, SID, MAC, None, [_t()]) is None
    assert any("journaling the db update of" in r.getMessage() for r in caplog.records)


# ============================================================ restore_stages

def _marks(*pairs):
    return [list(p) for p in pairs]


GOOD = _marks(("gpt", 0), ("p1", 2.5), ("readback", 10), ("end", 12))


def test_marks_become_durations_each_stage_until_the_next_and_end_closes():
    assert restore_stages.clean(GOOD) == [{"stage": "gpt", "seconds": 2.5}, {"stage": "p1", "seconds": 7.5},
                                          {"stage": "readback", "seconds": 2.0}]


def test_durations_are_rounded_to_one_decimal():
    assert restore_stages.clean(_marks(("gpt", 0), ("end", 1.26)))[0]["seconds"] == 1.3
    assert restore_stages.clean(_marks(("gpt", 0), ("end", 1.24)))[0]["seconds"] == 1.2


def test_a_stage_that_took_no_time_is_kept_and_equal_marks_are_not_going_backwards():
    assert restore_stages.clean(_marks(("gpt", 5), ("end", 5))) == [{"stage": "gpt", "seconds": 0.0}]


@pytest.mark.parametrize("name", ["gpt", "expand", "p1", "p12", "p128", "p999", "readback", "grow"])
def test_every_known_stage_name_is_accepted(name):
    assert restore_stages.clean(_marks((name, 0), ("end", 1))) == [{"stage": name, "seconds": 1.0}]


@pytest.mark.parametrize("name", ["", "p", "p1000", "pp1", "px", "end2", "GPT", "gpt ", " gpt", "sync", "p-1", "P1"])
def test_an_unknown_stage_name_drops_the_whole_field(name):
    assert restore_stages.clean(_marks((name, 0), ("end", 1))) is None


@pytest.mark.parametrize("raw", [None, "x", 5, {}, [], [["end", 1]], [["gpt", 0]], "gpt"])
def test_not_a_list_or_too_short_drops_the_field(raw):
    assert restore_stages.clean(raw) is None


def test_the_field_is_dropped_when_it_has_more_than_the_mark_limit_and_kept_at_the_limit():
    assert restore_stages.MAX_MARKS == 140
    at_limit = [["p1", float(n)] for n in range(139)] + [["end", 139.0]]
    assert len(at_limit) == 140 and restore_stages.clean(at_limit) is not None
    assert restore_stages.clean(at_limit + [["end", 140.0]]) is None
    assert restore_stages.clean([["p1", float(n)] for n in range(140)] + [["end", 140.0]]) is None


@pytest.mark.parametrize("bad", [True, False, "3", None, float("nan"), float("inf"), -1, -0.5, [3]])
def test_a_time_that_is_not_a_finite_non_negative_number_drops_the_field(bad):
    assert restore_stages.clean([["gpt", bad], ["end", 9]]) is None
    assert restore_stages.clean([["gpt", 0], ["end", bad]]) is None


@pytest.mark.parametrize("item", ["x", None, ["gpt"], ["gpt", 1, 2], [5, 1], [None, 1], {"gpt": 1}])
def test_a_mark_that_is_not_a_name_and_time_pair_drops_the_field(item):
    assert restore_stages.clean([item, ["end", 9]]) is None
    assert restore_stages.clean([["gpt", 0], item, ["end", 9]]) is None


def test_a_clock_that_went_backwards_drops_the_field():
    assert restore_stages.clean(_marks(("gpt", 5), ("p1", 4), ("end", 9))) is None
    assert restore_stages.clean(_marks(("gpt", 0), ("p1", 5), ("end", 4))) is None


def test_without_a_final_end_or_with_an_end_in_the_middle_the_field_is_dropped():
    assert restore_stages.clean(_marks(("gpt", 0), ("p1", 3))) is None
    assert restore_stages.clean(_marks(("gpt", 0), ("end", 3), ("end", 4))) is None
    assert restore_stages.clean(_marks(("end", 0), ("gpt", 3), ("end", 4))) is None


def test_clean_targets_rewrites_stages_in_place_or_drops_them_and_leaves_the_rest():
    targets = [{"dev": "a", "stages": [list(m) for m in GOOD]}, {"dev": "b", "stages": "junk"}, {"dev": "c"}, "x", None]
    restore_stages.clean_targets(targets)
    assert targets[0]["stages"][0] == {"stage": "gpt", "seconds": 2.5}
    assert "stages" not in targets[1] and targets[1] == {"dev": "b"}
    assert targets[2] == {"dev": "c"} and targets[3:] == ["x", None]


def _stage_rows(conn):
    return [tuple(r) for r in conn.execute("SELECT session_id, mac, dev, serial, stage, seconds FROM restore_stages"
                                           " ORDER BY dev, stage")]


STAGES = [{"stage": "gpt", "seconds": 1.5}, {"stage": "p1", "seconds": 8.0}]


@pytest.mark.parametrize("state", ["done", "failed", "cancelled"])
def test_a_final_target_with_stages_is_recorded_one_row_per_stage(conn, state):
    assert restore_stages.record(conn, SID, MAC, {"dev": "sda", "state": state, "stages": STAGES}, "SER1") == 2
    assert _stage_rows(conn) == [(SID, MAC, "sda", "SER1", "gpt", 1.5), (SID, MAC, "sda", "SER1", "p1", 8.0)]


def test_a_target_that_is_not_final_or_has_no_stages_or_no_dev_records_nothing(conn):
    for t in ({"dev": "sda", "state": "writing", "stages": STAGES}, {"dev": "sda", "state": "done"},
              {"dev": "sda", "state": "done", "stages": "x"}, {"state": "done", "stages": STAGES},
              {"dev": 5, "state": "done", "stages": STAGES}, {"dev": "sda", "stages": STAGES}):
        assert restore_stages.record(conn, SID, MAC, t, None) == 0
    assert _stage_rows(conn) == []


def test_an_unknown_serial_is_stored_as_null_and_a_resend_adds_nothing(conn):
    t = {"dev": "sda", "state": "done", "stages": STAGES}
    assert restore_stages.record(conn, SID, MAC, t, None) == 2
    assert restore_stages.record(conn, SID, MAC, t, None) == 0
    assert [r[3] for r in _stage_rows(conn)] == [None, None]


def test_recording_never_raises_and_says_so_in_the_log(conn, monkeypatch, caplog):
    monkeypatch.setattr(restore_stages, "_settle", lambda c: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level("ERROR", logger="imagesrv.restore_stages"):
        assert restore_stages.record(conn, SID, MAC, {"dev": "sda", "state": "done", "stages": STAGES}, None) == 0
    assert any("recording restore stages of" in r.getMessage() for r in caplog.records)


def _put(conn, sid, dev, stage, secs):
    conn.execute("INSERT INTO restore_stages (session_id, mac, dev, serial, stage, seconds, at) VALUES (?,?,?,?,?,?,?)",
                 (sid, MAC, dev, None, stage, secs, "x"))
    conn.commit()


def test_medians_take_the_slowest_drawer_of_each_wave_and_the_median_of_the_waves(conn):
    for sid, a, b in (("w1", 10.0, 30.0), ("w2", 20.0, 5.0), ("w3", 100.0, 1.0)):
        _put(conn, sid, "sda", "gpt", a)
        _put(conn, sid, "sdb", "gpt", b)
    assert restore_stages.medians(conn, MAC, ["w1", "w2", "w3"]) == {"gpt": 30.0}     # worst per wave: 30, 20, 100


def test_the_partitions_of_one_drawer_are_summed_under_one_name_and_other_stages_stay(conn):
    _put(conn, "w1", "sda", "p1", 10.0)
    _put(conn, "w1", "sda", "p2", 5.5)
    _put(conn, "w1", "sda", "readback", 3.0)
    _put(conn, "w1", "sdb", "p1", 2.0)
    assert restore_stages.medians(conn, MAC, ["w1"]) == {"partitions": 15.5, "readback": 3.0}


def test_a_stage_missing_in_some_waves_is_the_median_of_the_waves_that_have_it(conn):
    _put(conn, "w1", "sda", "grow", 4.0)
    _put(conn, "w2", "sda", "gpt", 1.0)
    _put(conn, "w3", "sda", "grow", 8.0)
    assert restore_stages.medians(conn, MAC, ["w1", "w2", "w3"]) == {"grow": 6.0, "gpt": 1.0}


def test_medians_are_none_when_no_wave_carried_stages_and_only_the_machines_own_rows_count(conn):
    assert restore_stages.medians(conn, MAC, ["w1"]) is None
    assert restore_stages.medians(conn, MAC, []) is None
    conn.execute("INSERT INTO restore_stages (session_id, mac, dev, serial, stage, seconds, at) VALUES ('w1', 'other', 'sda', NULL, 'gpt', 9, 'x')")
    conn.commit()
    assert restore_stages.medians(conn, MAC, ["w1"]) is None


def test_medians_round_to_one_decimal(conn):
    _put(conn, "w1", "sda", "gpt", 1.14)
    _put(conn, "w2", "sda", "gpt", 1.26)
    assert restore_stages.medians(conn, MAC, ["w1", "w2"]) == {"gpt": 1.2}


def test_a_failing_median_query_gives_none_and_a_log_line(conn, monkeypatch, caplog):
    class Broken:
        def execute(self, *a, **k):
            raise RuntimeError("boom")

    with caplog.at_level("ERROR", logger="imagesrv.restore_stages"):
        assert restore_stages.medians(Broken(), MAC, ["w1"]) is None
    assert any("stage medians of" in r.getMessage() for r in caplog.records)


def test_a_result_closes_one_request_only_and_the_other_stays_asked():
    got = beeps.summary([_beep(1, "success", "requested"), _beep(2, "success", "requested"), _beep(3, "success", "played")])
    assert got == "played: success · asked, outcome not known: success"


def test_a_target_that_is_not_an_object_does_not_stop_the_others_from_being_journalled(conn):
    db_update_log.journal_new(conn, SID, MAC, None, ["x", None, {"dev": "sdb", "db_update": "junk"}, _t("sdc", "failed")])
    assert [e[0] for e in _events(conn)] == ["db_update_failed"] and " sdc in " in _events(conn)[0][1]


def test_medians_round_to_one_decimal_and_not_two(conn):
    _put(conn, "w1", "sda", "gpt", 1.11)
    _put(conn, "w2", "sda", "gpt", 1.12)
    assert restore_stages.medians(conn, MAC, ["w1", "w2"]) == {"gpt": 1.1}


@pytest.mark.parametrize("seconds,clock", [(59, "0:59"), (60, "1:00"), (3660, "61:00"), (7325, "122:05")])
def test_elapsed_and_late_are_minutes_and_seconds_for_long_runs_too(seconds, clock):
    assert f" · {clock} " in local_clone_report.journal_line(_body(bytes=0, elapsed_s=seconds))
    assert f"נשלח {clock} אחריו" in local_clone_report.journal_line(_body(late_s=seconds))
