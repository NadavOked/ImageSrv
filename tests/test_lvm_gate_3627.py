"""#3627 (part 3, first slice) -- the LVM structures capture refuses, by name.

`lvm_gate` reads the text of `lvs` and `pvs` and answers: ok (0), refused with a named code per
reason (1), or could not decide (2). Thin pools, RAID, mirrors, snapshots, cache, a VG on two PVs
and a PV without exactly one metadata area are refused before the first byte; an empty listing is
"unknown", never "ok" (principle 5). Not wired into capture: the LVM2_member refusal in
capturegate.sh stays until the restore part.

Breaks when: a structure that is out of scope is let through, a plain Rocky layout (rl/root xfs +
swap on one PV) is refused, or an empty listing answers 0.
"""

from __future__ import annotations

import subprocess

import pytest

from native import requires_native
from test_agent import AGENT, BASH

pytestmark = requires_native(("bash", BASH))

LIB = AGENT / "lib" / "lvm" / "lvmgate.sh"

ROCKY_LVS = "  rl|root|-wi-ao----|linear\n  rl|swap|-wi-ao----|linear\n"
ROCKY_PVS = "  rl|/dev/sda3|1\n"


def gate(lvs: str, pvs: str):
    script = f'. "{LIB.as_posix()}"; lvm_gate "$1" "$2"'
    done = subprocess.run([BASH, "-c", script, "x", lvs, pvs], capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL)
    return done.returncode, done.stdout.splitlines()


def test_the_plain_rocky_layout_passes():
    assert gate(ROCKY_LVS, ROCKY_PVS) == (0, [])


@pytest.mark.parametrize("seg,attr,code", [
    ("thin-pool", "twi-a-tz--", "lvm-thin"),
    ("thin", "Vwi-a-tz--", "lvm-thin"),
    ("raid1", "rwi-a-r---", "lvm-raid"),
    ("mirror", "mwi-a-m---", "lvm-mirror"),
    ("linear", "swi-a-s---", "lvm-snapshot"),        # the attr alone: a snapshot's segtype is linear
    ("linear", "owi-a-s---", "lvm-snapshot"),        # its origin
    ("cache", "Cwi-a-C---", "lvm-cache"),
    ("vdo", "vwi-a-v---", "lvm-special"),
])
def test_each_structure_out_of_scope_is_refused_by_its_own_code(seg, attr, code):
    rc, out = gate(ROCKY_LVS + f"  rl|odd|{attr}|{seg}\n", ROCKY_PVS)
    assert rc == 1
    assert out == [f"refuse|{code}|rl/odd"]


def test_a_vg_on_two_pvs_is_refused_once_by_vg_name():
    rc, out = gate(ROCKY_LVS, "  rl|/dev/sda3|1\n  rl|/dev/sdb1|1\n")
    assert (rc, out) == (1, ["refuse|lvm-vg-multi-pv|rl"])


def test_a_pv_without_exactly_one_metadata_area_is_refused():
    assert gate(ROCKY_LVS, "  rl|/dev/sda3|0\n") == (1, ["refuse|lvm-mda-count|/dev/sda3"])
    assert gate(ROCKY_LVS, "  rl|/dev/sda3|2\n")[1] == ["refuse|lvm-mda-count|/dev/sda3"]
    assert gate(ROCKY_LVS, "  rl|/dev/sda3|\n")[0] == 1                      # an unread count is not "1"


@pytest.mark.parametrize("lvs,pvs", [("", ROCKY_PVS), (ROCKY_LVS, ""), ("", "")])
def test_an_empty_listing_is_unknown_not_ok(lvs, pvs):
    rc, out = gate(lvs, pvs)
    assert rc == 2 and out and out[0].startswith("unknown|")


def test_every_reason_is_listed_not_only_the_first():
    rc, out = gate(ROCKY_LVS + "  rl|t|twi-a-tz--|thin-pool\n", "  rl|/dev/sda3|1\n  rl|/dev/sdb1|0\n")
    assert rc == 1
    assert out == ["refuse|lvm-thin|rl/t", "refuse|lvm-vg-multi-pv|rl", "refuse|lvm-mda-count|/dev/sdb1"]
