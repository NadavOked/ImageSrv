"""#5166 -- `server/disks/slot_names.py`: the name an operator gives to a drive's connection ("דיסק 1", "דיסק מיוחד").

`test_slot_names_704.py` and `test_slot_map_2001.py` cover the feature through the server and the console. What is asserted here is the
module against a bare database and on pure inputs: which connection key a drive gets (SATA port, else serial, else none), which keys the
console may send, how the model's names and the machine's own are merged (the machine's win), how a drive is resolved to its name
(NVMe by PCI first, then by key), how a progress report that carries only `dev` finds its slot, and what `set_name` writes and deletes.

Equivalent mutants, not tested (three of the 29 that were run):
- `for_mac` without `ORDER BY slot`: the table's primary key is `(mac, slot)`, so SQLite walks that index for `WHERE mac = ?` and the
  rows come back in slot order anyway; the order is asserted here (`test_the_names_of_a_machine_come_back_in_slot_order`) and holds.
- `label` without the early `if not names: return None`: it only skips a query; `resolve` of an empty map is `None` as well.
- `label` that continues when the dev is unknown (instead of returning `None`): `resolve(names, None, None, None)` is `None` too.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.disks import model_slots, slot_names

MAC = "64:31:50:42:b1:9c"
OTHER = "64:31:50:42:b1:9d"
HP = "HP Compaq 8100 Elite SFF PC"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'cloner')")
    for mac, suffix in ((MAC, "01"), (OTHER, "02")):
        c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?,?,'g','x')", (mac, suffix))
    return c


def model(conn, *macs, names=None):
    """The HP machines get the model's map: sata:1 / sata:2 named."""
    for mac in macs:
        conn.execute("INSERT INTO machine_inventory (mac, seen_at, inventory_json) VALUES (?,?,?)",
                     (mac, "2026-11-01T10:00:00+00:00", json.dumps({"dmi": {"sys_vendor": "HP", "product_name": HP}})))
    model_slots.save(conn, macs[0], "model", ["sata:1", "sata:2"], names or {"sata:1": "Model one", "sata:2": "Model two"}, "sys")


def hello_disks(conn, mac, disks):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?,?)", (mac, json.dumps(disks)))


# --- the key of a connection ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("port, serial, want", [
    (1, None, "sata:1"), (32, "S1", "sata:32"),                       # a port wins over a serial; PORT_MAX is a port
    (33, "S1", "serial:S1"), (0, "S1", "serial:S1"), (-1, "S1", "serial:S1"),   # out of range: the serial
    (33, None, None), (0, None, None),
    (True, "S1", "serial:S1"), (False, None, None), ("1", "S1", "serial:S1"), (1.0, "S1", "serial:S1"),   # not an int port
    (None, "ABC123", "serial:ABC123"), (None, "A" * 80, "serial:" + "A" * 80), (None, "A" * 81, None),
    (None, "has space", None), (None, "pipe|here", None), (None, "", None), (None, 5, None), (None, None, None),
])
def test_a_drive_gets_one_key_its_sata_port_else_its_serial_else_none(port, serial, want):
    assert slot_names.key_for(port, serial) == want


@pytest.mark.parametrize("raw", ["sata:1", "sata:9", "sata:10", "sata:32", "serial:ABC", "serial:" + "A" * 80])
def test_a_key_the_console_may_send_is_returned_as_it_is(raw):
    assert slot_names.parse_key(raw) == raw


@pytest.mark.parametrize("raw", ["sata:0", "sata:33", "sata:01", "sata:100", "sata:", "sata:a", "serial:", "serial:a b",
                                 "serial:" + "A" * 81, "ata:1", "", None, 5, ["sata:1"]])
def test_a_key_that_is_not_a_connection_is_refused_with_the_range_in_the_message(raw):
    with pytest.raises(ValueError, match=r"sata:1\.\.32"):
        slot_names.parse_key(raw)


def test_a_trailing_newline_is_not_part_of_a_key():
    for raw in ("sata:1\n", "serial:ABC\n"):
        with pytest.raises(ValueError):
            slot_names.parse_key(raw)


# --- resolving a drive to its name ---------------------------------------------------------------------------------------


