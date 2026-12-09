"""#2531 (מקבץ הגיבוי): מה יעד הגיבוי בתוקף ומה האזהרה עליו -- קריאה בלבד, מודול עלה.

היה חלק מ-`backup_target`, ושורת הבריאות של `backup_job.health_check` ייבאה אותו משם בתוך פונקציה בזמן ש-`backup_target` ייבא את
`backup_job` (קבועים, מדיניות): מעגל ייבוא שנספר ב-CodeQL (`py/cyclic-import`). כאן הוא מודול של עצמו, ושני הצדדים קוראים אותו
משם. השמות של שלושת הקבועים (`SETTING`, `TARGET_SETTING`, `LEGACY_KINDS`) נשארים נגישים גם ב-`backup_job`, והקריאה והאזהרה גם
ב-`backup_target`. אין שינוי התנהגות: אותו קוד, בית-בבית.
"""

from __future__ import annotations

import json

from server.db import get_setting

#: ההגדרה בקונסולה (`POST /api/console/backup-target`): התיקייה שנבחרה. ריק / חסר = התיקייה הקבועה על כונן השרת.
DEST_SETTING = "backup_dest"
#: ה-JSON בלי סוד של היעד שנבחר.
TARGET_SETTING = "backup_target"
#: יעדי רשת שהוסרו (#1956). הגדרה שמורה כזו נשארת במקומה, והגיבוי עובר לכונן השרת.
LEGACY_KINDS = ("smb", "nfs")

KIND_LABELS = {"default": "כונן השרת", "local": "תיקייה", "smb": "SMB", "nfs": "NFS"}
SAME_DISK = "אותו כונן, לא מגן מתקלת כונן"
NOT_CHECKED = "לא נבדק אם התיקייה על כונן אחר מהמסד"

#: #2916 §5: יעד רשת ישן שהפירוק שלו לא הושלם. נשמר בתוך `backup_target` החדש עד שפירוק מצליח.
LEFTOVER = "legacy_left"


def _stored(conn) -> dict | None:
    try:
        target = json.loads(get_setting(conn, TARGET_SETTING) or "null")
    except ValueError:
        return None
    return target if isinstance(target, dict) else None


def load(conn) -> dict:
    """היעד בתוקף. `backup_dest` בלי `backup_target` (נבחר לפני #1956) = תיקייה שלא נבדק אם היא על
    כונן המסד (`same_disk: None`), לא "תקין". יעד SMB/NFS שנשמר — כונן השרת, והישן ב-`legacy`
    (גם יעד שנבחר מאז אבל הפירוק של הישן נכשל — `LEFTOVER`, #2916)."""
    dest = (get_setting(conn, DEST_SETTING) or "").strip()
    target = _stored(conn) or {}
    if target.get("type") in LEGACY_KINDS:
        return {"type": "default", "dest": "", "legacy": target}
    left = target.get(LEFTOVER)
    left = {"legacy": left} if isinstance(left, dict) and left.get("type") in LEGACY_KINDS else {}
    if not dest:
        return {"type": "default", "dest": "", **left}
    if target.get("type") != "local":
        target = {"type": "local", "path": dest, "same_disk": None}
    return {**target, "dest": dest, **left}


def legacy_display(legacy: dict) -> str:
    if legacy.get("type") == "smb":
        return f"//{legacy.get('server', '')}/{legacy.get('share', '')}"
    return f"{legacy.get('server', '')}:{legacy.get('export', '')}"


def disk_warning(target: dict) -> str | None:
    """האזהרה הכתומה: יעד רשת שהוסר; כונן השרת; תיקייה על כונן המסד, או שלא נבדק. None — כונן אחר."""
    legacy = target.get("legacy")
    if legacy:
        return (f"יעד הגיבוי {KIND_LABELS[legacy['type']]} {legacy_display(legacy)} הוסר: מגבים לכונן השרת. "
                "הגיבויים הישנים נשארו על השיתוף ולא נמחקו. בוחרים יעד בהגדרות כדי לנתק אותו")
    if target.get("type") == "default" or target.get("same_disk") is True:
        return SAME_DISK
    if target.get("same_disk") is None:
        return NOT_CHECKED
    return None
