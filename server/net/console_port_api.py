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

from fastapi import APIRouter, Depends, HTTPException, Request

from server.console import auth
from server.net import console_port, console_port_swap
from server.rounds import room_state

CONSOLE_ROW = "http_console"


def round_active(ctx) -> bool:
    """יש סבב חדר פעיל או סבב כיתה פעיל. שגיאה בקריאה עולה כחריגה: "לא נקרא" אינו "אין סבב"."""
    return bool(room_state.active_rounds(ctx.conn)) or ctx.store.active() is not None


def create_console_port_router(ctx, snapshot: Callable[[], list[dict]],
                               in_use: Callable[[int], bool | None] = console_port.probe_in_use,
                               swap_of: Callable[[], object | None] = lambda: None) -> APIRouter:
    """`swap_of()`: המבצע (`console_port_exec.ConsolePortSwap`) או `None` כשאין כזה בתהליך (#5039) -- ואז החלפה עונה 503."""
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
        swap = swap_of()
        return {"port": current_port(), "window_s": console_port_swap.WINDOW_S, "round_active": round_active(ctx),
                "pending": swap.pending() if swap is not None else None}

    @router.post("/check")
    def check(body: dict, user=Depends(admin_only)):
        del user
        verdict = console_port.check(body.get("port"), current=current_port(), round_active=round_active(ctx), in_use=in_use)
        return {"ok": verdict.ok, "reason": verdict.reason}

    def executor():
        swap = swap_of()
        if swap is None:
            raise HTTPException(503, "אין מבצע החלפת פורט בתהליך הזה: לא הוחלף דבר")
        return swap

    @router.post("")
    def start(body: dict, user=Depends(admin_only)):
        """#5039: פותח מאזין שני בפורט החדש **לצד הישן**. הפורט הנוכחי נשאר עד שמאשרים מהכתובת החדשה בתוך החלון."""
        del user
        verdict = executor().start(body.get("port"))
        if not verdict.ok:
            return {"ok": False, "reason": verdict.reason}
        return {"ok": True, "reason": "", "pending": executor().pending(), "window_s": console_port_swap.WINDOW_S}

    @router.post("/confirm")
    def confirm(request: Request, user=Depends(admin_only)):
        """אישור = בקשה שהגיעה **בפורט החדש**. הפורט נקרא מהסוקט (`scope["server"]`), לא מגוף הבקשה."""
        del user
        server = request.scope.get("server")
        arrived_on = server[1] if isinstance(server, (tuple, list)) and len(server) == 2 else None
        decision = executor().confirm(arrived_on)
        return {"committed": decision.action == console_port_swap.COMMIT, "action": decision.action,
                "reason": console_port_swap.REASON_HE.get(decision.reason, decision.reason)}

    return router
