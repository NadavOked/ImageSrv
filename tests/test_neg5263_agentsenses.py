"""#5263 -- בקרה שלילית ל-`server/brain/agentsenses.py`: כל מנקה קלט (`_count`, `_pct`, `_word`, `_obj`) בגבולות המדויקים, כל חוש בצורה
המלאה והחסרה, הפסקים והראיות כמחרוזות מדויקות, שער ה-AHCI, והכתיבה ל-`brain_decisions` ב-`note_final` וב-`note_hello`. הטסט הקיים
(`test_brain_agent_senses_server_3064`) עובר דרך השרת וה-API (כ-40 שניות לכל הרצה), ולכן הערכים כאן נקראים ישירות.
"""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.brain import agentsenses as A
from server.brain import memory, veto

MAC = "aa:bb:cc:dd:ee:01"
RX = {"passes": 3, "read": 2, "pkts": 10, "foreign": 1, "stray": 0, "bad_pkt": 2, "dup": 3, "evicted": 4, "busy": 5,
      "bad_chunk": 6, "good": 7, "skipped": 8, "conflict": 9, "version": 1}
HTTP = {"fetches": 4, "curl_failed": 1, "ranges": 2, "req_bytes": 100, "taken": 90, "secs": 5, "curl_rc": 0}
PEAK = {"cpu_some": 1.5, "io_some": 2, "io_full": 0, "mem_some": 100, "mem_full": 3.25}


def machine(delta=2, **over):
    raw = {"carrier": {"iface": "eth0", "changes": 5, "delta": delta}, "psi": {"samples": 10, "peak": dict(PEAK)},
           "ctrl": [{"mode": "ahci", "driver": "ahci"}, {"mode": "weird", "driver": "bad driver"}], "rx": dict(RX), "http": dict(HTTP)}
    raw.update(over)
    return raw


def target(**over):
    raw = {"phy": {"total": 3, "ids": {"0xb": 2, "0x1": 1, "bad": 5, "0x123456789": 1}}, "resets": {"boot": 1, "delta": 2},
           "conn": {"ata": 4, "sata": 2, "drawer": "unmapped"},
           "temp": {"before_c": 30, "peak_during_c": 45, "after_c": 40, "samples": 12}, "ready_s": 7, "at_boot": True}
    raw.update(over)
    return raw


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "senses.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    veto.forget()


# --- the cleaners, at their exact limits --------------------------------------------------------------------------------------


@pytest.mark.parametrize("v,ok", [(0, True), (1, True), (1 << 53, True), ((1 << 53) + 1, False), (-1, False), (True, False), (False, False),
                                  (1.0, False), ("1", False), (None, False)])
def test_a_count_is_a_whole_number_from_zero_to_two_to_the_fifty_three(v, ok):
    assert A._count(v) == (v if ok else None)


def test_a_count_takes_its_limit_from_the_caller():
    assert A._count(10, 10) == 10 and A._count(11, 10) is None


@pytest.mark.parametrize("v,out", [(0, 0.0), (100, 100.0), (50.5, 50.5), (100.1, None), (-0.1, None), (True, None), ("5", None), (None, None)])
def test_a_percent_is_zero_to_a_hundred_as_a_float(v, out):
    got = A._pct(v)
    assert got == out and (got is None or type(got) is float)


@pytest.mark.parametrize("v,out", [("abc", "abc"), ("a_b.c-d", "a_b.c-d"), ("a" * 40, "a" * 40), ("a" * 41, None), ("", None), ("a b", None),
                                   ("a/b", None), (5, None), (None, None)])
def test_a_word_is_a_short_name_of_letters_digits_and_underscore_dot_dash(v, out):
    assert A._word(v) == out


def test_a_word_takes_its_length_from_the_caller():
    assert A._word("abcd", 4) == "abcd" and A._word("abcde", 4) is None


def test_an_object_is_each_key_checked_and_what_is_not_an_object_is_not_measured():
    assert A._obj({"a": 1, "b": -1}, {"a": A._count, "b": A._count, "c": A._count}) == {"a": 1, "b": None, "c": None}
    assert A._obj([1], {"a": A._count}) is None and A._obj(None, {"a": A._count}) is None


# --- the machine senses -------------------------------------------------------------------------------------------------------------


