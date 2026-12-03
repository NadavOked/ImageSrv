"""כניסת קונסולה — #1085 + #1073. מנותק מ-console_api כדי ששני המיזוגים יישארו ממוקדים.

הסדר אחרי סיסמה נכונה:
  (1) deploy בקונסולה → 403 deploy_no_console, לפני MFA/כפייה (#1073)
  (2) mfa_required / must_change_password / mfa_enrollment_required — או session מלאה.
      MFA לפני החלפה כפויה (#2409): סיסמה זמנית מאיפוס אינה עוקפת את הקוד.
הקיוסק (`kiosk=True`) מקבל גם deploy, מדלג על MFA; החלפה כפויה → 403.
הגבלת ניסיונות (#1075) חלה על שלב הסיסמה לכל תפקיד.
"""

from __future__ import annotations

from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from server.agent import body as agent_body   # #2446
from server.console import auth, mfa as console_mfa, login_guard, remote_mode, users
from server.db import get_setting, journal


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _idle(conn) -> int:
    return int(get_setting(conn, "console_idle_seconds") or 600)


def _blocked_reply(exc: login_guard.LoginBlocked) -> JSONResponse:
    headers = {}
    if exc.retry_after is not None:
        headers["Retry-After"] = str(exc.retry_after)
    if exc.code == login_guard.ACCOUNT_CAPPED:
        # #2443: מה קרה ומתי זה נפתח — מסך הכניסה מציג את המשפט הזה כלשונו,
        # ולא את "החשבון נעול ל-N דקות" של התקרה לפי (שם, IP).
        return JSONResponse({"detail": exc.message, "error": exc.code,
                             "message_he": exc.message},
                            status_code=exc.status, headers=headers)
    raise HTTPException(exc.status, exc.message, headers=headers)


def login_surface(request: Request) -> str:
    """#2443: המשטח נקבע לפי הפורט — `/api/console/login` חי גם בפורט הסוכן
    (מחשב הבנייה), וכשלון משם אינו נספר בתקרה של הקונסולה."""
    on_agent_port = getattr(request.app.state, auth.KIOSK_APP_FLAG, False)
    return login_guard.AGENT if on_agent_port else login_guard.CONSOLE


async def finish_login(ctx, request: Request, response: Response, *,
                       tls, kiosk: bool = False):
    # #2446: גוף פגום (`{`, `\xff\xfe`, ריק), גוף שאינו אובייקט, או שם/סיסמה שאינם
    # מחרוזת — 400 לפני כל בדיקה, ולא 500 מ-`.strip()`/`.get()` על מה שהגיע.
    # `body.read_json` — אותה תקרה, עומק ונרמול של הסוכן; הנתיב חשוף גם ב-7712.
    try:
        body = await agent_body.read_json(request)
    except agent_body.BodyError as exc:
        raise HTTPException(exc.status, "גוף הבקשה אינו JSON תקין" if exc.status == 400
                            else "גוף הבקשה גדול מהתקרה") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "גוף הבקשה אינו אובייקט")
    username, password = body.get("username"), body.get("password")
    if not isinstance(username, (str, type(None))) or not isinstance(password, (str, type(None))):
        raise HTTPException(400, "שם המשתמש והסיסמה חייבים להיות טקסט")
    # #2750: מכאן והלאה sqlite ובדיקת הסיסמה (PBKDF2) לא על לולאת האירועים. על הלולאה כניסות רצו אחת בכל פעם: בדיקת
    # הגבלת הניסיונות, האימות וספירת הכשלון לא היו ניתנות לשילוב. ב-threadpool בלי נעילה, בקשות מקבילות עוברות את
    # הבדיקה לפני שאחת נספרה, ולכן אותה נעילה של נתיבי ה-MFA (`mfa._serialized`) -- הסדר נשמר, הלולאה חופשית.
    return await run_in_threadpool(console_mfa._serialized, _complete_login, ctx.conn, request, response,
                                   (username or "").strip(), password or "", tls, kiosk, body.get("remote") is True)


