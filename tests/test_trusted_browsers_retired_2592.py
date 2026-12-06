"""#2592 — הטבלה `trusted_browsers` (דפדפן זכור, #1085) הוצאה משימוש ונשארה בסכמה.

"דפדפן זכור" הוסר (63135798, #1243): כל כניסה עם MFA דורשת קוד. הטבלה נשארה
בסכמה כדי ש"חזור לגרסה" יעבוד, ונדב הכריע ב-30/11 (#2863) למחוק אותה, יחד עם
`smart_asks` (`test_smart_ask_removed_2044.py`), בגרסת סכמה 28. מה שננעל כאן: אין לה
קורא או כותב, היא אינה בסכמה, ורק פקודת ה-`DROP` שלה מופיעה ב-`db.py`, והתיעוד אינו
אומר שמשהו נמחק ממנה.

**בקרה שלילית:** הטסט השלישי נופל על main שלפני התיקון (`interfaces.md` כתב "מחיקת
`trusted_browsers`"). הראשון נשמר ירוק בשני המצבים ונופל רק כשמוסיפים קורא או כותב
לטבלה בקוד; שניהם נמדדו, והפקודות בגוף ה-PR.
"""

from __future__ import annotations

import re
from pathlib import Path
from interfaces_doc import interfaces_text  # #2579: the contract is split by domain

REPO = Path(__file__).resolve().parent.parent
TABLE = "trusted_browsers"
DROP = 'conn.execute("DROP TABLE IF EXISTS trusted_browsers")'
#: טקסט בלבד: קובצי bytecode ותמונות אינם "קוד שקורא".
TEXT = (".py", ".sh", ".js", ".sql", ".c", ".html", ".css", ".json", ".service", ".conf")
# משקל השארד מזכיר את שם קובץ הטסט בלבד (#4148).
ALLOWED_MENTIONS = {
    "tools/git/ci_shard_weights.json": re.compile(r'"tests/test_trusted_browsers_retired_2592\.py": \d+(?:\.\d+)?,?'),
}


def _mentions(roots: tuple[str, ...]) -> list[str]:
    hits = []
    for root in roots:
        for path in sorted((REPO / root).rglob("*")):
            if not path.is_file() or path.suffix not in TEXT:
                continue
            rel = path.relative_to(REPO).as_posix()
            allowed = ALLOWED_MENTIONS.get(rel)
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if TABLE in line and (allowed is None or not allowed.fullmatch(line.strip())):
                    hits.append(f"{rel}:{n}: {line.strip()}")
    return hits


def test_nothing_reads_or_writes_trusted_browsers_outside_its_drop():
    """The only code lines that name the table are its `DROP` in `db.py` (#2863); comments
    that explain the drop may name it too."""
    hits = _mentions(("server", "agent", "boot", "tools", "installer", "deploy", "native-gui"))
    code = [h for h in hits if not h.split(": ", 1)[1].lstrip().startswith(("#", "--"))]
    assert [h.split(": ", 1)[1] for h in code] == [DROP], hits
    assert code[0].startswith("server/db.py:"), hits


def test_the_table_is_dropped_from_the_schema():
    """RED on main before #2863: the CREATE is still in `SCHEMA` and nothing drops it."""
    from server import db
    assert TABLE not in db.SCHEMA


def test_the_interface_doc_does_not_claim_anything_is_deleted_from_it():
    """RED על main: `interfaces.md` כתב שאיפוס סיסמה מוחק את `trusted_browsers` ושיש
    עוגיית `imagesrv_trusted` שמדלגת על MFA; שניהם כבר לא קורים."""
    doc = interfaces_text()
    assert not re.search(r"מחיקת\s+`trusted_browsers`", doc)
    for n, line in enumerate(doc.splitlines(), 1):
        if "דפדפן זכור" in line or "הדפדפנים הזכורים" in line:
            assert "אין" in line or "מוסר" in line, f"interfaces.md:{n}: {line}"
    assert "שמדלגת על שלב 2" not in doc
