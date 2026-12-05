"""#3994 -- the toolbox's scan of NTFS (`ntfs-recover-scan`, a `part:` picker) on a machine with no NTFS partition.

Build-1 (22/11) said "אין מחיצות במחשב הזה" with two full GPT disks. The line that dropped every real row was #4059
(`parts_parse`); what is left is what the screen says when partitions WERE read:

* the file is missing, or has lines and none could be read -> "לא הצלחנו לקרוא" (not checked), never "no partitions";
* the file is empty                                         -> "אין מחיצות במחשב הזה" (checked, none);
* partitions, every filesystem known, none NTFS             -> "אין מחיצת NTFS במחשב הזה (נמצאו: ext4 ×2)", no rows,
                                                               the run button off -- and never "no partitions";
* some filesystem could not be read (blkid "?")            -> not claimed absent: said, and the rows stay;
* an NTFS partition among them                              -> the picker as before.

On the real binary (`handle()` of main.c, the driver of test_native_gui_toolbox_649.py), lab only: no compiler on Windows.
The ext4 tool (`extundelete`, also a `part:` picker) is the guard: only the scan of NTFS names a filesystem.
"""
from __future__ import annotations

from pathlib import Path

from test_native_gui_toolbox_649 import BUILD, GUI_TOOLS, _emitted, _run, drv  # noqa: F401  (drv is the 649 fixture)

NTFS_SCAN = ("machine=BUILD-01\n"
             "ntfs-recover-scan|recover|סריקת קבצים שנמחקו מ-NTFS|ro|part:מחיצת NTFS|סורק קבצים שנמחקו ממחיצת ווינדוס.\n")
EXT_TOOL = ("machine=BUILD-01\n"
            "extundelete|recover|שחזור קבצים מ-Linux|ro|part:מחיצת ext3/ext4|מחזיר קבצים שנמחקו מ-ext3/4.\n")
RECOVER = ("f3", "click:tile6", "enter")          # TCAT_RECOVER, its first tool: the run view with the partition picker
EXT4_TWICE = "sda1|sda|500000000000|ext4|root\nsdb1|sdb|500000000000|ext4|data\n"
NOT_NTFS = "אין מחיצת NTFS במחשב הזה"
NO_PARTS = "אין מחיצות במחשב הזה."
NOT_READ = "לא הצלחנו לקרוא את המחיצות של המחשב הזה"


def _said(drv: Path, tmp_path: Path, parts: str | None, tools: str = NTFS_SCAN, *more: str) -> tuple[list[str], list[str]]:
    log = tmp_path / "text.log"
    out = _run(drv, tmp_path, BUILD, *RECOVER, *more, signed=True, tools=tools, parts=parts, textlog=log)
    said = [s.replace("\u200e", "") for s in log.read_text(encoding="utf-8").splitlines()]   # the bidi marks are not words
    return said, out


@GUI_TOOLS
def test_partitions_with_no_ntfs_are_said_with_what_was_found_and_are_not_no_partitions(drv, tmp_path):
    said, out = _said(drv, tmp_path, EXT4_TWICE)
    assert f"{NOT_NTFS} (נמצאו: ext4 ×2)." in said, said[-30:]
    assert NO_PARTS not in said and not any(s.startswith(NOT_READ) for s in said), said[-30:]
    assert "מחיצה sda1" not in said and "מחיצה sdb1" not in said, said[-30:]            # nothing to pick: no rows


@GUI_TOOLS
def test_what_was_found_names_each_filesystem_once_with_its_count(drv, tmp_path):
    said, _ = _said(drv, tmp_path, EXT4_TWICE + "sda2|sda|100000000|vfat|EFI\nsda3|sda|100000000||\n")
    assert f"{NOT_NTFS} (נמצאו: ext4 ×2, vfat ×1, בלי מערכת קבצים ×1)." in said, said[-30:]


@GUI_TOOLS
def test_an_empty_file_is_no_partitions_and_a_missing_file_is_not_read(drv, tmp_path):
    said, _ = _said(drv, tmp_path / "empty", "")
    assert NO_PARTS in said and not any(NOT_NTFS in s for s in said), said[-30:]
    said, _ = _said(drv, tmp_path / "missing", None)
    assert any(s.startswith(NOT_READ) for s in said), said[-30:]
    assert NO_PARTS not in said and not any(NOT_NTFS in s for s in said), said[-30:]


@GUI_TOOLS
def test_lines_that_parse_to_nothing_are_not_read_never_no_partitions(drv, tmp_path):
    """A file with text and not one row the GUI could take is a file it could not read -- the #4059 shape."""
    said, _ = _said(drv, tmp_path, "garbage without bars\n/dev/sda1 /dev/sda 1 ext4 x\n")
    assert any(s.startswith(NOT_READ) for s in said), said[-30:]
    assert NO_PARTS not in said and not any(NOT_NTFS in s for s in said), said[-30:]


@GUI_TOOLS
def test_a_filesystem_that_could_not_be_read_is_not_claimed_absent_and_the_rows_stay(drv, tmp_path):
    said, _ = _said(drv, tmp_path, "sda1|sda|500000000000|ext4|root\nsdb1|sdb|500000000000|?|\n")
    assert any(s.startswith("לא זוהתה מחיצת NTFS, ובכמה מחיצות (1)") for s in said), said[-30:]
    assert not any(NOT_NTFS in s for s in said), said[-30:]
    assert "מחיצה sda1" in said and "מחיצה sdb1" in said, said[-30:]


@GUI_TOOLS
def test_an_ntfs_partition_among_the_others_leaves_the_picker_as_it_was(drv, tmp_path):
    said, out = _said(drv, tmp_path, EXT4_TWICE + "sda3|sda|200000000000|ntfs|Windows\n", NTFS_SCAN, "click:part2", "click:run")
    assert not any(NOT_NTFS in s or "לא זוהתה" in s for s in said), said[-30:]
    assert "מחיצה sda3" in said, said[-30:]
    # the run is sent for that partition. The confirm field is empty: the scan is `ro`, and since #1270 (no typed-word confirmation)
    # only rw/destroy tools carry the machine name there -- the old expectation of "BUILD-01" came from before that
    assert "tool-run|ntfs-recover-scan|/dev/sda3|" in _emitted(out), out


@GUI_TOOLS
def test_the_run_button_does_nothing_when_no_partition_is_ntfs(drv, tmp_path):
    _, out = _said(drv, tmp_path, EXT4_TWICE, NTFS_SCAN, "click:part0", "click:run")
    assert not any(e.startswith("tool-run|") for e in _emitted(out)), out


@GUI_TOOLS
def test_only_the_scan_of_ntfs_asks_for_ntfs__the_ext4_tool_still_offers_the_ext4_partitions(drv, tmp_path):
    said, _ = _said(drv, tmp_path, EXT4_TWICE, EXT_TOOL)
    assert not any(NOT_NTFS in s for s in said), said[-30:]
    assert "מחיצה sda1" in said and "מחיצה sdb1" in said, said[-30:]
