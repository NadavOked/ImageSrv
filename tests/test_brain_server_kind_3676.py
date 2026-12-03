"""#3676 (אפיק #3653), הכרעה 10 של נדב ב-20/11: סוג ישות "שרת" ב-`BRAIN_KIND_HE`.

שאלות המשתמש של #3676 (מחיקת אזורי עבודה יתומים, שימור טבלאות, תקרת העברה בין שרתים, אתחול אחרי התקנה) הן על **השרת**
עצמו ולא על משכפל, דיסק או סבב. בלי סוג כזה ב-`memory.KINDS` אי אפשר לפתוח עליהן שאלה (`open_ask` מסרב לסוג לא מוכר),
ובלי תרגום הקונסולה הייתה מציגה `server` באנגלית בעמודת "על מה" ובמסנן.

נבדק: הסוג מוכר לזיכרון ולערוץ; שאלה על `("server", "<מזהה>")` נפתחת ונקראת בחזרה עם הסוג; ו**אותו שם** ("שרת") בשלושת
המקומות שמתרגמים סוג: `server/brain/say.py`, `server/static/brain_asks.js`, ובדף השאלות (דרך `BRAIN_KIND_HE`).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from server import db
from server.brain import ask, memory, say

REPO = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)
KEEP = ask.Option("keep", "להשאיר את אזורי העבודה")
DELETE = ask.Option("delete", "למחוק אזורי עבודה יתומים", destructive=True, verb_he="מחיקה",
                    consequence_he="אזורי העבודה יימחקו ולא יהיה אפשר לשחזר אותם")
SPEC = ask.Spec(point="T1", title_he="נמצאו אזורי עבודה יתומים", options=(KEEP, DELETE), safe_default="keep", ttl_s=600)


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "kind.db")


def test_server_is_a_kind_the_memory_knows():
    assert "server" in memory.KINDS


def test_an_ask_about_the_server_opens_and_reads_back_with_its_kind(conn):
    asked = ask.open_ask(conn, SPEC, entity=("server", "primary"), now=NOW)
    assert asked is not None, "open_ask refused the kind (None = not asked)"
    assert [a["entity"] for a in ask.open_asks(conn, NOW)] == [{"kind": "server", "key": "primary"}]


def test_a_decision_about_the_server_is_remembered_not_refused(conn):
    saved = memory.record(conn, mode="shadow", rule="T1", point="T1", action="ASK", verdict="ASKED", reason="x",
                          entity=("server", "primary"))
    assert saved is not None, "record refused the kind (None = not remembered)"
    rows = conn.execute("SELECT entity_kind, entity_key FROM brain_decisions WHERE id = ?", (saved,)).fetchall()
    assert [(r["entity_kind"], r["entity_key"]) for r in rows] == [("server", "primary")]


def test_the_server_kind_has_the_same_hebrew_name_wherever_a_kind_is_translated():
    assert say.KIND_HE["server"] == "שרת"
    js = (REPO / "server" / "static" / "brain_asks.js").read_text(encoding="utf-8")
    assert re.search(r'const BRAIN_KIND_HE = \{[^}]*\bserver: "שרת"', js)
