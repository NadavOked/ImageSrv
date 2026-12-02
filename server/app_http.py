"""#3003/#2594: small pieces of the HTTP wiring — the no-stale-cache middleware of the console, the server's
version for the GUI header, and the kiosk's room wake.

Moved out of `server/app.py` as is, with no change in behaviour (#3003/#2594, Nadav 30/11); `server.app` still exports every name.
"""

from __future__ import annotations

from server.net import wol
from server.paths import REPO_ROOT
from server.runtime import ServerRuntime
from .update import current_version, default_hooks as default_update_hooks
from server.rounds.room import CLONERS_GROUP


class ConsoleNoStaleCache:
    """קבצי הקונסולה מתעדכנים עם השרת. בלי revalidation, עדכון גרסה
    משאיר אצל המשתמשים JS ישן מול API חדש — באגים בלתי ניתנים לשחזור.

    middleware גולמי ולא @app.middleware: העטיפה של Starlette בונה כל
    תשובה מחדש וממקטינה את שמות הכותרות — כולל של /boot, שם GRUB חייב
    "Content-Length" באותיות גדולות (ראו boot/http.py). כאן נוגעים אך
    ורק בתשובות הקונסולה; כל השאר עובר כמות שהוא."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/console"):
            await self.inner(scope, receive, send)
            return

        async def send_no_cache(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() != b"cache-control"]
                headers.append((b"Cache-Control", b"no-cache"))
                message = {**message, "headers": headers}
            await send(message)

        await self.inner(scope, receive, send_no_cache)


def _server_version(rt: ServerRuntime):
    """#1252: תג ה-git של השרת לכותרת הגואי (`/agent/state`) — אותו מקור
    כמו `/me.version` (#915) ואותה ברירת מחדל לתיקיית העץ (#748)."""
    repo_dir = rt.repo_dir or REPO_ROOT
    hooks = {**default_update_hooks(), **(rt.update_hooks or {})}
    return lambda: current_version(hooks, repo_dir)


def _kiosk_room_wake(rt: ServerRuntime):
    """שליחת ה-WoL של חדר השיכפולים — אותה פונקציה בקונסולה ובסוכן.
    `only` (נדב 17/10) — רק מחשבי השיכפול שנבחרו, כל אחד לפי ה-MAC שלו (הם כבר
    אומתו כמחשבי שיכפול רשומים, בכל קבוצת שיכפול); None = כל החדר."""
    conn = rt.conn
    kw = {"send": rt.wol_send} if rt.wol_send else {}

    def wake(only=None):
        if only is None:
            return wol.wake_group(conn, CLONERS_GROUP, **kw)
        each = [wol.wake_machine(conn, mac, **kw) for mac in sorted(only)]
        return wol.WakeResult(sum(int(r) for r in each), [m for r in each for m in r.failed],
                              [x for r in each for x in r.reasons])
    return wake
