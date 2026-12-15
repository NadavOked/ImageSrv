"""#5413 (child of #5169) -- drvgui.sh: the drivers outcome of one drawer, as the fields 13-20 of the cloner's `drawer=` record (#1331).

`drivers_gui_fields <drivers.json>` is one jq program. Each branch of it is asked on a drivers.json written here: the staged packages, the error of a
failed step, the reason of a skipped one, the boot-start outcome, the Linux object (only when it is an object), the cleaning of a bar and a line break,
and a file jq cannot read (a non-zero code and nothing printed, so the snapshot is not published). The existing tests reach it through a whole cloner
screen (`test_drivers_line_1331`, `test_linux_drivers_line_1331`).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _fields(tmp_path: Path, data, *, raw: str | None = None, name: str = "drivers.json") -> tuple[str, int]:
    f = tmp_path / "drivers.json"
    if data != "absent":
        f.write_text(raw if raw is not None else json.dumps(data), encoding="utf-8", newline="\n")
    script = f". {posix(AGENT)}/lib/gui/drvgui.sh; drivers_gui_fields {posix(tmp_path / name)!r}; echo rc=$?"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out = proc.stdout.splitlines()
    rc = int(out.pop().removeprefix("rc="))
    return "\n".join(out), rc


def test_a_staged_drawer_says_its_packages_joined_by_a_comma_and_its_boot_outcome(tmp_path):
    data = {"state": "staged", "packages": ["a", "b c", "d"], "boot": {"state": "set", "service": "storahci"}}
    assert _fields(tmp_path, data) == ("|staged|a, b c, d|set|storahci|", 0)


def test_a_staged_drawer_with_no_packages_says_an_empty_detail_and_never_its_error_or_reason(tmp_path):
    data = {"state": "staged", "error": "E", "reason": "R"}
    assert _fields(tmp_path, data) == ("|staged||||", 0)


def test_a_failed_drawer_says_its_error_and_not_its_reason_or_packages(tmp_path):
    data = {"state": "failed", "error": "no space", "reason": "R", "packages": ["p"]}
    assert _fields(tmp_path, data) == ("|failed|no space|||", 0)
    assert _fields(tmp_path, {"state": "failed", "reason": "R"}) == ("|failed||||", 0), "a failure with no error says nothing, not its reason"


@pytest.mark.parametrize("state", ["skipped", "nomodel", "", "other"])
def test_any_other_state_says_the_reason_and_not_the_error_or_packages(tmp_path, state):
    data = {"state": state, "reason": "no model", "error": "E", "packages": ["p"]}
    assert _fields(tmp_path, data) == (f"|{state}|no model|||", 0)


def test_a_missing_state_is_an_empty_field_and_nothing_else_is_made_up(tmp_path):
    assert _fields(tmp_path, {}) == ("|||||", 0)
    assert _fields(tmp_path, {"reason": "R"}) == ("||R|||", 0)


def test_the_boot_error_is_said_before_its_reason_and_either_alone_is_said(tmp_path):
    assert _fields(tmp_path, {"state": "staged", "boot": {"state": "x", "service": "s", "error": "E", "reason": "R"}}) == ("|staged||x|s|E", 0)
    assert _fields(tmp_path, {"state": "staged", "boot": {"state": "x", "service": "s", "reason": "R"}}) == ("|staged||x|s|R", 0)
    assert _fields(tmp_path, {"state": "staged", "boot": {"error": None, "reason": "R"}}) == ("|staged||||R", 0)
    assert _fields(tmp_path, {"state": "staged", "boot": {"error": False, "reason": "R"}}) == ("|staged||||R", 0), "false is no error"


def test_a_linux_object_adds_three_fields_after_the_boot_ones(tmp_path):
    data = {"state": "staged", "packages": ["p"], "boot": {"state": "set"}, "linux": {"state": "ok", "module": "ahci", "error": "E", "reason": "R"}}
    assert _fields(tmp_path, data) == ("|staged|p|set||" + "|ok|ahci|E", 0)
    assert _fields(tmp_path, {"state": "staged", "linux": {"state": "skipped", "reason": "R"}}) == ("|staged||||" + "|skipped||R", 0)
    assert _fields(tmp_path, {"state": "staged", "linux": {}}) == ("|staged||||" + "|||", 0), "an empty linux object is three empty fields"


@pytest.mark.parametrize("linux", [None, "ok", ["a"], 5, True])
def test_a_linux_value_that_is_not_an_object_leaves_the_record_at_five_fields(tmp_path, linux):
    assert _fields(tmp_path, {"state": "staged", "linux": linux}) == ("|staged||||", 0)


def test_a_bar_and_a_line_break_in_any_field_become_a_space_and_the_record_never_splits(tmp_path):
    data = {"state": "failed", "error": "a|b\r\nc\nd\re", "boot": {"service": "x|y", "error": "p\nq"}, "linux": {"module": "m|n", "error": "r\r\ns"}}
    out, rc = _fields(tmp_path, data)
    assert (out, rc) == ("|failed|a b  c d e||x y|p q||m n|r  s", 0)
    assert len(out.split("|")) == 9, "the record keeps its eight fields"


def test_a_number_in_a_field_is_said_as_text(tmp_path):
    assert _fields(tmp_path, {"state": "failed", "error": 5, "boot": {"state": 1}}) == ("|failed|5|1||", 0)


def test_a_file_jq_cannot_read_fails_the_call_and_prints_nothing(tmp_path):
    out, rc = _fields(tmp_path, None, raw="{not json")
    assert out == "" and rc != 0
    out, rc = _fields(tmp_path, "absent")
    assert out == "" and rc != 0
    assert _fields(tmp_path, None, raw="") == ("", 0), "an empty file is no input: nothing is printed"