def test_the_receiver_counters_need_the_passes_and_the_read_count_to_mean_anything():
    assert A._rx(dict(RX)) == RX
    assert A._rx({**RX, "passes": None}) is None and A._rx({**RX, "read": -1}) is None
    assert A._rx({"passes": 1, "read": 0})["pkts"] is None
    assert A._rx("x") is None and A._rx({}) is None


def test_the_http_counters_need_the_fetch_count():
    assert A._http(dict(HTTP)) == HTTP
    assert A._http({**HTTP, "fetches": None}) is None
    assert A._http({"fetches": 0, "taken": 5})["curl_failed"] is None
    assert A._http([]) is None


def test_the_pressure_is_the_samples_and_the_five_peaks_as_floats():
    assert A._psi({"samples": 10, "peak": dict(PEAK)}) == {
        "samples": 10, "peak": {"cpu_some": 1.5, "io_some": 2.0, "io_full": 0.0, "mem_some": 100.0, "mem_full": 3.25}}
    assert A._psi({"samples": -1, "peak": {"cpu_some": 101}}) == {
        "samples": None, "peak": {"cpu_some": None, "io_some": None, "io_full": None, "mem_some": None, "mem_full": None}}
    assert A._psi({"samples": 3}) is None and A._psi({"samples": 3, "peak": "x"}) is None and A._psi(None) is None


def test_the_controllers_are_the_first_eight_dicts_with_a_known_mode_and_a_plain_driver():
    got = A._ctrl([{"mode": "ahci", "driver": "ahci"}, {"mode": "weird", "driver": "bad driver"}, "junk", {"mode": "raid"}])
    assert got == [{"mode": "ahci", "driver": "ahci"}, {"mode": None, "driver": None}, {"mode": "raid", "driver": None}]
    assert len(A._ctrl([{"mode": "ide", "driver": "x"}] * 12)) == 8
    assert A._ctrl([]) == [] and A._ctrl("ahci") is None and A._ctrl(None) is None


def test_the_machine_senses_are_five_each_none_when_not_measured():
    got = A.well_formed_machine(machine())
    assert got["carrier"] == {"iface": "eth0", "changes": 5, "delta": 2}
    assert got["rx"] == RX and got["http"] == HTTP and got["psi"]["samples"] == 10
    assert got["ctrl"] == [{"mode": "ahci", "driver": "ahci"}, {"mode": None, "driver": None}]
    assert A.well_formed_machine({}) == {"carrier": None, "psi": None, "ctrl": None, "rx": None, "http": None}
    assert A.well_formed_machine([1]) is None and A.well_formed_machine(None) is None


# --- the target senses -----------------------------------------------------------------------------------------------------------


def test_the_phy_events_keep_only_hex_ids_of_at_most_eight_characters_with_a_count():
    assert A._phy({"total": 3, "ids": {"0xb": 2, "0x1": 1, "bad": 5, "0x123456789": 1, "0xff": -1, "0x12345": "x"}}) == {
        "total": 3, "ids": {"0xb": 2, "0x1": 1}}
    assert A._phy({"total": 3, "ids": {"0x12345": 1}}) == {"total": 3, "ids": {"0x12345": 1}}
    assert A._phy({"total": 3, "ids": {"0x123456": 1, "0x1234567": 1}}) == {"total": 3, "ids": {"0x123456": 1}}
    assert A._phy({"total": 0, "ids": {}}) == {"total": 0, "ids": {}}
    assert A._phy({"total": -1, "ids": {}}) is None and A._phy({"total": 1, "ids": []}) is None and A._phy({"ids": {}}) is None
    assert A._phy("x") is None


def test_the_connection_needs_its_ata_number_and_the_drawer_may_be_unmapped():
    assert A._conn({"ata": 4, "sata": 2, "drawer": "unmapped"}) == {"ata": 4, "sata": 2, "drawer": "unmapped"}
    assert A._conn({"ata": 0, "sata": None, "drawer": 3}) == {"ata": 0, "sata": None, "drawer": 3}
    assert A._conn({"ata": 1, "drawer": "other"})["drawer"] is None
    assert A._conn({"sata": 1}) is None and A._conn({"ata": -1}) is None and A._conn("x") is None


