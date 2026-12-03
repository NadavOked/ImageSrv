"""#3058 (mockup 19, Nadav 01/12) -- the Windows password reset in the native GUI: the partition, the user, the red window.

Run on the real binary (`handle()` of main.c, as test_native_gui_toolbox_649.py does), lab only -- no compiler on Windows:

* step 1 is a radio list of the partitions a Windows was FOUND on (`tool-winparts`, #3993) -- never a typed path, never a
  partition the agent did not identify; exactly one found is already chosen; "המשך" asks the bridge to run **win-users**
  on that partition (a read-only run, no confirmation) -- and nothing destructive is sent yet;
* the users are read out of that run's text (the table `chntpw -l` prints), never typed;
* step 2 lists them; "אפס סיסמה…" opens the red window, and only its red button sends `win-blank-password` with `DEV:USER`;
* a listing that did not end in a table is said, in orange, and is never "no users" (principle 5).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from test_native_gui_toolbox_649 import (BUILD, DRIVER, GUI, GUI_SRC_DIR, GUI_TOOLS, _emitted, _run, _states)  # noqa: F401
import shutil

REPO = Path(__file__).resolve().parent.parent

TOOLS = """machine=BUILD-01
win-blank-password|windows|איפוס סיסמה מקומית|destroy|winuser:איזו מחיצה היא Windows?|מאפס סיסמה מקומית לריקה.
win-users|windows|רשימת משתמשי Windows|ro||מציגה משתמשים מקומיים ומצב נעילה.
"""
PARTS = ("sda2|sda|1073741824|ntfs|Recovery\nsda3|sda|254000000000|ntfs|Windows\nsdb1|sdb|511000000000|ntfs|Data\n"
         "sdb2|sdb|237000000000|ntfs|OS\n")
WINDOWS_AT = "sda3|sda|254000000000|ntfs|Windows\nsdb2|sdb|237000000000|ntfs|OS\n"   # the two of those four with a SAM (tool-winparts)
ONE_WINDOWS = "sda3|sda|254000000000|ntfs|Windows\n"
TABLE = ("=== משתמשים מקומיים ב-Windows ===\nSAM: /run/win-mnt/Windows/System32/config/SAM\n"
         "| RID -|---------- Username ------------| Admin? |- Lock? --|\n"
         "| 01f4 | Administrator                  | ADMIN  | dis/lock |\n"
         "| 03e8 | teacher                        |        | *BLANK*  |\n"
         "| 03e9 | student                        |        |          |\n"
         "| 03ea | דוד כהן                        |        |          |\n")
WINDOWS_TILE = "click:tile3"          # TCAT_WINDOWS: the fourth tile of mockup 14's categories
OPEN = ("f3", WINDOWS_TILE, "enter")                  # the reset tool is open (the first row of the Windows tile)
STEP1 = (*OPEN, "click:part0")                        # ... and the first Windows found, sda3, is chosen


@pytest.fixture(scope="module")
def drv(tmp_path_factory) -> Path:
    """The 649 driver plus one click name for a user card of step 2 (HIT_WINPW_USER_BASE + n, see test_the_user_cards_hit_ids...)."""
    patched = DRIVER.replace('else if (!strcmp(n, "run")) id = HIT_TOOL_RUN;',
                             'else if (!strcmp(n, "run")) id = HIT_TOOL_RUN;\n'
                             '            else if (!strncmp(n, "wuser", 5)) id = 4800 + atoi(n + 5);')   # HIT_WINPW_USER_BASE, as a number: the driver must build on a tree without it
    assert patched != DRIVER, "the driver changed: the click name could not be added"
    d = tmp_path_factory.mktemp("winpw-drv")
    (d / "drv.c").write_text(patched % {"main_c": (GUI_SRC_DIR / "main.c").as_posix()}, encoding="utf-8")
    srcs = subprocess.run(["make", "-s", "-C", str(GUI), "print-gui-src"], capture_output=True, text=True, timeout=60,
                          check=True, stdin=subprocess.DEVNULL).stdout.split()
    pk = subprocess.run(["pkg-config", "--cflags", "--libs", "pangocairo", "cairo", "libdrm"], capture_output=True,
                        text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    cc = shutil.which("cc") or shutil.which("gcc")
    build = subprocess.run([cc, "-O1", "-std=c11", "-D_GNU_SOURCE", f"-I{GUI_SRC_DIR}", "-o", str(d / "drv"), str(d / "drv.c"),
                            *[str(GUI / s) for s in srcs if s != "src/main.c"], *pk, "-lm"],
                           capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr[-3000:]
    return d / "drv"


def listing_done(tmp_path: Path, text: str, rc: int = 0) -> str:
    """The bridge's answer to the win-users run: id|rc|<output file>|<seq>."""
    out = tmp_path / "win-users.out"
    out.write_text(text, encoding="utf-8", newline="\n")
    return f"result:win-users|{rc}|{out.as_posix()}|1"


