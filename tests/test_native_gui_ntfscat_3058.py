"""#3058 -- `windows-ntfs-cat` in the native GUI: a partition from the cards, the file's path typed under them.

Before: the one argument was a text field ("/dev/sda2:/Users/a.docx"), and nobody can read a device name off a machine they
are standing at. Now the row is `partfile:<label>`: the same partition cards as every `part:` tool (only the cards: no new
kind of screen), and a field under them for the path *inside* the partition -- the one thing that cannot be picked.
The GUI sends `/dev/<partition>:<path>`, the argument the agent already took.

Run on the real binary (`handle()` of main.c, like test_native_gui_winpw_3058.py); lab only -- no compiler on Windows.
"""
from __future__ import annotations

import pytest

from test_native_gui_toolbox_649 import BUILD, GUI_TOOLS, _emitted, _run, _states, drv  # noqa: F401

TOOLS = """machine=BUILD-01
windows-ntfs-cat|windows|קריאת קובץ מתוך NTFS|ro|partfile:איזו מחיצה?|שולף קובץ ממחיצת NTFS כשווינדוס לא עולה.
"""
PARTS = "sda1|sda|104857600|vfat|EFI\nsda2|sda|1073741824|ntfs|Recovery\nsda3|sda|254000000000|ntfs|Windows\n"
OPEN = ("f3", "click:tile3", "enter")        # the Windows tile, its one row
CARD = "click:part2"                         # sda3, the third card


def typed(text: str) -> list[str]:
    return [f"c:{c}" for c in text]


def go(drv, tmp_path, *actions, parts=PARTS):
    log = tmp_path / "text.log"
    out = _run(drv, tmp_path, BUILD, *actions, signed=True, tools=TOOLS, parts=parts, textlog=log)
    return out, log.read_text(encoding="utf-8")


def runs(out):
    return [line for line in _emitted(out) if line.startswith("tool-run|")]


@GUI_TOOLS
def test_the_cards_and_the_path_field_are_both_on_the_run_view(drv, tmp_path):
    _, said = go(drv, tmp_path, *OPEN)
    assert "איזו מחיצה?" in said and "מחיצה sda3" in said and "מחיצה sda2" in said, said
    assert "נתיב הקובץ במחיצה" in said, said


@GUI_TOOLS
def test_a_card_and_a_typed_path_run_the_tool_on_that_partition(drv, tmp_path):
    out, _ = go(drv, tmp_path, *OPEN, CARD, *typed("/Users/a.docx"), "click:run")
    assert runs(out) == ["tool-run|windows-ntfs-cat|/dev/sda3:/Users/a.docx|"], out


@GUI_TOOLS
def test_the_arrow_keys_pick_the_card_and_enter_runs_it(drv, tmp_path):
    out, _ = go(drv, tmp_path, *OPEN, "down", "down", "down", *typed("/x.txt"), "enter")      # the first "down" lands on the first card
    assert runs(out) == ["tool-run|windows-ntfs-cat|/dev/sda3:/x.txt|"], out


@GUI_TOOLS
def test_a_path_without_a_partition_is_not_run_and_no_partition_is_chosen_for_you(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN, *typed("/Users/a.docx"), "click:run", "enter")      # the button is off; Enter asks and is told why
    assert runs(out) == [], out
    assert "בחרו מחיצה" in said, said


@GUI_TOOLS
@pytest.mark.parametrize("path", ["", "Users/a.docx", "/Users/my file.docx"])
def test_a_partition_without_a_usable_path_is_not_run(drv, tmp_path, path):
    out, _ = go(drv, tmp_path, *OPEN, CARD, *typed(path), "click:run")
    assert runs(out) == [], (path, out)


@GUI_TOOLS
def test_partitions_that_were_not_read_are_not_an_empty_list(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN, *typed("/x"), "click:run", parts=None)                # no tool-parts file at all
    assert runs(out) == [], out
    assert "לא הצלחנו לקרוא את המחיצות" in said, said


@GUI_TOOLS
def test_no_ntfs_partition_is_said_and_nothing_runs(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN, "click:part0", *typed("/x"), "click:run", parts="sda1|sda|104857600|vfat|EFI\n")
    assert runs(out) == [], out
    assert "אין מחיצת NTFS במחשב הזה" in said, said
    assert _states(out)[-1]["confirm"] == "0"
