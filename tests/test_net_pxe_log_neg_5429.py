"""#5429 -- negative control for `server/net/pxe_log.py`.

What dnsmasq saw before GRUB (#1887): journal lines become events, TFTP is bound to a MAC through the last OFFER/ACK of
that IP, and `verdict` tells "never sent DHCP" from "got DHCP and never loaded the boot file" from "loaded it and never
reached the agent".  `test_pxe_log_1887.py` runs the happy path.  A mutation run showed what was still free: the parse
rules one by one, the binding rules (last wins, batch before table, what is dropped), the exact `journalctl` command and
cursor, what `sweep` stores and says when it fails, and every edge of the verdict (window, order, precedence, the cap of
twenty events, the failure answer).  Nothing here runs `journalctl`: the reader is a stub and the database is a temp file.
"""

from __future__ import annotations

import logging
import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta

import pytest

from server import db
from server.net import pxe_log

MAC = "78:ac:c0:9b:18:87"
OTHER = "aa:bb:cc:00:18:87"
TS = "2026-09-18T12:00:00+0000"
ISO = "2026-09-18T12:00:00+00:00"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "pxe.db")


def dhcp_line(kind, mac=MAC, ip=None, ts=TS, unit="dnsmasq-dhcp", pid=812, txn="2219812 "):
    where = f"{ip} " if ip else ""
    return f"{ts} host {unit}[{pid}]: {txn}DHCP{kind}(eth1) {where}{mac}"


def tftp_line(file="/srv/tftp/bootx64.efi", ip="10.44.12.31", ts=TS, unit="dnsmasq-tftp"):
    return f"{ts} host {unit}[812]: sent {file} to {ip}"


def tftp_err_line(err="error 0 Early terminate received", prep="from", ip="10.44.12.99", ts=TS):
    return f"{ts} host dnsmasq-tftp[812]: {err} {prep} {ip}"


def put(conn, mac, kind, at, ip=None, detail=None):
    conn.execute("INSERT INTO pxe_events (mac, kind, at, ip, detail) VALUES (?,?,?,?,?)", (mac, kind, at, ip, detail))
    conn.commit()


# ---- constants ---------------------------------------------------------------------------------------------------------

def test_the_constants():
    assert (pxe_log.EVERY_S, pxe_log.KEEP_DAYS, pxe_log.KEEP_ROWS) == (60, 14, 20000)
    assert pxe_log.PXE_FIRST_SINCE == "-15min"
    assert (pxe_log.CURSOR_KEY, pxe_log.STATE_KEY) == ("pxe_log_cursor", "pxe_log_state")
    assert pxe_log.DEFAULT_WINDOW_S == 1800
    assert set(pxe_log.STATES_HE) == {"no_dhcp", "no_tftp", "no_hello", "hello", "unchecked"}
    assert pxe_log.STATES_HE["unchecked"] == "לא נבדק — לוג ה-DHCP לא נקרא"
    assert pxe_log.STATES_HE["hello"] == "הגיע לסוכן"


def test_the_words_of_every_state_are_these():
    assert pxe_log.STATES_HE == {
        "no_dhcp": "לא שלח DHCP — כנראה עצר במסך ה-BIOS (F1), כבוי, או בלי קישור",
        "no_tftp": "קיבל DHCP ולא טען את קובץ האתחול — PXE/TFTP/Secure Boot",
        "no_hello": "טען את קובץ האתחול ולא הגיע לסוכן — GRUB/קרנל",
        "hello": "הגיע לסוכן",
        "unchecked": "לא נבדק — לוג ה-DHCP לא נקרא",
    }


# ---- _iso --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stamp, expected", [
    ("2026-09-18T12:00:00+0000", "2026-09-18T12:00:00+00:00"),
    ("2026-09-18T15:00:00+0300", "2026-09-18T12:00:00+00:00"),
    ("2026-09-18T15:00:00+03:00", "2026-09-18T12:00:00+00:00"),
    ("2026-09-18T12:00:00Z", "2026-09-18T12:00:00+00:00"),
    ("2026-09-18T12:00:00.987654+00:00", "2026-09-18T12:00:00+00:00"),
    ("2026-09-18T12:00:00,987654+00:00", "2026-09-18T12:00:00+00:00"),
    ("2026-09-18T12:00:00-0500", "2026-09-18T17:00:00+00:00"),
    ("2026-09-18T12:00:00", None),
    ("not a time", None),
    ("2026-13-45T12:00:00+0000", None),
    ("", None),
])
def test_a_stamp_becomes_utc_to_the_second_and_a_stamp_with_no_zone_is_nothing(stamp, expected):
    assert pxe_log._iso(stamp) == expected


