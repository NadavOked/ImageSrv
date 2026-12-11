"""#2531: החסד של עוגייה שהוחלפה, והביטול לפי גיבוב -- בשכבה שגם ``auth`` וגם ``presence`` נשענים עליה.

``presence.revoke_one`` (ניתוק סשן ממסך הסשנים) קרא ל-``auth.revoke_hash``, ו-``auth.read_session`` קורא ל-``presence`` (נוכחות,
חוסר פעילות): ``presence`` ייבא את ``auth`` בתוך הפונקציה וסגר מעגל. ``revoke_hash`` מוחק גם את החסד (``_grace``), ולכן שניהם כאן.
``auth`` מחזיק את אותם שמות (``in_grace``, ``supersede``, ``revoke_hash``, ``GRACE_SECONDS``) ומעביר לכאן את **השעון שלו**
(``auth.time``), כדי שטסט שמקדים אותו ימשיך להקדים גם את החסד.

#2757: חידוש מחליף עוגייה בחדשה, והישנה מבוטלת (``revoked_tokens``) -- אבל בקשות שכבר יצאו מהדפדפן עם הישנה עוד בדרך.
לחסד קצר, בזיכרון בלבד, הן עוברות. ביטול אמיתי מוחק את החסד. אתחול שרת מאבד אותו, וזה בכיוון הבטוח.
"""

import threading
import time

from server.db import _settle, _write_lock, SqlConnection, writing

GRACE_SECONDS = 60
_grace: dict[str, float] = {}
_grace_lock = threading.Lock()


def in_grace(key: str, now: float) -> bool:
    """``key`` = גיבוב העוגייה."""
    with _grace_lock:
        until = _grace.get(key)
        if until is not None and until < now:
            del _grace[key]
            return False
        return until is not None


def open_grace(key: str, now: float) -> None:
    with _grace_lock:
        for stale in [k for k, t in _grace.items() if t < now]:
            del _grace[stale]
        _grace[key] = now + GRACE_SECONDS


def revoke_hash(conn: SqlConnection, token_hash: str, expires: float, now: float | None = None) -> None:
    """#2552: ביטול לפי הגיבוב -- מסך הסשנים של המנהל מכיר רק את ה-sha256 של העוגייה (``console_sessions``), לא אותה.
    ``expires`` = תפוגת העוגייה."""
    with _grace_lock:
        _grace.pop(token_hash, None)
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (time.time() if now is None else now,))
        conn.execute(
            "INSERT OR REPLACE INTO revoked_tokens (token_hash, expires_at) VALUES (?, ?)",
            (token_hash, expires),
        )
