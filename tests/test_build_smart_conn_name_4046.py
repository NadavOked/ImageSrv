"""#4046: חלון ה-SMART של מחשב הבנייה אומר את השם שהמפעיל נתן לחיבור, כמו המשכפל.

עד כה סיבת כבל בחלון (`disk_smart_ask`, main.c) קיבלה רק "דיסק N" מהמיפוי של המגירות, כי רשומת `disk_slot=`
לא נשאה את שם החיבור (`slot_names`, #704). הנוסח קבוע (#3859): "חיבור של <שם> לא תקין".

הסדר: שם שהמפעיל נתן, אחרת "דיסק N" של המיפוי, אחרת "חיבור של הדיסק לא תקין" -- ולעולם לא מספר שחושב כאן.

**בקרה שלילית:** מחזירים לבסיס את `slotnames.sh`, `state.c`, `ui.h` ו-`main.c`: בלי שדה רביעי ב-`disk_slot=` ובלי שם
ב-`disk_smart_ask`, החלון אומר "חיבור של דיסק 2 לא תקין" גם כשהמפעיל קרא לחיבור אחרת, והטסטים נופלים על הטקסט.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, GUI, _pkgconfig, posix
from test_drawer_map_gui_1495 import JQ, LIBS, _run
from test_smart_warning_window import CAPTURE, DRIVER, drive, states

NAME = "קוריאים · xx-7"
STUBS = ('drawer_slots_refresh() { return 1; }; slot_names_refresh() { return 1; }; list_disks() { echo sda sdc nvme0n1; }; '
         'disk_port() { case "$1" in sda) echo 1;; sdc) echo 3;; esac; }; ')

native_gui = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)


@requires_native(("bash", BASH))
def test_a_named_connection_carries_its_name_and_an_unnamed_one_adds_nothing(tmp_path):
    out = _run(tmp_path, STUBS + "disk_slot_records", names=f"ok\n1|{NAME}\n")
    assert out.splitlines() == [f"disk_slot=sda|2|SATA 0|{NAME}", "disk_slot=sdc|1|SATA 2",
                                "disk_slot=nvme0n1|3|NVMe 03:00.0"], out


@requires_native(("bash", BASH))
def test_no_names_file_leaves_the_record_as_it_was(tmp_path):
    out = _run(tmp_path, STUBS + "disk_slot_records")
    assert out.splitlines() == ["disk_slot=sda|2|SATA 0", "disk_slot=sdc|1|SATA 2", "disk_slot=nvme0n1|3|NVMe 03:00.0"], out


@JQ
def test_the_build_machine_state_takes_the_name_from_the_hello_answer(tmp_path):
    """gui_state reads `slot_names` from the hello's answer (slot_names_refresh), as the cloner's state does."""
    from test_class_deploy_switch import state_records
    pre = LIBS + 'list_disks() { echo sda sdc; }; disk_port() { case "$1" in sda) echo 1;; sdc) echo 3;; esac; }; '
    lines = state_records(tmp_path, {"drawer_slots": ["sata:3", "sata:1"], "slot_names": {"sata:1": NAME}}, shell_pre=pre)
    assert [ln for ln in lines if ln.startswith("disk_slot=")] == [
        f"disk_slot=sda|2|SATA 0|{NAME}", "disk_slot=sdc|1|SATA 2"], lines


# --- the window itself: the real main.c, driven with a state file ---------------------------------------

#: the driver of test_smart_warning_window, plus the window's reason words on every line it prints
DRIVER_REASON = DRIVER.replace('        printf("\\n"); fflush(stdout);\n    }\n    return 0;',
                               '        printf(" reason=%s\\n", a.sdlg.reason); fflush(stdout);\n    }\n    return 0;')
assert DRIVER_REASON != DRIVER, "the driver's last printf moved; update the replace"


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("sdlg4046")
    (d / "driver.c").write_text(DRIVER_REASON, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [posix(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL, env=dict(os.environ))
    assert build.returncode == 0, build.stderr
    return d / "drv"


BASE = ("task=none\nmachine_name=BUILD-01\nimage=img_1|Office 2024|Office\nfolder=Office\n"
        "disk=sda|Samsung SSD 870 EVO|500107862016|1|0\n"
        "dsmart=sda|failed_last|cable|S5Y2NX0R123456|1\n")


def _reason(driver: Path, tmp_path: Path, slot: str) -> str:
    out = drive(driver, tmp_path, CAPTURE, BASE + slot, "key:ENTER")
    last = states(out)[-1]
    assert "sdlg=capture" in last, out        # the cable cause is a warning: the window opens
    return last.split(" reason=", 1)[1]


@native_gui
def test_the_smart_window_says_the_name_the_operator_gave_the_connection(driver, tmp_path):
    assert _reason(driver, tmp_path, f"disk_slot=sda|2|SATA 0|{NAME}\n") == f"חיבור של {NAME} לא תקין"


@native_gui
def test_without_a_name_the_window_falls_back_to_the_drawer_then_to_no_number(driver, tmp_path):
    assert _reason(driver, tmp_path, "disk_slot=sda|2|SATA 0\n") == "חיבור של דיסק 2 לא תקין"
    assert _reason(driver, tmp_path, "") == "חיבור של הדיסק לא תקין"   # no record at all: never a number made up here
