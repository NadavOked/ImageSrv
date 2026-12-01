"""MFA (TOTP) לקונסולה — #1085.

setup → verify → enable. קוד גיבוי חד-פעמי. disable על ידי admin.
המקומי (is_builtin) אינו יכול להפעיל MFA.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import string
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from server.agent import body as agent_body   # #2471
from server.console import auth, login_guard, totp, users
from server.agent.api import ServerContext
from server.db import _write_lock, get_setting, journal, now_iso, SqlConnection, writing
from server.system import steadyclock

#: נדב 18/10: "תכלס לא צריך לזה MFA. אם בנוי, אפשר להפעיל או לא". "true" = כל מנהל
#: שאינו המקומי (is_builtin) חייב לרשום MFA בכניסה ובהחלפת סיסמה — ההתנהגות שהייתה
#: עד rc6 לכולם. ברירת המחדל "false" (db.DEFAULT_SETTINGS): אין חיוב; מי שהפעיל MFA
#: ממשיך להתבקש לקוד, ומ"החשבון שלי" אפשר להפעיל או לבטל (/me/mfa/disable, עם קוד).
SETTING = "mfa_required_for_admins"

#: הסירוב לביטול עצמי כשהחיוב דלוק — אחרת הכניסה הבאה הייתה מחייבת רישום מחדש.
SELF_DISABLE_REQUIRED_HE = ("אימות דו-שלבי חובה למנהלים בשרת הזה — כדי לבטל אותו לעצמך, "
                            "כבו קודם את \"חיוב אימות דו-שלבי למנהלים\" בהגדרות ← אבטחה")


def mfa_demanded(conn: SqlConnection, info: dict) -> bool:
    """האם MFA חובה למשתמש הזה: החיוב הכללי למנהלים דלוק, או שסומן לו "דרוש אימות
    דו-שלבי" (נדב 18/10, users.mfa_required)."""
    return get_setting(conn, SETTING) == "true" or bool(info.get("mfa_required"))


def enrollment_required(conn: SqlConnection, role: str, info: dict) -> bool:
    """האם המשתמש חייב לרשום MFA לפני session מלאה. רק מנהל (ל-deploy אין קונסולה,
    ו-MFA הוא למנהל בלבד), לא המקומי (is_builtin), ורק כש-MFA חובה לו."""
    return (role == "admin" and not info["is_builtin"] and not info["mfa_enabled"]
            and mfa_demanded(conn, info))


#: 409 כשסומן למשתמש "דרוש אימות דו-שלבי" (נדב 18/10).
SELF_DISABLE_FLAGGED_HE = ('למשתמש שלך מסומן "דרוש אימות דו-שלבי" — מנהל יכול להסיר את הסימון'
                           ' בדף "משתמשים והרשאות"')
#: 400 לאיפוס של עצמך מדף המשתמשים.
RESET_SELF_HE = 'את האימות הדו-שלבי שלך מבטלים ב"החשבון שלי" (עם הסיסמה וקוד)'