def test_the_target_senses_are_six_each_none_when_not_measured_and_at_boot_is_a_real_boolean():
    got = A.well_formed_target(target())
    assert got["phy"] == {"total": 3, "ids": {"0xb": 2, "0x1": 1}}
    assert got["resets"] == {"boot": 1, "delta": 2}
    assert got["conn"] == {"ata": 4, "sata": 2, "drawer": "unmapped"}
    assert got["temp"] == {"before_c": 30, "peak_during_c": 45, "after_c": 40, "samples": 12}
    assert got["ready_s"] == 7 and got["at_boot"] is True
    assert A.well_formed_target(target(at_boot=False))["at_boot"] is False
    assert A.well_formed_target(target(at_boot=1))["at_boot"] is None and A.well_formed_target(target(at_boot="yes"))["at_boot"] is None
    assert A.well_formed_target({}) == {"phy": None, "resets": None, "conn": None, "temp": None, "ready_s": None, "at_boot": None}
    assert A.well_formed_target(None) is None and A.well_formed_target("x") is None


def test_a_missing_value_is_said_as_not_measured_and_zero_is_a_value():
    assert A._show(None) == "לא נמדד" and A._show(0) == "0" and A._show(2.5) == "2.5"


# --- the verdicts ----------------------------------------------------------------------------------------------------------------------


def test_no_machine_senses_at_all_is_not_read_and_not_ok():
    assert A.machine_verdict(None) == (A.NOT_READ, "הסוכן לא דיווח חושי מכונה (סוכן ישן, או שאף חוש לא נקרא)", ())
    assert A.machine_verdict(A.well_formed_machine({}))[0] == A.NOT_READ


def test_a_link_that_dropped_in_the_wave_is_link_dropped_with_all_the_evidence_in_order():
    verdict, reason, ev = A.machine_verdict(A.well_formed_machine(machine(delta=2)))
    assert verdict == A.LINK_DROPPED and reason == "קישור הרשת נפל 2 פעמים תוך הגל (eth0)"
    assert ev == ("carrier=eth0:5:delta=2",
                  "rx=passes=3,read=2,pkts=10,foreign=1,stray=0,bad_pkt=2,dup=3,evicted=4,busy=5,bad_chunk=6,good=7,skipped=8,conflict=9,version=1",
                  "http=fetches=4,ranges=2,req_bytes=100,taken=90,secs=5,curl_rc=0,curl_failed=1",
                  "psi=cpu_some=1.5,io_some=2.0,io_full=0.0,mem_some=100.0,mem_full=3.25",
                  "ctrl=ahci/ahci;None/None")


def test_a_link_with_no_drop_is_observed_and_the_reason_says_what_was_read():
    verdict, reason, _ = A.machine_verdict(A.well_formed_machine(machine(delta=0)))
    assert (verdict, reason) == (A.OBSERVED, "קישור: 0 · מקלט: 2 מתוך 3 מעברים אמרו את המונים")


def test_a_sense_that_was_not_read_is_null_in_the_evidence_and_not_measured_in_the_reason():
    raw = {"psi": {"samples": 1, "peak": dict(PEAK)}}
    verdict, reason, ev = A.machine_verdict(A.well_formed_machine(raw))
    assert (verdict, reason) == (A.OBSERVED, "קישור: לא נמדד · מקלט: לא נמדד")
    assert ev[:3] == ("carrier=null", "rx=null", "http=null") and ev[4] == "ctrl=null"
    raw = {"carrier": {"iface": "eth0", "changes": 5, "delta": None}}
    assert A.machine_verdict(A.well_formed_machine(raw))[:2] == (A.OBSERVED, "קישור: לא נמדד · מקלט: לא נמדד")


def test_no_target_senses_is_not_read_and_names_the_image_or_a_question_mark():
    assert A.target_verdict(None, "img") == (A.NOT_READ, "הסוכן לא דיווח חושי יעד", ("image_id=img",))
    assert A.target_verdict(A.well_formed_target({}))[2] == ("image_id=?",)
    assert A.target_verdict(None, "")[2] == ("image_id=?",)


