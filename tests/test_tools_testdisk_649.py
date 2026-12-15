"""#649/#2804: the catalog id `testdisk` runs through the real framework (tools_run) with a
fake testdisk on PATH, on the same fake machine as test_tools_carve_2804.

What this module is: testdisk's READ-ONLY partition search (Analyse + Quick Search),
its log kept in the destination. It never writes the partition table -- which found
partition goes back, and as what, is the operator's choice (mockup 14 pages 10-11).

The logs the fake writes are REAL: tests/fixtures/testdisk-7.2-2804/ are the testdisk.log files of nine
runs of testdisk 7.2 on Debian 13 (10/12, a 300 MB image with a DOS table whose one partition was deleted; the
image's sha256 was identical before and after the runs). The fake picks the log by the table word it is given,
as the real binary answers it: `partition_i386` -> the listing with the partition numbered, `partition_none`
-> the same partition unnumbered ("P"), an unknown word -> "Syntax error in command line" with exit 0.

12/12 (#5491) three more real logs, from image FILES on tr1: a GPT disk with an NTFS partition deleted from the table
(alone, and next to a FAT one) and a DOS disk with ext4 + FAT32 and all four table entries zeroed. In all three the
second pass loses what the first listed, so the tool shows every pass (see `_tc_td_found`).

STILL NOT MEASURED (metal/VM, #2804 stays needs:metal): a real block device instead of an image file, and
partitions made by the installer instead of by command-line tools.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from native import requires_native
from test_tools_carve_2804 import BASH, LIB, calls, dests, fake, hide, output, room, sh

pytestmark = requires_native(("bash", BASH))

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "testdisk-7.2-2804"

# $4 is the /cmd words ("<table>,analyse,search"): the log is the real one for that table word
TESTDISK = r'''
printf 'testdisk %s (in %s)\n' "$*" "$(pwd)" >> "$CASE/called"
if read -r _l; then echo "STDIN-OPEN testdisk" >> "$CASE/called"; fi
printf '\033[H\033[JTestDisk 7.2 CURSES-NOISE\r\n'
rc=$(cat "$CASE/rc.testdisk" 2>/dev/null || echo 0)
[ -f "$CASE/td.hang" ] && exec sleep 60
[ -f "$CASE/td.nolog" ] && exit "$rc"
case "${4%%,*}" in partition_i386|partition_gpt) real=G-deleted-i386 ;; partition_none) real=E-deleted-none ;; *) real=D-deleted-intel ;; esac
[ -f "$CASE/td.syntax" ] && real=D-deleted-intel
[ -f "$CASE/td.none" ] && real=I-empty-i386
[ -f "$CASE/td.log" ] && real=$(cat "$CASE/td.log")
log="@FIXTURES@/$real.log"
if [ -f "$CASE/td.abort" ]; then sed '/^TestDisk exited normally/d' "$log" > testdisk.log
elif [ -f "$CASE/td.noresults" ]; then sed '/^interface_write()/,$d' "$log" > testdisk.log; echo "TestDisk exited normally." >> testdisk.log
elif [ -f "$CASE/td.twolists" ]; then awk '/^ 1 \* FAT16/ && !d { sub(/FAT16/, "FIRSTPASS"); d = 1 } 1' "$log" > testdisk.log
else cp "$log" testdisk.log; fi
: > "$CASE/ran"                     # the fake df reads "after the run" from this
exit "$rc"
'''

# blkid -p -o value -s PTTYPE <disk>: $CASE/pttype is what it prints ("none" = it read the disk and found no table, rc 2)
BLKID = r'''
printf 'blkid %s\n' "$*" >> "$CASE/blkid.called"
t=$(cat "$CASE/pttype")
[ "$t" = none ] && exit 2
[ "$t" = fail ] && exit 4
echo "$t"
'''


def td_room(tmp_path, pttype="dos"):
    case = room(tmp_path, ["testdisk"])
    fake(case / "bin", "testdisk", TESTDISK.replace("@FIXTURES@", FIXTURES.as_posix()))
    fake(case / "bin", "blkid", BLKID)
    (case / "pttype").write_text(pttype)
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
    assert re.search(rf"^testdisk /log /cmd /dev/sda partition_i386,analyse,search \(in {out_dir}\)$", c, flags=re.M), c
    assert "STDIN-OPEN" not in c                               # </dev/null
    assert (stamp / "out/testdisk.log").is_file()              # the log is the result that is kept
    assert "CURSES-NOISE" not in text and "\x1b" not in text   # its screen is not the tool's output
    assert "מה ש-testdisk מצא" in text                         # the last interface_write() listing, shown:
    assert "1 * FAT16 >32M" in text and "[EFI System Partition]" in text   # numbered, with its boot flag (real log)
    assert "search_part()" not in text and "check_FAT" not in text         # not the whole log
    assert "לא נכתב דבר לדיסק" in text and "החלטה של מפעיל" in text


def test_the_steps_never_write_the_partition_table():
    """The steps after the table word are the whole of what a run may ask."""
    src = (LIB / "tools_carve.sh").read_text(encoding="utf-8")
    [default] = re.findall(r"TOOLS_TESTDISK_STEPS=\$\{TOOLS_TESTDISK_STEPS:-([^}]+)\}", src)
    words = default.split(",")
    assert words == ["analyse", "search"]
    assert not {"write", "fix_mbr", "undelete", "copy", "boot", "geometry", "advanced"} & set(words)


@pytest.mark.parametrize(("pttype", "word", "listing"), [
    ("dos", "partition_i386", "1 * FAT16 >32M"),     # measured (real run G): the partition, numbered
    ("none", "partition_none", "P FAT16"),           # measured (real run E): found, but unnumbered
    ("gpt", "partition_gpt", "1 * FAT16 >32M"),      # the word only: no real GPT run exists yet (needs:metal)
])
def test_the_table_word_follows_the_disks_table_type(tmp_path, pttype, word, listing):
    """testdisk does not guess: partition_none on a DOS disk ignores the table (measured)."""
    case = td_room(tmp_path, pttype)
    assert go(case) == "rc=0", output(case, "testdisk")
    assert re.search(rf"^testdisk /log /cmd /dev/sda {word},analyse,search ", calls(case), flags=re.M), calls(case)
    assert listing in output(case, "testdisk")
    assert re.search(r"^blkid -p -o value -s PTTYPE /dev/sda$", (case / "blkid.called").read_text(), flags=re.M)


@pytest.mark.parametrize("pttype", ["fail", "mac", "atari"])
def test_a_table_type_that_could_not_be_read_or_is_unknown_runs_nothing(tmp_path, pttype):
    """blkid failing is "could not look", not "no table": nothing runs (principle 5)."""
    case = td_room(tmp_path, pttype)
    assert go(case) == "rc=2", output(case, "testdisk")
    text = output(case, "testdisk")
    assert "לא נבדק: סוג טבלת המחיצות" in text and "מה שנמצא" not in text
    assert "testdisk /log" not in calls(case)


def test_a_missing_blkid_runs_nothing(tmp_path):
    case = td_room(tmp_path)
    # a host's own blkid may exist on PATH: hide it from `command -v` only
    hide = 'command() { if [ "$1" = -v ] && [ "$2" = blkid ]; then return 1; fi; builtin command "$@"; }; '
    out = sh(case, hide + '. "$LIB_DIR/waits.sh"; printf "y\ny\n" | tools_run testdisk /dev/sda lab-pc; echo rc=$?')
    assert out.stdout.splitlines()[-1] == "rc=2", out.stdout + out.stderr
    assert "blkid חסר" in output(case, "testdisk") and "testdisk /log" not in calls(case)


def test_passes_that_disagree_are_all_shown_and_none_is_chosen_for_the_operator(tmp_path):
    """The real log lists after each of its two passes and the second can LOSE what the first found (#5491):
    when they differ every listing is shown, labelled, under a sentence that says so."""
    case = td_room(tmp_path)
    (case / "td.twolists").write_text("")
    assert go(case) == "rc=0", output(case, "testdisk")
    text = output(case, "testdisk")
    assert "FIRSTPASS" in text and "1 * FAT16 >32M" in text            # the first pass AND the last one
    assert "שונות בין מעברי החיפוש" in text and "מעבר 1 מתוך 2" in text and "מעבר 2 מתוך 2" in text


def test_passes_that_agree_are_shown_once_without_a_notice(tmp_path):
    case = td_room(tmp_path)
    assert go(case) == "rc=0", output(case, "testdisk")
    text = output(case, "testdisk")
    assert text.count("1 * FAT16 >32M") == 1 and "שונות בין מעברי החיפוש" not in text and "מעבר 1" not in text


# Real testdisk 7.2 logs of 12/12 (#5491, image files on tr1, sha256 of the images unchanged by the runs):
# the first pass listed the partition the second pass lost.
LOST_BY_LAST_PASS = [
    # (fixture, what the FIRST pass listed that the LAST one does not)
    ("J-gpt-ntfs-only-5491", "1 P MS Data                    43008     104447      61440"),   # GPT, only an NTFS: the last pass was EMPTY
    ("K-gpt-fat-ntfs-5491", "2 P MS Data                    43008     104447      61440"),     # GPT, FAT + NTFS
    ("L-dos-ext4-fat32-5491", "1 * Linux                    0  32 33     2 172 42      40960"),  # DOS, ext4 + FAT32
]


@pytest.mark.parametrize(("fixture", "lost"), LOST_BY_LAST_PASS)
def test_a_partition_the_last_pass_lost_is_still_shown(tmp_path, fixture, lost):
    case = td_room(tmp_path, "gpt" if fixture[0] in "JK" else "dos")
    (case / "td.log").write_text(fixture)
    assert go(case) == "rc=0", output(case, "testdisk")
    text = output(case, "testdisk")
    assert lost in text and "שונות בין מעברי החיפוש" in text
    assert "החיפוש הסתיים ולא נמצאה מחיצה" not in text      # the old verdict on the GPT/NTFS image: "found nothing"


def test_found_nothing_needs_every_pass_to_say_so(tmp_path):
    """The empty last pass of the real GPT/NTFS image must not turn the first pass's NTFS into "not found"."""
    case = td_room(tmp_path, "gpt")
    (case / "td.log").write_text("J-gpt-ntfs-only-5491")
    assert go(case) == "rc=0", output(case, "testdisk")
    assert "לא נמצאה מחיצה" not in output(case, "testdisk")
    (case / "td.log").write_text("I-empty-i386")                     # both passes empty: found nothing, as before
    assert go(case) == "rc=1", output(case, "testdisk")
    assert "לא נמצאה מחיצה" in output(case, "testdisk")


def test_a_later_pass_may_find_what_the_first_did_not(tmp_path):
    """The rule is not "the first pass wins" either: swap the real passes of J and the partition is still shown."""
    case = td_room(tmp_path)
    text = (FIXTURES / "J-gpt-ntfs-only-5491.log").read_text(encoding="utf-8")
    head, first, second = text.split("interface_write()")
    first_body, tail = first.split("search_part()", 1)
    second_body, end = second.split("TestDisk exited normally.", 1)
    swapped = (head + "interface_write()" + second_body.rstrip() + "\n\nsearch_part()" + tail.rstrip() + "\n\n"
               + "interface_write()" + first_body + "TestDisk exited normally." + end)
    (case / "swapped.log").write_text(swapped, encoding="utf-8")
    out = sh(case, f'_tc_td_found {shlex.quote((case / "swapped.log").as_posix())}; echo rc=$?')
    assert out.stdout.splitlines()[-1] == "rc=0", out.stdout + out.stderr
    assert "43008     104447      61440" in out.stdout and "No partition found" in out.stdout


@pytest.mark.parametrize(("fixture", "rc", "expect"), [
    ("G-deleted-i386", 0, "1 * FAT16 >32M"),
    ("E-deleted-none", 0, "P FAT16"),
    ("I-empty-i386", 4, "No partition found or selected for recovery"),   # rc 4: EVERY pass listed none
    ("D-deleted-intel", 3, ""),                       # a syntax error: no listing at all
    ("B-intact-intel", 3, ""),
])
def test_the_listing_is_read_out_of_the_real_logs(tmp_path, fixture, rc, expect):
    case = td_room(tmp_path)
    out = sh(case, f'_tc_td_found {shlex.quote((FIXTURES / (fixture + ".log")).as_posix())}; echo rc=$?')
    assert out.stdout.splitlines()[-1] == f"rc={rc}", out.stdout + out.stderr
    assert expect in out.stdout and "search_part" not in out.stdout and "interface_write" not in out.stdout
    assert "Results" not in (FIXTURES / (fixture + ".log")).read_text(encoding="utf-8")   # the section the old parser needed does not exist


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
    assert "Syntax error in command line: partition_intel" in text   # the real log's own line, named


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


def test_a_log_without_a_listing_after_the_search_is_no_evidence_it_finished(tmp_path):
    case = td_room(tmp_path)
    (case / "td.noresults").write_text("")
    assert go(case) == "rc=2", output(case, "testdisk")
    assert "אין רשימה אחרי החיפוש" in output(case, "testdisk")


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
