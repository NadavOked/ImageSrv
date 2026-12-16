"""#5623 -- a wwid that is not libata's layout and is longer than the GUI's serial field keeps its END on the disk screen.

The GUI's serial field holds 47 bytes (``install_state.h``: ``char serial[48]``, filled by ``snprintf``), so a longer value is cut
from the END -- and the end is where one disk of a model differs from the next (#5617 did this for ``t10.ATA`` only, by reading
libata's fixed layout). Any other long value -- a ``t10.`` of a SCSI/SAS controller, a vendor wwid, a long ``device/serial`` --
is not read for a layout (principle 5: an unread shape is not guessed at); it keeps its tail after ``...``, and ``disk_serial``
(what the agent and the server key on) is not touched.

**No real wwid of this kind exists yet** (the issue says so: none from the lab or a real disk). The values below are invented, of
the two shapes the issue names (``t10.VMware, ...`` and a controller's ``t10.``) and one plain long string: they differ only at
the very end, as three disks of one model do. What this test proves is the cut of the display value, not that such a disk
appears at the college.
"""
from __future__ import annotations

import pytest

from test_installer_disk_identity_3051 import SATA, _inventory, _machine, _wired
from test_installer_engine import LINUX_ONLY
from test_installer_t10_serial_5617 import _serial_of

LIMIT = 47   # bytes: native-gui InstallDisk.serial is char[48]

FRONT = "t10.VMware, VMware Virtual S".ljust(40, "_")
LONG = [FRONT + "6000c29d1e2f4a5b-A1", FRONT + "6000c29d1e2f4a5b-A2", FRONT + "6000c29d1e2f4a5b-B7"]
CONTROLLER = ["t10.LSI     Logical Volume  " + "0000000000" * 2 + tail for tail in ("-L0001", "-L0002", "-L0003")]
PLAIN = ["x" * 60 + tail for tail in ("-S-0001", "-S-0002", "-S-0003")]


def _shown(tmp_path, wwid: str, serial: str | None = None) -> str | None:
    box = _machine(tmp_path)
    _wired(box, SATA, serial)
    if wwid is not None:
        (box["root"] / "sys" / "devices" / SATA / "wwid").write_text(wwid + "\n", newline="\n")
    return _serial_of(_inventory(box, tmp_path))


def test_the_fixtures_are_what_they_say():
    for group in (LONG, CONTROLLER, PLAIN):
        assert all(len(w) > LIMIT and not w.startswith("t10.ATA") for w in group), group
        assert len({w[:-8] for w in group}) == 1, "the three differ only at the end"


@LINUX_ONLY
@pytest.mark.parametrize("group", [LONG, CONTROLLER, PLAIN], ids=["vmware", "controller", "plain"])
def test_three_long_wwids_that_differ_only_at_the_end_show_three_different_serials(tmp_path, group):
    shown = []
    for i, wwid in enumerate(group):
        sub = tmp_path / f"d{i}"
        sub.mkdir()
        shown.append(_shown(sub, wwid))
    assert all(s and len(s.encode()) <= LIMIT for s in shown), shown
    assert len(set(shown)) == 3, shown
    for s, wwid in zip(shown, group):
        assert s.startswith("...") and wwid.endswith(s[3:]), (s, wwid)


@LINUX_ONLY
def test_a_value_of_exactly_the_limit_is_untouched_and_one_more_byte_keeps_its_tail(tmp_path):
    exact, over = "n" * 46 + "1", "n" * 47 + "2"
    assert len(exact) == LIMIT and len(over) == LIMIT + 1
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert _shown(a, exact) == exact
    assert _shown(b, over) == "..." + over[-44:]


@LINUX_ONLY
def test_the_disks_own_long_serial_keeps_its_tail_too(tmp_path):
    own = "SERIAL-" + "0123456789" * 6 + "-LAST"
    shown = _shown(tmp_path, "naa.5002538d42a58a2c", own)
    assert shown == "..." + own[-44:] and shown.endswith("-LAST")
