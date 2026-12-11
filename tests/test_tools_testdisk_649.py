"""#649: the catalog id `testdisk` runs through the real framework (tools_run) with a
fake testdisk on PATH, on the same fake machine as test_tools_carve_2804.

What this module is: testdisk's READ-ONLY partition search (Analyse + Quick Search),
its log kept in the destination. It never writes the partition table -- which found
partition goes back, and as what, is the operator's choice (mockup 14 pages 10-11).

HONEST LIMIT: unlike test_tools_photorec_2804 (whose fake copies a measured run of the
real binary), this fake is built from testdisk's manual and source, NOT from a run of
the real binary -- nothing could run one when it was written. So the tests prove the
module's own rules (the exact command, stdin closed, the verdict from the log and not
from the exit code, every unclear state is rc 2), and the PR lists what the real
binary must still confirm.
"""

from __future__ import annotations

import re
import shlex

import pytest

from native import requires_native
from test_tools_carve_2804 import BASH, LIB, calls, dests, fake, hide, output, room, sh

pytestmark = requires_native(("bash", BASH))

TESTDISK = r'''
printf 'testdisk %s (in %s)\n' "$*" "$(pwd)" >> "$CASE/called"
if read -r _l; then echo "STDIN-OPEN testdisk" >> "$CASE/called"; fi
printf '\033[H\033[JTestDisk 7.2 CURSES-NOISE\r\n'
rc=$(cat "$CASE/rc.testdisk" 2>/dev/null || echo 0)
[ -f "$CASE/td.hang" ] && exec sleep 60
[ -f "$CASE/td.nolog" ] && exit "$rc"
{ echo "Command line: TestDisk $*"; echo "Hard disk list"; } > testdisk.log
if [ -f "$CASE/td.syntax" ]; then
    echo "Syntax error in command line: frobnicate" >> testdisk.log
    echo "TestDisk exited normally." >> testdisk.log
    exit "$rc"
fi
echo "Analyse Disk /dev/sda - 4096 bytes" >> testdisk.log
: > "$CASE/ran"                     # the fake df reads "after the run" from this
[ -f "$CASE/td.abort" ] && exit "$rc"
[ -f "$CASE/td.noresults" ] || {
    echo "Results" >> testdisk.log
    if [ -f "$CASE/td.none" ]; then echo "No partition found or selected for recovery" >> testdisk.log
    else echo "   Linux                  0   1  1     0  0  8      8 [lost+found]" >> testdisk.log; fi
}
echo "TestDisk exited normally." >> testdisk.log
exit "$rc"
'''


def td_room(tmp_path):
    case = room(tmp_path, ["testdisk"])
    fake(case / "bin", "testdisk", TESTDISK)
    return case


def go(case, arg="/dev/sda", before="", **kw):
    """tools_run with waits.sh loaded as the agent has it: capped_run is the run's time ceiling."""
    out = sh(case, f'. "$LIB_DIR/waits.sh"; {before}printf "y\\ny\\n" | tools_run testdisk {shlex.quote(arg)} lab-pc; echo rc=$?', **kw)
    return out.stdout.splitlines()[-1] if out.stdout else ""


def test_a_testdisk_that_never_ends_is_stopped_by_its_ceiling_and_is_no_result(tmp_path):
    """photorec's expert mode spun at 100% CPU until killed: a curses tool on /dev/null can wait forever."""
    case = td_room(tmp_path)
    (case / "td.hang").write_text("")
    rc = go(case, before="export TOOLS_TESTDISK_MAX_S=1; ")
    text = output(case, "testdisk")
    assert rc == "rc=2", text
    assert "לא סיים תוך 1 שניות ונעצר" in text and "אין תוצאה" in text
    assert "מה שנמצא" not in text and "החיפוש הסתיים" not in text


def test_without_a_time_ceiling_available_nothing_runs(tmp_path):
    """No capped_run (waits.sh not loaded) = no way to stop a hang = not run, said (fail closed)."""
    case = td_room(tmp_path)
    # the shared prelude loads waits.sh (photorec needs it): take the ceiling away again
    out = sh(case, 'unset -f capped_run; printf "y\\n" | tools_run testdisk /dev/sda lab-pc; echo rc=$?')
    assert out.stdout.splitlines()[-1] == "rc=2"
    assert "אין מגבלת זמן" in output(case, "testdisk") and calls(case) == ""


