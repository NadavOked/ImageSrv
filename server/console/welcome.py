"""#3039 — חלון "צעדים ראשונים" אחרי התקנה ו"מה חדש" אחרי עדכון (מוקאפ 4, אושר 01/12).

**כל מתג בחלון הוא הגדרה אמיתית אחת** שכבר קיימת בהגדרות — אין ערך כפול. הקריאה כאן רק
אומרת מה המצב עכשיו; הכתיבה היא הנתיב הרגיל של כל הגדרה (`POST /settings`, `/backup-policy`,
`/monitor/settings`), ולכן היא נרשמת ביומן עם שם המשתמש בלי קוד נוסף.

**פעם אחת לכל מנהל ולכל גרסה:** `welcome_first_steps:<משתמש>` ו-`welcome_whatsnew:<משתמש>` ב-`settings`
מחזיקים את הגרסה שהחלון נסגר בה. "דלג" רושם ולא משנה דבר.

**"מה חדש" בא מקובץ לכל גרסה:** `server/whatsnew/vX.Y.Z.json`, שנבנה עם השחרור. פריט עם `setting`
מציג מתג רק כשההגדרה היא מתג אמיתי (`console.api.BOOLEAN_SETTINGS`); אחרת הוא טקסט — לא מתג
שאינו כותב לשום מקום (עיקרון 5).
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException

from server.agent.api import ServerContext
from server.console import monitor
from server.db import DEFAULT_SETTINGS, get_setting, set_setting
from server.learn import tuning
from server.paths import REPO_ROOT
from server.system import backup_target, email_config

log = logging.getLogger("imagesrv.welcome")

FIRST_PREFIX = "welcome_first_steps:"
NEWS_PREFIX = "welcome_whatsnew:"
WHATSNEW_DIR = REPO_ROOT / "server" / "whatsnew"
MODES = ("first_steps", "whats_new")
_VERSION = re.compile(r"^v?(\d+\.\d+\.\d+)$")

#: ששת המתגים, בסדר החלון. `how` = באיזה נתיב קיים הקונסולה כותבת (ראו welcome.js).
FIRST_STEPS = (
    ("learning", "למידה אוטומטית של הרשת והמחשבים", "settings:learning_enabled",
     "השרת מודד בכל מחשב דיסקים וחיבורים ב-2 השיפולים הראשונים, ומתאים את ההגדרות."),
    ("monitor", "מוניטור", "monitor",
     "צפייה במסך של תחנה מרחוק. מדליק יציאה בווילן ההפצה."),
    ("beep", "צפצוף בסיום שיכפול", "settings:cloner_beep",
     "המשכפל מצפצף כשכל המגירות הסתיימו."),
    ("backup", "גיבוי יומי של הגדרות השרת", "backup",
     "נשמר בתיקיית הגיבוי, פעם ביום ובכל שינוי אימג'."),
    ("mail", "התראות במייל", "settings:email_alerts_enabled",
     "דורש כתובת שרת מייל. אחרי ההפעלה נפתחת הגדרת המייל."),
    ("smart", "בדיקת SMART לכל דיסק", "settings:smart_check_enabled",
     "צבע המגירה לפי מצב הדיסק, לפני כל סבב."),
)
NO_MAIL_ACCOUNT_HE = "אין חשבון שליחה. מוסיפים אחד בהגדרות ← התראות במייל, ואז אפשר להפעיל."


def setting_on(conn, key: str) -> bool:
    """הגדרת true/false כפי שנשמרה; חסר = ברירת המחדל של `db.DEFAULT_SETTINGS` (ואם אין — כבוי)."""
    raw = get_setting(conn, key)
    if raw is None:
        raw = DEFAULT_SETTINGS.get(key, "false")
    return raw == "true"


def has_mail_account(conn) -> bool:
    doc, error = email_config.load(conn)
    return error is None and bool(doc["accounts"])


def first_steps_items(conn) -> list[dict]:
    """המצב בפועל של כל מתג — נקרא מההגדרה עצמה, לא מאחסון שלנו."""
    mail_account = has_mail_account(conn)
    state = {
        "learning": tuning.enabled(conn),
        "monitor": monitor.stations_enabled(conn),
        "beep": setting_on(conn, "cloner_beep"),
        "backup": backup_target.enabled(conn),
        "mail": setting_on(conn, "email_alerts_enabled") and mail_account,
        "smart": setting_on(conn, "smart_check_enabled"),
    }
    items = []
    for key, label, how, text in FIRST_STEPS:
        item = {"key": key, "label": label, "text": text, "how": how, "on": bool(state[key])}
        if key == "mail" and not mail_account:
            item.update(disabled=True, disabled_he=NO_MAIL_ACCOUNT_HE, on=False)
        items.append(item)
    return items


def release_name(version: str | None) -> str | None:
    """`0.102.2` מ-`v0.102.2`; גרסה שאינה סמנטית (או שלא נקראה) = None, לא ניחוש."""
    match = _VERSION.match(version or "")
    return match.group(1) if match else None


def whatsnew(version: str | None, directory: Path | None = None) -> dict | None:
    """תוכן "מה חדש" של הגרסה, או None כשאין קובץ. קובץ פגום נרשם ביומן הטכני ואין חלון."""
    name = release_name(version)
    if name is None:
        return None
    path = (directory or WHATSNEW_DIR) / f"v{name}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("whatsnew %s is unreadable: %s", path.name, exc)
        return None
    sections = doc.get("sections") if isinstance(doc, dict) else None
    if not isinstance(sections, list) or not sections:
        log.warning("whatsnew %s has no sections", path.name)
        return None
    from server.console.settings_rules import BOOLEAN_SETTINGS   # מתג אמיתי לפי הרשימה הקיימת, לא רשימה שנייה
    clean = []
    for section in sections:
        if not isinstance(section, dict) or not isinstance(section.get("title"), str):
            continue
        items = []
        for item in section.get("items") or []:
            if not isinstance(item, dict) or not isinstance(item.get("label"), str):
                continue
            entry = {"label": item["label"], "text": str(item.get("text") or "")}
            setting = item.get("setting")
            if isinstance(setting, str) and setting in BOOLEAN_SETTINGS:
                entry["setting"] = setting
            items.append(entry)
        clean.append({"title": section["title"], "text": str(section.get("text") or ""), "items": items})
    return {"version": name, "title": str(doc.get("title") or ""), "sections": clean} if clean else None


def pending_mode(conn, user: str, version: str | None) -> str | None:
    """איזה חלון מגיע למנהל הזה עכשיו: "צעדים ראשונים" לכל מנהל חדש; "מה חדש" רק לגרסה שיש לה קובץ."""
    if get_setting(conn, FIRST_PREFIX + user) is None:
        return "first_steps"
    name = release_name(version)
    if name is not None and get_setting(conn, NEWS_PREFIX + user) != name and whatsnew(version) is not None:
        return "whats_new"
    return None


def create_welcome_router(ctx: ServerContext, admin_only) -> APIRouter:
    router = APIRouter()

    def _version() -> str | None:
        from server.core.version import server_version
        try:
            return server_version()
        except Exception:                                   # noqa: BLE001
            return None

    @router.get("/welcome")
    def read_welcome(mode: str | None = None, user=Depends(admin_only)):
        """`mode` חסר = מה שמגיע למנהל עכשיו (None = כלום). `mode=...` = פתיחה חוזרת מתפריט העזרה."""
        version = _version()
        wanted = mode if mode is not None else pending_mode(ctx.conn, user[0], version)
        if wanted is not None and wanted not in MODES:
            raise HTTPException(400, "mode: first_steps או whats_new")
        out: dict = {"mode": wanted, "version": release_name(version), "reopened": mode is not None,
                     "whatsnew_available": whatsnew(version) is not None}
        if wanted == "first_steps":
            out["items"] = first_steps_items(ctx.conn)
        elif wanted == "whats_new":
            news = whatsnew(version)
            if news is None:
                raise HTTPException(404, "אין 'מה חדש' לגרסה הזו")
            for section in news["sections"]:
                for item in section["items"]:
                    if "setting" in item:
                        item["on"] = setting_on(ctx.conn, item["setting"])   # המצב בפועל, לא ערך שהקובץ טוען
            out["whatsnew"] = news
        return out

    @router.post("/welcome/seen")
    def mark_seen(body: dict = Body(default={}), user=Depends(admin_only)):
        """"דלג" או "החל": החלון נסגר ולא יחזור לגרסה הזו (פתיחה חוזרת מהעזרה עדיין עובדת)."""
        mode = body.get("mode")
        if mode not in MODES:
            raise HTTPException(400, "mode: first_steps או whats_new")
        name = release_name(_version()) or "unknown"
        if mode == "first_steps":
            set_setting(ctx.conn, FIRST_PREFIX + user[0], name)
        set_setting(ctx.conn, NEWS_PREFIX + user[0], name)   # אחרי הצעדים הראשונים אין "מה חדש" לאותה גרסה
        return {"ok": True, "version": name}

    return router
