"""#2528: יומן הכתיבה של משכפל שכבה לא נמחק לפני שהוא יכול לחזור.

ברזל 21/11 (פעמיים): K-LOST ב-180 ש' מחק את היומן, ו-WoL אפשרי רק 190 ש' אחרי כיבוי (#3504) ועוד ~35 ש' עלייה,
ולכן "המשך" אחרי כיבוי לעולם לא קרה. ההחלטה (K2 על `EXPIRE_LEDGER`, D21) מחזיקה עד `Config.resume_s` (260).
בצל (`brain_veto_mode`) זו שורה ב-`brain_decisions` ("היה חוסם"); הקוד הקיים עדיין מוחק.
"""

from __future__ import annotations

from server.brain import decide as brain
from server.brain.observe import Proposal
from tests.test_brain_decide_3064 import CFG, member, snap


def expire(mac="a", **kw):
    return Proposal("EXPIRE_LEDGER", "D21", (mac,), "lost", **kw)


def last(age, **kw):
    s = snap([member("a", age)], proposals=[expire(silent_s=age, **kw)])
    return brain.decide(s, CFG)[-1]


def test_a_cloner_silent_for_less_than_the_wake_window_keeps_its_ledger():
    got = last(200)                      # 180 < 200 < 260: LOST, but a WoL (190s) and a boot (~35s) can still bring it back
    assert got.verdict == brain.HOLD and "2528" in got.reason


def test_a_cloner_silent_past_the_window_loses_its_ledger_as_before():
    assert last(300).verdict == brain.PROCEED


def test_the_window_is_a_threshold_not_a_constant_in_the_judge():
    s = snap([member("a", 200)], proposals=[expire(silent_s=200)])
    assert brain.decide(s, brain.Config(suspect_s=30, lost_s=180, resume_s=190))[-1].verdict == brain.PROCEED


def test_other_destructive_actions_are_not_held_by_the_wake_window():
    s = snap([member("a", 200, state="lost")], proposals=[Proposal("FAIL_WAVE", "D16", ("a",), "x")])
    assert brain.decide(s, CFG)[-1].verdict == brain.PROCEED


def test_the_ceiling_still_ends_every_hold():
    assert last(200, held_s=1800).verdict == brain.PROCEED


def test_the_default_window_covers_wol_plus_boot():
    assert brain.Config().resume_s >= 190 + 35


# --- the real point: room._mark_lost passes the silence it measured BEFORE it overwrote updated_at ------------------

import logging  # noqa: E402

from server import db  # noqa: E402
from server.brain import veto  # noqa: E402
from tests.test_brain_veto_3064 import brain_lines, conn, kept, mark_lost, member as db_member, write_ledger  # noqa: E402,F401


def test_enforce_keeps_the_ledger_of_a_cloner_that_just_crossed_the_lost_line(conn):
    db_member(conn, "aa", 200)           # 20s past K-LOST: it can still be woken and come back
    write_ledger(conn, "aa")
    db.set_setting(conn, veto.SETTING, "enforce")
    mark_lost(conn)
    assert kept(conn, "aa")


def test_shadow_still_deletes_and_says_it_would_have_blocked(conn, caplog):
    db_member(conn, "aa", 200)
    write_ledger(conn, "aa")
    caplog.set_level(logging.INFO, logger="imagesrv.brain")
    mark_lost(conn)
    assert not kept(conn, "aa")
    k2 = [x for x in brain_lines(caplog) if x["rule"] == "K2"]
    assert [(x["point"], x["action"], x["say"]) for x in k2] == [("D21", "EXPIRE_LEDGER", "הווטו היה חוסם")]
