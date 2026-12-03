"""#2023 (mock-up bundle B item 19, Nadav 01/12) -- the three ends of a drawer's check, as the result screen tells them.

A local clone whose inline read-back (#2043) rewrote a chunk and read it back right ends the drawer ``repaired``; one whose
check failed is red and stops; one that was not checked is ``unverified``. The mock-up: **fixed = orange** ("N חתיכות נכתבו
מחדש ותוקנו — מומלץ לבדוק את הדיסק"; "fixed" is not green), **failed = red**, **not checked = orange** ("לא נבדק"), and the
orange line is the first thing a drawer's card says, before its checks.

What was wrong:

* ``idle.sh end_problem`` had no word for ``repaired``: it fell to "האימות אחרי הכתיבה לא נרשם — לא ידוע אם מה שנכתב תקין"
  beside the true sentence -- a fixed drawer said it was not recorded. Now ``repaired`` keeps the error file's own line, and
  without a line it still says orange (never "ok").
* the result card put the orange reasons (the fixed chunks, "not checked") after the green checks; now they follow the
  note directly, as in the mock-up.

Negative control: ``idle.sh`` and ``screens_lcrun.c`` back to main.
"""

from __future__ import annotations

import pytest

from test_end_hold_2024 import CLEAN, end, needs_jq
from test_lc_progress_1437_1440 import DISK, DISK2, driver, needs_cc, screens  # noqa: F401 -- driver is a fixture

FIXED = "3 חתיכות נכתבו מחדש ותוקנו — מומלץ לבדוק את הדיסק (מחיצה 3)"
FAILED = "הבדיקה נכשלה ב-62%: חתיכה 214 לא תואמת גם אחרי כתיבה חוזרת (ניסיון 2 מתוך 2). הכתיבה נעצרה."
UNCHECKED = "מה שנכתב לא נבדק מול הדיסק — הרשימה לא ירדה"
NOT_RECORDED = "האימות אחרי הכתיבה לא נרשם"


def problem(tmp_path, files: dict[str, str]) -> str:
    out, _run = end(tmp_path, {"sda": files}, "end_problem sda")
    assert out.stdout.strip().endswith("rc=0"), out.stdout + out.stderr
    return out.stdout.strip().splitlines()[-2]


# --- the agent: what a drawer's end says ------------------------------------------------------


@needs_jq
def test_a_fixed_drawer_is_orange_with_its_own_line_and_never_not_recorded(tmp_path):
    got = problem(tmp_path, {"state": "done", "readback": "repaired", "error": FIXED})
    assert got == f"o|{FIXED}", got                       # orange, its sentence, and nothing about "not recorded"


@needs_jq
def test_a_fixed_drawer_without_its_line_is_still_orange_never_ok(tmp_path):
    got = problem(tmp_path, {"state": "done", "readback": "repaired"})
    assert got.startswith("o|") and "ותוקנו" in got and NOT_RECORDED not in got, got


@needs_jq
def test_an_unchecked_drawer_is_orange_with_the_agents_reason(tmp_path):
    got = problem(tmp_path, {"state": "done", "readback": "unverified", "readback_reason": UNCHECKED})
    assert got == f"o|{UNCHECKED}", got


@needs_jq
def test_a_drawer_with_no_record_of_its_check_stays_orange_not_recorded(tmp_path):
    assert problem(tmp_path, {"state": "done"}).startswith(f"o|{NOT_RECORDED}")


@needs_jq
@pytest.mark.parametrize("rb", ["verified", "sampled"])
def test_a_checked_drawer_is_clean(tmp_path, rb):
    assert problem(tmp_path, {**CLEAN, "readback": rb}) == "ok"


@needs_jq
def test_a_failed_drawer_is_red(tmp_path):
    got = problem(tmp_path, {"state": "failed", "error": FAILED})
    assert got == f"r|{FAILED}", got


# --- the screen: the three states, the orange line first -----------------------------------------------


STATE = ("lc_screen=local\nlc_inv=done\nlc_phase=done\n"
         + DISK + DISK2
         + "lc_disk=1|sda|Samsung 860|S1|500107862016|ok|ok|Windows|2|-1|500107862016|1|\n"
         + "lc_disk=4|sdd|Kingston A400|S4|500107862016|ok|ok||0|0|-1|0|\n"
         + "lc_run=sdc|206000000000|206000000000|900|0|sent|2||\n"
         + "lc_part=1|EFI|vfat|3030000000|3030000000|done|0\n"
         + f"lc_tgt=sda|done|206000000000|2|2|||{FIXED}|206000000000\n"
         + f"lc_tgt=sdb|failed|91600000000|2|1|||{FAILED}|206000000000\n"
         + "lc_tgt=sdd|done|206000000000|2|2||||206000000000\n"
         + "end_poweroff=0|localclone|2|3|1\n"
         + f"end_problem=sda|o|{FIXED}\nend_problem=sdb|r|{FAILED}\nend_problem=sdd|o|{UNCHECKED}\n")


@needs_cc
def test_the_result_screen_tells_the_three_states_and_the_orange_line_comes_first(driver, tmp_path):
    (drawn,) = screens(driver, tmp_path, STATE)
    for text in (FIXED, FAILED, UNCHECKED):
        assert text in drawn, (text, drawn)
    checks = [i for i, s in enumerate(drawn) if "xxh64" in s]
    assert checks, drawn
    # drawer 1 (the fixed one) is drawn first: its orange line is read before its green checks
    assert drawn.index(FIXED) < checks[0], drawn
    # the not-checked drawer (4): its line precedes ITS checks (the last "xxh64" line), not only the first drawer's
    assert drawn.index(UNCHECKED) < checks[-1], drawn
    assert sum(s.endswith("· הושלם, עם בעיה") for s in drawn) == 2, drawn   # the fixed and the not-checked; the failed says "נכשל"
    assert any(s.endswith("· נכשל") for s in drawn), drawn
    assert NOT_RECORDED not in "".join(drawn)
