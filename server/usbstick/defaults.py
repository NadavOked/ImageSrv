"""#3676 (scene 3 of mockup m3676, slice 1): the defaults the clone stick uses when there is no server -- the server's setting.

The stick (`agent/lib/usb/usbclone.sh`) has fixed defaults (Nadav 20/10: 20GB free, sample read-back, 60C, power off after 20 s)
and a `settings.json` on its own data partition that overrides them field by field. This module is the **server's** copy of those
values, with the **same bounds** the stick enforces on its side (`usb_settings_load`: min_free_gb 0-500, temp_warn_c 30-100,
poweroff_s 0-3600, readback_mode sample|full), so a value the console accepts is never one the stick refuses aloud.

This slice is the stored, validated, effective value (`POST/GET /api/console/settings`). Not here: the console modal, and the
update that carries the values to the stick (#4986, ``carry`` below). `crc_warn` of the mockup is not carried: the CRC threshold
was removed on purpose (#2861, Nadav 11/11) and the stick has no such field.

Principle 5: a stored value that is not valid is the default, with a log line -- never a number nobody chose.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from server.db import SqlConnection, get_setting
from server.usbstick.device import Stick, StickError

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


#: server setting -> the field of ``settings.json`` on the stick's data partition (``usbclone.sh`` ``usb_settings_load``)
STICK_FIELD = {MIN_FREE: "min_free_gb", READBACK: "readback_mode", TEMP_WARN: "temp_warn_c", POWEROFF: "poweroff_s"}
SETTINGS_FILE = "settings.json"
MAX_FILE = 1 << 20


def stored(conn: SqlConnection) -> dict[str, int | str]:
    """The stick's field -> value, for what the admin **stored and is valid**. A key nobody set is not carried: the stick's own
    default stands (and moves with the stick's software), instead of being pinned on it as if someone had chosen it."""
    out: dict[str, int | str] = {}
    for key, field in STICK_FIELD.items():
        raw = get_setting(conn, key)
        value = None if raw is None else parse(key, raw)
        if value is not None:
            out[field] = int(value) if key != READBACK else value
    return out


def _read(root: Path) -> dict | None:
    """The stick's settings.json as an object; ``{}`` when there is none; ``None`` when it is there and is not one."""
    path = root / SETTINGS_FILE
    if path.is_symlink() or (path.exists() and not path.is_file()):
        return None
    if not path.exists():
        return {}
    with open(path, "rb") as fh:
        raw = fh.read(MAX_FILE + 1)
    try:
        doc = json.loads(raw) if len(raw) <= MAX_FILE else None
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def _merge(root: Path, want: dict[str, int | str]) -> list[str]:
    """Write only the fields the stick does not have yet: to ``.new``, fsync, rename. Returns the fields written.
    ``ValueError`` = settings.json is not an object -- it is left exactly as it is."""
    doc = _read(root)
    if doc is None:
        raise ValueError(SETTINGS_FILE)
    missing = {field: value for field, value in want.items() if field not in doc}
    if not missing:
        return []
    tmp, dest = root / (SETTINGS_FILE + ".new"), root / SETTINGS_FILE
    with open(tmp, "wb") as fh:
        fh.write((json.dumps({**doc, **missing}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, dest)
    fd = os.open(root, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return sorted(missing)


def carry(conn: SqlConnection, hooks: dict, stick: Stick) -> dict:
    """#4986: after an update, the stored defaults to the stick's ``settings.json`` -- only the fields it does not have (a value that
    is on the stick stays: the operator may have changed it there), and read back through the filesystem. ``state``:
    ``none`` (nothing stored, or the stick already has all; the data partition is not even opened when nothing is stored),
    ``ok``, ``refused`` (settings.json is not an object: not touched), ``failed`` / ``unverified`` (said, never "ok")."""
    want = stored(conn)
    if not want:
        return {"state": "none", "written": []}
    opener = hooks.get("open")
    if opener is None:
        return {"state": "failed", "written": [], "error": "מחיצת הנתונים של הדיסק-און-קי לא נפתחה — ההגדרות לא הועברו"}
    try:
        with opener(stick, write=True) as root:
            written = _merge(Path(root), want)
        if not written:
            return {"state": "none", "written": []}
        with opener(stick, write=False) as root:
            back = _read(Path(root)) or {}
    except ValueError:
        return {"state": "refused", "written": [], "error": "settings.json שבדיסק-און-קי אינו אובייקט JSON תקין — לא נגעתי בו, ברירות המחדל לא הועברו"}
    except (StickError, OSError) as exc:
        log.warning("usb stick defaults: %s: %s", type(exc).__name__, exc)
        return {"state": "failed", "written": [], "error": "ברירות המחדל לא נכתבו עד הסוף למחיצת הנתונים של הדיסק-און-קי (הפרטים ביומן השרת)"}
    bad = [f for f in written if back.get(f) != want[f]]
    if bad:
        return {"state": "unverified", "written": written, "error": f"ברירות המחדל נכתבו אבל לא נקראו בחזרה כמו שנכתבו ({', '.join(bad)})"}
    return {"state": "ok", "written": written}
