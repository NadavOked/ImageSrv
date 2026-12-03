"""#3674 (A38, מוקאפ מאושר 20/11 מסך 3): "לאתחל ל-Windows" -- מה שהקונסולה עונה בערוץ, הסוכן עושה כמו הכפתור במסך הכשל.

``power_action: "windows"`` בתשובת ה-hello (idle.sh ``power_check``) מבצע את אותה פונקציה שהכפתור במסך הכשל מבצע (hold.sh
``hold_windows``): BootNext לדיסק המקומי שנקרא בחזרה, ורק אז אתחול; בלי רשומה -- הסיבה במסך, והמכונה נשארת. הבדיקות מריצות את
bash האמיתי של הסוכן מול פונקציות מערכת מזויפות. ``poweroff`` ו-``reboot`` נשארים כמו שהיו.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

from pathlib import Path

from native import requires_native

from test_agent import BASH, posix, sh
from agentlib import flat_lib

pytestmark = requires_native(("bash", BASH))

LIB = flat_lib()


def power(tmp_path: Path, action: str, boot_next: str) -> tuple[str, str]:
    """``power_check`` על תשובה שנושאת ``action``; מחזיר (מה שהודפס, מה שנרשם בקריאות המערכת)."""
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    calls = tmp_path / "calls"
    calls.write_text("", encoding="utf-8")
    state = run / "fail.state"
    state.write_text("fail=1\n", encoding="utf-8", newline="\n")
    out = sh(
        f'export RUN_DIR={posix(run)!r}; . {posix(LIB)}/common.sh; . {posix(LIB)}/idle.sh; . {posix(LIB)}/hold.sh; '
        f'log() {{ printf "LOG %s\\n" "$*"; }}; sync() {{ :; }}; '
        f'json_get() {{ echo {action}; }}; '
        f'reboot() {{ printf "REBOOT %s\\n" "$*" >> {posix(calls)!r}; }}; '
        f'safe_poweroff() {{ printf "POWEROFF %s\\n" "$*" >> {posix(calls)!r}; }}; '
        f'boot_next_local() {{ echo {boot_next!r}; }}; '
        'RESP=resp; power_check; echo "rc=$?"; cat "$RUN_DIR/fail.state"'
    )
    return out, calls.read_text(encoding="utf-8")


def test_windows_sets_the_next_boot_to_the_local_disk_and_reboots_like_the_button(tmp_path):
    out, calls = power(tmp_path, "windows", "set:Boot0003")

    assert calls.strip() == "REBOOT -f", calls
    assert "BootNext set:Boot0003 -- rebooting to Windows" in out and "rc=0" in out


def test_windows_with_no_local_boot_entry_says_why_on_the_screen_and_does_not_reboot(tmp_path):
    out, calls = power(tmp_path, "windows", "failed:אין רשומת Boot#### של דיסק מקומי")

    assert calls == "", "אתחול בלי BootNext שנקרא בחזרה"
    assert "fail_step=אי אפשר לבחור מכאן את Windows (אין רשומת Boot#### של דיסק מקומי)" in out


def test_reboot_and_poweroff_stay_as_they_were(tmp_path):
    _, rebooted = power(tmp_path, "reboot", "set:Boot0003")
    _, off = power(tmp_path, "poweroff", "set:Boot0003")

    assert rebooted.strip() == "REBOOT -f" and off.strip() == "POWEROFF power: the console asked to power off"


def test_an_unknown_action_does_nothing(tmp_path):
    out, calls = power(tmp_path, "teleport", "set:Boot0003")

    assert calls == "" and "rc=0" in out
