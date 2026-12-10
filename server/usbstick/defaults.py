"""#3676 (scene 3 of mockup m3676, slice 1): the defaults the clone stick uses when there is no server -- the server's setting.

The stick (`agent/lib/usb/usbclone.sh`) has fixed defaults (Nadav 20/10: 20GB free, sample read-back, 60C, power off after 20 s)
and a `settings.json` on its own data partition that overrides them field by field. This module is the **server's** copy of those
values, with the **same bounds** the stick enforces on its side (`usb_settings_load`: min_free_gb 0-500, temp_warn_c 30-100,
poweroff_s 0-3600, readback_mode sample|full), so a value the console accepts is never one the stick refuses aloud.

This slice is the stored, validated, effective value (`POST/GET /api/console/settings`). Not here: the console modal, and the
update that carries the values to the stick (the update never opens the data partition today, `usbstick/update.py` -- writing
there is a decision of its own). `crc_warn` of the mockup has no field on the stick yet.

Principle 5: a stored value that is not valid is the default, with a log line -- never a number nobody chose.
"""

from __future__ import annotations

import logging

from server.db import SqlConnection, get_setting

log = logging.getLogger("imagesrv.usbstick.defaults")

MIN_FREE = "usb_min_free_gb"
READBACK = "usb_readback_mode"
TEMP_WARN = "usb_temp_warn_c"
POWEROFF = "usb_poweroff_s"

#: key -> (default, low, high): the integers. The defaults are `usbclone.sh` `USB_DEF_*`.
RANGES = {MIN_FREE: (20, 0, 500), TEMP_WARN: (60, 30, 100), POWEROFF: (20, 0, 3600)}
READBACK_MODES = ("sample", "full")
READBACK_DEFAULT = "sample"
KEYS = (MIN_FREE, READBACK, TEMP_WARN, POWEROFF)
LABELS_HE = {
    MIN_FREE: "מקום פנוי מינימלי בדיסק היעד (GB)",
    READBACK: "אימות אחרי הכתיבה (sample או full)",
    TEMP_WARN: "אזהרת טמפרטורה (C)",
    POWEROFF: "כיבוי אחרי שיכפול מקומי מוצלח (שניות, 0 = ממתין לאדם)",
}


def parse(key: str, raw: object) -> int | str | None:
    """The value, or `None` for a refusal. Integers: decimal digits only (no sign, no leading zero, `bool` is not a number)."""
    if key == READBACK:
        return raw if isinstance(raw, str) and raw in READBACK_MODES else None
    _default, low, high = RANGES[key]
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.isascii() and raw.isdigit() and (raw == "0" or not raw.startswith("0")) and len(raw) <= 5:
        value = int(raw)
    else:
        return None
    return value if low <= value <= high else None


def effective(conn: SqlConnection) -> dict[str, str]:
    """What the stick should use: the stored value, or the default when it is missing or not valid (with a log line)."""
    out: dict[str, str] = {}
    for key in KEYS:
        default = READBACK_DEFAULT if key == READBACK else str(RANGES[key][0])
        raw = get_setting(conn, key)
        value = None if raw is None else parse(key, raw)
        if raw is not None and value is None:
            log.warning("setting %s=%r is not valid -- using the default %s", key, raw, default)
        out[key] = default if value is None else str(value)
    return out
