"""#2804: the catalog id `photorec` runs through the real framework (tools_run)
with a fake photorec on PATH, on the same fake machine as test_tools_carve_2804
(source /dev/sda, destination the stick's data partition).

The fake copies what the REAL photorec 7.2-0.1 did when it was run on a raw
image (tr2, 23/11): it prints curses escapes to stdout even with /cmd, writes
photorec.log into the CURRENT folder, saves into "<prefix>.1/" plus a
report.xml, ends the log with "Total: N files found" and "PhotoRec exited
normally.", and -- the reason these tests exist -- exits 0 on a syntax error in
its command line (it logs the error and still "exited normally"). A runner
that trusted the exit code would call that run a clean "found nothing".
"""

from __future__ import annotations

import re

import pytest

from native import requires_native
from test_tools_carve_2804 import BASH, calls, dests, fake, hide, output, room, run

pytestmark = requires_native(("bash", BASH))

PHOTOREC = r'''
printf 'photorec %s (in %s)\n' "$*" "$(pwd)" >> "$CASE/called"
if read -r _l; then echo "STDIN-OPEN photorec" >> "$CASE/called"; fi
printf '\033[H\033[JPhotoRec 7.2 CURSES-NOISE\r\n'
rc=$(cat "$CASE/rc.photorec" 2>/dev/null || echo 0)
[ -f "$CASE/photorec.nolog" ] && exit "$rc"
prefix=""; prev=""
for a in "$@"; do [ "$prev" = /d ] && prefix=$a; prev=$a; done
{ echo "Command line: PhotoRec $*"; echo "Hard disk list"; echo "Partition table type defaults to None"; } > photorec.log
if [ -f "$CASE/photorec.syntax" ]; then
    echo "Syntax error in command line: frobnicate,search" >> photorec.log
    echo "PhotoRec exited normally." >> photorec.log
    exit "$rc"
fi
echo "Pass 1 (blocksize=4096) STATUS_EXT2_OFF" >> photorec.log
n=$(cat "$CASE/nfiles" 2>/dev/null || echo 3)
mkdir -p "$prefix.1" || exit 65
i=0; while [ "$i" -lt "$n" ]; do echo data > "$prefix.1/f$i.png"; i=$((i + 1)); done
echo '<report/>' > "$prefix.1/report.xml"
: > "$CASE/ran"                     # the fake df reads "after the run" from this
[ -f "$CASE/photorec.abort" ] && exit "$rc"
echo "Pass 1 +$n files" >> photorec.log
echo "Total: $(cat "$CASE/total.log" 2>/dev/null || echo "$n") files found" >> photorec.log
echo "PhotoRec exited normally." >> photorec.log
exit "$rc"
'''


def photorec_room(tmp_path):
    case = room(tmp_path, ["photorec"])
    fake(case / "bin", "photorec", PHOTOREC)
    return case


def go(case, arg="/dev/sda", **kw):
    return run(case, "photorec", arg, **kw)[1]


def test_photorec_runs_its_exact_command_in_the_output_folder_and_counts_what_landed(tmp_path):
    case = photorec_room(tmp_path)
    rc = go(case)
    text = output(case, "photorec")
    assert rc == "rc=0", text
    [stamp] = dests(case, "photorec")
    out_dir = rf"\S*/usbdata/recovered/photorec/{stamp.name}/out"
    c = calls(case)
    assert re.search(rf"^photorec /log /d {out_dir}/files/recup_dir /cmd /dev/sda partition_none,wholespace,search "
                     rf"\(in {out_dir}\)$", c, flags=re.M), c      # the log lands in the destination, not in RAM
    assert "STDIN-OPEN" not in c
    assert "fileopt" not in c                                 # no file types invented: photorec's own defaults
    assert "נספרו ביעד: 3 קבצים" in text, text                # report.xml and the log are not recovered files
    assert (stamp / "out/photorec.log").is_file()
    assert len(list((stamp / "out/files/recup_dir.1").glob("*.png"))) == 3
    assert "CURSES-NOISE" not in text and "\x1b" not in text  # its screen output is not the tool's output
    assert "photorec סיים את החיפוש" in text and "מה זה אומר" in text


