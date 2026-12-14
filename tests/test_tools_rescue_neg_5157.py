"""#5157 -- negative control for `agent/lib/tools/tools_rescue.sh` (ddrescue-image and safecopy): the mutants that
survived `test_tools_carve_2804.py` and `test_tools_recovery_cap_649.py`, each killed here.

Mutants (one at a time, `ship.py --mutate-base`) and the test that fails on each:

* the space the image needs counts what an earlier run already wrote the wrong way round / has no floor of 1 MB
  -> `test_a_continued_run_needs_the_floor_and_not_the_size_of_what_is_already_there`
* a mapfile block whose size is not hex is read (`case "$_trsb" in 0x*)`)  -> `test_a_map_with_a_decimal_size_is_not_read`
* the last check of `_trs_map_read` (a status line was found) is dropped  -> `test_a_map_of_comments_only_is_unreadable_and_not_empty`
* a map that covers MORE than the disk is trusted (`!=` became `-lt`)  -> `test_a_map_that_covers_more_than_the_disk_is_not_trusted`
* "an empty image file" (`-le 0` -> `-lt 0`) and "an image file that is not there" (the default size 0 -> 1)
  -> `test_a_map_that_says_data_was_copied_over_an_empty_or_missing_image_is_not_trusted`
* one unreadable byte is not red (`-gt 0` -> `-gt 1`)  -> `test_one_bad_byte_is_red`
* an unreadable bad-blocks list counts as "no bad blocks" (default -1 -> 0)  -> `test_safecopy_without_a_bad_blocks_list_is_not_green`
* an unknown tool id returns success  -> `test_an_unknown_id_is_rc_4`
* the model written to source.txt keeps its newline, bar or CR (`tr -d` became `cat`)  -> `test_the_model_in_source_txt_is_one_line_without_a_bar_or_a_carriage_return`

Two mutants are equivalent and are NOT tested: `[ -s "$1" ] || return 1` in `_trs_map_read` (an empty or missing map
leaves the status-line flag at 0, so the last line of the function returns 1 anyway), and the safecopy default size -1
-> 0 (it differs only for a source of 0 bytes, which `tooldest_source` refuses before anything runs).
"""

from __future__ import annotations

import pytest
from test_tools_carve_2804 import (
    BASH,
    SAFECOPY,
    SRC_BYTES,
    calls,
    fake,
    full_map,
    output,
    room,
    run,
    sh,
)

pytestmark = pytest.mark.skipif(not BASH, reason="bash")

IMG_KB = 2048


def folder_with_a_continued_image(case):
    """An earlier run of this disk: an image of IMG_KB KB and the source.txt that says it was this disk."""
    d = case / "usbdata/recovered/rescue/SER-sda"
    d.mkdir(parents=True)
    (d / "image.img").write_bytes(b"\0" * (IMG_KB * 1024))
    (d / "source.txt").write_text(f"{SRC_BYTES}|MODEL-sda\n")
    return d


def test_a_continued_run_needs_the_floor_and_not_the_size_of_what_is_already_there(tmp_path):
    case = room(tmp_path)
    folder_with_a_continued_image(case)
    (case / "df.kb").write_text("2000")                       # more than the 1 MB floor, less than 4 + 2048 + 1024
    _, rc = run(case, "ddrescue-image")
    assert rc == "rc=0", output(case, "ddrescue-image")
    (case / "df.kb").write_text("1023")                       # less than the floor: refused, however big the old image is
    _, rc = run(case, "ddrescue-image")
    assert rc == "rc=2" and "אין מספיק מקום" in output(case, "ddrescue-image"), output(case, "ddrescue-image")


def test_a_first_run_needs_the_size_of_the_source_plus_a_megabyte(tmp_path):
    case = room(tmp_path)
    (case / "df.kb").write_text("1027")                       # 4 KB of source + 1024
    _, rc = run(case, "ddrescue-image")
    assert rc == "rc=2" and "אין מספיק מקום" in output(case, "ddrescue-image")
    (case / "df.kb").write_text("1028")
    _, rc = run(case, "ddrescue-image")
    assert rc == "rc=0", output(case, "ddrescue-image")