def test_phy_events_or_a_link_reset_are_link_trouble_with_the_evidence_in_order():
    verdict, reason, ev = A.target_verdict(A.well_formed_target(target()), "img1")
    assert verdict == A.LINK_TROUBLE
    assert reason == "אירועי phy +3 · איפוס קישור +2 -- כבל או מגע, לא פסק דין על הדיסק"
    assert ev == ("image_id=img1", "phy=total=3,0x1=1,0xb=2", "resets=boot=1,delta=2", "conn=ata4/SATA 2/drawer=unmapped",
                  "temp=before=30,peak=45,after=40,n=12", "ready_s=7", "at_boot=True")


def test_either_phy_or_a_reset_alone_is_link_trouble_and_neither_is_observed():
    only_phy = A.target_verdict(A.well_formed_target(target(resets={"boot": 0, "delta": 0})))
    assert only_phy[0] == A.LINK_TROUBLE and only_phy[1].startswith("אירועי phy +3 -- ")
    only_reset = A.target_verdict(A.well_formed_target(target(phy={"total": 0, "ids": {}})))
    assert only_reset[0] == A.LINK_TROUBLE and only_reset[1].startswith("איפוס קישור +2 -- ")
    clean = A.target_verdict(A.well_formed_target(target(phy={"total": 0, "ids": {}}, resets={"boot": 0, "delta": 0})))
    assert clean[:2] == (A.OBSERVED, "phy: 0 · איפוסים: 0 · מוכן אחרי: 7")
    assert clean[2][1] == "phy=total=0," and clean[2][2] == "resets=boot=0,delta=0"


def test_a_target_where_only_the_ready_time_was_read_says_the_rest_was_not_measured():
    verdict, reason, ev = A.target_verdict(A.well_formed_target({"ready_s": 7}))
    assert (verdict, reason) == (A.OBSERVED, "phy: לא נמדד · איפוסים: לא נמדד · מוכן אחרי: 7")
    assert ev[1:5] == ("phy=null", "resets=null", "conn=null", "temp=null") and ev[5:] == ("ready_s=7", "at_boot=None")


# --- the AHCI gate ---------------------------------------------------------------------------------------------------------------------


def test_an_unread_controller_mode_is_not_read_and_not_a_block():
    for mode in (None, "", "nvme", 3):
        assert A.ahci_gate(mode)[0] == A.NOT_READ
    assert A.controller_warning(None) is None


def test_ahci_is_ok_and_the_other_modes_would_block_the_band_in_shadow():
    assert A.ahci_gate("ahci") == (A.AHCI_OK, "הבקר במצב AHCI")
    assert A.ahci_gate("ahci", "ahci") == (A.AHCI_OK, "הבקר במצב AHCI (הדרייבר: ahci)")
    assert A.ahci_gate("ide", "bad driver") == (
        A.WOULD_BLOCK_BAND, "הבקר במצב IDE, לא AHCI: בלי AHCI אין פס ייצור (צל: לא נחסם)")
    assert A.ahci_gate("raid", "megaraid")[1].startswith("הבקר במצב RAID (הדרייבר: megaraid), לא AHCI")


def test_the_console_warning_is_orange_only_when_the_band_would_be_blocked():
    assert A.controller_warning("ahci", "ahci") is None
    assert A.controller_warning("raid", "megaraid") == {
        "severity": "warn", "mode": "raid", "driver": "megaraid",
        "text": "הבקר במצב RAID (הדרייבר: megaraid), לא AHCI: בלי AHCI אין פס ייצור. להעביר ל-AHCI ב-BIOS."}
    assert A.controller_warning("ide", "bad driver")["driver"] is None


# --- recording -------------------------------------------------------------------------------------------------------------------------


def _session(conn, sid="ses1", image="img1"):
    conn.execute("INSERT OR IGNORE INTO groups (id, label, role, sort) VALUES ('cloners', 'x', 'cloner', 1)")
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                 " last_join_at, kind) VALUES (?, 'cloners', ?, '', 1, 1, 'closed', 'x', 't', 0, 'multicast')", (sid, image))
    conn.commit()


def _disk(conn, dev="sda", serial="SN1"):
    conn.execute("INSERT OR REPLACE INTO net_devices (mac, disks_json) VALUES (?, ?)", (MAC, json.dumps([{"dev": dev, "serial": serial}])))
    conn.commit()