def go(drv: Path, tmp_path: Path, *actions: str, table: str = TABLE, rc: int = 0, winparts: str | None = WINDOWS_AT):
    tmp_path.mkdir(parents=True, exist_ok=True)
    log = tmp_path / "text.log"
    done = listing_done(tmp_path, table, rc)
    acts = [done if a == "LISTED" else a for a in actions]
    out = _run(drv, tmp_path, BUILD, *acts, signed=True, tools=TOOLS, parts=PARTS, textlog=log, winparts=winparts)
    return out, log.read_text(encoding="utf-8")


@GUI_TOOLS
def test_two_steps_then_the_red_window_then_the_reset(drv, tmp_path):
    out, said = go(drv, tmp_path, *STEP1, "click:run", "LISTED", "click:wuser2", "click:run", "click:ok")
    sent = [line for line in _emitted(out) if line.startswith("tool-run|")]
    assert sent == ["tool-run|win-users|/dev/sda3|",                                 # step 1: a read-only listing, no confirmation
                    "tool-run|win-blank-password|/dev/sda3:student|BUILD-01"], sent    # step 2: DEV:USER, after the red window
    assert "שלב 1 מתוך 2" in said and "שלב 2 מתוך 2" in said, said
    for name in ("Administrator", "teacher", "student"):                              # the users came from the table
        assert name in said, name
    assert "מנהל · חשבון מושבת או נעול" in said and "בלי סיסמה" in said and "יש סיסמה" in said, said
    assert "לאפס את הסיסמה של student?" in said, said                                 # the window names the user
    assert "הסיסמה של student נמחקת, והחשבון נכנס בלי סיסמה." in said, said
    assert re.search(r"^אפס סיסמה$", said, flags=re.M), said                          # the red button's own word


@GUI_TOOLS
def test_step_one_sends_nothing_destructive_and_the_window_is_not_opened_by_the_continue_button(drv, tmp_path):
    out, _ = go(drv, tmp_path, *STEP1, "click:run")
    s = _states(out)
    assert s[-1]["confirm"] == "0", s[-1]                                             # "המשך" opens no confirmation
    assert [line for line in _emitted(out) if "win-blank-password" in line] == [], out


@GUI_TOOLS
def test_cancel_in_the_window_sends_no_reset(drv, tmp_path):
    out, _ = go(drv, tmp_path, *STEP1, "click:run", "LISTED", "click:wuser2", "click:run", "click:cancel")
    assert not [line for line in _emitted(out) if "win-blank-password" in line], out
    assert _states(out)[-1]["confirm"] == "0"


@GUI_TOOLS
def test_no_user_is_chosen_for_you(drv, tmp_path):
    out, said = go(drv, tmp_path, *STEP1, "click:run", "LISTED", "click:run")      # "אפס סיסמה…" with nobody picked
    assert _states(out)[-1]["confirm"] == "0", _states(out)[-1]
    assert not [line for line in _emitted(out) if "win-blank-password" in line], out


@GUI_TOOLS
def test_a_name_that_cannot_travel_is_shown_but_never_sent(drv, tmp_path):
    out, said = go(drv, tmp_path, *STEP1, "click:run", "LISTED", "click:wuser3", "click:run", "click:ok")
    assert "דוד כהן" in said and "השם כולל תווים שאי אפשר להעביר מכאן" in said, said
    assert not [line for line in _emitted(out) if "win-blank-password" in line], out
    assert _states(out)[-1]["confirm"] == "0"


@GUI_TOOLS
def test_a_listing_that_is_not_a_table_is_orange_never_no_users(drv, tmp_path):
    out, said = go(drv, tmp_path, *STEP1, "click:run", "LISTED", table="chntpw: finished\n")
    assert "לא נקרא אף משתמש מהטבלה של הכלי" in said, said
    assert "שלב 2 מתוך 2" not in said, said                                           # no step 2 on a guess
    assert "? לא הצלחנו לבדוק" in said, said                                         # rc 2's card, not green
    assert "✓ הסתיים" not in said, said


