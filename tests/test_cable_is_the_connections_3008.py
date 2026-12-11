"""#3008 (נדב 12/11, הוכרע 23/11): כשל שסיבתו כבל/חריץ הוא של **החיבור** -- הדיסק לא מואשם.

לפני: רשומת כשל עם ``cause=cable`` נספרה כ-``failed_last`` ("נכשל בשיכפול הקודם"), ולכן כרטיס המשכפל בקונסולה (``bayChip`` /
``bayLines`` מתוך ``slotRule``, שהוא המוח) כתב על דיסק תקין שנכנס לחריץ בעייתי שהוא נכשל. אחרי: המוח מסווג אותו ``cable_failed`` --
**צבע צהוב** ומילים אחרות: "חיבור לא תקין", כמו שבב הטבלה והכותרת "חיבור של <שם> לא תקין".

**הכרעת נדב 23/11:** דיסק שהכשל הפתוח היחיד שלו הוא כבל **מותר כמקור, עם אזהרה** (כבל גרוע נראה בדרך כלל כקישור איטי או כשגיאות CRC). לפני כן היה
"לא מעתיקים ממנו". בטבלה זה kind ``caution``: צהוב שאינו חוסם לא מקור ולא יעד, והמשפט שלו הוא האזהרה. כשל של הדיסק עצמו (`failed_last`) נשאר לא מקור.

מה נבדק: (1) הפיצול ב-`failures_of`; (2) הסיווג: צהוב, מקור ויעד מותרים, אזהרה במילים של חיבור; (3) כשל של הדיסק עצמו גובר ונשאר לא מקור; (4) מה שלא כבל לא זז
(אדום, קריאה בלבד, חריץ של דיסק אחר); (5) הראיה שנרשמת; (6) המילים שהקונסולה כותבת הן המילים שהמוח שולח; (7) הסירוב של הקליטה וההפצה הישירה לא חל.
"""

from __future__ import annotations

import re

import pytest

from console_src import console_js
from server import db
from server.brain import diskcolor, memory
from server.disks import disk_rule

CABLE = {"serial": "S1", "port": 1, "cause": "cable"}
DISK_HIS = {"serial": "S1", "port": 1, "cause": "disk"}
DISK = {"serial": "S1", "port": 1, "smart": "ok"}
CABLE_HE = ("אזהרה: חיבור לא תקין — מותר להעתיק ממנו, אבל ייתכן שההעתקה תהיה איטית (קישור איטי או שגיאות CRC); "
            "כדאי לבדוק את הכבל. אפשר גם לכתוב עליו")
FAILED_LAST_HE = "נכשל בשיכפול הקודם — לא מעתיקים ממנו; אפשר לכתוב עליו"


def test_failures_of_splits_a_cable_cause_from_the_disks_own():
    assert disk_rule.failures_of([CABLE], DISK) == {"failed_last": False, "readonly": False, "cable_failed": True}
    assert disk_rule.failures_of([DISK_HIS], DISK) == {"failed_last": True, "readonly": False, "cable_failed": False}
    assert disk_rule.failures_of([{**DISK_HIS, "cause": "readonly"}], DISK) == {"failed_last": False, "readonly": True, "cable_failed": False}
    assert disk_rule.failures_of([], DISK) == {"failed_last": False, "readonly": False, "cable_failed": False}


def test_a_cable_cause_is_yellow_in_the_connections_words_not_the_disks():
    got = diskcolor.classify(DISK, [CABLE])
    assert (got["color"], got["reason"], got.get("warning"), got["source_reason"]) == ("yellow", "cable_failed", "cable_failed", None)
    assert got["warning_he"] == got["reason_he"] == CABLE_HE and got["warning_short_he"] == "חיבור לא תקין"
    assert "נכשל בשיכפול הקודם" not in got["warning_he"] + got["warning_short_he"]


def test_a_disk_whose_only_failure_is_a_cable_may_be_a_source_with_a_warning():
    """#3008, Nadav 23/11: a cable record is a caution -- the disk is a source and a target; the sentence is the warning (low speed)."""
    cable = diskcolor.classify(DISK, [CABLE])
    assert (cable["color"], cable["source"], cable["target"], cable["verdict"]) == ("yellow", True, True, "DISK_YELLOW")
    assert cable["source_reason"] is None and cable["source_reason_he"] is None
    assert "מותר להעתיק ממנו" in cable["warning_he"] and "איטית" in cable["warning_he"]


