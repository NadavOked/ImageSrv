"""#5147 -- the branches of `lvm_gate` that `test_lvm_gate_3627.py` cannot tell apart (a mutation sweep).

`lvm_gate` decides a refusal code from two inputs, the segment type and the first letter of the `lv_attr`.
`test_lvm_gate_3627.py` always hands it a segment type and an attr that agree, so deleting either half of a
pair (the segtype arm, or the attr arm) changes nothing it can see: the other half answers for it.
Of 34 single-line mutations of `agent/lib/lvm/lvmgate.sh`, 15 survived it (measured 10/12, WSL, one mutation at a time).
These tests give each half its own input, and give the column padding of `lvs --aligned` an input too.

Breaks when: a refusal depends on only one of segtype / attr, a padded listing is read as a different volume,
or one of the arms is deleted.
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_agent import BASH
from test_lvm_gate_3627 import ROCKY_LVS, ROCKY_PVS, gate

pytestmark = requires_native(("bash", BASH))

NEUTRAL_ATTR = "-wi-a-----"      # an attr whose first letter names nothing: only the segtype can decide


@pytest.mark.parametrize("seg,code", [
    ("thin-pool", "lvm-thin"),
    ("thin", "lvm-thin"),
    ("raid1", "lvm-raid"),
    ("raid10", "lvm-raid"),
    ("mirror", "lvm-mirror"),
    ("snapshot", "lvm-snapshot"),
    ("cache", "lvm-cache"),
    ("cache-pool", "lvm-cache"),
    ("writecache", "lvm-cache"),
])
def test_the_segment_type_alone_names_the_refusal(seg, code):
    rc, out = gate(ROCKY_LVS + f"  rl|odd|{NEUTRAL_ATTR}|{seg}\n", ROCKY_PVS)
    assert rc == 1
    assert out == [f"refuse|{code}|rl/odd"]


@pytest.mark.parametrize("attr,code", [
    ("twi-a-tz--", "lvm-thin"),
    ("Vwi-a-tz--", "lvm-thin"),
    ("rwi-a-r---", "lvm-raid"),
    ("Rwi-a-r---", "lvm-raid"),
    ("mwi-a-m---", "lvm-mirror"),
    ("Mwi-a-m---", "lvm-mirror"),
    ("Cwi-a-C---", "lvm-cache"),
])
def test_the_attr_alone_names_the_refusal_when_the_segment_type_says_linear(attr, code):
    rc, out = gate(ROCKY_LVS + f"  rl|odd|{attr}|linear\n", ROCKY_PVS)
    assert rc == 1
    assert out == [f"refuse|{code}|rl/odd"]


def test_padded_columns_are_read_as_the_same_volumes():
    """`lvs --aligned` pads every column with spaces; the gate strips them before it splits."""
    padded_lvs = "  rl | root | -wi-ao---- | linear \n  rl | swap | -wi-ao---- | linear \n"
    padded_pvs = "  rl | /dev/sda3 | 1 \n"
    assert gate(padded_lvs, padded_pvs) == (0, [])


def test_padded_columns_name_the_volume_without_the_padding():
    rc, out = gate(ROCKY_LVS + "  rl | odd | twi-a-tz-- | thin-pool \n", "  rl | /dev/sda3 | 0 \n")
    assert rc == 1
    assert out == ["refuse|lvm-thin|rl/odd", "refuse|lvm-mda-count|/dev/sda3"]