# ---- parse -------------------------------------------------------------------------------------------------------------

def test_a_dhcp_line_is_an_event_with_a_lowercase_mac_and_kind():
    got = pxe_log.parse([dhcp_line("DISCOVER", mac=MAC.upper())])
    assert got == [{"mac": MAC, "kind": "discover", "at": ISO, "ip": None, "detail": None}]


@pytest.mark.parametrize("kind", ["DISCOVER", "OFFER", "REQUEST", "ACK"])
def test_the_four_dhcp_kinds(kind):
    (event,) = pxe_log.parse([dhcp_line(kind, ip="10.44.12.31")])
    assert event["kind"] == kind.lower() and event["ip"] == "10.44.12.31" and event["mac"] == MAC


@pytest.mark.parametrize("line", [
    dhcp_line("INFORM"), dhcp_line("NAK"), dhcp_line("DECLINE"),
    f"{TS} host dnsmasq-dhcp[812]: DHCPACK(eth1) 10.0.0.1 not-a-mac",
    f"{TS} host other[812]: DHCPACK(eth1) 10.0.0.1 {MAC}",
    f"{TS} host dnsmasq-dhcp: DHCPACK(eth1) 10.0.0.1 {MAC}",
    f"{TS} host dnsmasq-dhcp[x]: DHCPACK(eth1) 10.0.0.1 {MAC}",
    "", "nothing here",
    f"2026-09-18 12:00:00 host dnsmasq-dhcp[1]: DHCPACK(eth1) 10.0.0.1 {MAC}",
])
def test_lines_that_are_not_dhcp_events_are_ignored(line):
    assert pxe_log.parse([line]) == []


def test_both_unit_names_are_read_and_the_transaction_number_is_optional():
    lines = [dhcp_line("ACK", ip="10.0.0.1", unit="dnsmasq"), dhcp_line("ACK", ip="10.0.0.2", unit="dnsmasq-dhcp", txn=""),
             dhcp_line("ACK", ip="10.0.0.3", unit="dnsmasq-tftp")]
    assert [e["ip"] for e in pxe_log.parse(lines)] == ["10.0.0.1", "10.0.0.2"]


@pytest.mark.parametrize("stamp", [
    "2026-09-18T12:00:00+0000", "2026-09-18T12:00:00+00:00", "2026-09-18T12:00:00Z",
    "2026-09-18T12:00:00.123456+0000", "2026-09-18T12:00:00,123456+0000", "2026-09-18T12:00:00,5Z",
])
def test_every_form_of_the_stamp_journald_prints_is_read_from_a_line(stamp):
    (event,) = pxe_log.parse([dhcp_line("ACK", ip="10.0.0.1", ts=stamp)])
    assert event["at"] == ISO
    (event,) = pxe_log.parse([tftp_line(ts=stamp)])
    assert event["at"] == ISO
    (event,) = pxe_log.parse([tftp_err_line(ts=stamp)])
    assert event["at"] == ISO


def test_a_stamp_with_no_zone_is_not_a_line_at_all():
    assert pxe_log.parse([dhcp_line("ACK", ip="10.0.0.1", ts="2026-09-18T12:00:00")]) == []
    assert pxe_log.parse([tftp_line(ts="2026-09-18T12:00:00")]) == []


def test_text_before_the_stamp_does_not_hide_the_line():
    assert len(pxe_log.parse(["  " + dhcp_line("ACK", ip="10.0.0.1")])) == 1
    assert len(pxe_log.parse(["x " + dhcp_line("ACK", ip="10.0.0.1")])) == 1


def test_one_line_is_at_most_one_event():
    both = dhcp_line("ACK", ip="10.0.0.1") + " " + tftp_line(ip="10.0.0.1")
    assert [e["kind"] for e in pxe_log.parse([both])] == ["ack"]


def test_a_file_name_with_a_space_in_it_is_not_a_tftp_line():
    assert pxe_log.parse([tftp_line("my boot.efi")]) == []


def test_a_dhcp_line_with_a_stamp_that_cannot_be_read_is_dropped():
    assert pxe_log.parse([dhcp_line("ACK", ip="10.0.0.1", ts="2026-13-45T12:00:00+0000")]) == []


