"""מתג הווטו (#2531: עלה, כדי ש-`recall` לא ייבא את `veto`, ש-`veto` מייבא אותו; `veto.mode` הוא אותו אובייקט)."""

from __future__ import annotations

import logging

from server.db import get_setting

log = logging.getLogger("imagesrv.brain")

SETTING = "brain_veto_mode"
OFF, SHADOW, ENFORCE = "off", "shadow", "enforce"
MODES = (OFF, SHADOW, ENFORCE)
DEFAULT = SHADOW


def mode(conn) -> str:
    """המתג. ערך חסר, לא מוכר, או שלא נקרא = ``shadow``: רושם בלבד, לעולם לא חוסם ולא שותק."""
    try:
        raw = get_setting(conn, SETTING)
    except Exception:                       # noqa: BLE001 — הנקודה ההרסנית אינה נופלת בגלל המוח
        log.exception("brain: %s unreadable, using %s", SETTING, DEFAULT)
        return DEFAULT
    return raw if raw in MODES else DEFAULT