NAMES = {"sata:1": "By port", "serial:S9": "By serial", "nvme:0000:01:00.0": "By PCI"}


def test_a_drive_is_named_by_its_port_or_by_its_serial_and_an_unnamed_one_has_none():
    assert slot_names.resolve(NAMES, 1, "whatever") == "By port"
    assert slot_names.resolve(NAMES, None, "S9") == "By serial"
    assert slot_names.resolve(NAMES, 2, "S9") is None                 # a port that is not named: the serial is not tried
    assert slot_names.resolve(NAMES, None, "S-OTHER") is None and slot_names.resolve(NAMES, None, None) is None


def test_an_nvme_drive_is_named_by_its_pci_slot_first_then_by_its_serial():
    assert slot_names.resolve(NAMES, None, "S9", "0000:01:00.0") == "By PCI"
    assert slot_names.resolve(NAMES, None, "S9", "0000:02:00.0") == "By serial"     # a PCI that is not named
    assert slot_names.resolve(NAMES, None, "S9", None) == "By serial"
    assert slot_names.resolve(NAMES, None, "S9", 7) == "By serial"                  # a PCI that is not text


def test_a_sata_drive_is_never_named_by_a_pci_address():
    assert slot_names.resolve(NAMES, 1, "S9", "0000:01:00.0") == "By port"
    assert slot_names.resolve({"nvme:0000:01:00.0": "By PCI"}, 5, None, "0000:01:00.0") is None


def test_the_journal_suffix_is_the_quoted_name_or_nothing():
    assert slot_names.journal_suffix("Disk 1") == ' name="Disk 1"'
    assert slot_names.journal_suffix(None) == "" and slot_names.journal_suffix("") == ""


# --- the names of a machine ----------------------------------------------------------------------------------------------


def test_the_names_of_a_machine_are_its_own_and_a_machine_without_names_has_none(conn):
    slot_names.set_name(conn, MAC, "sata:1", "Mine", "alice")
    assert slot_names.for_mac(conn, MAC) == {"sata:1": "Mine"}
    assert slot_names.for_mac(conn, OTHER) == {}
    assert slot_names.all_by_mac(conn) == {MAC: {"sata:1": "Mine"}}


def test_the_names_of_the_model_apply_to_a_machine_without_a_map_of_its_own(conn):
    model(conn, MAC, OTHER)
    assert slot_names.for_mac(conn, OTHER) == {"sata:1": "Model one", "sata:2": "Model two"}
    assert slot_names.all_by_mac(conn)[OTHER] == {"sata:1": "Model one", "sata:2": "Model two"}


def test_a_name_the_machine_gave_wins_over_the_models_and_the_rest_of_the_models_stays(conn):
    model(conn, MAC, OTHER)
    slot_names.set_name(conn, MAC, "sata:1", "Mine", "alice")
    want = {"sata:1": "Mine", "sata:2": "Model two"}
    assert slot_names.for_mac(conn, MAC) == want
    assert slot_names.all_by_mac(conn)[MAC] == want
    assert slot_names.for_mac(conn, OTHER) == {"sata:1": "Model one", "sata:2": "Model two"}     # the neighbour is not touched


def test_a_machine_with_a_map_of_its_own_does_not_inherit_the_models_names(conn):
    model(conn, MAC, OTHER)
    model_slots.save(conn, OTHER, "machine", ["sata:2"], {"sata:2": "Own"}, "sys")
    assert slot_names.for_mac(conn, OTHER) == {"sata:2": "Own"}
    assert slot_names.all_by_mac(conn)[OTHER] == {"sata:2": "Own"}


# --- the label of a drive for a journal line ---------------------------------------------------------------------------------


def test_the_label_of_a_drive_by_its_port_or_serial(conn):
    slot_names.set_name(conn, MAC, "sata:2", "Special", "alice")
    slot_names.set_name(conn, MAC, "serial:S9", "By serial", "alice")
    assert slot_names.label(conn, MAC, port=2) == "Special"
    assert slot_names.label(conn, MAC, serial="S9") == "By serial"
    assert slot_names.label(conn, MAC, port=3) is None and slot_names.label(conn, OTHER, port=2) is None