def test_an_address_of_one_to_three_digits_per_part_is_taken_and_a_longer_one_is_not_a_line_at_all():
    (event,) = pxe_log.parse([dhcp_line("OFFER", ip="1.22.133.4")])
    assert event["ip"] == "1.22.133.4"
    assert pxe_log.parse([dhcp_line("OFFER", ip="10.0.0.1234")]) == []


def test_a_tftp_line_keeps_only_the_file_name_cut_at_eighty_characters():
    (event,) = pxe_log.parse([tftp_line("/srv/imagesrv/tftp/bootx64.efi")])
    assert event == {"mac": None, "kind": "tftp", "at": ISO, "ip": "10.44.12.31", "detail": "bootx64.efi"}
    assert pxe_log.parse([tftp_line("plain.bin")])[0]["detail"] == "plain.bin"
    assert pxe_log.parse([tftp_line("/" + "x" * 100)])[0]["detail"] == "x" * 80
    assert pxe_log.parse([tftp_line("a/" + "y" * 80)])[0]["detail"] == "y" * 80
    assert pxe_log.parse([tftp_line("a/b/c/d.efi")])[0]["detail"] == "d.efi"


def test_the_tftp_unit_can_also_be_plain_dnsmasq_and_a_bad_stamp_or_unit_is_ignored():
    assert len(pxe_log.parse([tftp_line(unit="dnsmasq")])) == 1
    assert pxe_log.parse([tftp_line(unit="dnsmasq-dhcp")]) == []
    assert pxe_log.parse([tftp_line(ts="2026-13-45T12:00:00+0000")]) == []
    assert pxe_log.parse([f"{TS} host dnsmasq-tftp[1]: sent file.efi to nowhere"]) == []


@pytest.mark.parametrize("err, prep", [
    ("error 0 Early terminate received", "from"),
    ("file /srv/tftp/x.efi not found", "for"),
    ("error 3 TFTP Aborted", "to"),
])
def test_a_tftp_error_line_is_an_event_with_the_error_text(err, prep):
    (event,) = pxe_log.parse([tftp_err_line(err, prep)])
    assert event == {"mac": None, "kind": "tftp_error", "at": ISO, "ip": "10.44.12.99",
                     "detail": err}


def test_the_error_text_is_trimmed_and_cut_at_a_hundred_and_twenty_characters():
    (event,) = pxe_log.parse([tftp_err_line("error 1 " + "z" * 200)])
    assert event["detail"] == ("error 1 " + "z" * 200)[:120]


@pytest.mark.parametrize("line", [
    tftp_err_line(ts="2026-13-45T12:00:00+0000"),
    f"{TS} host dnsmasq-tftp[1]: error 0 oops from 10.0.0.1 extra",
    f"{TS} host dnsmasq-tftp[1]: warning 0 oops from 10.0.0.1",
    f"{TS} host dnsmasq-dhcp[1]: error 0 oops from 10.0.0.1",
    f"{TS} host dnsmasq-tftp[1]: errors 0 oops from 10.0.0.1",
])
def test_error_lines_that_do_not_fit_are_ignored(line):
    assert pxe_log.parse([line]) == []


def test_the_events_come_out_in_the_order_of_the_lines_and_unknown_lines_are_skipped_between():
    got = pxe_log.parse([dhcp_line("DISCOVER"), "noise", tftp_line(), tftp_err_line(), dhcp_line("ACK", ip="10.0.0.9")])
    assert [e["kind"] for e in got] == ["discover", "tftp", "tftp_error", "ack"]


# ---- _bind -------------------------------------------------------------------------------------------------------------

def ev(kind, mac=None, ip=None, at=ISO):
    return {"mac": mac, "kind": kind, "at": at, "ip": ip, "detail": None}


def test_a_tftp_line_is_bound_to_the_mac_that_was_offered_or_acked_that_ip_in_the_same_batch(conn):
    events = [ev("offer", MAC, "10.0.0.1"), ev("tftp", None, "10.0.0.1")]
    assert pxe_log._bind(conn, events) == [events[0], {**events[1], "mac": MAC}]
    events = [ev("ack", MAC, "10.0.0.1"), ev("tftp", None, "10.0.0.1")]
    assert pxe_log._bind(conn, events)[1]["mac"] == MAC


def test_the_last_offer_or_ack_for_an_ip_wins_and_each_ip_has_its_own():
    events = [ev("offer", MAC, "10.0.0.1"), ev("ack", OTHER, "10.0.0.1"), ev("offer", MAC, "10.0.0.2"),
              ev("tftp", None, "10.0.0.1"), ev("tftp", None, "10.0.0.2")]
    out = pxe_log._bind(None, events)
    assert [e["mac"] for e in out if e["kind"] == "tftp"] == [OTHER, MAC]