def test_a_failure_of_the_disk_itself_is_still_not_a_source():
    """The decision is about a cable ONLY: `failed_last` (the disk's own failure) stays yellow, not a source, still a target."""
    disk = diskcolor.classify(DISK, [DISK_HIS])
    assert disk["source_reason_he"] == FAILED_LAST_HE and (disk["color"], disk["source"], disk["target"]) == ("yellow", False, True)
    assert disk["warning"] is None


def test_a_cable_caution_does_not_loosen_red():
    """Group (ג), hard safety: red is never a target, with or without a cable record beside it."""
    red = diskcolor.classify({**DISK, "smart": "fail"}, [CABLE])
    assert (red["color"], red["target"], red["target_reason"]) == ("red", False, "smart_fail")


def test_a_failure_of_the_disk_itself_wins_over_a_cable_one():
    got = diskcolor.classify(DISK, [CABLE, DISK_HIS])
    assert (got["reason"], got["source_reason_he"], got["source"]) == ("failed_last", FAILED_LAST_HE, False)
    assert diskcolor.classify(DISK, [DISK_HIS, CABLE])["reason"] == "failed_last"      # not the order of the records


def test_what_is_not_a_cable_cause_did_not_move():
    red = diskcolor.classify({**DISK, "smart": "fail"}, [CABLE])
    assert (red["color"], red["reason"], red["target"]) == ("red", "smart_fail", False)   # a failing SMART beats the connection
    ro = diskcolor.classify(DISK, [{**DISK_HIS, "cause": "readonly"}])
    assert (ro["color"], ro["reason"]) == ("red", "smart_fail")
    other = diskcolor.classify(DISK, [{"serial": "OTHER", "port": 2, "cause": "cable"}])   # another serial in another drawer: nothing here
    assert (other["color"], other["reason"]) == ("green", None)
    none = diskcolor.classify(DISK, [])
    assert (none["color"], none["reason"]) == ("green", None)


def test_the_table_has_the_connection_row_and_its_words_are_the_table_chip():
    assert disk_rule.YELLOW == ("failed_last", "write_incomplete") and disk_rule.CAUTION == ("cable_failed",)
    assert disk_rule.REASON_SHORT_HE["cable_failed"] == "חיבור לא תקין"
    js = console_js()
    pill = re.search(r'cause === "cable"\) return chip\("y", "([^"]+)"\)', js)
    assert pill and pill.group(1) == disk_rule.REASON_SHORT_HE["cable_failed"]          # the disk tab says the same word


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "brain.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c


def test_the_brain_records_the_connection_verdict_with_its_evidence(conn):
    got = diskcolor.decide(conn, DISK, [CABLE], point="test", mac="aa:bb")
    assert got.get("warning") == "cable_failed" and got["source_reason"] is None
    (row,) = [r for r in memory.decisions(conn, kind="disk", key="S1", rule="K3") if r["action"] == "DISK_COLOR"]
    assert (row["verdict"], row["reason"]) == ("DISK_YELLOW", CABLE_HE)
    (facts,) = row["evidence"]
    assert facts["cable_failed"] is True and facts["failed_last"] is False and facts["reasons"] == ["cable_failed"]


def test_the_source_gate_lets_a_cable_disk_through_and_still_refuses_the_disks_own_failure(conn, monkeypatch):
    """The gate of capture and direct distribution (`disk_rule.source_refusal`): a cable record is no refusal (Nadav 23/11), `failed_last` is."""
    from server.rounds import room_state
    monkeypatch.setattr(room_state, "_disks", lambda c, mac: [{"dev": "sda", **DISK}])
    for failures, refusal in (([CABLE], None), ([DISK_HIS], FAILED_LAST_HE), ([CABLE, DISK_HIS], FAILED_LAST_HE)):
        monkeypatch.setattr(disk_rule, "machine_failures", lambda c, mac, disks, f=failures: f)
        assert disk_rule.source_refusal(conn, "aa:bb", "sda") == refusal, failures
