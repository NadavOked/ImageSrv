"""#2219 (part 1) -- the server reads which ImageSrv is on the stick, read-only, and says how it stands.

"Update the stick from the server" starts with knowing what is on it. The stick's software is on its
boot partition (IMGSRV_USB, ``imagesrv-usb.json``); what the operator set is on the data partition.

What is held here:

* the version is read from the boot partition mounted **read-only** -- there is no way to open it for
  writing -- and looking at the page leaves both partitions byte for byte as they were;
* "not read" is never "the same version" (principle 5): no manifest, a manifest that is not an object,
  no version in it, a server that does not know its own version, a stick with two boot partitions --
  each is ``unread`` with its reason;
* a stick of another version is named with both versions (#2862), and **every stick built so far
  (format 1) is not updatable in place**: it is told to be written again. Only ``"format": 2`` is;
* the page's answer for a stick the tests inject never mounts anything on this host.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from server.usbstick import device, slots, software
from test_usb_stick_device_1920 import Calls, disk, internal, part, stick_disk, tree

SERVER = "v0.94.0"


# --- judge: how the stick stands ------------------------------------------------------------------------

@pytest.mark.parametrize("stick,state", [
    ("v0.94.0", "same"), ("v0.93.0", "older"), ("v0.93.9", "older"), ("v0.95.0", "newer"), ("v1.0.0", "newer"),
    ("v0.94.0-3-g0e11e46b", "other_build"), ("v0.93.0-3-g0e11e46b", "older"), ("v0.100.0", "newer"),   # 100 > 94: numbers, not text
])
def test_the_stick_is_same_older_newer_or_another_build_of_the_servers_release(stick, state):
    got = software.judge({"version": stick}, SERVER)
    assert (got.state, got.stick_version, got.server_version, got.format) == (state, stick, SERVER, 1)
    if state == "same":
        assert got.reason == "" and not got.updatable
    else:
        assert stick in got.reason and SERVER in got.reason, got.reason     # both versions, by name (#2862)


@pytest.mark.parametrize("manifest,server,why", [
    ({}, SERVER, "אין גרסה תקינה"),
    ({"version": 93}, SERVER, "אין גרסה תקינה"),
    ({"version": "v0.93.0; rm -rf /"}, SERVER, "אין גרסה תקינה"),
    ({"version": "v0.93.0"}, "", "אינו יודע את הגרסה של עצמו"),
    ({"version": "0e11e46b"}, SERVER, "אינה תג גרסה"),               # a bare hash orders nothing
    ({"version": "v0.93.0"}, "unknown", "אינה תג גרסה"),
    ({"version": "v0.93.0", "format": 3}, SERVER, "אינו מוכר לשרת הזה"),
    ({"version": "v0.93.0", "format": True}, SERVER, "אינו מוכר לשרת הזה"),
    ({"version": "v0.93.0", "format": "2"}, SERVER, "אינו מוכר לשרת הזה"),
])
def test_what_cannot_be_told_is_unread_with_its_reason_never_the_same_version(manifest, server, why):
    got = software.judge(manifest, server)
    assert got.state == "unread" and not got.updatable and why in got.reason, got


def test_a_format_one_stick_of_another_version_is_named_and_told_to_be_written_again():
    got = software.judge({"version": "v0.93.0"}, SERVER)                  # no "format": every stick so far
    assert got.format == 1 and got.state == "older" and not got.updatable
    assert "פורמט ישן" in got.reason and "צרבו אותו מחדש" in got.reason


def _slot(name: str, version: str, seq: int) -> slots.Slot:
    return slots.Slot(name, version, seq, (("vmlinuz", "0" * 64, 1), ("initrd.img", "1" * 64, 1)))


def _layout(pointing: dict[str, str], a: str | None, b: str | None) -> slots.Layout:
    return slots.Layout({ld: 9 + i for i, ld in enumerate(pointing)}, pointing,
                        {"a": _slot("a", a, 1) if a else None, "b": _slot("b", b, 2) if b else None})


def test_only_a_format_two_stick_of_another_version_is_updatable():
    two = {"version": "v0.90.0", "format": 2}            # what the stick was first written with, for ever
    got = software.judge(two, SERVER, _layout({"grub": "b", "syslinux": "b"}, "v0.90.0", "v0.93.0"))
    assert (got.state, got.stick_version, got.updatable) == ("older", "v0.93.0", True), got
    assert "פורמט ישן" not in got.reason
    same = software.judge(two, SERVER, _layout({"grub": "b"}, "v0.90.0", SERVER))
    assert (same.state, same.stick_version, same.updatable) == ("same", SERVER, False), same   # nothing to update


def test_a_format_two_stick_whose_slots_were_not_read_is_unread_not_the_version_of_its_manifest():
    """The manifest's version is the build's. Taking it for the booted one would call an updated stick old."""
    got = software.judge({"version": SERVER, "format": 2}, SERVER)
    assert got.state == "unread" and not got.updatable and "לא נקראו" in got.reason, got
    unfinished = software.judge({"version": SERVER, "format": 2}, SERVER, _layout({"grub": "b"}, SERVER, None))
    assert unfinished.state == "unread" and unfinished.stick_version is None and "אינה שלמה" in unfinished.reason, unfinished


def test_pointers_that_disagree_are_split_with_both_versions_named():
    got = software.judge({"version": "v0.90.0", "format": 2}, SERVER,
                         _layout({"grub": "b", "syslinux": "a"}, "v0.93.0", SERVER))
    assert (got.state, got.stick_version, got.updatable) == ("split", None, True), got
    assert "v0.93.0" in got.reason and SERVER in got.reason, got.reason


def test_the_install_partitions_version_is_carried_as_it_is_on_the_stick():
    got = software.judge({"version": SERVER, "install": {"tag": "v0.93.0", "release": True}}, SERVER)
    assert got.install_tag == "v0.93.0"                    # #2062: the ISO on partition 3 is another release's
    assert software.judge({"version": SERVER, "install": None}, SERVER).install_tag is None
    assert software.judge({"version": SERVER, "install": "v0.93.0"}, SERVER).install_tag is None


# --- read: the manifest on the mounted partition ---------------------------------------------------------

@pytest.mark.parametrize("content,why", [
    (None, "אין imagesrv-usb.json"), (b"{not json", "אינו JSON תקין"), (b"[1, 2]", "אינו אובייקט JSON"),
    (b"\xff\xfe\x00", "אינו JSON תקין"), (b" " * (software.MAX_MANIFEST + 1), "גדול מ-"),
], ids=["missing", "not-json", "a-list", "not-utf8", "too-big"])
def test_a_manifest_that_is_not_one_is_an_error_by_name(tmp_path, content, why):
    if content is not None:
        (tmp_path / software.MANIFEST).write_bytes(content)
    with pytest.raises(software.SoftwareError) as exc:
        software.read(tmp_path)
    assert why in str(exc.value)


def test_a_directory_in_place_of_the_manifest_is_not_read(tmp_path):
    (tmp_path / software.MANIFEST).mkdir()
    with pytest.raises(software.SoftwareError):
        software.read(tmp_path)


# --- the device: which partition, and only read-only ---------------------------------------------------------

def test_the_boot_partition_is_the_one_fat_imgsrv_usb_of_the_sticks_disk():
    got = device.classify(tree(stick_disk()), {"/dev/sdb1": "/dev/disk/by-id/usb-X-part1"})
    assert got.stick.boot_partition == "/dev/sdb1" and got.stick.boot_by_id == "/dev/disk/by-id/usb-X-part1"
    assert got.stick.partition == "/dev/sdb2"                              # the data partition is still the stick's


def test_two_boot_partitions_or_one_that_is_not_fat_is_no_boot_partition():
    d = stick_disk()
    d["children"].append(part("sdb3", "IMGSRV_USB"))
    assert device.classify(tree(d)).stick.boot_partition == ""
    e = stick_disk()
    e["children"][0]["fstype"] = "ext4"
    assert device.classify(tree(e)).stick.boot_partition == ""


@pytest.fixture()
def not_mounted(monkeypatch):
    monkeypatch.setattr(device.sl, "is_mounted", lambda target: False)


def connected():
    return device.classify(tree(stick_disk()))


def test_the_boot_partition_is_mounted_read_only_and_unmounted(not_mounted):
    c = Calls(connected())
    with device.open_boot(connected().stick, scanner=c.scan, mount=c.mount, umount=c.umount) as root:
        assert Path(root) == Path(device.MOUNT_POINT)
    assert c.log[0][:3] == ("mount", "vfat", "/dev/sdb1")
    opts = c.log[0][4].split(",")
    assert "ro" in opts and "rw" not in opts and "noexec" in opts
    assert c.log[-1] == ("umount", device.MOUNT_POINT)


def test_the_boot_partition_cannot_be_opened_for_writing(not_mounted):
    c = Calls(connected())
    with pytest.raises(device.StickError) as exc:
        with device.open_stick(connected().stick, write=True, which="boot", scanner=c.scan, mount=c.mount, umount=c.umount):
            pass
    assert "לקריאה בלבד" in str(exc.value) and c.log == []                 # refused before any mount


def test_a_stick_without_one_boot_partition_is_not_mounted_at_all(not_mounted):
    d = stick_disk()
    d["children"].append(part("sdb3", "IMGSRV_USB"))
    scan = device.classify(tree(d))
    c = Calls(scan)
    with pytest.raises(device.StickError) as exc:
        with device.open_boot(scan.stick, scanner=c.scan, mount=c.mount, umount=c.umount):
            pass
    assert "IMGSRV_USB" in str(exc.value) and c.log == []


def test_an_unknown_partition_name_is_refused(not_mounted):
    c = Calls(connected())
    with pytest.raises(device.StickError):
        with device.open_stick(connected().stick, which="install", scanner=c.scan, mount=c.mount, umount=c.umount):
            pass
    assert c.log == []


# --- the update's two ways into the software partition (part 2) ------------------------------------------

def test_only_open_slots_mounts_the_boot_partition_read_write_and_unmounts(not_mounted):
    c = Calls(connected())
    with device.open_slots(connected().stick, scanner=c.scan, mount=c.mount, umount=c.umount) as root:
        assert Path(root) == Path(device.MOUNT_POINT)
    assert c.log[0][:3] == ("mount", "vfat", "/dev/sdb1")                  # the software partition, never the data one
    opts = c.log[0][4].split(",")
    assert "rw" in opts and "ro" not in opts and "noexec" in opts and "nosuid" in opts
    assert c.log[-1] == ("umount", device.MOUNT_POINT)


def test_the_sector_hooks_reach_only_the_boot_partition_of_the_stick_that_was_shown(monkeypatch):
    seen = []
    monkeypatch.setattr(device, "read_sector_of", lambda path, sector: seen.append(("r", path, sector)) or b"x" * 512)
    monkeypatch.setattr(device, "write_sector_of", lambda path, sector, data: seen.append(("w", path, sector, len(data))))
    c = Calls(connected())
    device.read_boot_sector(connected().stick, 4957, scanner=c.scan)
    device.write_boot_sector(connected().stick, 4957, b"y" * 512, scanner=c.scan)
    assert seen == [("r", "/dev/sdb1", 4957), ("w", "/dev/sdb1", 4957, 512)], seen
    other = Calls(device.classify(tree(stick_disk(serial="ANOTHER-STICK"))))   # another stick was plugged in since
    with pytest.raises(device.StickError, match="אינו זה שהוצג"):
        device.write_boot_sector(connected().stick, 4957, b"y" * 512, scanner=other.scan)
    gone = Calls(device.Scan(device.NONE))
    with pytest.raises(device.StickError):
        device.read_boot_sector(connected().stick, 4957, scanner=gone.scan)
    assert len(seen) == 2, seen                                              # neither reached the device


# --- the two old sticks, against a server that knows one (#2862) -----------------------------------------

def iso_stick(name: str = "sdc") -> dict:
    """The old second stick: the server's install ISO written whole to a stick (no IMGSRV_DATA on it)."""
    return disk(name, serial="ISO-STICK-0001", fstype="iso9660", label="IMAGESRV_INSTALL", children=[
        part(f"{name}1", "IMAGESRV_INSTALL", fstype="iso9660", uuid="2026-11-12-09-55-00-00"),
        part(f"{name}2", "", fstype="vfat", uuid="AAAA-0001")])


def test_the_old_install_stick_is_not_a_clone_stick_alone_or_beside_one():
    alone = device.classify(tree(internal(), iso_stick()))
    assert alone.state == device.NONE and alone.stick is None, (alone.state, alone.reason)   # nothing to sync, nothing to update
    both = device.classify(tree(internal(), iso_stick("sdc"), stick_disk("sdb")))
    assert both.state == device.CONNECTED and both.stick.device_id == "usb-0123456789AB", (both.state, both.reason)
    assert both.stick.boot_partition == "/dev/sdb1" and both.notes == []                     # not ambiguous, and no note about the ISO


def test_two_clone_sticks_of_any_format_are_ambiguous_and_neither_is_opened():
    two = device.classify(tree(stick_disk("sdb"), stick_disk("sdc", serial="OTHER-STICK")))
    assert two.state == device.AMBIGUOUS and two.stick is None, (two.state, two.reason)
