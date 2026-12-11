"""#5141 -- a local clone of a disk with an LVM physical volume copies the PV raw (Nadav 22/10, #2017: "never worse than dd"),
and the screen's note says so by name: "LVM", raw, and that the root LV is not grown. Until now it was the generic line
"the filesystem LVM2_member is not supported in smart copy", which does not tell the operator that a bigger target keeps its
root LV at the old size.

Breaks when: `lc_raw_why` loses the LVM2_member case (the generic text comes back), the PV stops being raw in the manifest
fields (`lc_raw_json`), or the note stops naming what is not done.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))

LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
LVM = "E6D6D379-F507-44C2-A23C-238F2A3DF928"


@pytest.mark.parametrize("role,guid", [("data", LVM), ("linux", LINUX)])
def test_a_pv_is_copied_raw_and_the_note_names_lvm_and_what_is_not_done(tmp_path: Path, role, guid):
    out = run(tmp_path, f'lc_raw_why LVM2_member {role} {guid}')
    assert out.returncode == 0, out.stderr
    why = out.stdout.strip()
    assert why.startswith("LVM"), why
    assert "גולמית" in why and "root LV לא יורחב" in why, why
    assert "אינה נתמכת בהעתקה חכמה" not in why, "the generic line came back"


def test_the_manifest_marks_the_pv_raw_with_that_note(tmp_path: Path):
    out = run(tmp_path, f'lc_raw_why LVM2_member data {LVM}; echo "|$(lc_raw_json LVM2_member data {LVM})"')
    assert out.returncode == 0, out.stderr
    why, js = out.stdout.rstrip("\n").split("|", 1)
    assert js == f',"copy":"raw","raw_why":"{why.strip()}"', js


def test_another_unknown_filesystem_keeps_the_generic_line(tmp_path: Path):
    out = run(tmp_path, f'lc_raw_why refs data {LINUX}')
    assert out.stdout.strip() == "מערכת הקבצים refs אינה נתמכת בהעתקה חכמה"