def test_testdisk_runs_its_exact_command_in_the_output_folder_and_shows_what_it_found(tmp_path):
    case = td_room(tmp_path)
    rc = go(case)
    text = output(case, "testdisk")
    assert rc == "rc=0", text
    [stamp] = dests(case, "testdisk")
    out_dir = rf"\S*/usbdata/recovered/testdisk/{stamp.name}/out"
    c = calls(case)
    assert re.search(rf"^testdisk /log /cmd /dev/sda partition_none,analyse,search \(in {out_dir}\)$", c, flags=re.M), c
    assert "STDIN-OPEN" not in c                               # </dev/null
    assert (stamp / "out/testdisk.log").is_file()              # the log is the result that is kept
    assert "CURSES-NOISE" not in text and "\x1b" not in text   # its screen is not the tool's output
    assert "Linux" in text and "מה ש-testdisk מצא" in text     # the Results section, shown
    assert "לא נכתב דבר לדיסק" in text and "החלטה של מפעיל" in text


def test_the_command_never_writes_the_partition_table():
    """The one list of words after the disk is the whole of what a run may ask."""
    src = (LIB / "tools_carve.sh").read_text(encoding="utf-8")
    [default] = re.findall(r"TOOLS_TESTDISK_CMD=\$\{TOOLS_TESTDISK_CMD:-([^}]+)\}", src)
    words = default.split(",")
    assert words == ["partition_none", "analyse", "search"]
    assert not {"write", "fix_mbr", "undelete", "copy", "boot", "geometry", "advanced"} & set(words)


def test_nothing_found_is_not_green_and_is_not_an_error(tmp_path):
    case = td_room(tmp_path)
    (case / "td.none").write_text("")
    assert go(case) == "rc=1", output(case, "testdisk")
    assert "לא נמצאה מחיצה" in output(case, "testdisk")


def test_a_syntax_error_with_exit_zero_is_not_found_nothing(tmp_path):
    """photorec 7.2 exits 0 on a syntax error (measured); the same trap is closed here."""
    case = td_room(tmp_path)
    (case / "td.syntax").write_text("")
    assert go(case) == "rc=2", output(case, "testdisk")
    text = output(case, "testdisk")
    assert "דחה את שורת הפקודה" in text and "לא נמצאה מחיצה" not in text


def test_without_a_log_there_is_no_evidence_it_ran(tmp_path):
    case = td_room(tmp_path)
    (case / "td.nolog").write_text("")
    assert go(case) == "rc=2", output(case, "testdisk")
    assert "לא הותיר יומן" in output(case, "testdisk")


def test_a_log_that_stops_before_the_end_is_no_result(tmp_path):
    case = td_room(tmp_path)
    (case / "td.abort").write_text("")
    assert go(case) == "rc=2", output(case, "testdisk")
    assert "לא סיים כראוי" in output(case, "testdisk")


def test_a_log_without_a_results_section_is_no_evidence_the_search_finished(tmp_path):
    case = td_room(tmp_path)
    (case / "td.noresults").write_text("")
    assert go(case) == "rc=2", output(case, "testdisk")
    assert "אין סעיף Results" in output(case, "testdisk")


def test_a_non_zero_exit_with_a_complete_log_is_not_green(tmp_path):
    case = td_room(tmp_path)
    (case / "rc.testdisk").write_text("3")
    assert go(case) == "rc=2", output(case, "testdisk")


def test_a_destination_that_filled_up_is_partial(tmp_path):
    case = td_room(tmp_path)
    (case / "df.after").write_text("100")
    assert go(case) == "rc=2", output(case, "testdisk")
    assert "היעד התמלא" in output(case, "testdisk")


def test_a_partition_is_refused_where_a_disk_is_searched(tmp_path):
    case = td_room(tmp_path)
    assert go(case, "/dev/sda1") == "rc=2" and "דיסק שלם" in output(case, "testdisk")
    assert calls(case) == "", "testdisk ran on a partition"


@pytest.mark.parametrize("arg", ["", "sda", "/dev/../sda", "/dev/loop0", "/dev/sdz", "/dev/sdb", "/dev/sdb2"])
def test_no_explicit_readable_source_or_the_stick_runs_nothing(tmp_path, arg):
    case = td_room(tmp_path)
    assert go(case, arg) == "rc=2"
    assert calls(case) == ""


def test_a_missing_binary_is_not_checked(tmp_path):
    case = room(tmp_path, ["testdisk"])      # no fake testdisk on PATH
    hide(case, "testdisk")                   # nor the real one: tr1 has testdisk in /usr/bin
    assert go(case) == "rc=2"
    assert "לא נבדק: הכלי testdisk חסר" in output(case, "testdisk")


def test_with_a_server_and_no_channel_nothing_runs(tmp_path):
    case = td_room(tmp_path)
    rc = go(case, mode="normal")
    assert rc == "rc=2" and "אין עדיין ערוץ שמירה לשרת" in output(case, "testdisk")
    assert calls(case) == ""