def test_only_an_offer_or_an_ack_with_an_ip_binds_a_later_tftp_line(conn):
    events = [ev("discover", MAC, "10.0.0.1"), ev("request", MAC, "10.0.0.1"), ev("tftp", None, "10.0.0.1")]
    assert [e["kind"] for e in pxe_log._bind(conn, events)] == ["discover", "request"]
    assert pxe_log._bind(conn, [ev("offer", MAC, None), ev("tftp", None, None)]) == [ev("offer", MAC, None)]


def test_a_tftp_line_the_batch_cannot_bind_is_bound_from_the_table_newest_first(conn):
    put(conn, OTHER, "ack", "2026-09-18T11:00:00+00:00", "10.0.0.1")
    put(conn, MAC, "offer", "2026-09-18T11:30:00+00:00", "10.0.0.1")
    put(conn, "00:00:00:00:00:01", "discover", "2026-09-18T11:59:00+00:00", "10.0.0.1")
    put(conn, "00:00:00:00:00:02", "ack", "2026-09-18T11:59:00+00:00", "10.0.0.2")
    (bound,) = pxe_log._bind(conn, [ev("tftp", None, "10.0.0.1")])
    assert bound["mac"] == MAC


def test_the_row_with_the_latest_time_wins_even_when_it_was_stored_before_an_older_one(conn):
    put(conn, MAC, "ack", "2026-09-18T11:30:00+00:00", "10.0.0.1")
    put(conn, OTHER, "offer", "2026-09-18T11:00:00+00:00", "10.0.0.1")
    assert pxe_log._bind(conn, [ev("tftp", None, "10.0.0.1")])[0]["mac"] == MAC


def test_when_two_rows_have_the_same_time_the_later_row_wins(conn):
    put(conn, OTHER, "offer", "2026-09-18T11:30:00+00:00", "10.0.0.1")
    put(conn, MAC, "ack", "2026-09-18T11:30:00+00:00", "10.0.0.1")
    assert pxe_log._bind(conn, [ev("tftp", None, "10.0.0.1")])[0]["mac"] == MAC


def test_the_batch_wins_over_the_table(conn):
    put(conn, OTHER, "ack", "2026-09-18T11:30:00+00:00", "10.0.0.1")
    out = pxe_log._bind(conn, [ev("offer", MAC, "10.0.0.1"), ev("tftp", None, "10.0.0.1")])
    assert out[1]["mac"] == MAC


def test_a_tftp_line_with_no_known_mac_is_dropped_and_events_with_a_mac_pass_untouched(conn):
    put(conn, OTHER, "offer", "2026-09-18T11:30:00+00:00", "10.0.0.7")
    events = [ev("tftp_error", None, "10.0.0.5"), ev("discover", MAC), ev("tftp", None, "10.0.0.5")]
    assert pxe_log._bind(conn, events) == [events[1]]


def test_binding_does_not_change_the_events_it_was_given(conn):
    events = [ev("offer", MAC, "10.0.0.1"), ev("tftp", None, "10.0.0.1")]
    pxe_log._bind(conn, events)
    assert events[1]["mac"] is None


def test_the_table_is_asked_only_for_what_the_batch_could_not_bind():
    class Spy:
        def __init__(self):
            self.asked = []

        def execute(self, sql, params):
            self.asked.append(params)
            return self

        def fetchone(self):
            return None
    spy = Spy()
    pxe_log._bind(spy, [ev("offer", MAC, "10.0.0.1"), ev("tftp", None, "10.0.0.1"), ev("tftp", None, "10.0.0.2")])
    assert spy.asked == [("10.0.0.2",)]


# ---- journal_reader ----------------------------------------------------------------------------------------------------

class Done:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


@pytest.fixture()
def journal(monkeypatch):
    calls = []
    answer = {"value": Done()}

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return answer["value"]
    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls, answer


def test_without_a_cursor_the_last_fifteen_minutes_are_read_with_both_units_read_only(journal):
    calls, answer = journal
    answer["value"] = Done("line one\nline two\n")
    lines, cursor = pxe_log.journal_reader(None)
    assert lines == ["line one", "line two"] and cursor is None
    (cmd, kwargs), = calls
    assert cmd == ["journalctl", "-u", "dnsmasq", "-u", "imagesrv-tftp", "-o", "short-iso", "--no-pager",
                   "--show-cursor", "--since=-15min"]
    assert kwargs == {"capture_output": True, "text": True, "timeout": 20, "stdin": subprocess.DEVNULL, "check": False}


