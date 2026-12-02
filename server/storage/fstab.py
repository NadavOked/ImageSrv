"""שורות fstab של המערכת: מיקומי האחסון **ויעד הגיבוי** (#2531).

כאן שני המודולים נפגשים, כדי ש-`locations` ו-`backup_target` לא יייבאו זה את זה:
`locations` כותב את הבלוק ומקבל את שורת הגיבוי כ-`extra`, ו-`backup_target` מקבל את פירוק
היעד הישן (`leave_network`) מהקונסולה. הועבר כמות שהוא, בלי שינוי התנהגות.
"""

from __future__ import annotations

from pathlib import Path

from server.storage import locations as sl
from server.storage.mount_opts import nfs_opts, smb_opts
from server.system import backup_job
from server.system import backup_target as bt
from server.system.backup_target import CREDS_ID, MOUNT_NAME


def fstab_entry(conn) -> dict | None:
    """שורת העיגון של יעד רשת **שנשמר לפני שהוסרו**, בפורמט של `storage_locations.fstab_entries` —
    כתיבה מחדש של fstab אינה מנתקת את השיתוף בשקט; הוא יורד רק כשהמפעיל בוחר יעד."""
    target = bt._stored(conn) or {}
    point = target.get("mount_point")
    if target.get("type") not in backup_job.LEGACY_KINDS or not point:
        return None
    if target["type"] == "nfs":
        return {"source": f"{target['server']}:{target['export']}", "target": point, "fstype": "nfs",
                "opts": nfs_opts(target) + ",_netdev,nofail"}
    creds = sl.creds_path(CREDS_ID) if target.get("username") else ""
    return {"source": f"//{target['server']}/{target['share']}", "target": point, "fstype": "cifs",
            "opts": smb_opts(target, creds) + ",_netdev,nofail"}


def leave_network(conn, data_dir: Path, hooks: dict) -> list[str]:
    """פירוק יעד רשת שנשמר: umount, שורת ה-fstab (כתיבה מחדש אחרי שההגדרה כבר הוחלפה), credentials.
    מהשיתוף לא נמחק דבר. מחזיר אזהרה על כל שלב שלא הצליח — ההגדרה כבר הוחלפה, ולכן לא חריגה."""
    steps = (("הניתוק", hooks["umount"](str(Path(data_dir) / "storage" / MOUNT_NAME))),
             ("הסרת השורה מ-fstab", rewrite_fstab(conn, hooks)),
             ("מחיקת קובץ ה-credentials", hooks["creds_remove"](sl.creds_path(CREDS_ID))))
    return [f"היעד הישן: {what} נכשל: {result.reason or result.status}"
            for what, result in steps if result.status != sl.OK]


def fstab_entries(conn, include: str | None = None) -> list[dict]:
    backup = fstab_entry(conn)
    return sl.fstab_entries(conn, include, extra=[backup] if backup else [])


def rewrite_fstab(conn, hooks: dict, include: str | None = None):
    backup = fstab_entry(conn)
    return sl.rewrite_fstab(conn, hooks, include, extra=[backup] if backup else [])
