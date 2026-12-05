"""#2442: האם יש UKI חתום שמותר להציע ל-GRUB, ואיפה.

המודול `grub_menu` טהור ואינו נוגע בדיסק, ולכן הבדיקה יושבת כאן, כמו `gui_initrd_path`. UKI מוצע רק כשכל
אלה הוכחו **באותה בקשה**:

- הקובץ והרשומה שלצדו (`<שם>.json`, שנכתבת רק על ידי `tools/uki_build.py` אחרי `sbverify` חיובי) קיימים;
- ה-sha256 של הקובץ הוא מה שהרשומה אומרת (לא הוחלף ולא נקטע);
- הקרנל וה-initrd שבתיקיית האתחול הם אלה שהתמונה נבנתה מהם (שרת שעודכן ולא בנה UKI מחדש לא מגיש את הישן);
- שורת הפקודה שנבנתה לתוכו היא **בדיוק** מה ש-GRUB היה נותן לקרנל לבקשה הזו (כתובת השרת והמצב): UKI שנבנה
  לכתובת אחרת, או עם פרמטר אחר, הוא ממשק שני שיכול לסתור את הראשון (עיקרון 2).

כל דבר אחר מחזיר None, והערך הוא כמו היום. כשיש קובץ UKI אך הוא אינו מתאים, הסיבה נכתבת ביומן השרת:
"אין UKI" ו"יש UKI ישן" אינם אותו מצב. המפתח הפרטי אינו כאן ואינו על השרת הזה אלא היכן שנבנה.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
from pathlib import Path

from .grub_menu import GrubConfig, _kernel_cmdline

log = logging.getLogger("imagesrv.boot")

UKI_NAME = "uki.efi"
UKI_RECOVERY_NAME = "uki-recovery.efi"
KERNEL_NAME = "vmlinuz"
INITRD_NAME = "initrd.img"

#: (נתיב, גודל, mtime) -> sha256. קבצים של עשרות מגה לכל בקשת תפריט אינם נקראים מחדש כשלא השתנו.
_SHA_CACHE: dict[tuple[str, int, int], str] = {}


def _sha(path: Path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    known = _SHA_CACHE.get(key)
    if known is None:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        known = _SHA_CACHE[key] = digest.hexdigest()
        if len(_SHA_CACHE) > 64:
            _SHA_CACHE.pop(next(iter(_SHA_CACHE)))
    return known


def problem(root: Path, name: str, cmdline: str) -> str | None:
    """None = ה-UKI `name` מתאים; אחרת הסיבה. קובץ שאינו קיים: `"absent"`, והקורא לא כותב על כך דבר."""
    image = root / name
    if not image.is_file():
        return "absent"
    try:
        record = json.loads((root / (name + ".json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "the record next to it (written by tools/uki_build.py after sbverify) is missing or unreadable"
    if not isinstance(record, dict):
        return "the record next to it is not an object"
    try:
        actual = {"uki_sha256": _sha(image), "kernel_sha256": _sha(root / KERNEL_NAME),
                  "initrd_sha256": _sha(root / INITRD_NAME)}
    except OSError as exc:
        return f"a file could not be read ({exc.__class__.__name__}), so it was not checked"
    for field, value in actual.items():
        if record.get(field) != value:
            return f"{field} in the record is not the file's: rebuild the UKI"
    if record.get("cmdline") != cmdline:
        return "its baked-in cmdline is not the one GRUB would give the kernel for this request"
    return None


def with_uki(config: GrubConfig, boot_dir: str | Path | None) -> GrubConfig:
    """אותה תצורה, עם נתיבי ה-UKI שמותר להציע. לעולם לא זורקת: כל כשל = אין UKI."""
    if boot_dir is None:
        return config
    found: dict[str, str | None] = {}
    try:
        root = Path(boot_dir)
        for field, name, recovery in (("uki_path", UKI_NAME, False), ("uki_recovery_path", UKI_RECOVERY_NAME, True)):
            why = problem(root, name, _kernel_cmdline(config, recovery=recovery))
            if why is None:
                found[field] = f"/boot/{name}"
            elif why != "absent":
                log.warning("signed UKI %s is not offered: %s", name, why)
    except Exception:  # noqa: BLE001 -- UKI is an addition; whatever fails here, the kernel path is served
        log.exception("could not check the signed UKI; the kernel path is served")
        return config
    if not found:
        return config
    return dataclasses.replace(config, uki_path=found.get("uki_path", config.uki_path),
                               uki_recovery_path=found.get("uki_recovery_path", config.uki_recovery_path))
