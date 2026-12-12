"""#5166 -- `server/disks/shrink_records.py`: the server's memory of a shrunk source disk (#926).

`test_shrink_records.py` and its neighbours cover the memory through the agent's endpoints and the hello. What is asserted here is the
module against a bare database, field by field: what a partition entry must carry and what it may not (the layout comes back to `sgdisk`
as a command line, so a `|`, a newline or 15 hex digits would be an extra argument), what `open_record` refuses and in which order, who
owns an open record, what `close_record` / `note_record` / `clear` change and what they journal, and the order of what the hello and
the console read. A record that cannot be returned from is a record that must not be opened (principle 5).

Equivalent mutants, not tested: `open_for` that does not drop a serial it already has (SQL `IN (?, ?)` of the same value is the same rows),
and `open_for` that does not return early on an empty serial list (`IN ()` is empty in SQLite, and the `mac` placeholder is still bound).
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.disks import shrink_records as sr
from server.disks.shrink_records import AlreadyOpen, BadRecord

MAC = "b4:2e:99:07:1a:c4"
OTHER = "b4:2e:99:07:1a:c5"
SERIAL = "S3TWNE0JB04745"
GPT = "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def part(**over) -> dict:
    p = {"idx": 3, "start_sector": 1085440, "size_sectors": 998244352, "type_guid": GPT,
         "unique_guid": "4C7B1E00-0000-4000-8000-000000000003", "attrs": "0000000000000000", "name": "Basic data partition",
         "ntfs_bytes": 511101108224}
    p.update(over)
    return p


def body(**over) -> dict:
    b = {"mac": MAC, "dev": "sda", "serial": SERIAL, "port": 1, "model": "Samsung SSD 870", "image_name": "win11", "task_id": "tsk_1",
         "partitions": [part()]}
    b.update(over)
    return b


def bad(call, code: str, text: str = "") -> BadRecord:
    with pytest.raises(BadRecord) as got:
        call()
    assert got.value.code == code and text in got.value.message and str(got.value) == got.value.message
    return got.value


def journal_rows(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT event, detail, user, machine FROM journal ORDER BY id")]


def raw(conn, record_id) -> dict:
    return dict(conn.execute("SELECT * FROM shrink_records WHERE id = ?", (record_id,)).fetchone())


# --- one partition entry -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("entry", ["x", None, 5, ["idx"]])
def test_a_partition_that_is_not_an_object_is_refused(entry):
    bad(lambda: sr._partition(entry), "bad_layout", "must be an object")


@pytest.mark.parametrize("over", [{"idx": None}, {"idx": True}, {"idx": "3"}, {"idx": -1}, {"idx": 1.5},
                                  {"start_sector": None}, {"start_sector": -1}, {"start_sector": False},
                                  {"size_sectors": None}, {"size_sectors": "9"},
                                  {"type_guid": None}, {"type_guid": ""}, {"type_guid": 5}])
def test_a_partition_without_a_whole_number_layout_and_a_type_is_refused_by_what_is_missing(over):
    bad(lambda: sr._partition(part(**over)), "bad_layout", "idx, start_sector, size_sectors and type_guid are required")


def test_a_partition_that_misses_a_field_altogether_is_refused_too():
    for key in ("idx", "start_sector", "size_sectors", "type_guid"):
        entry = part()
        del entry[key]
        bad(lambda: sr._partition(entry), "bad_layout", "are required")


@pytest.mark.parametrize("over", [{"idx": 0}, {"size_sectors": 0}, {"idx": 0, "size_sectors": 0}])
def test_gpt_starts_at_entry_one_and_a_partition_of_no_sectors_is_not_a_partition(over):
    bad(lambda: sr._partition(part(**over)), "bad_layout", "at least 1")


def test_the_smallest_partition_gpt_can_hold_is_accepted_and_the_first_sector_may_be_zero():
    got = sr._partition(part(idx=1, size_sectors=1, start_sector=0))
    assert (got["idx"], got["size_sectors"], got["start_sector"]) == (1, 1, 0)


def test_an_entry_comes_back_with_the_numbers_and_the_text_it_was_given_and_an_empty_text_is_none():
    got = sr._partition(part(name="", unique_guid=None, ntfs_bytes=None))
    assert got == {"idx": 3, "start_sector": 1085440, "size_sectors": 998244352, "type_guid": GPT, "ntfs_bytes": None,
                   "unique_guid": None, "attrs": "0000000000000000", "name": None}
    assert sr._partition(part())["ntfs_bytes"] == 511101108224 and sr._partition(part())["name"] == "Basic data partition"


@pytest.mark.parametrize("ntfs", [-5, True, "100", 1.5])
def test_the_size_of_the_filesystem_is_a_whole_number_or_not_known(ntfs):
    assert sr._partition(part(ntfs_bytes=ntfs))["ntfs_bytes"] is None


@pytest.mark.parametrize("attrs", [None, "", "0000000000000000", "8000000000000001", "abcdefABCDEF0123"])
def test_the_flags_are_sixteen_hex_digits_or_nothing(attrs):
    assert sr._partition(part(attrs=attrs))["attrs"] == (attrs or None)


@pytest.mark.parametrize("attrs", ["000000000000000", "00000000000000000", "000000000000000g", "0000000000000000\n",
                                   " 0000000000000000", "0x00000000000000", 0, 5, ["0000000000000000"]])
def test_flags_that_are_not_exactly_sixteen_hex_digits_are_refused_as_an_extra_argument_to_sgdisk(attrs):
    bad(lambda: sr._partition(part(attrs=attrs)), "bad_layout", "16 hex digits")


@pytest.mark.parametrize("key", ["type_guid", "unique_guid", "name"])
@pytest.mark.parametrize("sep", ["|", "\r", "\n"])
def test_a_field_the_agent_reads_as_a_pipe_separated_line_may_not_carry_the_separators(key, sep):
    bad(lambda: sr._partition(part(**{key: f"a{sep}b"})), "bad_layout", f"{key} must not carry")


def test_a_separator_in_a_field_the_agent_does_not_read_that_way_is_not_refused():
    assert sr._partition(part(attrs="0000000000000000"))["attrs"] == "0000000000000000"
    assert sr._partition(part(name="Recovery (x) / y"))["name"] == "Recovery (x) / y"


# --- the list of partitions --------------------------------------------------------------------------------------------------


def test_a_body_from_before_929_is_one_partition_in_the_top_level_fields():
    got = sr._partitions({**part(), "mac": MAC})
    assert [p["idx"] for p in got] == [3] and got[0]["size_sectors"] == 998244352


def test_a_body_with_partitions_is_all_of_them_in_the_order_given():
    got = sr._partitions({"partitions": [part(idx=3), part(idx=1), part(idx=2)]})
    assert [p["idx"] for p in got] == [3, 1, 2]


@pytest.mark.parametrize("raw_", [[], "x", {"idx": 1}, 0, ""])
def test_partitions_must_be_a_non_empty_list(raw_):
    bad(lambda: sr._partitions({"partitions": raw_}), "bad_layout", "non-empty list")


def test_two_partitions_of_the_same_index_are_refused_and_so_is_one_bad_partition_among_good_ones():
    bad(lambda: sr._partitions({"partitions": [part(idx=2), part(idx=2, start_sector=5)]}), "bad_layout", "distinct idx")
    bad(lambda: sr._partitions({"partitions": [part(idx=1), part(idx=2, size_sectors=0)]}), "bad_layout", "at least 1")


# --- opening a record --------------------------------------------------------------------------------------------------------


def test_an_opened_record_keeps_the_identity_the_first_partition_and_all_of_them(conn):
    parts = [part(idx=3, name="Windows ×"), part(idx=4, start_sector=2000000, name="Recovery")]
    row = sr.open_record(conn, body(mac="B4:2E:99:07:1A:C4", partitions=parts))
    stored = raw(conn, row["id"])
    assert row["mac"] == MAC and stored["mac"] == MAC                       # the canonical MAC, not what was sent
    assert (stored["serial"], stored["dev"], stored["port"], stored["model"], stored["image_name"], stored["task_id"]) == (
        SERIAL, "sda", 1, "Samsung SSD 870", "win11", "tsk_1")
    assert (stored["idx"], stored["start_sector"], stored["size_sectors"], stored["name"]) == (3, 1085440, 998244352, "Windows ×")
    assert stored["opened_at"] and stored["closed_at"] is None and stored["note"] is None
    assert json.loads(stored["partitions"]) == row["partitions"] == [sr._partition(p) for p in parts]
    assert "Recovery" in stored["partitions"] and "×" in stored["partitions"]       # kept as text, not as \u escapes
    assert row["id"] == stored["id"] and row["opened_at"] == stored["opened_at"]


def test_a_body_in_the_old_shape_is_remembered_as_a_record_of_one_partition(conn):
    row = sr.open_record(conn, {**part(), "mac": MAC, "serial": SERIAL})
    assert [p["idx"] for p in row["partitions"]] == [3]


def test_the_optional_identity_that_was_not_sent_is_none_and_not_an_empty_text(conn):
    row = sr.open_record(conn, body(dev="", model=None, image_name="", task_id=None, port="1"))
    assert (row["dev"], row["model"], row["image_name"], row["task_id"], row["port"]) == (None, None, None, None, None)
    row2 = sr.open_record(conn, body(serial="OTHER-S", port=True))
    assert row2["port"] is None


def test_opening_is_journaled_with_the_machine_the_disk_the_port_and_every_partition(conn):
    sr.open_record(conn, body(partitions=[part(idx=3, size_sectors=100), part(idx=4, size_sectors=200)]))
    sr.open_record(conn, body(serial="S2", dev=None, port=None, partitions=[part()]))
    assert journal_rows(conn)[0] == {"event": "shrink_open", "user": "", "machine": MAC,
                                    "detail": f"{MAC} sda serial={SERIAL} port=1 partitions 3: 100 sectors, 4: 200 sectors"}
    assert journal_rows(conn)[1]["detail"] == f"{MAC} ? serial=S2 port=? partitions 3: 998244352 sectors"


def test_a_body_that_is_not_a_record_is_refused_by_what_is_wrong_and_in_that_order(conn):
    bad(lambda: sr.open_record(conn, body(mac=None, serial=None, partitions=[])), "bad_mac", "mac")
    bad(lambda: sr.open_record(conn, body(mac="not-a-mac")), "bad_mac", "malformed")
    bad(lambda: sr.open_record(conn, body(serial=None, partitions=[])), "no_serial", "no serial")
    bad(lambda: sr.open_record(conn, body(serial="")), "no_serial", "remember")
    bad(lambda: sr.open_record(conn, body(partitions=[])), "bad_layout", "non-empty")
    bad(lambda: sr.open_record(conn, []), "bad_mac", "mac")
    assert conn.execute("SELECT COUNT(*) FROM shrink_records").fetchone()[0] == 0 and journal_rows(conn) == []


def test_a_second_open_on_the_same_serial_is_refused_with_the_record_that_holds_it(conn):
    first = sr.open_record(conn, body())
    with pytest.raises(AlreadyOpen) as got:
        sr.open_record(conn, body(mac=OTHER))
    assert got.value.record_id == first["id"] and got.value.opened_at == first["opened_at"]
    assert str(first["id"]) in str(got.value) and first["opened_at"] in str(got.value)
    assert conn.execute("SELECT COUNT(*) FROM shrink_records").fetchone()[0] == 1


def test_a_closed_record_does_not_block_a_new_one_and_another_serial_never_does(conn):
    first = sr.open_record(conn, body())
    assert sr.close_record(conn, SERIAL) is True
    assert sr.open_record(conn, body())["id"] != first["id"]
    assert sr.open_record(conn, body(serial="S2"))["serial"] == "S2"


def test_the_agent_must_have_reported_the_serial_for_that_dev_in_its_last_hello(conn):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?,?)",
                 (MAC, json.dumps([{"dev": "sda", "serial": SERIAL}, {"dev": "sdb", "serial": "OTHER-S"}])))
    assert sr.open_record(conn, body(), require_reported=True)["serial"] == SERIAL
    bad(lambda: sr.open_record(conn, body(serial="OTHER-S"), require_reported=True), "serial_not_reported", "did not report")
    bad(lambda: sr.open_record(conn, body(serial="NEVER-REPORTED", dev="sdb"), require_reported=True), "serial_not_reported")
    bad(lambda: sr.open_record(conn, body(serial="S-NO-DEV", dev=None), require_reported=True), "serial_not_reported")
    bad(lambda: sr.open_record(conn, body(serial="S-INT-DEV", dev=5), require_reported=True), "serial_not_reported")
    assert sr.open_record(conn, body(serial="NEVER-REPORTED", dev="sdb"))["serial"] == "NEVER-REPORTED"     # not required: not checked


def test_with_the_agents_check_only_the_machines_own_open_record_blocks_it(conn):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?,?)", (MAC, json.dumps([{"dev": "sda", "serial": SERIAL}])))
    theirs = sr.open_record(conn, body(mac=OTHER))                        # another machine's record on the same serial
    mine = sr.open_record(conn, body(), require_reported=True)            # does not block the owner
    assert mine["id"] != theirs["id"]
    with pytest.raises(AlreadyOpen) as got:
        sr.open_record(conn, body(), require_reported=True)
    assert got.value.record_id == mine["id"]
    with pytest.raises(AlreadyOpen):
        sr.open_record(conn, body(mac="b4:2e:99:07:1a:c6"))               # without the check anyone's open record blocks


# --- who owns an open record -------------------------------------------------------------------------------------------------


def test_the_owner_is_the_mac_that_opened_the_open_record_and_nobody_when_there_is_none(conn):
    assert sr.open_owner(conn, SERIAL) is None
    rec = sr.open_record(conn, body())
    assert sr.open_owner(conn, SERIAL) == MAC and sr.open_owner(conn, SERIAL, record_id=rec["id"]) == MAC
    assert sr.open_owner(conn, SERIAL, record_id=rec["id"] + 1) is None
    sr.close_record(conn, SERIAL)
    assert sr.open_owner(conn, SERIAL) is None


@pytest.mark.parametrize("serial", [None, "", 5, ["S"]])
def test_a_serial_that_is_not_text_has_no_owner(conn, serial):
    sr.open_record(conn, body())
    assert sr.open_owner(conn, serial) is None


def test_when_two_machines_hold_a_record_the_one_that_asks_is_the_owner(conn):
    a = sr.open_record(conn, body(mac=MAC))
    b = sr.open_record(conn, body(mac=OTHER)) if False else None
    conn.execute("INSERT INTO shrink_records (mac, serial, idx, start_sector, size_sectors, type_guid, opened_at)"
                 " VALUES (?,?,1,1,1,?,'2026-11-02T10:00:00+00:00')", (OTHER, SERIAL, GPT))
    assert b is None and a["id"]
    assert sr.open_owner(conn, SERIAL, mac=OTHER) == OTHER
    assert sr.open_owner(conn, SERIAL, mac=MAC) == MAC
    assert sr.open_owner(conn, SERIAL, mac="b4:2e:99:07:1a:ff") in (MAC, OTHER)        # a stranger: one of them, never nobody


# --- closing -----------------------------------------------------------------------------------------------------------------


def test_closing_an_open_record_is_true_once_and_leaves_who_closed_it_and_a_journal_line(conn):
    rec = sr.open_record(conn, body())
    assert sr.close_record(conn, SERIAL, rec["id"], mac=MAC) is True
    stored = raw(conn, rec["id"])
    assert stored["closed_at"] and stored["closed_by"] == "agent"
    assert journal_rows(conn)[-1] == {"event": "shrink_close", "detail": f"serial={SERIAL} #{rec['id']}", "user": "", "machine": MAC}
    assert sr.close_record(conn, SERIAL, rec["id"], mac=MAC) is False                  # already closed: not "closed now"
    assert len([r for r in journal_rows(conn) if r["event"] == "shrink_close"]) == 1


def test_a_close_without_a_record_id_says_only_the_serial(conn):
    sr.open_record(conn, body())
    assert sr.close_record(conn, SERIAL) is True
    assert journal_rows(conn)[-1]["detail"] == f"serial={SERIAL}" and journal_rows(conn)[-1]["machine"] is None


def test_a_person_who_closes_is_named_in_the_record_and_in_the_journal_under_the_event_they_give(conn):
    sr.open_record(conn, body())
    assert sr.close_record(conn, SERIAL, by="alice", event="shrink_forced") is True
    assert conn.execute("SELECT closed_by FROM shrink_records").fetchone()[0] == "alice"
    assert journal_rows(conn)[-1] == {"event": "shrink_forced", "detail": f"serial={SERIAL}", "user": "alice", "machine": None}


@pytest.mark.parametrize("serial", [None, "", 5, "NOT-THERE"])
def test_closing_what_is_not_open_is_false_and_writes_nothing(conn, serial):
    sr.open_record(conn, body())
    before = len(journal_rows(conn))
    assert sr.close_record(conn, serial) is False
    assert len(journal_rows(conn)) == before and conn.execute("SELECT closed_at FROM shrink_records").fetchone()[0] is None


def test_a_close_that_names_another_record_or_another_machine_closes_nothing(conn):
    rec = sr.open_record(conn, body())
    assert sr.close_record(conn, SERIAL, rec["id"] + 1) is False
    assert sr.close_record(conn, SERIAL, rec["id"], mac=OTHER) is False
    assert sr.close_record(conn, SERIAL, mac=OTHER) is False
    assert conn.execute("SELECT closed_at FROM shrink_records").fetchone()[0] is None
    assert sr.close_record(conn, SERIAL, rec["id"], mac=MAC) is True


def test_a_close_closes_only_that_serial(conn):
    sr.open_record(conn, body())
    other = sr.open_record(conn, body(serial="S2"))
    assert sr.close_record(conn, SERIAL) is True
    assert raw(conn, other["id"])["closed_at"] is None


# --- the note ----------------------------------------------------------------------------------------------------------------


def test_a_note_is_kept_stripped_and_the_reason_is_in_the_journal(conn):
    rec = sr.open_record(conn, body())
    assert sr.note_record(conn, SERIAL, rec["id"], "  table restored, filesystem not grown  ", MAC) is True
    assert raw(conn, rec["id"])["note"] == "table restored, filesystem not grown"
    assert journal_rows(conn)[-1] == {"event": "shrink_note", "detail": f"serial={SERIAL}: table restored, filesystem not grown",
                                      "user": "", "machine": MAC}


def test_a_long_note_is_cut_at_the_limit_in_the_record_and_in_the_journal(conn):
    rec = sr.open_record(conn, body())
    assert sr.NOTE_MAX_CHARS == 400
    assert sr.note_record(conn, SERIAL, rec["id"], "x" * 399 + "YZ" + "w" * 50) is True
    assert raw(conn, rec["id"])["note"] == "x" * 399 + "Y"
    assert journal_rows(conn)[-1]["detail"] == f"serial={SERIAL}: " + "x" * 399 + "Y"
    assert sr.note_record(conn, SERIAL, rec["id"], "y" * 400) is True and raw(conn, rec["id"])["note"] == "y" * 400


def test_a_note_cut_leaves_no_leading_blank_inside_the_limit(conn):
    rec = sr.open_record(conn, body())
    sr.note_record(conn, SERIAL, rec["id"], "    " + "a" * 400)
    assert raw(conn, rec["id"])["note"] == "a" * 400


@pytest.mark.parametrize("note", ["", "   ", "\n\t", None, 5, ["x"]])
def test_a_note_that_says_nothing_is_not_a_note(conn, note):
    rec = sr.open_record(conn, body())
    assert sr.note_record(conn, SERIAL, rec["id"], note) is False
    assert raw(conn, rec["id"])["note"] is None


@pytest.mark.parametrize("serial", [None, "", 5])
def test_a_note_without_a_serial_is_false(conn, serial):
    sr.open_record(conn, body())
    assert sr.note_record(conn, serial, None, "why") is False


def test_a_note_lands_only_on_the_open_record_the_record_id_and_the_mac_name(conn):
    rec = sr.open_record(conn, body())
    assert sr.note_record(conn, SERIAL, rec["id"] + 1, "x") is False
    assert sr.note_record(conn, SERIAL, rec["id"], "x", mac=OTHER) is False
    assert sr.note_record(conn, SERIAL, None, "x", mac=OTHER) is False
    assert raw(conn, rec["id"])["note"] is None
    sr.close_record(conn, SERIAL)
    assert sr.note_record(conn, SERIAL, rec["id"], "x", mac=MAC) is False and raw(conn, rec["id"])["note"] is None


def test_a_note_without_a_record_id_goes_to_the_open_record_of_that_serial(conn):
    rec = sr.open_record(conn, body())
    assert sr.note_record(conn, SERIAL, None, "why") is True and raw(conn, rec["id"])["note"] == "why"


# --- what the hello and the console read -------------------------------------------------------------------------------------


def two_open(conn):
    a = sr.open_record(conn, body(serial="SA"))
    b = sr.open_record(conn, body(serial="SB", mac=OTHER))
    conn.execute("UPDATE shrink_records SET opened_at = '2026-11-01T10:00:00+00:00' WHERE id = ?", (a["id"],))
    conn.execute("UPDATE shrink_records SET opened_at = '2026-11-02T10:00:00+00:00' WHERE id = ?", (b["id"],))
    return a, b


def test_the_hello_gets_the_open_records_of_the_disks_it_reported_oldest_first(conn):
    a, b = two_open(conn)
    got = sr.open_for(conn, [{"serial": "SB"}, {"serial": "SA"}, {"serial": "SZ"}])
    assert [r["id"] for r in got] == [a["id"], b["id"]]
    assert set(got[0]) >= set(sr.FIELDS) | {"partitions"}


def test_a_serial_the_machine_reported_twice_gives_its_record_once(conn):
    a, _ = two_open(conn)
    assert [r["id"] for r in sr.open_for(conn, [{"serial": "SA"}, {"serial": "SA"}])] == [a["id"]]


@pytest.mark.parametrize("disks", [None, [], [{"dev": "sda"}], [{"serial": ""}], ["SA"], [None], [{"serial": 5}], [{"serial": None}]])
def test_disks_without_a_usable_serial_get_no_records(conn, disks):
    two_open(conn)
    assert sr.open_for(conn, disks) == []


def test_with_the_machine_given_the_hello_gets_only_what_that_machine_opened(conn):
    a, b = two_open(conn)
    disks = [{"serial": "SA"}, {"serial": "SB"}]
    assert [r["id"] for r in sr.open_for(conn, disks, MAC)] == [a["id"]]
    assert [r["id"] for r in sr.open_for(conn, disks, OTHER)] == [b["id"]]
    assert sr.open_for(conn, disks, "b4:2e:99:07:1a:ff") == []
    assert [r["id"] for r in sr.open_for(conn, disks)] == [a["id"], b["id"]]


def test_the_hello_does_not_get_a_closed_record(conn):
    a, b = two_open(conn)
    sr.close_record(conn, "SA")
    assert [r["id"] for r in sr.open_for(conn, [{"serial": "SA"}, {"serial": "SB"}])] == [b["id"]]


def test_a_record_opened_before_929_is_read_as_one_partition_from_its_columns(conn):
    conn.execute("INSERT INTO shrink_records (mac, serial, idx, start_sector, size_sectors, type_guid, unique_guid, attrs, name,"
                 " ntfs_bytes, opened_at, partitions) VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
                 (MAC, SERIAL, 2, 100, 200, GPT, "U-1", "0000000000000000", "old", 300, "2026-11-01T10:00:00+00:00"))
    (got,) = sr.list_open(conn)
    assert got["partitions"] == [{"idx": 2, "start_sector": 100, "size_sectors": 200, "type_guid": GPT, "unique_guid": "U-1",
                                  "attrs": "0000000000000000", "name": "old", "ntfs_bytes": 300}]
    assert got["serial"] == SERIAL and got["closed_at"] if "closed_at" in got else True


def test_the_console_lists_the_open_records_newest_first_and_not_the_closed_ones(conn):
    a, b = two_open(conn)
    c = sr.open_record(conn, body(serial="SC", mac=OTHER))
    conn.execute("UPDATE shrink_records SET opened_at = '2026-11-02T10:00:00+00:00' WHERE id = ?", (c["id"],))     # ties b: id decides
    assert [r["id"] for r in sr.list_open(conn)] == [c["id"], b["id"], a["id"]]
    sr.close_record(conn, "SB")
    assert [r["id"] for r in sr.list_open(conn)] == [c["id"], a["id"]]


def test_a_tie_in_the_hello_is_broken_by_the_id_oldest_first(conn):
    a = sr.open_record(conn, body(serial="SA"))
    b = sr.open_record(conn, body(serial="SB"))
    conn.execute("UPDATE shrink_records SET opened_at = '2026-11-02T10:00:00+00:00'")
    assert [r["id"] for r in sr.open_for(conn, [{"serial": "SB"}, {"serial": "SA"}])] == [a["id"], b["id"]]


# --- "נקה" from the console -----------------------------------------------------------------------------------------------------


def test_clearing_closes_that_record_as_the_console_or_as_the_person_and_journals_it(conn):
    a, b = two_open(conn)
    assert sr.clear(conn, a["id"]) is True
    assert sr.clear(conn, b["id"], "alice") is True
    assert conn.execute("SELECT closed_by FROM shrink_records WHERE id = ?", (a["id"],)).fetchone()[0] == "console"
    assert conn.execute("SELECT closed_by FROM shrink_records WHERE id = ?", (b["id"],)).fetchone()[0] == "alice"
    rows = [r for r in journal_rows(conn) if r["event"] == "shrink_cleared"]
    assert rows == [{"event": "shrink_cleared", "detail": f"#{a['id']}", "user": "", "machine": None},
                    {"event": "shrink_cleared", "detail": f"#{b['id']}", "user": "alice", "machine": None}]


def test_clearing_a_record_that_is_closed_or_not_there_is_false_and_writes_nothing(conn):
    a, _ = two_open(conn)
    sr.clear(conn, a["id"])
    stamp = raw(conn, a["id"])["closed_at"]
    before = len(journal_rows(conn))
    assert sr.clear(conn, a["id"], "bob") is False and sr.clear(conn, 9999) is False
    assert raw(conn, a["id"])["closed_by"] == "console" and raw(conn, a["id"])["closed_at"] == stamp
    assert len(journal_rows(conn)) == before


def test_clearing_one_record_leaves_the_others_open(conn):
    a, b = two_open(conn)
    sr.clear(conn, a["id"])
    assert raw(conn, b["id"])["closed_at"] is None


def test_a_dev_that_is_not_text_is_not_a_reported_disk_even_when_the_hello_carries_that_same_value(conn):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?,?)", (MAC, json.dumps([{"dev": 5, "serial": SERIAL}])))
    bad(lambda: sr.open_record(conn, body(dev=5), require_reported=True), "serial_not_reported")


def test_port_zero_is_written_in_the_journal_as_zero_and_a_missing_port_as_a_question_mark(conn):
    sr.open_record(conn, body(port=0))
    sr.open_record(conn, body(serial="S2", port=None))
    details = [r["detail"] for r in journal_rows(conn)]
    assert f"{MAC} sda serial={SERIAL} port=0 partitions" in details[0]
    assert "port=? partitions" in details[1]


def test_an_empty_serial_has_no_owner_even_if_a_row_with_an_empty_serial_somehow_exists(conn):
    conn.execute("INSERT INTO shrink_records (mac, serial, idx, start_sector, size_sectors, type_guid, opened_at)"
                 " VALUES (?,?,1,1,1,?,'2026-11-02T10:00:00+00:00')", (MAC, "", GPT))
    assert sr.open_owner(conn, "") is None
