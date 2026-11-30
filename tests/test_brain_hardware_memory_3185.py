"""#3185 (section 5): the hardware of a machine is kept for ever, in summary.

`agent/firmware_image.py` keeps the last ``KEEP`` firmware images of a MAC (SATA controller mode, boot mode, Secure Boot,
BIOS). What falls out of that window used to be deleted; now it is summed into ``brain_memory`` (``machine/<mac>``, source
``fw_snapshots``): how many images were AHCI / IDE / RAID and UEFI / BIOS, and the last word of each field. A field that was
not reported is counted as none of its values (principle 5: "not read" is not "IDE").
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.agent import firmware_image
from server.brain import memory

MAC = "aa:00:00:00:00:01"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "hw.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def hello(mode=None, boot=None, bios="1.0"):
    body: dict = {"bios": {"version": bios, "date": "01/01/2020", "vendor": "V"}}
    if mode:
        body["sata_mode"] = mode
    if boot:
        body["firmware"] = boot
    return body


def summary(conn):
    return memory.summary(conn, "machine", MAC).get("fw_snapshots") or {"rows": 0, "num": {}, "text": {}}


def test_images_that_leave_the_window_are_summed_by_mode_and_nothing_is_lost(conn, monkeypatch):
    monkeypatch.setattr(firmware_image, "KEEP", 3)
    modes = ["ide", "ide", "ahci", "ahci", "ahci", "raid"]           # 6 images, 3 stay
    for n, mode in enumerate(modes):
        firmware_image.record(conn, MAC, hello(mode, "uefi" if n % 2 else "bios", bios=f"1.{n}"))
    kept = conn.execute("SELECT COUNT(*) FROM fw_snapshots WHERE mac = ?", (MAC,)).fetchone()[0]
    got = summary(conn)
    assert kept == 3 and got["rows"] == 3                             # what left + what stayed = what came in
    assert got["num"]["fw_images"]["sum"] == 3
    assert (got["num"]["fw_sata_ide"]["sum"], got["num"]["fw_sata_ahci"]["sum"]) == (2, 1)    # modes of the first three images
    assert got["num"]["fw_boot_uefi"]["sum"] == 1 and got["num"]["fw_boot_bios"]["sum"] == 2
    assert got["text"]["sata_mode"]["value"] == "ahci" and got["text"]["bios_version"]["value"] == "1.2"


def test_a_field_that_was_not_reported_is_counted_as_none_of_its_values(conn):
    """Principle 5: an image with no ``sata_mode`` is not IDE and not "not AHCI" -- it is not in the mode counts at all."""
    for snap in ({"boot": "uefi"}, {"sata_mode": "ide", "boot": "bios", "secure_boot": True}):
        conn.execute("INSERT INTO fw_snapshots (mac, at, snap_json) VALUES (?, '2026-01-01T00:00:00+00:00', ?)",
                     (MAC, json.dumps(snap)))
    conn.commit()
    memory.fold(conn, "fw_snapshots", "DELETE FROM fw_snapshots WHERE mac = ?", (MAC,))
    conn.commit()
    got = summary(conn)
    assert got["num"]["fw_images"]["n"] == 2
    assert got["num"]["fw_sata_ide"]["n"] == 1 and got["num"]["fw_sata_ahci"]["n"] == 1     # only the image that reported a mode
    assert got["num"]["fw_secure_boot"]["n"] == 1 and got["num"]["fw_boot_uefi"]["n"] == 2


def test_an_unreadable_summary_does_not_fail_the_hello_and_keeps_the_rows(conn, monkeypatch):
    monkeypatch.setattr(firmware_image, "KEEP", 1)
    firmware_image.record(conn, MAC, hello("ide", "bios", bios="1.0"))
    firmware_image.record(conn, MAC, hello("ahci", "bios", bios="1.1"))       # folds image 1
    conn.execute("UPDATE brain_memory SET stats_json = 'garbage' WHERE kind = 'machine' AND source = 'fw_snapshots'")
    conn.commit()
    firmware_image.record(conn, MAC, hello("raid", "bios", bios="1.2"))       # must not raise
    assert conn.execute("SELECT COUNT(*) FROM fw_snapshots WHERE mac = ?", (MAC,)).fetchone()[0] == 2