def test_a_progress_report_with_only_dev_finds_its_slot_from_the_last_hello(conn):
    slot_names.set_name(conn, MAC, "sata:2", "Special", "alice")
    slot_names.set_name(conn, MAC, "nvme:0000:01:00.0", "The NVMe", "alice")
    hello_disks(conn, MAC, [{"dev": "sda", "port": 1, "serial": "A1"}, {"dev": "sdb", "port": 2, "serial": "A2"},
                            {"dev": "nvme0n1", "serial": "N1", "pci": "0000:01:00.0"}])
    assert slot_names.label(conn, MAC, dev="sdb") == "Special"        # not "disk 2 by the letter": by the port it reported
    assert slot_names.label(conn, MAC, dev="sda") is None             # sata:1 is not named
    assert slot_names.label(conn, MAC, dev="nvme0n1") == "The NVMe"   # and the PCI slot of an NVMe


def test_a_dev_the_machine_never_reported_has_no_label_and_not_a_guess(conn):
    slot_names.set_name(conn, MAC, "sata:1", "One", "alice")
    hello_disks(conn, MAC, [{"dev": "sda", "port": 1, "serial": "A1"}])
    assert slot_names.label(conn, MAC, dev="sdz") is None


@pytest.mark.parametrize("stored", [None, "", "not json"])
def test_a_machine_whose_last_hello_cannot_be_read_has_no_label_and_no_exception(conn, stored):
    slot_names.set_name(conn, MAC, "sata:1", "One", "alice")
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?,?)", (MAC, stored))
    assert slot_names.label(conn, MAC, dev="sda") is None


def test_the_dev_is_ignored_when_the_report_carries_the_port_or_the_serial(conn):
    slot_names.set_name(conn, MAC, "sata:1", "One", "alice")
    hello_disks(conn, MAC, [{"dev": "sda", "port": 2, "serial": "A2"}])
    assert slot_names.label(conn, MAC, port=1, dev="sda") == "One"
    assert slot_names.label(conn, MAC, serial=None, port=1, dev="sda") == "One"


# --- writing ------------------------------------------------------------------------------------------------------------------


def test_a_name_for_a_machine_nobody_registered_is_refused_and_nothing_is_written(conn):
    with pytest.raises(LookupError):
        slot_names.set_name(conn, "aa:aa:aa:aa:aa:aa", "sata:1", "x", "alice")
    assert conn.execute("SELECT COUNT(*) FROM machine_slot_names").fetchone()[0] == 0


def test_setting_a_name_again_replaces_the_name_and_who_set_it_and_keeps_one_row(conn):
    slot_names.set_name(conn, MAC, "sata:1", "First", "alice")
    first = dict(conn.execute("SELECT * FROM machine_slot_names").fetchone())
    slot_names.set_name(conn, MAC, "sata:1", "Second", "bob")
    rows = [dict(r) for r in conn.execute("SELECT * FROM machine_slot_names")]
    assert len(rows) == 1 and rows[0]["name"] == "Second" and rows[0]["set_by"] == "bob"
    assert first["name"] == "First" and first["set_by"] == "alice"


def test_none_deletes_that_slots_name_only_and_deleting_a_name_that_is_not_there_is_silent(conn):
    slot_names.set_name(conn, MAC, "sata:1", "One", "alice")
    slot_names.set_name(conn, MAC, "sata:2", "Two", "alice")
    slot_names.set_name(conn, OTHER, "sata:1", "Other one", "alice")
    slot_names.set_name(conn, MAC, "sata:1", None, "alice")
    slot_names.set_name(conn, MAC, "sata:7", None, "alice")
    assert slot_names.all_by_mac(conn) == {MAC: {"sata:2": "Two"}, OTHER: {"sata:1": "Other one"}}


def test_the_names_of_a_machine_come_back_in_slot_order(conn):
    for key, name in (("sata:3", "C"), ("sata:1", "A"), ("sata:2", "B")):
        slot_names.set_name(conn, MAC, key, name, "alice")
    assert list(slot_names.for_mac(conn, MAC)) == ["sata:1", "sata:2", "sata:3"]


def test_a_drive_with_no_key_is_never_looked_up_even_in_a_map_that_carries_a_none_key():
    assert slot_names.resolve({None: "ghost"}, None, None) is None
