"""#2976 (נדב 12/11, הכרעה 15/11): שאלת חלוקת המקום של המשכפל (#1898) מופיעה גם אצל מי שיזם את הסבב.

עד כאן השאלה נשאלה רק על המסך של המשכפל ששואל; במחשב הבנייה שיזם את ההפצה הישירה נשאר "ממתין לתחילת הזרם", ובקונסולה
לא היה דבר. עכשיו המשכפל פותח אותה גם בערוץ האחיד של המוח (`ask.py`, #3654): הקונסולה מציגה אותה בפעמון ובחלון התשובה,
מחשב הבנייה שיזם את הסבב מציג אותה במסך שלו עם כפתורי התשובה, והמשכפל ממשיך להציג אותה בעצמו. **תשובה מאחד מהם
מספיקה** וסוגרת את השאלה בכולם; בלי תשובה — ברירת המחדל הבטוחה: לא נכתב.

השרת רק מגיש את השאלה ושומר את התשובה: את החלוקה עצמה (השורות) מחשב המשכפל, והוא זה שמבצע.
"""

from __future__ import annotations

from server.agent import registry
from server.brain import ask
from server.db import SqlConnection
from server.rounds import cloner_round

POINT = "SHARE"
#: תקרת ההמתנה היא תקרת שאלות המגירה בסוכן (`WAIT_SMART_GUI_S`, agent/lib/core/waits.sh).
TTL_S = 1800
SPLIT, SKIP = "split", "skip"
MAX_ROWS = 16     # `MAX_ASK_ROWS` של הגואי
OPTIONS = (
    ask.Option(SPLIT, "אשר וכתוב", outcome_he="החלוקה אושרה, והדיסק ייכתב"),
    ask.Option(SKIP, "דלג", outcome_he="הדיסק לא ייכתב"),
)


def _gb(raw: str) -> str:
    return f"{int(raw) / 1e9:.1f} GB"


def detail(rows: object) -> str | None:
    """שורות `פורט|מחיצה|עכשיו|אחרי` (בבייטים) כפירוט אחד. ``None`` = השורות אינן בצורה הזו: שאלה בחצי אינה נפתחת."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        return None
    parts = []
    for raw in rows:
        fields = raw.split("|") if isinstance(raw, str) else []
        if len(fields) != 4 or not all(f.isascii() and f.isdigit() and len(f) <= 15 for f in fields):
            return None
        port, idx = int(fields[0]), int(fields[1])
        disk = f"דיסק {port} · " if port > 0 else ""
        parts.append(f"{disk}מחיצה {idx}: {_gb(fields[3])} במקום {_gb(fields[2])}")
    return "\n".join(parts)


def _round_of(conn: SqlConnection, mac: str) -> str | None:
    """הסבב הפעיל שהמשכפל חבר בגל שלו (`None` = אין: שאלה כזו מופיעה רק בקונסולה ובמשכפל)."""
    row = conn.execute(
        "SELECT r.id FROM room_rounds r JOIN session_members m ON m.session_id = r.wave_session_id"
        " WHERE m.mac = ? AND r.state = 'active' ORDER BY r.created_at DESC LIMIT 1", (mac,)).fetchone()
    return row["id"] if row else None


def open_share(conn: SqlConnection, mac: str, rows: object) -> int | None:
    """השאלה הפתוחה, ומספרה; ``None`` = לא נפתחה (שורות פגומות, מכונה לא רשומה, או כשל כתיבה) והמשכפל שואל במסך שלו בלבד."""
    text, machine = detail(rows), registry.lookup(conn, mac)
    if text is None or machine is None:
        return None
    spec = ask.Spec(point=POINT, title_he=f"ממתין לאישור חלוקת המקום ב{cloner_round._who(machine)}", options=OPTIONS,
                    safe_default=SKIP, ttl_s=TTL_S)
    return ask.open_ask(conn, spec, entity=("machine", mac), round_id=_round_of(conn, mac), detail_he=text, mode="enforce")
