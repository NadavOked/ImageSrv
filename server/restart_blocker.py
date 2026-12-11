"""מה מונע עכשיו הפעלה מחדש של השרת (#1891; #2531: יצא מ-`update`, כי `auto_reboot` מייבא את `update`)."""

from __future__ import annotations

import logging

from server import auto_reboot

log = logging.getLogger("imagesrv.update")


def restart_blocker(rt) -> str | None:
    """מה מונע עכשיו פעולה שמסתיימת ב-restart של השרת, או None (#1891).

    ההגדרה היא `auto_reboot.busy_reason` — סבב, סבב חדר **גם בין גלים**
    (`room_rounds` active/closing, כש-`sessions` כבר סגור), קליטה רצה,
    העברה בין אתרים, העלאת אימג' וקבלה משרת אחר, עדכון VM ושיכפול מקומי. עד כאן נבדקה כאן רק `sessions`, ו"החל עדכון"
    התקבל בין גל לגל ובאמצע קליטה. ``rt`` הוא כל אובייקט עם ``conn`` (ובשרת
    — גם ``vmupdate``).

    DB שלא נקרא אינו "לא עסוק": זה סירוב בשם (עיקרון 5)."""
    try:
        return auto_reboot.busy_reason(rt, include_update=False, site="update")
    except Exception as exc:                             # noqa: BLE001 — לא ידוע = סירוב
        log.warning("restart_blocker: could not read the busy state: %r", exc)
        return "לא ניתן היה לבדוק אם השרת עסוק (קריאת ה-DB נכשלה)"