def test_with_a_cursor_it_reads_after_it(journal):
    calls, _answer = journal
    pxe_log.journal_reader("s=abc;i=1")
    assert calls[0][0][-1] == "--after-cursor=s=abc;i=1" and "--since=-15min" not in calls[0][0]
    assert calls[0][0][:9] == ["journalctl", "-u", "dnsmasq", "-u", "imagesrv-tftp", "-o", "short-iso", "--no-pager",
                               "--show-cursor"]


def test_an_empty_cursor_is_no_cursor(journal):
    calls, _ = journal
    pxe_log.journal_reader("")
    assert calls[0][0][-1] == "--since=-15min"


def test_the_new_cursor_is_the_last_cursor_line_and_the_old_one_is_kept_when_there_is_none(journal):
    _calls, answer = journal
    answer["value"] = Done("a\n-- cursor: s=one\nb\n-- cursor:   s=two;i=9\nc\n")
    assert pxe_log.journal_reader("old")[1] == "s=two;i=9"
    answer["value"] = Done("a\nb\n")
    assert pxe_log.journal_reader("old")[1] == "old"
    answer["value"] = Done("")
    assert pxe_log.journal_reader(None) == ([], None)


def test_the_cursor_may_follow_the_colon_with_no_space(journal):
    _calls, answer = journal
    answer["value"] = Done("a\n-- cursor:s=tight\n")
    assert pxe_log.journal_reader("old")[1] == "s=tight"


def test_a_cursor_line_is_only_one_that_starts_with_the_marker(journal):
    _calls, answer = journal
    answer["value"] = Done("note -- cursor: s=no\n --cursor: s=no\n-- cursor:\n")
    assert pxe_log.journal_reader("old")[1] == "old"


def test_a_failure_raises_with_the_code_and_the_first_two_hundred_characters_of_stderr(journal):
    _calls, answer = journal
    answer["value"] = Done("", returncode=1, stderr="  No journal files were opened  \n")
    with pytest.raises(RuntimeError) as caught:
        pxe_log.journal_reader(None)
    assert str(caught.value) == "journalctl rc=1: No journal files were opened"
    answer["value"] = Done("", returncode=2, stderr="e" * 300)
    with pytest.raises(RuntimeError) as caught:
        pxe_log.journal_reader(None)
    assert str(caught.value) == "journalctl rc=2: " + "e" * 200


# ---- sweep -------------------------------------------------------------------------------------------------------------

def lines_of_one_boot():
    return [dhcp_line("OFFER", ip="10.0.0.1"), tftp_line(ip="10.0.0.1"), "-- cursor: s=1"]


def rows(conn):
    return [dict(r) for r in conn.execute("SELECT mac, kind, at, ip, detail FROM pxe_events ORDER BY rowid")]


def test_a_sweep_stores_the_bound_events_remembers_the_cursor_and_says_it_was_read(conn):
    assert pxe_log.sweep(conn, lambda cursor: (lines_of_one_boot(), "s=1")) == 2
    assert rows(conn) == [{"mac": MAC, "kind": "offer", "at": ISO, "ip": "10.0.0.1", "detail": None},
                          {"mac": MAC, "kind": "tftp", "at": ISO, "ip": "10.0.0.1", "detail": "bootx64.efi"}]
    assert db.get_setting(conn, pxe_log.CURSOR_KEY) == "s=1"
    assert db.get_setting(conn, pxe_log.STATE_KEY).startswith("ok 20") and pxe_log.readable(conn)
    stamp = db.get_setting(conn, pxe_log.STATE_KEY)[3:]
    assert abs(datetime.fromisoformat(stamp) - datetime.now(UTC)) < timedelta(minutes=5)


def test_the_reader_is_given_the_stored_cursor(conn):
    seen = []
    pxe_log.sweep(conn, lambda cursor: (seen.append(cursor), ([], "c1"))[1])
    pxe_log.sweep(conn, lambda cursor: (seen.append(cursor), ([], "c2"))[1])
    assert seen == [None, "c1"] and db.get_setting(conn, pxe_log.CURSOR_KEY) == "c2"


