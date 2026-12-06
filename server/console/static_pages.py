"""#4041: ה-`?v=` של הקונסולה = גרסת המוצר, והשרת ממלא אותו בהגשה.

בקבצי המקור (`index.html`, `monitor.html`) יושב placeholder קבוע, ואף PR לא נוגע בו;
השרת מחליף אותו בגרסה של `/health/live` (`read_version`). גרסה חדשה = כתובות חדשות
בדפדפן. בעבר מונה ידני נספר בכל PR, והתנגש בכל PR אחר שנגע בקונסולה.

**גרסה שלא נקראה** (`version_error`) נופלת לערך שמשתנה בכל עלייה של השרת, ולעולם
לא לערך קבוע: ערך קבוע משאיר בדפדפן JS ישן מול API חדש (עיקרון 5, וה-gotcha של
המטמון ב-CLAUDE.md).
"""

import hashlib
import logging
import time
from collections.abc import Callable
from urllib.parse import quote

from fastapi import APIRouter, Request, Response

from server.console import remote_mode   # #3066
from server.paths import STATIC_DIR

log = logging.getLogger("imagesrv.console_static_pages")

#: מה שיושב אחרי `?v=` בקבצי המקור. אין לשנות אותו בשום PR.
PLACEHOLDER = "__IMAGESRV_V__"


def boot_token() -> str:
    """ערך שמשתנה בכל עלייה (ננו-שניות), לגרסה שלא נקראה."""
    return f"boot{time.time_ns():x}"


def render(name: str, version: str | None, boot: str) -> bytes:
    """הדף עם ה-placeholder מוחלף: בגרסה, ואם אין — ב-`boot`."""
    raw = (STATIC_DIR / name).read_text(encoding="utf-8")
    return raw.replace(PLACEHOLDER, quote(version or boot, safe="")).encode("utf-8")


def create_static_pages_router(version: Callable[[], str | None], conn=None) -> APIRouter:
    """`/console/`, `/console/index.html`, `/console/monitor.html`, `/console/remote.html`. נרשם **לפני**
    ה-mount של `/console`, כדי שהוא יקבל אותם לפני `StaticFiles`.

    #3066 (נדב 01/12): `conn` -- בלעדיו (או כשמתג מצב שלט כבוי) `/console/` הוא תמיד הקונסולה.
    עם מתג דלוק: מטלפון מוגש מסך השלט (`remote.html`), ממחשב או כשלא ודאי -- הקונסולה."""
    router = APIRouter()
    boot = boot_token()

    def current() -> str | None:
        try:
            return version()
        except Exception:                              # noqa: BLE001
            # קריאת גרסה שהתפוצצה לא מפילה את הקונסולה: ממשיכים לערך הבוט.
            log.warning("console ?v=: the version read raised; using the boot value", exc_info=True)
            return None

    def serve(name: str, request: Request, vary: bool = False, ui: str | None = None) -> Response:
        body = render(name, current(), boot)
        if name == "remote.html":    # #3066: the page learns the switch from the server, not from a call that needs a login
            body = body.replace(b"__REMOTE_ON__", b"1" if conn is not None and remote_mode.enabled(conn) else b"0")
        etag = f'"{hashlib.sha1(body).hexdigest()}"'   # noqa: S324 - not security, a validator
        headers = {"ETag": etag}
        if vary:    # #3066: the same URL answers differently by device and by the saved choice
            headers["Vary"] = "User-Agent, Sec-CH-UA-Mobile, Cookie"
        if etag in (request.headers.get("if-none-match") or ""):
            response = Response(status_code=304, headers=headers)
        else:
            response = Response(body, media_type="text/html; charset=utf-8", headers=headers)
        if ui:      # a manual choice (`?ui=`) is remembered; the next visit needs no query
            response.set_cookie(remote_mode.UI_COOKIE, ui, max_age=365 * 86400, path="/console",
                                samesite="lax", httponly=True)
        return response

    def entry(request: Request) -> Response:
        query = request.query_params.get("ui")
        picked = remote_mode.chosen_ui(query, None)
        remote = remote_mode.wants_remote(conn, request.headers, query, request.cookies.get(remote_mode.UI_COOKIE))
        return serve("remote.html" if remote else "index.html", request, vary=True, ui=picked)

    @router.api_route("/console/", methods=["GET", "HEAD"], include_in_schema=False)
    def index_root(request: Request) -> Response:
        return entry(request)

    @router.api_route("/console/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    def index_page(request: Request) -> Response:
        return entry(request)

    @router.api_route("/console/remote.html", methods=["GET", "HEAD"], include_in_schema=False)
    def remote_page(request: Request) -> Response:
        return serve("remote.html", request)

    @router.api_route("/console/monitor.html", methods=["GET", "HEAD"], include_in_schema=False)
    def monitor_page(request: Request) -> Response:
        return serve("monitor.html", request)

    return router
