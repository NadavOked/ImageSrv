"""#4956: K11 בגל המשך שנפתח מעצמו, או אחרי `room_rejoin` -- בלי "כתוב מחדש".

עד כאן ה-ledger נשמר ל-K11 רק במסלול "כתוב מחדש" (`interrupt.settle` -> `resume.snapshot`). בגל שנפתח מעצמו
אין צילום, והדיווח הראשון של הגל (`chunkledger.note_report` -> `forget_others`) מוחק את ה-ledger **לפני**
שהסוכן שואל `/agent/resume`: ב-`agent/imagesrv-agent` הפונקציה `progress_loop` (דיווח עם `targets` מיד,
ואז כל 2 ש') מתחילה לפני `run_restore_drawers`, וזו קוראת ל-`resume_round` שמודדת קריאה ורק אז שואלת.
ברזל 08/12 (T3, `brain_decisions` 40295): RESTART "אין לדיסק הזה ledger", ו-77.98GB נכתבו במקום כ-55%.

כאן אותו סדר בדיוק, דרך הפונקציות שהנקודות קוראות להן: הדיווח הראשון של הגל החדש, ואחריו השאלה.

**בקרה שלילית:** החזרת `server/rounds/chunkledger.py` ו-`server/brain/resume.py` לבסיס (שניהם, יחד) מפילה את
הטסט הראשון על הערך: `verdict == "restart"` עם "אין לדיסק הזה ledger" (ו-`ledger == {}`), במקום `resume`.
"""

from __future__ import annotations

import types

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import resume
from server.rounds import chunkledger as L

from test_brain_resume_2528 import MAC, _ask, _interrupted, _rows, conn   # noqa: F401 -- conn is a fixture
from test_chunk_ledger_2533 import SIZE, rec


def _first_report(conn, wave: str) -> None:
    """הדיווח הראשון של הגל `wave`: `targets` בלי `durable` (הסוכן עוד לא כתב), כמו ש-/agent/progress מוסר אותו."""
    assert L.note_report(types.SimpleNamespace(conn=conn), MAC,
                         {"session_id": wave, "targets": [{"dev": "sda", "bytes_written": 0, "state": "waiting"}]}) == []


def test_an_automatic_wave_resumes_from_the_ledger_its_first_report_erased(conn):
    _interrupted(conn)                                   # ses_1 wrote 50+2 chunks on S1; no "כתוב מחדש", no snapshot
    _first_report(conn, "ses_2")
    assert L.of_disk(conn, "S1", SIZE) == {}, "the report erased the ledger"

    got = _ask(conn, session="ses_2")[0]
    assert (got["verdict"], got["enforced"], got["ledger"]) == ("resume", False, {"3": 50, "1": 2}), got
    assert "חסרות 50 מתוך 102" in got["reason"]
    row = _rows(conn)[0]
    assert (row["mode"], row["verdict"], row["round_id"]) == ("shadow", "RESUME", "ses_2")


def test_enforce_on_an_automatic_wave_sends_the_resume(conn):
    _interrupted(conn)
    _first_report(conn, "ses_2")
    db.set_setting(conn, resume.SETTING, "enforce")
    got = _ask(conn, session="ses_2")[0]
    assert (got["verdict"], got["enforced"]) == ("resume", True), got


@pytest.mark.parametrize("wave, image", [
    ("ses_1", "img_aaaaaa"),        # a report of the same wave erases nothing, and keeps nothing
    ("ses_2", "img_bbbbbb"),        # the wave writes another image: not a continuation of the same write
])
def test_what_is_not_a_continuation_stays_restart(conn, wave, image):
    _interrupted(conn)
    _first_report(conn, wave)
    got = _ask(conn, session=wave, image=image)[0]
    assert got["verdict"] == "restart" and "אין לדיסק הזה ledger" in got["reason"], got


def test_the_later_waves_ledger_wins_over_an_older_rewrite_snapshot(conn):
    """"כתוב מחדש" אחרי גל 1 (50 חתיכות), גל 2 כתב עד 80 וכבה שוב, וגל 3 נפתח מעצמו: K11 שוקל את 80, לא את 50."""
    _interrupted(conn)
    resume.snapshot(conn, {"id": "room_1", "image_id": "img_aaaaaa"}, [MAC])
    _first_report(conn, "ses_2")
    rec(conn, [{"part": 3, "ranges": [[0, 79]]}], round_id="ses_2")
    _first_report(conn, "ses_3")
    assert _ask(conn, session="ses_3")[0]["ledger"] == {"3": 80}
