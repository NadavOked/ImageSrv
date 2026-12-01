"""#3555: the util of a drawer in the wave's FIRST pass alone (`util_first_max`).

The rate the server learns for a drive is the first pass's goodput. `util_max` is the peak over the whole wave, and the
HTTP catch-up after the first pass keeps every drive busy -- so it passes 90% even when the drive waited for the sender
in the first pass. The first pass's own util is the evidence the server can tell the two apart with.
"""
from test_wave_senses_3041 import LOADED, _unit, needs_bash


@needs_bash
def test_the_first_pass_util_is_its_own_number(tmp_path):
    got = _unit(tmp_path, LOADED)
    assert got["w1"]["disks"]["sda"]["util_first_max"] == 80


@needs_bash
def test_a_busy_later_pass_does_not_raise_the_first_pass_util(tmp_path):
    got = _unit(tmp_path, LOADED + r'''
pass
up 111; cpus "178 0 80 880 55 2 5 0" "100 0 0 1100 0 0 0 0"; netrx 7000 2000
nodisks; disk sda 210 1310 1 15000
tick; show w2
''')
    sda = got["w2"]["disks"]["sda"]
    assert sda["util_max"] > 80, "the second pass was busier than the first"
    assert sda["util_first_max"] == 80, sda


@needs_bash
def test_a_drawer_with_no_first_pass_reading_says_null_not_zero(tmp_path):
    got = _unit(tmp_path, LOADED.replace("nodisks; disk sda 200 1300 12 9400; missed 9; nobuf 4",
                                         "nodisks; missed 9; nobuf 4"))
    assert got["w1"]["disks"]["sda"] is None