def test_a_sweep_with_nothing_new_is_zero_and_still_marks_the_log_as_read_and_keeps_the_cursor(conn):
    db.set_setting(conn, pxe_log.CURSOR_KEY, "keep")
    assert pxe_log.sweep(conn, lambda cursor: ([], None)) == 0
    assert db.get_setting(conn, pxe_log.CURSOR_KEY) == "keep" and pxe_log.readable(conn)
    assert pxe_log.sweep(conn, lambda cursor: ([], "")) == 0
    assert db.get_setting(conn, pxe_log.CURSOR_KEY) == "keep"


def test_the_table_keeps_only_the_newest_rows_up_to_the_cap(conn, monkeypatch):
    monkeypatch.setattr(pxe_log, "KEEP_ROWS", 3)
    lines = [dhcp_line("DISCOVER", mac=f"00:00:00:00:00:0{i}") for i in range(1, 6)]
    assert pxe_log.sweep(conn, lambda cursor: (lines, None)) == 5
    assert [r["mac"][-1] for r in rows(conn)] == ["3", "4", "5"]
    pxe_log.sweep(conn, lambda cursor: ([dhcp_line("DISCOVER", mac="00:00:00:00:00:09")], None))
    assert [r["mac"][-1] for r in rows(conn)] == ["4", "5", "9"]


def test_a_failed_read_returns_minus_one_leaves_the_cursor_and_records_why(conn, caplog):
    db.set_setting(conn, pxe_log.CURSOR_KEY, "keep")

    def broken(cursor):
        raise RuntimeError("journalctl rc=1: " + "x" * 400)
    with caplog.at_level(logging.WARNING, logger="imagesrv.pxe_log"):
        assert pxe_log.sweep(conn, broken) == -1
    state = db.get_setting(conn, pxe_log.STATE_KEY)
    assert state.startswith("failed 20") and not pxe_log.readable(conn)
    assert state.split(" ", 2)[2] == ("journalctl rc=1: " + "x" * 400)[:200]
    assert db.get_setting(conn, pxe_log.CURSOR_KEY) == "keep" and rows(conn) == []
    assert [r.getMessage() for r in caplog.records] == ["dnsmasq log not read: journalctl rc=1: " + "x" * 400]
    assert caplog.records[0].levelno == logging.WARNING


def test_when_even_the_failure_cannot_be_recorded_it_is_logged_and_the_answer_is_still_minus_one(conn, monkeypatch, caplog):
    def no_write(*args):
        raise OSError("disk full")
    monkeypatch.setattr(pxe_log, "set_setting", no_write)
    with caplog.at_level(logging.WARNING, logger="imagesrv.pxe_log"):
        assert pxe_log.sweep(conn, lambda cursor: (_ for _ in ()).throw(RuntimeError("first"))) == -1
    messages = [r.getMessage() for r in caplog.records]
    assert messages == ["dnsmasq log not read: first", "pxe log state not saved"]
    assert caplog.records[1].exc_info is not None and caplog.records[1].levelno == logging.ERROR


def test_a_failure_that_is_not_an_oserror_while_recording_the_failure_is_also_logged_and_swallowed(conn, monkeypatch, caplog):
    def no_write(*args):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(pxe_log, "set_setting", no_write)
    with caplog.at_level(logging.WARNING, logger="imagesrv.pxe_log"):
        assert pxe_log.sweep(conn, lambda cursor: (_ for _ in ()).throw(RuntimeError("first"))) == -1
    assert [r.getMessage() for r in caplog.records] == ["dnsmasq log not read: first", "pxe log state not saved"]


def test_the_open_transaction_is_settled_before_the_write_lock_is_taken(conn, monkeypatch):
    order = []
    real = pxe_log._write_lock

    class Spy:
        def __enter__(self):
            order.append("lock")
            return real.__enter__()

        def __exit__(self, *exc):
            return real.__exit__(*exc)
    monkeypatch.setattr(pxe_log, "_settle", lambda c: order.append(("settle", c)))
    monkeypatch.setattr(pxe_log, "_write_lock", Spy())
    assert pxe_log.sweep(conn, lambda cursor: ([], None)) == 0
    assert order == [("settle", conn), "lock"]


def test_readable_needs_an_ok_state_with_a_space(conn):
    assert pxe_log.readable(conn) is False
    for value, expected in [("ok 2026-09-18T12:00:00+00:00", True), ("ok", False), ("okay", False),
                            ("failed 2026 ok ", False), ("", False)]:
        db.set_setting(conn, pxe_log.STATE_KEY, value)
        assert pxe_log.readable(conn) is expected


# ---- verdict -----------------------------------------------------------------------------------------------------------

NOW = datetime(2026, 9, 18, 12, 0, 0, tzinfo=UTC)


