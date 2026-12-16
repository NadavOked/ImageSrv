"""#5617 -- three SATA disks of one model, told apart by the serial the installer shows.

A SATA disk with no ``device/serial`` has only its wwid, and libata writes that in a fixed layout: ``t10.`` + vendor (8:
``ATA`` and five spaces) + model (40, padded with spaces) + serial. The installer's inventory (``disk_serial_field``) sent the
whole string, ~65 characters, and the GUI's serial field holds 47: the cut took the end, and the end is the only part that
differs between disks of one model. Three QEMU disks of the lab (``VMLAB-B-C1-S1`` ...) all showed ``SN t10.ATA`` and
the model.

The wwid values below are the real ones, from the lab's clone runs of 15-16/12 (journals and agent logs of the APS cloner and
of the VM lab's three-disk cloners); the padding is the kernel's, not typed by hand. The inventory is read through the real
installer engine (``--inventory``), so ``disk_serial`` and ``disk_serial_field`` are the real ones.
"""
from __future__ import annotations

import pytest

from test_installer_disk_identity_3051 import SATA, _inventory, _machine, _wired
from test_installer_engine import LINUX_ONLY

APS = "t10.ATA     APS-SL3N-512                            SICSD40302WL"
QEMU = "t10.ATA     QEMU HARDDISK                           "
REAL = [(QEMU + "VMLAB-B-C1-S1", "VMLAB-B-C1-S1"), (QEMU + "VMLAB-B-C1-S2", "VMLAB-B-C1-S2"),
        (APS, "SICSD40302WL")]


def _line(tmp_path, wwid: str | None, serial: str | None = None) -> str:
    box = _machine(tmp_path)
    _wired(box, SATA, serial)
    if wwid is not None:
        (box["root"] / "sys" / "devices" / SATA / "wwid").write_text(wwid + "\n", newline="\n")
    return _inventory(box, tmp_path)


def _serial_of(line: str) -> str | None:
    fields = dict(f.split("=", 1) for f in line.split("|")[1:] if "=" in f)
    return fields.get("serial")


def test_the_fixture_is_the_kernels_layout():
    for wwid, serial in REAL:
        assert wwid.startswith("t10.ATA     ") and wwid[52:] == serial and len(wwid) > 47, wwid


@LINUX_ONLY
@pytest.mark.parametrize(("wwid", "serial"), REAL)
def test_a_t10_ata_wwid_gives_its_own_serial(tmp_path, wwid, serial):
    assert _serial_of(_line(tmp_path, wwid)) == serial


@LINUX_ONLY
def test_three_disks_of_one_model_show_three_different_serials(tmp_path):
    shown = []
    for i, (wwid, _) in enumerate(REAL):
        sub = tmp_path / f"m{i}"
        sub.mkdir()
        shown.append(_serial_of(_line(sub, wwid)))
    assert len(set(shown)) == 3 and all(s and len(s) < 47 for s in shown), shown


@LINUX_ONLY
def test_a_model_of_the_full_forty_characters_has_its_serial_too(tmp_path):
    model = "WDC WD10EZEX-00BN5A0 0123456789ABCDEFGHIJ"[:40]
    assert len(model) == 40
    assert _serial_of(_line(tmp_path, "t10.ATA     " + model + "WD-WCC3F7XXXXXX")) == "WD-WCC3F7XXXXXX"


@LINUX_ONLY
@pytest.mark.parametrize("wwid", [QEMU.rstrip(), "t10.ATA     " + "QEMU HARDDISK".ljust(40)])
def test_a_wwid_with_no_serial_after_the_model_has_no_serial_field(tmp_path, wwid):
    assert _serial_of(_line(tmp_path, wwid)) is None


@LINUX_ONLY
@pytest.mark.parametrize("wwid", [
    "t10.ATA APS-SL3N-512 SICSD40302WL",        # not libata's layout: not read, not guessed at
    "naa.5002538d42a58a2c",                     # a number: shown as it is
    "eui.0025388b01234567",
])
def test_any_other_wwid_is_shown_as_it_was(tmp_path, wwid):
    assert _serial_of(_line(tmp_path, wwid)) == wwid


@LINUX_ONLY
def test_the_disks_own_serial_still_wins_over_the_wwid(tmp_path):
    assert _serial_of(_line(tmp_path, APS, "NV0001")) == "NV0001"
