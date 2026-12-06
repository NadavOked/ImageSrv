"""#2231 -- רשומות האתחול (Boot####) בכרטיס המכונה, ומחיקת המתות מביניהן (מוקאפ 17, הכרעת נדב 01/12).

``GET  /api/console/machines/{mac}/boot-entries``        -- מה שהמכונה דיווחה, מי מתה, בקשה ממתינה, התוצאה האחרונה.
``POST /api/console/machines/{mac}/boot-entries/clean``  -- ``{"nums": ["0003", ...]}``: בקשה שנוסעת ב-hello הבא.

מנהל בלבד. בלי הקלדת מילה (נדב 10/10): האישור הוא חלון האישור בקונסולה, ו-``nums`` הוא רשימת מה שהוצג בו.
השרת מסרב לרשומה שאינה מתה **לפי הדיווח האחרון**, והסוכן בודק שוב מול ה-NVRAM -- שתי בדיקות, כי השנייה
היא של מי שרואה את הדיסק. 200 = הבקשה נרשמה, **לא** "נמחק": התוצאה חוזרת ב-hello (``last`` ב-GET).
הערוץ הוא של ``agent/bootentries.py``; כאן רק מי רשאי ומתי.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from server.agent import bootentries
from server.agent.api import ServerContext
from server.agent.registry import normalize_mac
from server.console import auth

#: מכונת בנייה ומשכפל. תחנות כיתה הן v2 (כמו WoL ואתחול מרחוק, ``wake_api.py``).
ROLES = ("build", "cloner")
CLASSROOM_V2 = "מחיקת רשומות אתחול לתחנות כיתה — v2"


def create_boot_entries_router(ctx: ServerContext) -> APIRouter:
    router = APIRouter(prefix="/api/console")
    _current, admin_only = auth.dependencies(ctx.conn)

    def _machine(mac: str) -> tuple[str, str]:
        canonical = normalize_mac(mac)
        if canonical is None:
            raise HTTPException(400, "MAC לא תקין")
        row = ctx.conn.execute(
            "SELECT g.role FROM machines m JOIN groups g ON g.id = m.group_id WHERE m.mac = ?",
            (canonical,)).fetchone()
        if row is None:
            raise HTTPException(404, "מכונה לא רשומה")
        return canonical, row["role"]

    def _busy(canonical: str, role: str) -> str | None:
        """למה אי אפשר עכשיו. הסוכן מטפל בבקשה רק כשהוא ממתין (hello), כך שמכונה שעובדת הייתה מחכה עד שהבקשה פגה."""
        if ctx.conn.execute("SELECT 1 FROM tasks WHERE mac = ? AND state IN ('pending', 'running')",
                            (canonical,)).fetchone():
            return "למחשב יש משימה פתוחה — בטלו אותה לפני מחיקת רשומות אתחול"
        if role == "cloner" and ctx.conn.execute(
                "SELECT 1 FROM room_rounds WHERE state IN ('active', 'closing') LIMIT 1").fetchone():
            return "יש סבב חדר פעיל — המשכפל יענה אחרי שיסתיים"
        return None

    @router.get("/machines/{mac}/boot-entries")
    def boot_entries(mac: str, _user=Depends(admin_only)):
        canonical, role = _machine(mac)
        return {**bootentries.view(ctx.conn, canonical), "busy": _busy(canonical, role),
                "supported": role in ROLES}

    @router.post("/machines/{mac}/boot-entries/clean")
    def clean_boot_entries(mac: str, body: dict, user=Depends(admin_only)):
        canonical, role = _machine(mac)
        if role not in ROLES:
            raise HTTPException(403, CLASSROOM_V2)
        busy = _busy(canonical, role)
        if busy is not None:
            raise HTTPException(409, busy)
        try:
            result = bootentries.request_clean(ctx.conn, canonical, body.get("nums"), user[0])
        except bootentries.Refused as refused:
            raise HTTPException(refused.status, {"code": refused.code, "error": refused.text}) from refused
        return {"requested": len(result["nums"]), **result}

    return router