@GUI_TOOLS
def test_a_refused_listing_stays_what_the_tool_said(drv, tmp_path):
    out, said = go(drv, tmp_path, *STEP1, "click:run", "LISTED", rc=2,
                   table="לא ניתן לבדוק: ntfs-3g.probe החזיר 14 על /dev/sda3.\nלא נכתב ולא נקרא דבר.\n")
    assert "ntfs-3g.probe" in said and "שלב 2 מתוך 2" not in said, said
    assert "? לא הצלחנו לבדוק" in said, said


@GUI_TOOLS
def test_back_from_the_users_is_one_step_back_and_the_listing_is_asked_again(drv, tmp_path):
    out, _ = go(drv, tmp_path, *STEP1, "click:run", "LISTED", "esc", "click:run")
    assert [line for line in _emitted(out) if line.startswith("tool-run|")] == ["tool-run|win-users|/dev/sda3|"] * 2, out
    assert _states(out)[-2]["tools"] == "1"                                           # Esc did not leave the toolbox


def test_the_button_that_opens_the_red_window_is_red_words_not_blue_and_not_solid():
    shots = (GUI_SRC_DIR / "screens_tools.c").read_text(encoding="utf-8")
    assert "users ? TB_GHOST_DANGER" in shots, "step 2's button is not the ghost-danger one"
    home = (GUI_SRC_DIR / "screens_tools_home.c").read_text(encoding="utf-8")
    ghost = re.search(r"TB_GHOST_DANGER\) \{([^}]*)\}", home).group(1)
    assert "danger" in ghost and "bg =" not in ghost, ghost                            # red line and words, the fill stays the surface


def test_the_user_cards_hit_ids_are_the_ones_the_driver_clicks():
    assert re.search(r"HIT_WINPW_USER_BASE\s*=\s*4800", (GUI_SRC_DIR / "ui.h").read_text(encoding="utf-8"))


# --- #3993 + #3058, Nadav 02/12: the cards are the Windows the agent found; one found is chosen; nothing is typed -----------

def runs(out: list[str]) -> list[str]:
    return [line for line in _emitted(out) if line.startswith("tool-run|")]


@GUI_TOOLS
def test_the_cards_are_the_windows_found_not_every_partition(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN)
    assert "מחיצה sda3" in said and "מחיצה sdb2" in said, said
    for other in ("sda2", "sdb1"):                      # in tool-parts (NTFS too), but no SAM was found on them
        assert f"מחיצה {other}" not in said, (other, said)


@GUI_TOOLS
def test_a_partition_the_agent_did_not_identify_cannot_be_clicked_into_a_run(drv, tmp_path):
    out, _ = go(drv, tmp_path, *OPEN, "click:part2", "click:run")    # a third card does not exist: tool-parts has more rows than there are cards
    assert "nohit part2" in out and runs(out) == [], out


@GUI_TOOLS
def test_exactly_one_windows_found_is_already_chosen(drv, tmp_path):
    out, _ = go(drv, tmp_path, *OPEN, "click:run", winparts=ONE_WINDOWS)     # no click on a card at all
    assert runs(out) == ["tool-run|win-users|/dev/sda3|"], out


@GUI_TOOLS
def test_two_windows_found_nothing_is_chosen_for_you(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN, "click:run", "enter")      # the button and the Enter key: neither runs anything with nobody chosen
    assert runs(out) == [], out
    assert "מחיצה sda3" in said and "מחיצה sdb2" in said, said     # both cards are there, to be chosen by a person


@GUI_TOOLS
def test_no_windows_found_is_said_in_orange_as_not_found_never_as_no_windows(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN, "click:run", winparts="")
    assert "לא נמצאה התקנת Windows שאפשר לקרוא" in said and "ייתכן שהדיסק מוצפן" in said, said
    assert runs(out) == [], out


@GUI_TOOLS
def test_a_scan_that_was_not_read_is_not_none(drv, tmp_path):
    out, said = go(drv, tmp_path, *OPEN, "click:run", winparts=None)
    assert "לא הצלחנו לקרוא את המחיצות" in said, said
    assert "לא נמצאה התקנת Windows" not in said, said
    assert runs(out) == [], out


@GUI_TOOLS
def test_the_arrow_keys_walk_only_the_windows_found(drv, tmp_path):
    out, _ = go(drv, tmp_path, *OPEN, "down", "down", "down", "enter")      # past the last card: stays on the last, sdb2
    assert runs(out) == ["tool-run|win-users|/dev/sdb2|"], out


@GUI_TOOLS
def test_the_users_tool_on_its_own_takes_no_input_and_runs_at_once(drv, tmp_path):
    out, said = go(drv, tmp_path, "f3", WINDOWS_TILE, "down", "enter")     # the second row: win-users, whose args are empty
    assert runs(out) == ["tool-run|win-users||"], out
