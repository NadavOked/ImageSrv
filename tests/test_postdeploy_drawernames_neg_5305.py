"""#5305 -- negative control for `agent/lib/postdeploy/drawernames.sh`: the mutants that survived
`test_drawer_names_2786.py` and `test_drawer_slice3_3561_agent.py`, each killed here.

* a round without names leaves no error on any drawer (`-eq 0` -> `-ne 0` on the null check)
  -> `test_a_round_without_names_leaves_no_error_on_any_drawer`
* names that are not an object are "not read", not "no name for the slot" (`||` -> `&&`)
  -> `test_names_that_are_not_an_object_are_a_read_failure`
* a disk that joined mid-round (`newdisk`) is named by its serial (`-f` -> `-d`, and `-n` flipped either way)
  -> `test_a_disk_that_joined_mid_round_is_named_by_its_serial`, `test_a_joined_disk_without_a_name_says_so_and_is_not_written`
* a note from `write_hostname` is kept for a green drawer, and no note file without one
  -> `test_a_note_from_write_hostname_is_kept_and_a_drawer_without_one_has_none`
* a failure with no reason, or reason "null", says "unknown reason (rc=...)" (`&&` -> `||`)
  -> `test_a_failure_without_a_reason_says_so`
* an empty `error` file is not carried into the new error (`-s` -> `-e`)
  -> `test_an_empty_error_file_is_not_prefixed_and_a_full_one_is`
"""

from __future__ import annotations

import pytest
from test_drawer_names_2786 import NAMES, _answer, _final_targets, _names, _run
from test_final_report import native_tools, reports  # noqa: F401

BOTH_DONE = ('run_restore_drawers() { target_set sdb done; target_set sdc done; '
             'echo done > "$RUN_DIR/state"; return 0; }; ')


@native_tools
def test_a_round_without_names_leaves_no_error_on_any_drawer(tmp_path, reports):  # noqa: F811
    _run(tmp_path, reports, _answer(None))
    targets = _final_targets(reports)
    assert targets["sdb"]["state"] == targets["sdc"]["state"] == "done"
    assert not targets["sdb"].get("error") and not targets["sdc"].get("error"), targets


@native_tools
@pytest.mark.parametrize("names", [["100-INS", "100-01"], "100-INS"], ids=["array", "string"])
def test_names_that_are_not_an_object_are_a_read_failure(tmp_path, reports, names):  # noqa: F811
    result = _run(tmp_path, reports, _answer(names))
    assert not [n for n in _names(result) if n.startswith("NAME")], result["trace"]
    for dev in ("sdb", "sdc"):
        assert _final_targets(reports)[dev]["error"] == "שם המחשב לא נכתב: שמות המחשב בתשובת השרת לא נקראו"


JOINED = ('run_restore_drawers() { target_set sdb done; target_set sdc done; : > "$RUN_DIR/targets/sdc/newdisk"; '
          'echo done > "$RUN_DIR/state"; return 0; }; target_bound_serial() { printf SER9; }; ')


@native_tools
def test_a_disk_that_joined_mid_round_is_named_by_its_serial(tmp_path, reports):  # noqa: F811
    result = _run(tmp_path, reports, _answer(NAMES), stubs=JOINED + 'prodline_name() { printf "NEW-07"; }; ')
    assert [n for n in _names(result) if n.startswith("NAME")] == ["NAME sdb 100-INS os=", "NAME sdc NEW-07 os="]
    assert not _final_targets(reports)["sdc"].get("error")


@native_tools
def test_a_joined_disk_without_a_name_says_so_and_is_not_written(tmp_path, reports):  # noqa: F811
    result = _run(tmp_path, reports, _answer(NAMES), stubs=JOINED + "prodline_name() { return 0; }; ")
    assert [n for n in _names(result) if n.startswith("NAME")] == ["NAME sdb 100-INS os="]
    assert _final_targets(reports)["sdc"]["error"] == \
        "שם המחשב לא נכתב: השרת לא שלח שם לדיסק שהצטרף באמצע הסבב (serial SER9)"


NOTE_SPY = ('write_hostname() { echo "NAME $1 $3 os=${HOSTNAME_OS:-}" >> "$RUN_DIR/trace"; '
            'case "$3" in *NOTE*) printf \'{"ok":true,"hostname":"%s","note":"לא כובה נקי"}\n\' "$3"; return 0;; '
            'FAIL-NOERR*) printf \'{"ok":false}\n\'; return 1;; '
            'FAIL-NULL*) printf \'{"ok":false,"error":null}\n\'; return 1;; esac; '
            'printf \'{"ok":true,"hostname":"%s"}\n\' "$3"; }; ')


@native_tools
def test_a_note_from_write_hostname_is_kept_and_a_drawer_without_one_has_none(tmp_path, reports):  # noqa: F811
    _run(tmp_path, reports, _answer({"1": "100-NOTE", "2": "100-01"}), stubs=NOTE_SPY)
    assert (tmp_path / "run/targets/sdb/note").read_text(encoding="utf-8").strip() == "לא כובה נקי"
    assert not (tmp_path / "run/targets/sdc/note").exists()


@native_tools
@pytest.mark.parametrize("name", ["FAIL-NOERR", "FAIL-NULL"])
def test_a_failure_without_a_reason_says_so(tmp_path, reports, name):  # noqa: F811
    _run(tmp_path, reports, _answer({"1": "100-INS", "2": name}), stubs=NOTE_SPY)
    assert _final_targets(reports)["sdc"]["error"] == "שם המחשב לא נכתב: סיבה לא ידועה (rc=1)"


@native_tools
@pytest.mark.parametrize("before, expected", [
    ("", "שם המחשב לא נכתב: כוורת SYSTEM לא נמצאה"),
    ("הדיסק איטי", "הדיסק איטי | שם המחשב לא נכתב: כוורת SYSTEM לא נמצאה"),
], ids=["empty-file", "full-file"])
def test_an_empty_error_file_is_not_prefixed_and_a_full_one_is(tmp_path, reports, before, expected):  # noqa: F811
    stubs = ('run_restore_drawers() { target_set sdb done; target_set sdc done; '
             f'printf %s \'{before}\' > "$RUN_DIR/targets/sdc/error"; echo done > "$RUN_DIR/state"; return 0; }}; ')
    _run(tmp_path, reports, _answer({"1": "100-INS", "2": "FAIL-01"}), stubs=stubs)
    assert _final_targets(reports)["sdc"]["error"] == expected
