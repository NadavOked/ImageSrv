"""#3723 (המקרה של 19/11) -- K-STALL ("הזרם נעצר ולא הכונן") לא נאמר כשהשידור נגמר אבל `send_done` מתעכב בגלל מדווח מאוחר.

הפצה ישירה, שורה 12636 ב-`brain_decisions` (10:46:21Z, `lab/vm-direct-1119/step4c`): `send_done` נרשם רק ב-10:48:50, אחרי שהמדווח
המאוחר (MC2, ניתוק כרטיס של 40 ש') שוחרר. עד אז אין ביומן ראיה שהשידור הסתיים, ו-K-STALL כתב "כל 2 המגירות הכותבות עצרו יחד: הזרם נעצר".
`status.log` של אותו סבב ב-10:46:22: MC1 `7516389888 / 7516389888` (קיבלה הכול), MC2 `6773978610 / 7516389888` (90%, חסרו לה חתיכות
והיא חיכתה להשלמה). מגירה שקיבלה את כל הבייטים שלה אינה מחכה לזרם, ולכן "כולן עצרו יחד" לא אמר דבר על הזרם.

התיקון: מגירה שהגיעה ל-`bytes_total` אינה נספרת בהכרעה (ראיה חיובית בלבד: בייטים שאינם נקראים = עדיין נספרת). נשארה מגירה אחת
שממתינה, ומגירה בודדת שעצרה היא **המגירה** (`NOT_MEASURED`), לא הזרם.

מה נבדק: (1) המקרה עצמו, במספרים של `status.log`; (2) שתי מגירות שעוד חסרים להן בייטים וכולן עצרו -- עדיין `STREAM_STALLED` (בקרה: עצירת
זרם אמיתית לא מוסתרת); (3) שלוש מגירות, אחת שלמה: שתי הממתינות מכריעות; (4) בייטים שאינם נקראים אינם "שלם"; (5) דרך מסך החדר: בלי שורה ב-`brain_decisions`.
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import memory, silence, veto
from server.rounds import room

R = "room_3d9d57f5"
WAVE = "ses_7b436ebb"
TOTAL = 7516389888


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    silence.forget()
    c = db.connect(tmp_path / "brain.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    veto.forget()
    silence.forget()


def _drawer(written, total=TOTAL, stalled=400, state="writing") -> dict:
    return {"state": state, "stalled_s": stalled, "bytes_written": written, "bytes_total": total}


def _machines(*drawers) -> list[dict]:
    return [{"drawer_list": list(drawers)}]


def test_the_case_of_1119_one_drawer_has_everything_so_the_stall_is_the_other_drawer_not_the_stream():
    machines = _machines(_drawer(7516389888), _drawer(6773978610))         # MC1, MC2 at 10:46:22 (status.log)
    got = silence.judge_stall(machines, R)
    assert got.verdict == "NOT_MEASURED", got
    assert got.verdict != "STREAM_STALLED" and "complete=1" in got.evidence
    assert "כבר קיבלו את כל הבייטים" in got.reason


def test_two_drawers_that_still_miss_bytes_and_all_stopped_are_still_a_stalled_stream():
    """הבקרה: המנגנון החדש לא מסתיר עצירת זרם אמיתית."""
    got = silence.judge_stall(_machines(_drawer(6773978610), _drawer(5000000000)), R)
    assert got.verdict == "STREAM_STALLED", got
    assert not any(e.startswith("complete=") for e in got.evidence)


def test_every_drawer_complete_is_not_a_stream_stall_either():
    got = silence.judge_stall(_machines(_drawer(TOTAL), _drawer(TOTAL)), R)
    assert got.verdict == "NOT_MEASURED" and "complete=2" in got.evidence, got


def test_a_complete_drawer_does_not_vote_and_the_waiting_ones_do():
    machines = _machines(_drawer(TOTAL), _drawer(6000000000), _drawer(5000000000))
    got = silence.judge_stall(machines, R)
    assert got.verdict == "STREAM_STALLED" and "complete=1" in got.evidence, got
    assert "כל 2 המגירות הכותבות" in got.reason and "1 כבר קיבלו" in got.reason
    moving = silence.judge_stall(_machines(_drawer(TOTAL), _drawer(6000000000, stalled=5), _drawer(5000000000)), R)
    assert moving.verdict == "NOT_STALLED", moving                       # מי שממתינה וזזה עדיין מונעת "הזרם נעצר"


@pytest.mark.parametrize("written, total", [
    (None, TOTAL), (TOTAL, None), (TOTAL, 0), (0, 0), (True, True), ("100", "100"), (TOTAL + 1, True), (-1, TOTAL),
])
def test_bytes_that_are_not_read_are_not_complete(written, total):
    """עיקרון 5: "לא ידוע" אינו "קיבלה הכול". מגירה כזו נשארת בהכרעה, והעצירה נשפטת כמו קודם."""
    got = silence.judge_stall(_machines(_drawer(written, total), _drawer(6000000000)), R)
    assert got.verdict == "STREAM_STALLED", (written, total, got)


def test_through_the_room_screen_nothing_is_recorded_for_the_case_of_1119(conn):
    machines = _machines(_drawer(7516389888), _drawer(6773978610))
    for _ in range(3):
        assert room._stream_stalled(machines, conn, R, WAVE) is False
    assert memory.decisions(conn, rule="K-STALL", limit=16) == []
    both = _machines(_drawer(6773978610), _drawer(5000000000))
    assert room._stream_stalled(both, conn, R, WAVE) is True               # הבקרה: שתיהן חסרות -- עצירה אמיתית נרשמת
    assert len(memory.decisions(conn, rule="K-STALL", limit=16)) == 1