def _complete_login(conn, request: Request, response: Response, username: str, password: str, tls, kiosk: bool,
                    remote: bool = False):
    ip = _ip(request)
    auth.assert_secret(conn)
    surface = login_surface(request)
    try:
        login_guard.check(conn, username, ip, surface)
    except login_guard.LoginBlocked as exc:
        return _blocked_reply(exc)

    role = users.verify(conn, username, password)
    if role is None:
        login_guard.record_failure(conn, username, ip, surface)
        journal(conn, "login_failed", username)
        raise HTTPException(401, "שם משתמש או סיסמה שגויים")

    stored = users.canonical_name(conn, username) or username
    info = users.flags(conn, stored)
    # #1120: למשתמש MFA בקונסולה הסיסמה היא חצי כניסה — המונה מתאפס רק
    # ב-`/login/mfa`. אחרת קוד שגוי + כניסה מחדש
    # היו מאפסים את הספירה, ו-10 ניסיונות לא היו מצטברים לנעילה לעולם.
    # #2409: גם עם החלפה כפויה — הסיסמה הזמנית היא עדיין רק חצי כניסה.
    if kiosk or not info["mfa_enabled"]:
        login_guard.clear(conn, username, ip)

    if role in ("deploy", "admin") and not kiosk and remote_mode.enabled(conn)             and (role == "deploy" or remote):
        # #3066 (נדב 01/12): מצב שלט דלוק -- משתמש הפצה נכנס מהטלפון בסיסמה בלבד, בלי MFA (גם אם סומן לו),
        # ועם עוגייה שמותרת על נתיב מצב שלט בלבד. מנהל נכנס כך רק כשביקש במפורש (`"remote": true`, מסך
        # השלט שולח אותו); בלי הבקשה הכניסה שלו היא הקונסולה המלאה, עם MFA, כמו היום. אף אחד מהשניים לא
        # מקבל מכאן עוגיית קונסולה, ולכן "בלי MFA" נשאר רק בתוך מצב שלט. כבוי: סירוב #1073 / כניסה רגילה.
        if info["must_change_password"]:
            raise HTTPException(403, "החלף סיסמה בקונסולה קודם")
        login_guard.clear(conn, username, ip)
        auth.attach_cookie(response, conn, stored, role, tls, purpose=auth.PURPOSE_REMOTE)
        users.record_login(conn, stored, ip)
        journal(conn, "login", "remote", stored)
        return {"username": stored, "role": role, "remote": True, "idle_seconds": _idle(conn)}

    if role == "deploy" and not kiosk:
        # #1073: הסיסמה נכונה — וזו בדיוק הסיבה שהתשובה אינה 401.
        # "בדקנו, ואתה לא נכנס מכאן" הוא מצב משלו (עיקרון 5), עם
        # הודעה שמסך הכניסה מציג כלשונה. לפני MFA/כפייה: להפצה אין
        # קונסולה בכלל. JSONResponse ולא HTTPException: הגוף הוא חוזה
        # (`error` + `message_he`), לא `detail` חופשי.
        journal(conn, "login_refused_console", "deploy", stored)
        return JSONResponse(
            {"error": auth.DEPLOY_NO_CONSOLE,
             "message_he": auth.DEPLOY_NO_CONSOLE_HE}, status_code=403)

    if kiosk:
        if info["must_change_password"]:
            raise HTTPException(403, "החלף סיסמה בקונסולה קודם")
        # #1340: בפורט הסוכן העוגייה מסומנת — סיסמה בלבד; הקונסולה מסרבת לה.
        purpose = auth.PURPOSE_KIOSK if getattr(
            request.app.state, auth.KIOSK_APP_FLAG, False) else ""
        # #4066: `tls` כאן הוא של הקונסולה (ל-kiosk הוא `None`), ומאזין הסוכן מוגש ב-HTTPS בתעודה אחרת.
        # `Secure` נקבע לפי החיבור שהבקשה באה בו: HTTPS = `Secure`; HTTP (פיתוח, loopback) נשאר בלי,
        # כי עוגיית `Secure` על HTTP נזרקת והכניסה לא הייתה עובדת.
        auth.attach_cookie(response, conn, stored, role, tls, purpose=purpose,
                           secure=request.url.scheme == "https")
        users.record_login(conn, stored, ip)
        journal(conn, "login", "kiosk", stored)
        # #1499 (נדב 16/10): ערכת הנושא השמורה של המשתמש — ה-GUI הנייטיבי
        # של מחשב הבנייה נפתח בה. auto/light/dark; auto = ברירת המחדל (בהיר).
        return {"username": stored, "role": role, "idle_seconds": _idle(conn),
                "theme": users.get_theme(conn, stored),
                # #3025: בסיסי/מתקדם — הגואי שומר, ולא משנה בו מסך (אין בו מה להסתיר).
                "view": users.get_view(conn, stored)}

    # #2409: MFA לפני החלפה כפויה. בסדר ההפוך, סיסמה זמנית מאיפוס של מנהל
    # הספיקה: pwchange → `/me/password` → עוגייה מלאה, בלי קוד. ההחלפה
    # הכפויה נמשכת **אחרי** הקוד — `/login/mfa` מנפיק אז את עוגיית ה-pwchange.
    if info["mfa_enabled"]:
        challenge = console_mfa.make_challenge(conn, stored)
        journal(conn, "login", "mfa_required", stored)
        return {"mfa_required": True, "challenge": challenge}

    if info["must_change_password"]:
        auth.attach_cookie(response, conn, stored, role, tls,
                           purpose=auth.PURPOSE_PWCHANGE)
        users.record_login(conn, stored, ip)
        journal(conn, "login", "must_change_password", stored)
        return {"must_change_password": True}

    if console_mfa.enrollment_required(conn, role, info):   # נדב 18/10: רק כשהחיוב דלוק
        auth.attach_cookie(response, conn, stored, role, tls,
                           purpose=auth.PURPOSE_MFAENROLL)
        users.record_login(conn, stored, ip)
        journal(conn, "login", "mfa_enrollment_required", stored)
        return {"mfa_enrollment_required": True}

    auth.attach_cookie(response, conn, stored, role, tls)
    users.record_login(conn, stored, ip)
    journal(conn, "login", "", stored)
    return {"username": stored, "role": role, "idle_seconds": _idle(conn)}