def test_a_map_with_a_decimal_size_is_not_read(tmp_path):
    case = room(tmp_path)
    (case / "map").write_text(f"# Mapfile\n0x00000000     +               1\n0x00000000  {SRC_BYTES}  +\n", newline="\n")
    _, rc = run(case, "ddrescue-image")
    text = output(case, "ddrescue-image")
    assert rc == "rc=2" and "חסרה או לא נקראה" in text and "כל הדיסק הועתק" not in text, text


def test_a_map_of_comments_only_is_unreadable_and_not_empty(tmp_path):
    case = room(tmp_path)
    (case / "map").write_text("# Mapfile. Created by GNU ddrescue version 1.29\n# pos size status\n", newline="\n")
    _, rc = run(case, "ddrescue-image")
    text = output(case, "ddrescue-image")
    assert rc == "rc=2" and "חסרה או לא נקראה" in text and "ולא את כל הדיסק" not in text, text


def test_a_map_that_covers_more_than_the_disk_is_not_trusted(tmp_path):
    case = room(tmp_path)
    full_map(case, [(0, SRC_BYTES * 2, "+")])
    _, rc = run(case, "ddrescue-image")
    text = output(case, "ddrescue-image")
    assert rc == "rc=2" and "ולא את כל הדיסק" in text and "כל הדיסק הועתק" not in text, text


@pytest.mark.parametrize("image", [": > \"$img\"", "rm -f \"$img\""], ids=["empty", "missing"])
def test_a_map_that_says_data_was_copied_over_an_empty_or_missing_image_is_not_trusted(tmp_path, image):
    case = room(tmp_path)
    body = "printf 'ddrescue %s\n' \"$*\" >> \"$CASE/called\"\nimg=$3; map=$4\n" + image + "\ncp \"$CASE/map\" \"$map\"\nexit 0\n"
    fake(case / "bin", "ddrescue", body)
    _, rc = run(case, "ddrescue-image")
    text = output(case, "ddrescue-image")
    assert rc == "rc=2" and "קובץ האימג׳ ביעד ריק" in text and "כל הדיסק הועתק" not in text, text


def test_one_bad_byte_is_red(tmp_path):
    case = room(tmp_path)
    full_map(case, [(0, SRC_BYTES - 1, "+"), (SRC_BYTES - 1, 1, "-")])
    _, rc = run(case, "ddrescue-image")
    text = output(case, "ddrescue-image")
    assert rc == "rc=1" and "1 בתים לא נקראו" in text and "בלי בלוק פגום" not in text, text


def test_safecopy_without_a_bad_blocks_list_is_not_green(tmp_path):
    case = room(tmp_path)
    fake(case / "bin", "safecopy", SAFECOPY.replace('exit "$(cat', 'rm -f stage3.badblocks; exit "$(cat'))
    _, rc = run(case, "safecopy")
    text = output(case, "safecopy")
    assert rc == "rc=2" and "רשימת הבלוקים לא נקראה" in text and "בלי בלוק פגום" not in text, text
    assert "בלוקים שלא נקראו בשלב האחרון: -1" in text, "an unreadable list is -1, never 0"


def test_an_unknown_id_is_rc_4(tmp_path):
    case = room(tmp_path)
    out = sh(case, "tools_load; tools_rescue_run not-a-rescue-tool /dev/sda; echo rc=$?")
    assert out.stdout.splitlines()[-1] == "rc=4", (out.stdout, out.stderr)
    assert calls(case) == ""


def test_the_model_in_source_txt_is_one_line_without_a_bar_or_a_carriage_return(tmp_path):
    case = room(tmp_path)
    (case / "sysroot/sys/block/sda/device/model").write_bytes(b"MO|DEL\r\n")
    _, rc = run(case, "ddrescue-image")
    assert rc == "rc=0", output(case, "ddrescue-image")
    assert (case / "usbdata/recovered/rescue/SER-sda/source.txt").read_bytes() == f"{SRC_BYTES}|MODEL\n".encode()
