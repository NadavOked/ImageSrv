"""#5166 -- `server/disks/f1_marks.py`: the "F1 observed" mark of a disk, by serial.

`test_f1_marks_1858.py` covers the feature through the server (the schema, the console route, the hello, "did not arrive").
What is asserted here is the module itself, against a bare database: what `mark` accepts and refuses and with which status, what it
stores (the stripped serial, the source, the user), what it writes to the journal, what `for_hello` and `all_marks` answer, and that a
read that failed is `None` and never "no marks" (principle 5).

Equivalent mutant, not tested: `local_date` without its `isinstance(stamp, str)` guard. `datetime.fromisoformat(5)` raises `TypeError`,
which the very next `except (TypeError, ValueError)` turns into the same `None`; the guard only says it earlier.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from server import db
from server.disks import f1_marks
from server.disks.f1_marks import AUTO, MANUAL, MarkError

MAC = "78:ac:c0:9b:11:c2"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def stored(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM disk_f1_marks ORDER BY serial")]


def journal_rows(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT event, detail, user, machine FROM journal ORDER BY id")]


def inventory(conn, serial):
    conn.execute("INSERT INTO disk_inventory (serial, model, size_bytes, mac, port, first_seen, last_seen)"
                 " VALUES (?,?,?,?,?,?,?)", (serial, "WDC WD10", 10**12, MAC, 1, "2026-11-01T10:00:00+00:00", "2026-11-02T10:00:00+00:00"))


def reported(conn, serial, mac=MAC):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?,?)", (mac, json.dumps([{"serial": serial, "port": 2}])))


def refused(call) -> MarkError:
    with pytest.raises(MarkError) as got:
        call()
    return got.value


# --- the serial --------------------------------------------------------------------------------------------------------


def test_a_serial_of_exactly_the_limit_is_taken_and_one_character_more_is_refused(conn):
    f1_marks.mark(conn, "S" * f1_marks.SERIAL_MAX, AUTO, "sys")
    assert [r["serial"] for r in stored(conn)] == ["S" * 64]
    err = refused(lambda: f1_marks.mark(conn, "S" * (f1_marks.SERIAL_MAX + 1), AUTO, "sys"))
    assert err.status == 400 and "מספר סידורי חסר או ארוך מדי" in str(err)


@pytest.mark.parametrize("raw", ["", "   ", None, 7, b"S1"])
def test_a_missing_or_blank_or_non_text_serial_is_refused_by_name(conn, raw):
    err = refused(lambda: f1_marks.mark(conn, raw, AUTO, "sys"))
    assert err.status == 400 and "מספר סידורי חסר או ארוך מדי" in str(err)
    assert stored(conn) == []


def test_the_serial_is_stored_stripped_and_found_stripped(conn):
    f1_marks.mark(conn, "  S-1  ", AUTO, "sys")
    assert [r["serial"] for r in stored(conn)] == ["S-1"]
    assert list(f1_marks.all_marks(conn)) == ["S-1"]
    f1_marks.clear(conn, "  S-1  ", "sys")
    assert stored(conn) == []


def test_a_serial_of_spaces_around_the_limit_counts_without_the_spaces(conn):
    f1_marks.mark(conn, " " + "S" * 64 + " ", AUTO, "sys")
    assert [len(r["serial"]) for r in stored(conn)] == [64]


# --- what `mark` accepts and what it stores -----------------------------------------------------------------------------


def test_the_mark_keeps_who_where_and_how_and_the_view_says_it(conn):
    got = f1_marks.mark(conn, "S1", AUTO, "alice", MAC)
    assert got["source"] == "auto" and got["by"] == "alice" and got["mac"] == MAC
    assert got["at"] == stored(conn)[0]["observed_at"] and got["date"] == f1_marks.local_date(got["at"])
    assert stored(conn)[0]["source"] == "auto" and stored(conn)[0]["marked_by"] == "alice"


def test_a_mark_without_a_user_has_no_author_and_not_an_empty_one(conn):
    assert f1_marks.mark(conn, "S1", AUTO, "")["by"] is None
    assert f1_marks.all_marks(conn)["S1"]["by"] is None


def test_a_source_nobody_named_is_refused_and_both_named_ones_are_taken(conn):
    err = refused(lambda: f1_marks.mark(conn, "S1", "hacked", "sys"))
    assert err.status == 400 and "מקור סימון לא מוכר" in str(err) and stored(conn) == []
    inventory(conn, "S2")
    assert f1_marks.mark(conn, "S2", MANUAL, "sys")["source"] == "manual"
    assert f1_marks.mark(conn, "S3", AUTO, "sys")["source"] == "auto"


def test_a_manual_mark_needs_a_disk_the_server_knows_and_an_automatic_one_does_not(conn):
    err = refused(lambda: f1_marks.mark(conn, "GHOST", MANUAL, "sys"))
    assert err.status == 404 and "GHOST" in str(err) and stored(conn) == []
    assert f1_marks.mark(conn, "GHOST", AUTO, "sys")["source"] == "auto"      # a machine that came back: its disk is the evidence


def test_a_disk_in_the_inventory_or_in_a_machines_last_hello_is_known(conn):
    inventory(conn, "S-INV")
    reported(conn, "S-HELLO")
    assert f1_marks.mark(conn, "S-INV", MANUAL, "sys")["source"] == "manual"
    assert f1_marks.mark(conn, "S-HELLO", MANUAL, "sys")["source"] == "manual"
    assert [r["serial"] for r in stored(conn)] == ["S-HELLO", "S-INV"]


def test_marking_twice_is_409_and_the_first_mark_stays_with_its_source(conn):
    first = f1_marks.mark(conn, "S1", AUTO, "robot", MAC)
    err = refused(lambda: f1_marks.mark(conn, "S1", AUTO, "someone else"))
    assert err.status == 409 and "כבר מסומן" in str(err) and "S1" in str(err)
    assert [(r["marked_by"], r["observed_at"]) for r in stored(conn)] == [("robot", first["at"])]


def test_the_error_carries_400_unless_it_says_otherwise():
    assert MarkError("x").status == 400 and MarkError("x", 404).status == 404 and str(MarkError("x")) == "x"


# --- the journal -------------------------------------------------------------------------------------------------------


def test_a_manual_mark_is_journaled_with_the_model_how_and_by_whom(conn):
    inventory(conn, "S1")
    f1_marks.mark(conn, "S1", MANUAL, "alice", MAC, model="WDC WD10")
    assert journal_rows(conn) == [{"event": "disk_f1_marked", "detail": "S1 · WDC WD10 · סומן ידנית", "user": "alice", "machine": MAC}]


def test_an_automatic_mark_is_journaled_as_automatic_and_without_a_model_it_has_no_model_text(conn):
    f1_marks.mark(conn, "S1", AUTO, "sys", MAC)
    assert journal_rows(conn) == [{"event": "disk_f1_marked", "detail": "S1 · סומן אוטומטית: המכונה לא הגיעה אחרי WoL וחזרה",
                                   "user": "sys", "machine": MAC}]


def test_a_refused_mark_leaves_no_journal_line(conn):
    refused(lambda: f1_marks.mark(conn, "GHOST", MANUAL, "sys"))
    refused(lambda: f1_marks.mark(conn, "S1", "hacked", "sys"))
    assert journal_rows(conn) == []


def test_clearing_deletes_the_row_and_journals_the_date_of_the_mark(conn):
    f1_marks.mark(conn, "S1", AUTO, "sys", MAC)
    f1_marks.mark(conn, "S2", AUTO, "sys")
    stamp = stored(conn)[0]["observed_at"]
    f1_marks.clear(conn, "S1", "alice")
    assert [r["serial"] for r in stored(conn)] == ["S2"]              # only that serial
    assert journal_rows(conn)[-1] == {"event": "disk_f1_cleared", "detail": f"S1 · הסימון מ-{f1_marks.local_date(stamp)} נוקה",
                                     "user": "alice", "machine": MAC}


def test_clearing_a_disk_that_is_not_marked_is_404_and_changes_nothing(conn):
    f1_marks.mark(conn, "S1", AUTO, "sys")
    err = refused(lambda: f1_marks.clear(conn, "S2", "alice"))
    assert err.status == 404 and "אינו מסומן" in str(err)
    assert [r["serial"] for r in stored(conn)] == ["S1"]


# --- local_date --------------------------------------------------------------------------------------------------------


def test_local_date_is_the_servers_local_day_and_not_the_utc_one():
    stamp = datetime(2026, 11, 7, 23, 30, tzinfo=timezone.utc).isoformat()
    assert f1_marks.local_date(stamp) == datetime.fromisoformat(stamp).astimezone().date().isoformat()


@pytest.mark.parametrize("stamp", [None, 5, "", "not a date", b"2026-11-07"])
def test_local_date_of_something_that_is_not_a_timestamp_is_none(stamp):
    assert f1_marks.local_date(stamp) is None


# --- all_marks and for_hello --------------------------------------------------------------------------------------------


def test_all_marks_is_every_mark_by_serial_with_its_view(conn):
    f1_marks.mark(conn, "S1", AUTO, "robot", MAC)
    f1_marks.mark(conn, "S2", AUTO, "")
    got = f1_marks.all_marks(conn)
    assert set(got) == {"S1", "S2"} and got["S1"]["by"] == "robot" and got["S2"]["by"] is None
    assert set(got["S1"]) == {"at", "date", "source", "by", "mac"}


def test_no_marks_is_an_empty_dict_but_a_read_that_failed_is_none(conn, caplog):
    assert f1_marks.all_marks(conn) == {}
    conn.execute("DROP TABLE disk_f1_marks")
    assert f1_marks.all_marks(conn) is None
    assert any("reading the F1 marks failed" in r.getMessage() for r in caplog.records)


def test_the_hello_answer_is_the_marked_disks_the_machine_sent_and_only_those(conn):
    f1_marks.mark(conn, "S1", AUTO, "sys")
    f1_marks.mark(conn, "S2", AUTO, "sys")
    got = f1_marks.for_hello(conn, [{"serial": "S1"}, {"serial": "S9"}, {"serial": "S1"}, "junk", {"serial": 5}, {"dev": "sdz"}])
    assert got == [{"serial": "S1", "date": f1_marks.all_marks(conn)["S1"]["date"], "source": "auto"}]


def test_the_hello_serials_are_stripped_the_same_way_the_marks_are(conn):
    f1_marks.mark(conn, "S1", AUTO, "sys")
    assert [d["serial"] for d in f1_marks.for_hello(conn, [{"serial": " S1 "}])] == ["S1"]


@pytest.mark.parametrize("disks", [None, "S1", {"serial": "S1"}, 5])
def test_disks_that_are_not_a_list_are_no_disks_and_not_a_failure(conn, disks):
    f1_marks.mark(conn, "S1", AUTO, "sys")
    assert f1_marks.for_hello(conn, disks) == []


def test_the_hello_answer_carries_the_source_of_each_mark(conn):
    inventory(conn, "S-MANUAL")
    f1_marks.mark(conn, "S-MANUAL", MANUAL, "sys")
    f1_marks.mark(conn, "S-AUTO", AUTO, "sys")
    got = {d["serial"]: d["source"] for d in f1_marks.for_hello(conn, [{"serial": "S-MANUAL"}, {"serial": "S-AUTO"}])}
    assert got == {"S-MANUAL": "manual", "S-AUTO": "auto"}


def test_a_failed_read_of_the_marks_is_none_for_the_hello_and_not_an_empty_list(conn):
    conn.execute("DROP TABLE disk_f1_marks")
    assert f1_marks.for_hello(conn, [{"serial": "S1"}]) is None
