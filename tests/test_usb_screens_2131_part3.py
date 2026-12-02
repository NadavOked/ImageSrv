"""#2131 part 3 (mockups 07, 09, 11) -- the clone stick draws the screens the approved mockups draw.

The stick has no screens of its own: it runs the local clone's native screens with ``lc_usb=1`` (one
screen for the stick, the cloner and the build machine; the flag adds "הפעל מחדש", takes the "חזרה"
away and says there is no server to report to). So mockups 07 (the drawer's frame and tint, the honest
count), 09 (the failure's words) and 11 (the check after the write, green filling the blue) reach the
stick through that code -- and what could still go wrong is a place where ``usb`` changes the drawing.

This test draws the real screen for the same agent state twice, with and without ``lc_usb=1``, and
requires the stick's drawing to be the cloner's: the same words (the top bar's connection chip and clock
are the room's, not these screens', and are left out), and the same pixels of blue, green and red (the bars,
the tick, the frames).

**Negative control:** two mutations of production code that make the stick draw differently, each alone:
``screens_lcrun.c`` with the check's title ("בודק את הדיסקים") taken from the stick -> the words differ; and with the
drawer's read-back bar skipped when ``usb`` is set -> the pixels of green differ.
"""

from __future__ import annotations

import re

from test_readback_progress_2046 import driver, local_state, pytestmark_gui, show  # noqa: F401 -- the fixture and the native requirement

STICK = "lc_usb=1\n"
# The top bar's connection chip and clock ("סוכן לא ידוע · שרת: לא מחובר", "15:00 UTC") are the room's, not the
# screens of 07, 09 and 11: the stick has no server to be connected to. Everything under the bar is compared.
BAR = re.compile(r"^(סוכן |\d\d:\d\d)")


def pair(driver, tmp_path, rows, **kw):
    cloner = show(driver, tmp_path, local_state(rows, **kw), "cloner")
    kw["extra"] = kw.get("extra", "") + STICK
    stick = show(driver, tmp_path, local_state(rows, **kw), "stick")
    return cloner, stick


def same(cloner, stick):
    (cpx, cwords), (spx, swords) = cloner, stick
    assert spx == cpx, ("pixels of blue/green/red differ", spx, cpx)
    cwords, swords = [w for w in cwords if not BAR.match(w)], [w for w in swords if not BAR.match(w)]
    assert swords == cwords, ("the words differ", [w for w in swords if w not in cwords], [w for w in cwords if w not in swords])


@pytestmark_gui
def test_the_check_after_the_write_is_the_same_on_the_stick_mockup_11(driver, tmp_path):
    """Two drawers being read back (30%, 90%): green fills the blue, the title counts, the mean is the big number."""
    rows = [("verifying", "300|1000||-1", ""), ("verifying", "900|1000||-1", "")]
    cloner, stick = pair(driver, tmp_path, rows)
    same(cloner, stick)
    px, said = stick
    assert "בודק את הדיסקים — 0 מתוך 2 נבדקו" in said and "30%" in said and "90%" in said, said
    assert px["green"] > 800, px


@pytestmark_gui
def test_a_verified_drawer_and_a_check_that_stopped_are_the_same_on_the_stick_mockups_07_and_11(driver, tmp_path):
    """One drawer read whole ("אומת — זהה למקור"), one stopped at 18% with its reason: the green frame, the red
    frame, the red tick and the words."""
    reason = "מחיצה 2: האימות אחרי הכתיבה נכשל — הדיסק לא שמר את מה שנכתב"
    rows = [("done", "1000|1000|verified|-1", ""), ("failed", "180|1000||-1", reason)]
    cloner, stick = pair(driver, tmp_path, rows, extra="rb_mode=full\n")
    same(cloner, stick)
    px, said = stick
    assert "אומת — זהה למקור" in said and f"הבדיקה נכשלה ב-18%: {reason}" in said, said
    assert px["red"] > 400, px


@pytestmark_gui
def test_a_failed_write_is_the_same_on_the_stick_mockups_07_and_09(driver, tmp_path):
    """A drawer whose write failed: the red frame and tint, and a sentence about the drawer -- never a device name."""
    reason = "מחיצה 3: שגיאת כתיבה אחרי 91.6 GB"
    rows = [("writing", "", ""), ("failed", "", reason)]
    cloner, stick = pair(driver, tmp_path, rows, phase="copying")
    same(cloner, stick)
    px, said = stick
    assert px["red"] > 400, px
    assert not [s for s in said if "sdb" in s or "sda" in s or "sdc" in s], said
