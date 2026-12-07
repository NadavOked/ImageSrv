"""#3995 (Nadav 22/11, metal on build-1): the TPM is not a disk.

`tpm-clear` sat under "מחיקת דיסקים" (domain `wipe`) and the red warning above it said "make sure this is the
right computer **and disk**" -- but the TPM is a chip on the motherboard and the run view has no disk to choose.
Now it is under "חומרה" (domain `hw`, which mockup 14 already draws as a category), and the warning names the
computer only whenever the tool takes no disk or partition (`kind` 0 or 3 of `arg_kind`). The disk wording stays
for the erasers (`disk:`) and for a partition picker (`part:`).

The GUI is checked on its source, like tests/test_native_gui_tools.py (no compiler on the Windows station).
What is NOT done here, and stays open on #3995: choosing several disks / all disks in one confirmation.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_C = (ROOT / "native-gui" / "src" / "tools_sample.c").read_text(encoding="utf-8")
CATALOG = json.loads((ROOT / "server" / "tools_catalog.json").read_text(encoding="utf-8"))
HW_SH = (ROOT / "agent" / "lib" / "tools" / "tools_hw.sh").read_text(encoding="utf-8")
TOOLS_C = (ROOT / "native-gui" / "src" / "screens_tools.c").read_text(encoding="utf-8")


def test_tpm_clear_is_listed_under_hardware_not_under_disk_erasing():
    row = next(l for l in HW_SH.splitlines() if l.startswith("tpm-clear|"))
    assert row.split("|")[1] == "hw", row
    assert row.split("|")[3] == "destroy"   # still the red confirmation, only the category moved


def test_the_destroy_warning_names_the_disk_only_when_the_tool_takes_one():
    call = re.search(r"if \(level == 2\) y \+= alert_box\((.*?)\) \+ 12;", TOOLS_C, flags=re.S)
    assert call, "the level-2 alert box of the run view was not found"
    text = call.group(1)
    assert "kind == 1 || kind == 2 ?" in text
    plural, with_disk, without_disk = re.findall(r'"(ודאו שזה[^"]*)"', text)   # the multi-disk wipe's plural comes first (feat/3995-multi-disk-wipe)
    assert plural == "ודאו שזה המחשב והדיסקים הנכונים לפני שממשיכים."
    assert with_disk == "ודאו שזה המחשב והדיסק הנכונים לפני שממשיכים."
    assert without_disk == "ודאו שזה המחשב הנכון לפני שממשיכים."
    assert "והדיסק" not in without_disk


def test_the_console_toolbox_lists_the_tpm_under_hardware_not_under_erasing():
    """Nadav 01/12: the same move in the console's toolbox page (`server/tools_catalog.json`, group per card)."""
    row = next(t for t in CATALOG["tools"] if t["id"] == "tpm-clear")
    assert row["group"] == "חומרה" and "חומרה" in CATALOG["groups"]
    assert row["risk"] == "destroy"                     # only the category moved, not the red confirmation
    assert row["moved_from"] == "מחיקה לפני מסירה/מכירה"
    erase = [t["id"] for t in CATALOG["tools"] if t["group"] == "מחיקה לפני מסירה/מכירה"]
    assert "tpm-clear" not in erase and len(erase) == 9


def test_the_gui_sample_of_the_toolbox_has_the_same_category():
    row = next(l for l in SAMPLE_C.splitlines() if l.lstrip().startswith('"tpm2-clear|'))
    assert row.split("|")[1] == "hw", row
