"""#1892: מחיצת ה-DB בבריאות (#2531: עלה, כדי ששער המוח לא ייבא את `health` כולו; `health.db_space_check` הוא אותו אובייקט)."""

from __future__ import annotations

from server.storage import disk_reserve
from server.system.health_rows import check

#: #1892: מתחת לזה — אדום. 1 GiB הוא נתח "ה-DB ו-/var/tmp" ברזרבת המערכת
#: (`disk_reserve`, #1737); מתחת לרזרבה כולה — כתום.
DB_FREE_BAD_BYTES = 1024 ** 3


def db_space_check(free: int | None, full: dict | None) -> dict:
    """#1892: מחיצת ה-DB. כתיבה שכבר נכשלה ב-SQLITE_FULL אדומה גם אם
    המדידה עכשיו מראה מקום — היא הראיה, והיא מתנקה בכתיבה המוצלחת הבאה."""
    label = "מקום פנוי ל-DB"
    if full is not None:
        return check("db_space", label, "bad",
                     f"כתיבה ל-DB נכשלה כי המחיצה מלאה ({full['what']}, {full['at']})")
    if free is None:
        return check("db_space", label, "unknown", "לא ניתן למדוד את המחיצה — לא נבדק")
    shown = disk_reserve.gb(free)
    if free < DB_FREE_BAD_BYTES:
        return check("db_space", label, "bad",
                     f"נותרו {shown} — ה-DB עומד להתמלא ויפסיק לרשום")
    if free < disk_reserve.reserve():
        return check("db_space", label, "warn",
                     f"נותרו {shown}, פחות מרזרבת המערכת ({disk_reserve.gb(disk_reserve.reserve())})")
    return check("db_space", label, "ok", f"פנויים {shown}")