def _ledger(conn, serial, image, part=1):
    size = conn.execute("SELECT COUNT(*) + 1 FROM chunk_ledger").fetchone()[0]
    conn.execute("INSERT INTO chunk_ledger (serial, size_bytes, part, round_id, mac, image_id, index_xxh64, chunks, ranges_json, updated_at)"
                 " VALUES (?,?,?,?,?,?,?,?,?,?)", (serial, size, part, "r", MAC, image, "x", 1, "[]", "t"))
    conn.commit()


def _rows(conn, rule):
    return list(reversed(memory.decisions(conn, rule=rule, limit=50)))


def test_the_final_report_records_the_machine_and_each_target_in_shadow(conn):
    _session(conn)
    _disk(conn)
    A.note_final(conn, MAC, "ses1", machine(), ["junk", {"dev": 5}, {"senses": {}}, {"dev": "sda", "senses": target()}])
    rows = _rows(conn, A.RULE)
    assert [(r["entity_kind"], r["entity_key"], r["point"], r["verdict"]) for r in rows] == [
        ("machine", MAC, f"{MAC}/machine", A.LINK_DROPPED), ("disk", "SN1", f"{MAC}/sda/SN1", A.LINK_TROUBLE)]
    assert all(r["mode"] == "shadow" and r["action"] == A.ACTION and r["round_id"] == "ses1" and r["outcome"] == A.SHADOW_HE for r in rows)
    assert "image_id=img1" in rows[1]["evidence"]


def test_a_target_with_no_known_serial_is_recorded_against_the_machine_with_a_question_mark(conn):
    _session(conn)
    A.note_final(conn, MAC, "ses1", None, [{"dev": "sdb", "senses": None}])
    rows = _rows(conn, A.RULE)
    assert [(r["entity_kind"], r["point"], r["verdict"]) for r in rows] == [
        ("machine", f"{MAC}/machine", A.NOT_READ), ("machine", f"{MAC}/sdb/?", A.NOT_READ)]
    assert _rows(conn, A.IDENT_RULE) == []


def test_the_image_identity_says_same_mixed_or_no_ledger(conn):
    _session(conn)
    _disk(conn)
    A.note_final(conn, MAC, "ses1", None, [{"dev": "sda"}])
    assert [r["verdict"] for r in _rows(conn, A.IDENT_RULE)] == [A.NO_LEDGER]
    _ledger(conn, "SN1", "img1")
    A.note_final(conn, MAC, "ses1", None, [{"dev": "sda"}])
    assert [r["verdict"] for r in _rows(conn, A.IDENT_RULE)][-1] == A.SAME
    _ledger(conn, "SN1", "other-b")
    _ledger(conn, "SN1", "other-a")
    _ledger(conn, "SN1", "img-gone", part=-1)
    A.note_final(conn, MAC, "ses1", None, [{"dev": "sda"}])
    last = _rows(conn, A.IDENT_RULE)[-1]
    assert last["verdict"] == A.MIXED and last["evidence"] == ["image_id=img1", "other=other-a", "other=other-b"] or \
        sorted(last["evidence"][1:]) == ["other=other-a", "other=other-b"]
    assert "other-a" in last["reason"] and "img-gone" not in last["reason"]
    assert (last["rule"], last["action"], last["entity_kind"], last["entity_key"]) == (A.IDENT_RULE, A.IDENT_ACTION, "disk", "SN1")


def test_a_ledger_row_of_the_negative_part_is_not_a_ledger(conn):
    _session(conn)
    _disk(conn)
    _ledger(conn, "SN1", "img1", part=-1)
    A.note_final(conn, MAC, "ses1", None, [{"dev": "sda"}])
    assert [r["verdict"] for r in _rows(conn, A.IDENT_RULE)] == [A.NO_LEDGER]


def test_no_image_means_no_identity_check(conn):
    _disk(conn)
    A.note_final(conn, MAC, "no-such-session", None, [{"dev": "sda"}])
    assert _rows(conn, A.IDENT_RULE) == [] and len(_rows(conn, A.RULE)) == 2
    assert "image_id=?" in _rows(conn, A.RULE)[1]["evidence"]


