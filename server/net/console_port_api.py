"""#2445 (שלב 3): ה-endpoint של **הבדיקה** לפני החלפת פורט הקונסולה -- קריאה בלבד, בלי לפתוח ובלי לסגור מאזין.

הכרעת נדב 20/11 ("מסכים רק הקונסולה", #3871) ותגובת 10/12 (חלון ההחזרה הוא 60 ש', `console_port_swap.WINDOW_S`).
המסך (מוקאפ מאושר) שואל כאן שתי שאלות לפני כפתור "שנה", ואינו מנחש אותן בעצמו:

* `GET  /ports/console-port` -- הפורט הנוכחי של הקונסולה (השורה `http_console` של `/ports`, כפי שנמדד), חלון ההחזרה, והאם יש סבב.
* `POST /ports/console-port/check` `{"port": N}` -- הכללים של `console_port.check` על המכונה הזו: `{"ok", "reason"}`.
  סירוב אינו שגיאת HTTP: הוא תשובה (200, `ok=false`) עם הסיבה בעברית. "לא הצלחנו לבדוק" הוא סירוב (עיקרון 5).

**לא כאן (ילדים של #2445):** ההחלפה עצמה (פתיחת מאזין שני לצד הישן, אישור מהפורט החדש, החזרה), חומת האש, `imagesrv.server` בקרנל,
bootstrap ו-grub.cfg, והמסך. עד שהם קיימים אין כאן endpoint שמשנה פורט, כדי שאי אפשר יהיה "לשנות" בלי שהחלקים האחרים קיימים.
"""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, HTTPException

from server.console import auth
from server.net import console_port, console_port_swap
from server.rounds import room_state

CONSOLE_ROW = "http_console"


def round_active(ctx) -> bool:
    """יש סבב חדר פעיל או סבב כיתה פעיל. שגיאה בקריאה עולה כחריגה: "לא נקרא" אינו "אין סבב"."""
    return bool(room_state.active_rounds(ctx.conn)) or ctx.store.active() is not None


def create_console_port_router(ctx, snapshot: Callable[[], list[dict]],
                               in_use: Callable[[int], bool | None] = console_port.probe_in_use) -> APIRouter:
    router = APIRouter(prefix="/ports/console-port")
    _current_user, admin_only = auth.dependencies(ctx.conn)

    def current_port() -> int:
        row = next((r for r in snapshot() if r.get("id") == CONSOLE_ROW), None)
        port = row.get("port") if row else None   # `/ports` מחזיר את הפורט כמחרוזת ("443")
        if not isinstance(port, str) or not port.isdigit():
            raise HTTPException(503, "לא נקרא: הפורט הנוכחי של הקונסולה אינו ידוע")
        return int(port)

    @router.get("")
    def state(user=Depends(admin_only)):
        del user
        return {"port": current_port(), "window_s": console_port_swap.WINDOW_S, "round_active": round_active(ctx)}

    @router.post("/check")
    def check(body: dict, user=Depends(admin_only)):
        del user
        verdict = console_port.check(body.get("port"), current=current_port(), round_active=round_active(ctx), in_use=in_use)
        return {"ok": verdict.ok, "reason": verdict.reason}

    return router