def stamp(seconds_ago):
    return (NOW - timedelta(seconds=seconds_ago)).isoformat(timespec="seconds")


def readable_log(conn):
    db.set_setting(conn, pxe_log.STATE_KEY, "ok " + NOW.isoformat())


def crumb(conn, mac, step, at):
    conn.execute("INSERT INTO boot_steps (mac, step, idx, at, first_at) VALUES (?, ?, 1, ?, ?)", (mac, step, at, at))
    conn.commit()


def test_the_answer_has_the_state_the_words_the_window_start_and_the_events(conn):
    readable_log(conn)
    put(conn, MAC, "discover", stamp(30), None, None)
    put(conn, MAC, "tftp", stamp(20), "10.0.0.1", "bootx64.efi")
    got = pxe_log.verdict(conn, MAC, stamp(60))
    assert set(got) == {"state", "he", "since", "events"}
    assert got["state"] == "no_hello" and got["he"] == pxe_log.STATES_HE["no_hello"] and got["since"] == stamp(60)
    assert got["events"] == [{"kind": "discover", "at": stamp(30), "ip": None, "detail": None},
                             {"kind": "tftp", "at": stamp(20), "ip": "10.0.0.1", "detail": "bootx64.efi"}]


def test_without_a_since_the_window_is_the_last_thirty_minutes(conn):
    readable_log(conn)
    before = datetime.now(UTC)
    got = pxe_log.verdict(conn, MAC)
    after = datetime.now(UTC)
    since = datetime.fromisoformat(got["since"])
    assert before - timedelta(seconds=1801) <= since <= after - timedelta(seconds=1799)
    assert got["since"].endswith("+00:00") and "." not in got["since"]


def test_events_before_the_window_other_machines_and_events_exactly_at_its_start(conn):
    readable_log(conn)
    put(conn, MAC, "discover", stamp(100))                       # before the window
    put(conn, OTHER, "discover", stamp(30))                      # another machine
    got = pxe_log.verdict(conn, MAC, stamp(60))
    assert got["state"] == "no_dhcp" and got["events"] == []
    put(conn, MAC, "discover", stamp(60))                        # exactly at the start: inside
    got = pxe_log.verdict(conn, MAC, stamp(60))
    assert got["state"] == "no_tftp" and len(got["events"]) == 1


def test_times_are_compared_as_times_and_not_as_text(conn):
    readable_log(conn)
    put(conn, MAC, "discover", "2026-09-18T15:00:00+03:00")      # = 12:00 UTC
    got = pxe_log.verdict(conn, MAC, "2026-09-18T11:59:59+00:00")
    assert got["state"] == "no_tftp"
    assert pxe_log.verdict(conn, MAC, "2026-09-18T12:00:01+00:00")["state"] == "no_dhcp"


def test_events_come_in_time_order_and_only_the_last_twenty_are_shown(conn):
    readable_log(conn)
    for i in range(1, 26):                                       # stored newest first, so the stored order is the wrong one
        put(conn, MAC, "discover", stamp(i), None, str(i))
    got = pxe_log.verdict(conn, MAC, stamp(100))
    assert [e["detail"] for e in got["events"]] == [str(i) for i in range(20, 0, -1)]


def test_events_with_the_same_time_keep_the_order_they_were_stored_in(conn):
    readable_log(conn)
    put(conn, MAC, "discover", stamp(10), None, "first")
    put(conn, MAC, "offer", stamp(10), None, "second")
    put(conn, MAC, "request", stamp(10), None, "third")
    assert [e["detail"] for e in pxe_log.verdict(conn, MAC, stamp(100))["events"]] == ["first", "second", "third"]


def test_exactly_twenty_events_are_all_shown(conn):
    readable_log(conn)
    for i in range(20):
        put(conn, MAC, "discover", stamp(30 - i), None, str(i))
    assert len(pxe_log.verdict(conn, MAC, stamp(100))["events"]) == 20
    put(conn, MAC, "discover", stamp(1), None, "21st")
    shown = pxe_log.verdict(conn, MAC, stamp(100))["events"]
    assert len(shown) == 20 and shown[-1]["detail"] == "21st" and shown[0]["detail"] == "1"