def test_the_off_switch_records_nothing(conn):
    _session(conn)
    db.set_setting(conn, veto.SETTING, "off")
    A.note_final(conn, MAC, "ses1", machine(), [{"dev": "sda"}])
    A.note_hello(conn, MAC, {"sata_mode": "raid"})
    assert memory.decisions(conn, limit=10) == []


def test_a_failure_while_recording_is_logged_and_does_not_escape(conn, caplog):
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        A.note_final(None, MAC, "ses1", machine(), [])
        A.note_hello(None, MAC, {"sata_mode": "raid"})
    messages = [r.getMessage() for r in caplog.records]
    assert any("were not recorded" in m for m in messages) and any("AHCI gate" in m for m in messages)


def test_the_warning_level_is_for_trouble_and_the_info_level_for_the_rest(conn, caplog):
    _session(conn)
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        A.note_final(conn, MAC, "ses1", machine(delta=2), [])
        A.note_final(conn, MAC, "ses1", machine(delta=0), [])
    levels = [r.levelno for r in caplog.records if r.getMessage().startswith("brain ")]
    assert levels == [logging.WARNING, logging.INFO]
    raw = next(r.getMessage() for r in caplog.records)
    assert "קישור הרשת נפל 2 פעמים" in raw, "the reason is written as it is, not escaped"
    line = json.loads(raw.removeprefix("brain "))
    assert line["rule"] == A.RULE and line["verdict"] == A.LINK_DROPPED and line["enforced"] is False
    assert line["round"] == "ses1" and line["target"] == f"{MAC}/machine" and "קישור" in line["reason"]


def test_a_hello_is_recorded_only_when_the_mode_or_the_driver_changed(conn):
    A.note_hello(conn, MAC, {"sata_mode": "raid", "sata_driver": "megaraid"})
    A.note_hello(conn, MAC, {"sata_mode": "raid", "sata_driver": "megaraid"})
    assert len(_rows(conn, A.GATE_RULE)) == 1
    A.note_hello(conn, MAC, {"sata_mode": "raid", "sata_driver": "other"})
    A.note_hello(conn, MAC, {"sata_mode": "ahci", "sata_driver": "ahci"})
    rows = _rows(conn, A.GATE_RULE)
    assert [r["verdict"] for r in rows] == [A.WOULD_BLOCK_BAND, A.WOULD_BLOCK_BAND, A.AHCI_OK]
    assert rows[0]["evidence"] == ["mode=raid", "driver=megaraid"] and rows[2]["evidence"] == ["mode=ahci", "driver=ahci"]
    assert (rows[0]["mode"], rows[0]["action"], rows[0]["point"], rows[0]["entity_kind"], rows[0]["entity_key"]) == (
        "shadow", A.GATE_ACTION, MAC, "machine", MAC)


def test_a_hello_without_a_known_mode_leaves_the_last_decision_alone(conn):
    A.note_hello(conn, MAC, {})
    A.note_hello(conn, MAC, {"sata_mode": "nvme"})
    assert _rows(conn, A.GATE_RULE) == []
    A.note_hello(conn, MAC, {"sata_mode": "ide", "sata_driver": "bad driver"})
    A.note_hello(conn, MAC, {})
    [row] = _rows(conn, A.GATE_RULE)
    assert row["evidence"] == ["mode=ide", "driver=None"]


def test_the_gate_log_line_is_a_warning_for_a_block_and_info_for_ok(conn, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        A.note_hello(conn, MAC, {"sata_mode": "ide"})
        A.note_hello(conn, MAC, {"sata_mode": "ahci"})
    messages = [r.getMessage() for r in caplog.records if r.getMessage().startswith("brain ")]
    assert [r.levelno for r in caplog.records if r.getMessage().startswith("brain ")] == [logging.WARNING, logging.INFO]
    assert "הבקר במצב IDE" in messages[0], "the reason is written as it is, not escaped"
    block, ok = (json.loads(m.removeprefix("brain ")) for m in messages)
    assert (block["rule"], block["action"], block["target"], block["verdict"], block["enforced"], block["mode"]) == (
        "B23", "AHCI_GATE", MAC, A.WOULD_BLOCK_BAND, False, "shadow")
    assert (ok["verdict"], ok["enforced"]) == (A.AHCI_OK, False) and "at" in ok and "memory" not in ok
