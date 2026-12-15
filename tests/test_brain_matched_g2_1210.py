"""#3321 (אפיק #3653, אכיפה): ``matched`` נכתב ב-`brain_decisions` לכללי G2 -- פסק המוח מול מה שהקוד הישן עשה **בפועל** באותו גל.

K-WRITE: הבסיס של `--write-kbps` מול הקצב שהמנוע בפועל החיל אחרי K8 (`writerate.old_match`, `settle_match`; החיווט ב-`ChunkEngine._write_kbps`).
החישוב הישן של הבסיס הוצא מהשרת באפס שינוי התנהגות (#3655), ולכן הערך הישן שנשאר הוא הקצב שיצא לשולח.

**בקרה שלילית:** מחזירים את `server/brain/writerate.py` ו-`server/rounds/chunksend.py` לבסיס: `settle_match` חסר, ולכן הטסטים של השורה ב-DB נופלים על
`matched IS NULL` במקום 1/0 (`AssertionError` על הערך), והטסטים הטהורים על `old_match` נופלים על `AttributeError` -- אלה לא הבקרה; השורות
שכותבות ל-DB דרך `_wave` הן הבקרה, ושומרי ה-NULL עוברים בשני המצבים.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import memory, silence, writerate

from test_chunksend_2533 import rig, wait_for   # noqa: F401 -- rig is a fixture

FLOOR = 50
BASE = FLOOR * writerate.KBPS_PER_MBS           # בדיקת כתיבה של 15MB/s: הרצפה קובעת, 400000


@pytest.fixture()
def conn(tmp_path):
    silence.forget()
    yield db.connect(tmp_path / "imagesrv.db")
    silence.forget()


# --- ההגדרה הטהורה ------------------------------------------------------------------------------------------------


def test_k_write_the_rate_that_went_out_equal_to_the_brains_base_is_a_match():
    assert writerate.old_match(BASE, BASE, "HOLD no change") is True


def test_k_write_a_rate_that_the_loop_changed_is_not_a_match():
    assert writerate.old_match(BASE, BASE * 2, "RAISE quiet") is False
    assert writerate.old_match(BASE, BASE // 2, "CUT rcvbuf") is False


@pytest.mark.parametrize("ruled", [None, "", 5, ["x"]])
def test_k_write_without_an_answer_of_the_loop_it_is_not_measured(ruled):
    """K8 לא ענה (או נפל): הקצב הסופי הוא הבסיס מעצם הבנייה -- לא הסכמה (עיקרון 5)."""
    assert writerate.old_match(BASE, BASE, ruled) is None
    assert writerate.old_match(BASE, BASE * 2, ruled) is None


@pytest.mark.parametrize("base,applied", [(0, BASE), (BASE, 0), (None, BASE), (BASE, None), (True, BASE), (BASE, "400000"), (-1, -1), (4.5, 4.5)])
def test_k_write_a_number_that_is_not_a_positive_whole_one_is_not_measured(base, applied):
    assert writerate.old_match(base, applied, "k8") is None


# --- הנתיב האמיתי: מנוע, K8, שורה ב-DB ------------------------------------------------------------------------------


def _wave(rig, conn, answer):
    """גל אחד של מחיצה אחת; `answer` הוא מה ש-K8 (`write_rate`) עונה, או `None` = לא מחובר. מחזיר את `--write-kbps` של הפקודה."""
    rig.members = ["a"]
    engine = rig.make()
    engine.brain_conn = conn
    engine.write_rate = None if answer is None else (lambda sid, part, base, serials: answer(base))
    assert rig.tell("a", 1, "listening", {"A1": []}, mbps=15)["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    cmd = rig.runner.commands[0]
    engine.stop()
    return int(cmd[cmd.index("--write-kbps") + 1])


def _row(conn):
    rows = [dict(r) for r in conn.execute("SELECT * FROM brain_decisions WHERE rule = 'K-WRITE' AND action = 'WRITE_BASE' ORDER BY id")]
    assert len(rows) == 1, rows
    return rows[0]


def test_k_write_row_is_matched_when_the_loop_kept_the_brains_base(rig, conn):
    assert _wave(rig, conn, lambda base: (base, "HOLD")) == BASE
    assert _row(conn)["matched"] == 1


def test_k_write_row_is_not_matched_when_the_loop_raised_the_rate(rig, conn):
    """אי-התאמה אמיתית: המוח אמר 400000 והמנוע שלח 900000."""
    assert _wave(rig, conn, lambda base: (900_000, "RAISE quiet")) == 900_000
    row = _row(conn)
    assert row["matched"] == 0
    assert row["outcome"], "ה-outcome שנכתב ברגע ההחלטה נשאר"


def test_k_write_row_stays_empty_when_the_loop_is_not_wired(rig, conn):
    assert _wave(rig, conn, None) == BASE
    assert _row(conn)["matched"] is None


def test_k_write_row_stays_empty_when_the_loop_answered_without_a_label(rig, conn):
    assert _wave(rig, conn, lambda base: (base, None)) == BASE
    assert _row(conn)["matched"] is None


def test_k_write_a_row_that_has_a_matched_is_not_overwritten(rig, conn):
    call = writerate.decide_base(conn, [("A1", 15)], {}, FLOOR, round_id="W-1", part=0)
    assert call is not None and call.row is not None
    memory._write(conn, "UPDATE brain_decisions SET matched = 1 WHERE id = ?", (call.row,))
    assert writerate.settle_match(conn, call, BASE * 3, "RAISE") is False         # ההשוואה נעשתה...
    assert conn.execute("SELECT matched FROM brain_decisions WHERE id = ?", (call.row,)).fetchone()[0] == 1   # ...והשורה לא נדרסה


def test_k_write_settle_match_never_raises_and_writes_nothing_without_a_row(conn):
    assert writerate.settle_match(None, None, BASE, "x") is None
    call = writerate.judge_base([("A1", 15)], {}, FLOOR)                           # בלי רישום: row=None
    assert call.row is None and writerate.settle_match(conn, call, BASE, "x") is None
    assert conn.execute("SELECT COUNT(*) FROM brain_decisions").fetchone()[0] == 0