@pytest.mark.parametrize("kinds, state", [
    ([], "no_dhcp"),
    (["tftp_error"], "no_dhcp"),
    (["discover"], "no_tftp"), (["request"], "no_tftp"), (["offer"], "no_tftp"), (["ack"], "no_tftp"),
    (["discover", "offer", "request", "ack", "tftp_error"], "no_tftp"),
    (["tftp"], "no_hello"), (["discover", "ack", "tftp"], "no_hello"),
])
def test_the_state_follows_what_dnsmasq_saw_when_the_log_is_readable(conn, kinds, state):
    readable_log(conn)
    for i, kind in enumerate(kinds):
        put(conn, MAC, kind, stamp(30 - i))
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == state


def test_an_unreadable_log_is_unchecked_unless_there_is_positive_evidence(conn):
    put(conn, MAC, "discover", stamp(30))
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "unchecked"
    db.set_setting(conn, pxe_log.STATE_KEY, "failed 2026 boom")
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "unchecked"
    put(conn, MAC, "tftp", stamp(20))
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "no_hello"
    crumb(conn, OTHER, "agent-hello", stamp(10))
    assert pxe_log.verdict(conn, OTHER, stamp(60))["state"] == "hello"


def test_a_boot_crumb_wins_over_everything_and_an_agent_crumb_means_hello(conn):
    readable_log(conn)
    put(conn, MAC, "discover", stamp(30))
    crumb(conn, MAC, "menu", stamp(20))
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "no_hello"
    conn.execute("UPDATE boot_steps SET step = 'agent-hello' WHERE mac = ?", (MAC,))
    conn.commit()
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "hello"
    conn.execute("UPDATE boot_steps SET step = 'agent' WHERE mac = ?", (MAC,))
    conn.commit()
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "no_hello"


def test_a_crumb_exactly_at_the_start_of_the_window_is_evidence(conn):
    readable_log(conn)
    crumb(conn, MAC, "agent-hello", stamp(60))
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "hello"
    assert pxe_log.verdict(conn, MAC, stamp(59))["state"] == "no_dhcp"


def test_a_crumb_outside_the_window_or_of_another_machine_is_not_evidence(conn):
    readable_log(conn)
    crumb(conn, MAC, "agent-hello", stamp(500))
    crumb(conn, OTHER, "agent-hello", stamp(10))
    assert pxe_log.verdict(conn, MAC, stamp(60))["state"] == "no_dhcp"
    assert pxe_log.verdict(conn, MAC, stamp(600))["state"] == "hello"


def test_a_failure_in_the_question_is_unchecked_with_no_events_and_is_logged(conn, caplog):
    class Broken:
        def execute(self, *args):
            raise RuntimeError("db gone")
    with caplog.at_level(logging.ERROR, logger="imagesrv.pxe_log"):
        got = pxe_log.verdict(Broken(), "aa:bb:cc:00:00:01\nforged", "2026-09-18T11:00:00+00:00")
    assert got == {"state": "unchecked", "he": pxe_log.STATES_HE["unchecked"], "since": "2026-09-18T11:00:00+00:00",
                   "events": []}
    (record,) = caplog.records
    assert record.getMessage() == "pxe verdict of aa:bb:cc:00:00:01 forged failed" and record.exc_info is not None
    assert record.levelno == logging.ERROR


def test_a_failure_without_a_since_still_answers_with_the_window_start_it_made(conn):
    class Broken:
        def execute(self, *args):
            raise RuntimeError("db gone")
    got = pxe_log.verdict(Broken(), MAC)
    assert got["state"] == "unchecked" and got["events"] == [] and got["since"] is not None
    datetime.fromisoformat(got["since"])


# ---- since_last_wake ----------------------------------------------------------------------------------------------------

def wake(conn, mac, sent_at, epoch):
    conn.execute("INSERT INTO wol_wakes (mac, sent_at, sent_epoch) VALUES (?,?,?)", (mac, sent_at, epoch))
    conn.commit()


def test_the_last_wake_is_the_one_with_the_highest_epoch_for_this_machine(conn):
    assert pxe_log.since_last_wake(conn, MAC) is None
    wake(conn, MAC, "2026-09-18T10:00:00+00:00", 100.0)
    wake(conn, MAC, "2026-09-18T11:00:00+00:00", 300.0)
    wake(conn, MAC, "2026-09-18T10:30:00+00:00", 200.0)
    wake(conn, OTHER, "2026-09-18T11:59:00+00:00", 999.0)
    assert pxe_log.since_last_wake(conn, MAC) == "2026-09-18T11:00:00+00:00"
    assert pxe_log.since_last_wake(conn, OTHER) == "2026-09-18T11:59:00+00:00"
    assert pxe_log.since_last_wake(conn, "00:00:00:00:00:77") is None