CHALLENGE_TTL = 5 * 60
#: #2101: כמה זמן setup שלא אושר מחזיר את אותו סוד ממתין. אחרי זה — סוד חדש.
PENDING_TTL = 15 * 60
#: #2101: מתי הוגרל הסוד הממתין של כל משתמש. בזיכרון ולא בעמודה: בלי שינוי
#: סכמה, ואתחול שרת באמצע הגדרה פשוט מגריל סוד חדש — כמו לפני התיקון.
_pending_since: dict[str, float] = {}
_now = steadyclock.now
BACKUP_COUNT = 8
BACKUP_LEN = 10
BACKUP_ALPHABET = string.ascii_uppercase + string.digits


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _hash_backup(code: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()
    return f"{salt}${digest}"


def _backup_matches(code: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    guess = hashlib.sha256(f"{salt}:{code.strip().upper()}".encode()).hexdigest()
    return hmac.compare_digest(guess, digest)


def make_challenge(conn: SqlConnection, username: str) -> str:
    raw = secrets.token_urlsafe(32)
    expires = time.time() + CHALLENGE_TTL
    with _write_lock, writing(conn):
        conn.execute(
            "INSERT INTO mfa_challenges (token_hash, username, expires_at)"
            " VALUES (?, ?, ?)",
            (_hash_token(raw), username, expires),
        )
    return raw


def _challenge_user(conn: SqlConnection, raw: str) -> str | None:
    row = conn.execute(
        "SELECT username, expires_at FROM mfa_challenges WHERE token_hash = ?",
        (_hash_token(raw or ""),),
    ).fetchone()
    now = time.time()
    if row is None or row["expires_at"] < now:
        return None
    # #3752: אתגר לא חי יותר מ-`CHALLENGE_TTL` מהנפקתו; רחוק מזה = השעון חזר אחורה.
    if row["expires_at"] - now > CHALLENGE_TTL + auth.CLOCK_SLACK_SECONDS:
        return None
    return row["username"]


def consume_challenge(conn: SqlConnection, raw: str) -> None:
    with _write_lock, writing(conn):
        conn.execute(
            "DELETE FROM mfa_challenges WHERE token_hash = ?",
            (_hash_token(raw or ""),),
        )


def claim_challenge(conn: SqlConnection, raw: str) -> bool:
    """#2750: לוקח את האתגר **אטומית** -- DELETE עם תנאי תוקף ובדיקת rowcount. שתי בקשות מקבילות עם אותו אתגר:
    רק אחת מקבלת True. (הבדיקה הישנה, SELECT ואחריו DELETE מאוחר, הייתה בטוחה רק כי הנתיב רץ על לולאת האירועים.)"""
    with _write_lock, writing(conn):
        cur = conn.execute(
            "DELETE FROM mfa_challenges WHERE token_hash = ? AND expires_at >= ?",
            (_hash_token(raw or ""), time.time()),
        )
    return cur.rowcount == 1


#: #2750: נתיבי האימות (`/login/mfa`, `verify`, `enable`, `disable`) רצו על לולאת האירועים, ולכן **אחד בכל פעם**:
#: הבדיקה (`login_guard.check`), האימות, הספירה (`record_failure`) וצריכת הקוד לא היו ניתנות לשילוב בין בקשות.
#: ב-`run_in_threadpool` הן כן, ושתי בקשות מקבילות היו עוברות את הבדיקה לפני שאחת מהן נספרה, או מקבלות אותו קוד
#: פעמיים. הנעילה מחזירה את הסדר, בלי לחסום את הלולאה.
_verify_lock = threading.Lock()


def _serialized(fn, *args):
    with _verify_lock:
        return fn(*args)


def _new_backup_codes(conn: SqlConnection, username: str) -> list[str]:
    codes = [
        "".join(secrets.choice(BACKUP_ALPHABET) for _ in range(BACKUP_LEN))
        for _ in range(BACKUP_COUNT)
    ]
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM mfa_backup_codes WHERE username = ?", (username,))
        conn.executemany(
            "INSERT INTO mfa_backup_codes (username, code_hash) VALUES (?, ?)",
            [(username, _hash_backup(c)) for c in codes],
        )
    return codes


def _replayed(step: int, last_step: int | None) -> bool:
    """#2414: קוד TOTP תקף רק ל-step שאחרי האחרון שנצרך. ``valid_window=1`` מקבל
    גם את ה-step הקודם — ובלי ``<=``, קוד N נכנס שוב אחרי כניסה בקוד N+1."""
    return last_step is not None and step <= last_step


def consume_backup(conn: SqlConnection, username: str, code: str) -> bool:
    rows = conn.execute(
        "SELECT code_hash, used_at FROM mfa_backup_codes WHERE username = ?",
        (username,),
    ).fetchall()
    for row in rows:
        if row["used_at"]:
            continue
        if _backup_matches(code, row["code_hash"]):
            with _write_lock, writing(conn):
                cur = conn.execute(
                    "UPDATE mfa_backup_codes SET used_at = ?"
                    " WHERE username = ? AND code_hash = ? AND used_at IS NULL",
                    (now_iso(), username, row["code_hash"]),
                )
            return cur.rowcount == 1
    return False


def _qr_svg(otpauth_url: str) -> str:
    """QR של ה-URI כ-SVG inline (בלי `<?xml`), ל-`innerHTML` של הקונסולה.

    #1150: הייבוא בתוך הפונקציה — python3-qrcode (דביאן 13: 8.2) מגיע
    מהמתקין, ושרת שהותקן לפניו לא ייפול בכניסה; הוא מחזיר `""` והקורא
    אומר זאת בשם. `SvgPathImage` אינו צריך PIL.
    """
    try:
        import qrcode
        import qrcode.image.svg as qsvg
    except ImportError:
        return ""
    img = qrcode.make(otpauth_url, image_factory=qsvg.SvgPathImage)
    return img.to_string(encoding="unicode")


#: #1814: מגבלת ה-TOTP היא ±30 ש' — מסטייה כזו כל קוד נכון נראה "שגוי". זה אותו
#: סף של שורת "שעון" בבריאות (`health.time_sync_check`).
CLOCK_SKEW_MS = 30_000
CLOCK_HINT_HE = " — ייתכן שהשעון בשרת לא מדויק; בדקו אותו בדף הבריאות"


def clock_problem(clock_status) -> str | None:
    """#1814: למה קוד נכון ייראה שגוי — פירוט אנגלי ליומן, או None כשהשעון תקין.

    רק ראיה חיובית על שעון בעייתי (סטייה מ-30 ש' או "לא מסונכרן") מוסיפה הערה.
    מדידה שנכשלה או לא הוזרקה אינה הערה: ההודעה נשארת "קוד שגוי" בלבד, כי
    להאשים את השעון בלי ראיה היה שולח מנהל לחפש תקלה שאולי אינה שם.
    """
    if clock_status is None:
        return None
    try:
        status = clock_status() or {}
    except Exception:
        return None
    offset = status.get("offset_ms")
    if offset is not None and abs(offset) >= CLOCK_SKEW_MS:
        return f"the server clock is off by {round(abs(offset) / 1000)}s"
    if status.get("synchronized") is False:
        return "the server clock is not synchronized"
    return None


def register(router: APIRouter, ctx: ServerContext, current_user, admin_only, tls,
             clock_status=None) -> None:
    """מוסיף את נתיבי ה-MFA לראוטר הקונסולה הקיים — מיזוג קל מול #1073.

    `clock_status` (#1814): `() -> {"synchronized", "offset_ms"}` — מצב השעון של
    השרת (health `timesync_status`). כש-TOTP נדחה והשעון בעייתי, ההודעה אומרת זאת."""

    def wrong_code(message: str, username: str, what: str) -> HTTPException:
        """401 של "קוד שגוי" — עם הערת שעון כשיש לה ראיה, ושורת יומן אחת."""
        problem = clock_problem(clock_status)
        if problem is None:
            return HTTPException(401, message)
        journal(ctx.conn, "mfa_clock_skew", f"code rejected ({what}) while {problem}", username)
        return HTTPException(401, message + CLOCK_HINT_HE)

    def guarded_ip(request: Request, username: str) -> str:
        """#2470: `verify`/`enable` עוברים באותו מונה ובאותם ספים כמו `/login/mfa`
        (login_guard — שם משתמש + IP): בלעדיו עוגייה גנובה מנחשת TOTP בלי הגבלה."""
        ip = request.client.host if request.client else "?"
        try:
            login_guard.check(ctx.conn, username, ip)
        except login_guard.LoginBlocked as exc:
            headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else {}
            raise HTTPException(exc.status, exc.message, headers=headers)
        return ip

    @router.post("/me/mfa/setup")
    def mfa_setup(user=Depends(current_user)):
        username, role = user
        info = users.flags(ctx.conn, username)
        if info["is_builtin"]:
            raise HTTPException(403, "builtin_no_mfa")
        if role != "admin":
            raise HTTPException(403, "MFA למנהל בלבד")
        # #2101: setup שעוד לא אושר מחזיר את **אותו** סוד ממתין עד `PENDING_TTL` —
        # רענון הדף אחרי סריקת ה-QR לא ינתק את מה שהטלפון כבר שמר. ההחלטה בתוך
        # נעילת הכתיבה, כדי ששתי קריאות במקביל לא יגרילו שני סודות.
        now = _now()
        with _write_lock, writing(ctx.conn):
            row = ctx.conn.execute(
                "SELECT mfa_secret, mfa_enabled FROM users WHERE username = ?", (username,),
            ).fetchone()
            # #2114: setup must not bypass the authenticated MFA disable flow.
            if row is not None and row["mfa_enabled"]:
                raise HTTPException(409, "MFA כבר מופעל — יש לבטל אותו לפני הגדרה מחדש")
            since = _pending_since.get(username)
            if (row is not None and not row["mfa_enabled"] and row["mfa_secret"]
                    and since is not None and 0 <= now - since < PENDING_TTL):
                secret = row["mfa_secret"]
            else:
                secret = totp.new_secret()
                ctx.conn.execute(
                    "UPDATE users SET mfa_secret = ?, mfa_enabled = 0,"
                    " mfa_enrolled_at = NULL WHERE username = ?",
                    (secret, username),
                )
                _pending_since[username] = now
        url = totp.otpauth_url(username, secret)
        svg = _qr_svg(url)
        # #1150: "אין חבילה" נאמר בשם ביומן ובקונסולה — לא נקפל ל"הצלחה"
        # (עיקרון 5). ההרשמה עצמה ממשיכה: הסוד וה-URI מספיקים להקלדה ידנית.
        journal(ctx.conn, "mfa_setup",
                "QR SVG" if svg else
                "python3-qrcode חסר בשרת — בלי QR, URI להקלדה ידנית",
                username)
        return {"secret": secret, "otpauth_url": url, "svg": svg}

    @router.post("/me/mfa/verify")
    async def mfa_verify(request: Request, user=Depends(current_user)):
        body = await request.json()
        return await run_in_threadpool(_serialized, _mfa_verify, request, body, user)   # #2750: sqlite והאימות לא על לולאת האירועים

    def _mfa_verify(request, body, user):
        username = user[0]
        info = users.flags(ctx.conn, username)
        if info["is_builtin"]:
            raise HTTPException(403, "builtin_no_mfa")
        if not info["mfa_secret"]:
            raise HTTPException(400, "יש לקרוא ל-setup קודם")
        ip = guarded_ip(request, username)
        if totp.verify_totp(info["mfa_secret"], str(body.get("code") or "")) is None:
            login_guard.record_failure(ctx.conn, username, ip)
            raise wrong_code("קוד שגוי, נסה שוב", username, "setup")
        # הצלחה אינה מאפסת את המונה: הבדיקה אינה צורכת את הקוד, ואיפוס כאן היה מאפשר
        # לשלב ניחושי סיסמה (`enable` כש-MFA פעיל) עם קוד ידוע. `enable` מאפס.
        return {"verified": True}

    @router.post("/me/mfa/enable")
    async def mfa_enable(request: Request, response: Response,
                         user=Depends(current_user)):
        body = await request.json()
        return await run_in_threadpool(_serialized, _mfa_enable, request, response, body, user)   # #2750

    def _mfa_enable(request, response, body, user):
        username, role = user
        info = users.flags(ctx.conn, username)
        if info["is_builtin"]:
            raise HTTPException(403, "builtin_no_mfa")
        if not info["mfa_secret"]:
            raise HTTPException(400, "יש לקרוא ל-setup קודם")
        ip = guarded_ip(request, username)
        # #2470: כש-MFA כבר פעיל, זה "קודי גיבוי חדשים" (accountNewBackupCodes) — הקודים
        # הישנים נפסלים ונמסרים חדשים. לכן כמו ב-`/me/mfa/disable`: הסיסמה הנוכחית **וגם**
        # קוד TOTP שלא נצרך (#2414). הקוד נבדק רק אחרי סיסמה נכונה.
        renew = bool(info["mfa_enabled"])
        password_ok = (not renew or users.verify(
            ctx.conn, username, str(body.get("current_password") or "")) is not None)
        step = totp.verify_totp(info["mfa_secret"], str(body.get("code") or "")) if password_ok else None
        if step is None or (renew and _replayed(step, info["mfa_last_step"])):
            login_guard.record_failure(ctx.conn, username, ip)
            if renew:
                journal(ctx.conn, "mfa_backup_codes_failed", username, username)
                raise HTTPException(401, "סיסמה או קוד שגויים — לא נוצרו קודים חדשים")
            raise wrong_code("קוד שגוי, לא ניתן להפעיל MFA", username, "enable")
        login_guard.clear(ctx.conn, username, ip)
        codes = _new_backup_codes(ctx.conn, username)
        with _write_lock, writing(ctx.conn):
            # #2414: הקוד שהפעיל את ה-MFA נצרך — אחרת הוא נכנס שוב ב-`/login/mfa`.
            cur = ctx.conn.execute(
                "UPDATE users SET mfa_enabled = 1, mfa_enrolled_at = ?, mfa_last_step = ?"
                " WHERE username = ? AND (mfa_last_step IS NULL OR mfa_last_step < ?)",
                (now_iso(), step, username, step),
            )
        if cur.rowcount != 1:      # #2750: הקוד כבר נצרך בבקשה אחרת
            login_guard.record_failure(ctx.conn, username, ip)
            raise wrong_code("קוד שגוי, לא ניתן להפעיל MFA", username, "enable")
        _pending_since.pop(username, None)   # #2101: אושר — אין עוד סוד ממתין
        journal(ctx.conn, "mfa_enabled", username, username)
        auth.attach_cookie(response, ctx.conn, username, role, tls)
        return {"mfa_enabled": True, "backup_codes": codes}

    @router.post("/me/mfa/disable")
    async def mfa_disable_self(request: Request, response: Response,
                               user=Depends(current_user)):
        """נדב 18/10: מי שהפעיל MFA לעצמו יכול לבטל אותו — עם **הסיסמה הנוכחית וקוד**
        (TOTP או קוד גיבוי). כשהחיוב דלוק — 409: ביטול היה מוביל לרישום כפוי בכניסה הבאה.

        סקירת האבטחה על 7534e0e7: בלי הגבלה, session גנוב יכול לנחש קוד עד שיצליח.
        עכשיו אותו מונה ואותם ספים כמו ב-`/login/mfa` (login_guard — שם משתמש + IP):
        בדיקה לפני כל אימות, כשל נספר (סיסמה או קוד), הצלחה מאפסת; בזמן נעילה גם
        סיסמה וקוד נכונים נדחים."""
        body = await request.json()
        return await run_in_threadpool(_serialized, _mfa_disable_self, request, response, body, user)   # #2750

    def _mfa_disable_self(request, response, body, user):
        username, role = user
        info = users.flags(ctx.conn, username)
        if info["is_builtin"]:
            raise HTTPException(403, "builtin_no_mfa")
        if not info["mfa_enabled"] or not info["mfa_secret"]:
            raise HTTPException(400, "MFA אינו מופעל")
        if get_setting(ctx.conn, SETTING) == "true":
            raise HTTPException(409, SELF_DISABLE_REQUIRED_HE)
        if info.get("mfa_required"):
            raise HTTPException(409, SELF_DISABLE_FLAGGED_HE)
        ip = request.client.host if request.client else "?"
        try:
            login_guard.check(ctx.conn, username, ip)
        except login_guard.LoginBlocked as exc:
            headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else {}
            raise HTTPException(exc.status, exc.message, headers=headers)
        password_ok = users.verify(ctx.conn, username, str(body.get("current_password") or "")) is not None
        code = str(body.get("code") or "")
        step = totp.verify_totp(info["mfa_secret"], code) if password_ok else None
        replay = step is not None and _replayed(step, info["mfa_last_step"])
        # קוד גיבוי נצרך רק אחרי סיסמה נכונה — ניחוש סיסמה אינו שורף קודים.
        if not password_ok or ((step is None or replay)
                               and not consume_backup(ctx.conn, username, code)):
            login_guard.record_failure(ctx.conn, username, ip)
            journal(ctx.conn, "mfa_disable_failed", username, username)
            raise HTTPException(401, "סיסמה או קוד שגויים — MFA לא בוטל")
        login_guard.clear(ctx.conn, username, ip)
        with _write_lock, writing(ctx.conn):
            ctx.conn.execute(
                "UPDATE users SET mfa_enabled = 0, mfa_secret = NULL,"
                " mfa_enrolled_at = NULL, mfa_last_step = NULL WHERE username = ?",
                (username,),
            )
            ctx.conn.execute("DELETE FROM mfa_backup_codes WHERE username = ?", (username,))
        journal(ctx.conn, "mfa_disabled", username, username)
        auth.attach_cookie(response, ctx.conn, username, role, tls)
        return {"ok": True, "mfa_enabled": False}

    @router.post("/users/{target}/mfa/disable")
    def mfa_disable(target: str, user=Depends(admin_only)):
        """נדב 18/10: "איפוס אימות דו-שלבי" למשתמש אחר — הסוד, ההפעלה וקודי הגיבוי נמחקים,
        וכל ה-sessions שלו מבוטלים (bump_auth_epoch): הוא נכנס מחדש — עם רישום MFA אם
        הוא חובה לו (`mfa_demanded`), אחרת בסיסמה בלבד. יומן `mfa_reset` (מי, למי, מתי)."""
        actor = user[0]
        if target.strip().lower() == actor.lower():
            raise HTTPException(400, RESET_SELF_HE)
        row = users.lookup(ctx.conn, target)
        if row is None:
            raise HTTPException(404, "משתמש לא קיים")
        if row["is_builtin"]:
            raise HTTPException(400, "לחשבון המקומי אין MFA")
        stored = row["username"]
        with _write_lock, writing(ctx.conn):
            ctx.conn.execute(
                "UPDATE users SET mfa_enabled = 0, mfa_secret = NULL,"
                " mfa_enrolled_at = NULL, mfa_last_step = NULL"
                " WHERE username = ?",
                (stored,),
            )
            ctx.conn.execute(
                "DELETE FROM mfa_backup_codes WHERE username = ?", (stored,),
            )
        users.bump_auth_epoch(ctx.conn, stored)
        journal(ctx.conn, "mfa_reset", stored, actor)
        return {"ok": True, "mfa_enabled": False}

    @router.post("/login/mfa")
    async def login_mfa(request: Request, response: Response):
        # #2471: הנתיב הלא-מאומת היחיד בקונסולה שקרא את הגוף בלי תקרה — לפני בדיקת
        # האתגר. `read_json` כמו ב-`/login` (#2446): תקרה, עומק, ו-400 על לא-אובייקט.
        try:
            body = await agent_body.read_json(request)
        except agent_body.BodyError as exc:
            raise HTTPException(exc.status, "גוף הבקשה אינו JSON תקין" if exc.status == 400
                                else "גוף הבקשה גדול מהתקרה") from None
        if not isinstance(body, dict):
            raise HTTPException(400, "גוף הבקשה אינו אובייקט")
        raw = body.get("challenge") or ""
        code = body.get("code") or ""
        if not isinstance(raw, str) or not isinstance(code, str):
            raise HTTPException(400, "האתגר והקוד חייבים להיות טקסט")
        return await run_in_threadpool(_serialized, _login_mfa, request, response, raw, code)   # #2750

    def _login_mfa(request, response, raw, code):
        auth.assert_secret(ctx.conn)
        stored = _challenge_user(ctx.conn, raw)
        if stored is None:
            raise HTTPException(401, "אתגר MFA פג או שגוי")
        # #1120: אותו מונה ואותם ספים כמו שלב הסיסמה — שם משתמש + IP.
        # `/login` אינו מאפס אותו למשתמש MFA (ראו console_login), אחרת
        # "סיסמה נכונה → קוד שגוי → כניסה מחדש" היה מאפס בכל סיבוב.
        ip = request.client.host if request.client else "?"
        try:
            login_guard.check(ctx.conn, stored, ip)
        except login_guard.LoginBlocked as exc:
            headers = {}
            if exc.retry_after is not None:
                headers["Retry-After"] = str(exc.retry_after)
            raise HTTPException(exc.status, exc.message, headers=headers)
        info = users.flags(ctx.conn, stored)
        if not info["mfa_enabled"] or not info["mfa_secret"]:
            raise HTTPException(401, "MFA אינו מופעל")
        # #2750: האתגר נלקח אטומית לפני שהקוד נבדק -- בקשה שנייה עם אותו אתגר נדחית כאן.
        if not claim_challenge(ctx.conn, raw):
            raise HTTPException(401, "אתגר MFA פג או שגוי")
        step = totp.verify_totp(info["mfa_secret"], code)
        used_backup = False
        if step is None and consume_backup(ctx.conn, stored, code):
            used_backup = True
        elif step is None or _replayed(step, info["mfa_last_step"]):
            # #1120: ה-challenge חד-פעמי גם בכישלון — ניחוש שני דורש
            # סיסמה מחדש. הכישלון נספר, והמסך חוזר לכניסה.
            consume_challenge(ctx.conn, raw)
            login_guard.record_failure(ctx.conn, stored, ip)
            journal(ctx.conn, "login_failed", f"{stored} (mfa)")
            raise wrong_code("קוד שגוי — היכנס מחדש", stored, "login")
        consume_challenge(ctx.conn, raw)
        login_guard.clear(ctx.conn, stored, ip)
        if step is not None:
            with _write_lock, writing(ctx.conn):
                cur = ctx.conn.execute(
                    "UPDATE users SET mfa_last_step = ? WHERE username = ?"
                    " AND (mfa_last_step IS NULL OR mfa_last_step < ?)",
                    (step, stored, step),
                )
            if cur.rowcount != 1:      # #2750: הקוד כבר נצרך בבקשה אחרת
                login_guard.record_failure(ctx.conn, stored, ip)
                journal(ctx.conn, "login_failed", f"{stored} (mfa)")
                raise wrong_code("קוד שגוי — היכנס מחדש", stored, "login")
        row = users.lookup(ctx.conn, stored)
        if info["must_change_password"]:
            # #2409: הקוד עבר — ועכשיו ההחלפה הכפויה, כמו בכניסה בלי MFA.
            # עוגייה מוגבלת בלבד: `/me/password` מנפיק את המלאה.
            auth.attach_cookie(response, ctx.conn, stored, row["role"], tls,
                               purpose=auth.PURPOSE_PWCHANGE)
            users.record_login(ctx.conn, stored, ip)
            journal(ctx.conn, "login", "must_change_password", stored)
            return {"must_change_password": True}
        auth.attach_cookie(response, ctx.conn, stored, row["role"], tls)
        users.record_login(ctx.conn, stored, ip)
        journal(ctx.conn, "login", "mfa_backup" if used_backup else "mfa", stored)
        idle = int(get_setting(ctx.conn, "console_idle_seconds") or 600)
        return {"username": stored, "role": row["role"], "idle_seconds": idle}

    @router.post("/sessions/revoke")
    async def revoke_sessions(request: Request, user=Depends(admin_only)):
        body = await request.json()
        return await run_in_threadpool(_revoke_sessions, body, user)   # #2750

    def _revoke_sessions(body, user):
        target = (body.get("username") or "").strip()
        row = users.lookup(ctx.conn, target)
        if row is None:
            raise HTTPException(404, "משתמש לא קיים")
        users.bump_auth_epoch(ctx.conn, row["username"])
        journal(ctx.conn, "sessions_revoked", row["username"], user[0])
        return {"ok": True}