def test_photorec_a_run_that_found_nothing_is_not_green(tmp_path):
    case = photorec_room(tmp_path)
    (case / "nfiles").write_text("0")
    assert go(case) == "rc=1", output(case, "photorec")
    assert "לא חולץ אף קובץ" in output(case, "photorec")


def test_photorec_a_syntax_error_with_exit_zero_is_not_found_nothing(tmp_path):
    """The measured trap: exit 0, a log that says "exited normally", no search."""
    case = photorec_room(tmp_path)
    (case / "photorec.syntax").write_text("")
    assert go(case) == "rc=2", output(case, "photorec")
    text = output(case, "photorec")
    assert "דחה את שורת הפקודה" in text and "Syntax error" in text
    assert "לא חולץ אף קובץ" not in text


def test_photorec_without_a_log_there_is_no_evidence_it_ran(tmp_path):
    case = photorec_room(tmp_path)
    (case / "photorec.nolog").write_text("")
    assert go(case) == "rc=2", output(case, "photorec")
    assert "לא הותיר יומן" in output(case, "photorec")


def test_photorec_a_log_that_stops_before_the_end_is_partial_even_with_files_saved(tmp_path):
    case = photorec_room(tmp_path)
    (case / "photorec.abort").write_text("")
    assert go(case) == "rc=2", output(case, "photorec")
    assert "לא סיים את החיפוש" in output(case, "photorec")


def test_photorec_a_non_zero_exit_is_partial_even_with_a_complete_log(tmp_path):
    case = photorec_room(tmp_path)
    (case / "rc.photorec").write_text("3")
    assert go(case) == "rc=2", output(case, "photorec")
    assert "חלקי" in output(case, "photorec")


@pytest.mark.parametrize("claimed", ["5", "2"])
def test_photorec_a_log_total_that_is_not_what_the_destination_holds_is_partial(tmp_path, claimed):
    case = photorec_room(tmp_path)
    (case / "total.log").write_text(claimed)
    assert go(case) == "rc=2", output(case, "photorec")
    assert f"דיווח {claimed} קבצים ונספרו ביעד 3" in output(case, "photorec")


def test_photorec_a_destination_that_filled_up_is_partial(tmp_path):
    case = photorec_room(tmp_path)
    (case / "df.after").write_text("100")
    assert go(case) == "rc=2", output(case, "photorec")
    assert "היעד התמלא" in output(case, "photorec")


@pytest.mark.parametrize("arg", ["", "sda", "/dev/../sda", "/dev/loop0", "/dev/sdz", "/dev/sdb", "/dev/sdb2", "/dev/sda1"])
def test_photorec_no_explicit_whole_disk_or_the_stick_runs_nothing(tmp_path, arg):
    case = photorec_room(tmp_path)
    assert go(case, arg) == "rc=2", output(case, "photorec")
    assert calls(case) == "", calls(case)
    assert not (case / "usbdata/recovered").exists()


def test_photorec_a_destination_on_the_source_disk_is_refused(tmp_path):
    case = photorec_room(tmp_path)
    assert go(case, mounts='"$SYSROOT/dev/sda1" "$CASE/usbdata" vfat') == "rc=2"
    assert "הדיסק שממנו קוראים" in output(case, "photorec") and calls(case) == ""


def test_photorec_not_enough_space_is_refused_before_the_run(tmp_path):
    case = photorec_room(tmp_path)
    (case / "df.kb").write_text("2")
    assert go(case) == "rc=2" and "אין מספיק מקום" in output(case, "photorec")
    assert calls(case) == ""


def test_photorec_a_missing_binary_is_not_checked(tmp_path):
    case = photorec_room(tmp_path)
    (case / "bin/photorec").unlink()
    hide(case, "photorec")
    assert go(case) == "rc=2" and "הכלי photorec חסר" in output(case, "photorec")


def test_photorec_with_a_server_and_no_channel_nothing_runs(tmp_path):
    case = photorec_room(tmp_path)
    assert go(case, mode="normal") == "rc=2" and "אין עדיין ערוץ שמירה לשרת" in output(case, "photorec")
    assert calls(case) == ""
