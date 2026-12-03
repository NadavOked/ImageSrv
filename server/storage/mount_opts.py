"""אפשרויות העיגון של NFS ו-SMB (#2531): עלה בלי תלויות, כדי ש-`locations` ו-`backup_target`
לא יצטרכו לייבא זה את זה. הועבר כמות שהוא מ-`server/storage/locations.py`."""

from __future__ import annotations

OK = "ok"

#: #1812: תקרת הזמן של בקשת NFS תקועה — כתובה כאן ולא נשענת על ברירת
#: המחדל של הקרנל. `timeo` בעשיריות שנייה; ב-TCP הקרנל מגדיל את ההמתנה
#: ליניארית אחרי כל ניסיון חוזר, ולכן בקשה מוותרת אחרי 60+120+180 ≈ 6 דקות
#: (nfs(5) — חישוב, לא מדידה) ומחזירה EIO/ETIMEDOUT. אלה **ערכי ברירת
#: המחדל של הקרנל ל-TCP** — מיקום קיים מתנהג בדיוק כמו קודם; מה שהשתנה
#: הוא שהתקרה כתובה ונבדקת. NAS שמאותחל (2–5 דקות) עובר בלי כשל.
NFS_TIMEO_DECISECONDS = 600
NFS_RETRANS = 2


def nfs_opts(params: dict) -> str:
    """אפשרויות העיגון של NFS — `soft` נשאר, בהכרעה מנומקת (#1812).

    **הבעיה של `soft`:** אחרי `timeo×retrans` הקרנל מוותר, ו-`write()` שכבר
    החזיר הצלחה (ל-page cache) מאבד את הבייטים שלו. **אבל הוויתור אינו
    שקט למי ששואל:** השגיאה נשמרת על הקובץ ומוחזרת ב-`fsync`/`close` של
    ה-fd שכתב. לכן התיקון הוא בצד הכותב (#1813, `server/core/atomicfile.py`):
    כל נתיב שמכניס אימג' לספרייה עושה fsync לכל קובץ לפני הפרסום, וכשל
    fsync הוא חריגה שהופכת לכשל בשם — לא אימג' "תקין".

    **למה לא `hard`:** בקשה תקועה ב-`hard` לא נגמרת לעולם — התהליכון
    נתקע ב-D-state, `systemctl stop` ממתין עד SIGKILL (SVR-27), והמפעיל
    רואה קליטה "רצה" בלי סוף ובלי הודעה. תקרת זמן ברמת האפליקציה לא
    משחררת את התהליכון התקוע ולא את הקובץ שהוא מחזיק. ב-`soft` הקרנל
    עצמו מחזיר שגיאה אחרי `NFS_TIMEO_DECISECONDS`/`NFS_RETRANS`, והקוד
    שלנו מכריע כשל בשם — תקיעה הופכת לכשל גלוי עם תקרה.
    """
    ver = str(params.get("version") or "4.1")
    opts = [f"vers={ver}", "soft", f"timeo={NFS_TIMEO_DECISECONDS}",
            f"retrans={NFS_RETRANS}"]
    if params.get("readonly"):
        opts.append("ro")
    return ",".join(opts)


def smb_opts(params: dict, creds_file: str = "") -> str:
    """#1123: הסיסמה לעולם לא כאן — רק `credentials=<קובץ>` (0600)."""
    opts = ["vers=3.0"]
    if creds_file:
        opts.append(f"credentials={creds_file}")
    if params.get("readonly"):
        opts.append("ro")
    return ",".join(opts)
