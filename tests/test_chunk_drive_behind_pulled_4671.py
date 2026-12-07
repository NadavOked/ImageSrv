"""#4671 (D25, 02/12 20:45): `chunk_drive_behind` אמר "הדיסק פיגר אחרי הזרם" על דיסק שנשלף שנייה קודם.

הרצף מהראיה (`lab/metal-1126/runs/d25-return`): המשכפל דיווח `ended` של מעבר 1 במחיצה 3, והדיסק `naa...91ac` בו מסומן
`failed` + `pulled` (הסוכן: "הכונן נעלם" 20:45:13), עם 136 חתיכות ש-`chunkcast recv` ספר כ"דולגו". דיסק שיצא מהזרם לא פיגר
אחריו: הכשל שלו נרשם ביומן בשמו (`disk_failure`), ושורת "פיגר" היא סיבה שגויה (עיקרון 5). דיסק חי שדולג אצלו כן פיגר, ונשאר
עם השורה. מה שהסוכן אמר נשמר בטבלה בכל מקרה.

בקרה שלילית: `chunkpass.py` ו-`chunksend.py` מוחזרים לבסיס; הטסט נכשל על השורה שנכתבה על הדיסק שנשלף.
"""

from __future__ import annotations

import json

import pytest

from server import db
from test_chunksend_2533 import ALL, SID, rig, wait_for     # noqa: F401 -- rig הוא fixture

pytestmark = pytest.mark.filterwarnings("ignore")

PULLED = "naa.5002538da02991ac"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _ended(rig, mac, targets):
    """`ended` של מעבר 1 כפי שהסוכן שולח (`_chunk_body`): לכל דיסק serial, `failed`, ובנשלף גם `pulled`, ו-`skipped`."""
    return rig.engine.report(SID, mac, {"part": 3, "pass": 1, "state": "ended", "targets": [
        {"serial": serial, "write_mbps": 120, "failed": failed, **({"pulled": True} if failed else {}),
         "skipped": skipped, "durable": [{"part": 3, "ranges": ranges}]}
        for serial, failed, skipped, ranges in targets]})


def test_a_pulled_drive_is_not_said_to_have_fallen_behind_but_a_live_one_is(rig, conn):
    engine = rig.make()
    engine.passlog.conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    _ended(rig, "a", [("A1", False, 5, ALL)])                                    # slow but alive: it did fall behind
    _ended(rig, "b", [(PULLED, True, 136, [[0, 3]])])                            # pulled a second ago
    _ended(rig, "c", [("C1", False, 0, ALL)])
    said = rig.named("chunk_drive_behind")
    assert len(said) == 1 and said[0].startswith("a A1: 5 חתיכות"), said        # nothing about the pulled drive
    assert not any(PULLED in line for line in said), said
    row = next(r for r in conn.execute("SELECT * FROM chunk_pass_counters WHERE mac = 'b' AND pass = 1"))
    assert row["skipped"] == 136 and json.loads(row["skipped_json"]) == {PULLED: 136}    # what the agent said is kept
