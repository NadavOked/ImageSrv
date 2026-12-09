"""#2531 (מקבץ הגיבוי): "האם שני נתיבים על אותו דיסק פיזי" -- sysfs בלבד, מודול עלה.

היה חלק מ-`backup_target`, ו-`backup_job` ייבא אותו משם בתוך פונקציה בזמן ש-`backup_target` ייבא את `backup_job` (קבועים): מעגל
ייבוא שנספר ב-CodeQL (`py/cyclic-import`). כאן הוא מודול של עצמו, בלי ייבוא מהשרת; `backup_target` ממשיך לחשוף את אותם שמות.

**לא נקרא = `None`, לא "דיסק אחר"** (עיקרון 5): `/sys` שלא נקרא, התקן שאינו בדיסק (tmpfs, `0:44`), או `os.stat` שנכשל.
"""

from __future__ import annotations

import os
from pathlib import Path


def _disks(dev: int, sys_root: Path) -> set[str]:
    """הדיסקים השלמים שמאחורי התקן — `/sys/dev/block/<maj>:<min>`; מחיצה → ההורה; dm/LVM/RAID →
    דרך `slaves/`. קבוצה ריקה = לא נקרא (לא "אין דיסק")."""
    try:
        node = (sys_root / "dev" / "block" / f"{os.major(dev)}:{os.minor(dev)}").resolve(strict=True)
    except (OSError, AttributeError):
        return set()
    return _whole(node, 0)


def _whole(node: Path, depth: int) -> set[str]:
    slaves = node / "slaves"
    try:
        below = sorted(slaves.iterdir()) if slaves.is_dir() else []
    except OSError:
        return set()
    if below and depth < 8:
        found: set[str] = set()
        for item in below:
            try:
                found |= _whole(item.resolve(strict=True), depth + 1)
            except OSError:
                return set()
        return found
    return {node.parent.name if (node / "partition").exists() else node.name}


def same_disk_devs(dev_a: int, dev_b: int, sys_root: Path = Path("/sys")) -> bool | None:
    """True/False לפי sysfs; None = לא הצלחנו לקרוא אחד מהם (לא "דיסק אחר")."""
    if dev_a == dev_b:
        return True
    disks_a, disks_b = _disks(dev_a, sys_root), _disks(dev_b, sys_root)
    if not disks_a or not disks_b:
        return None
    return bool(disks_a & disks_b)


def same_disk(path: Path, data_dir: Path) -> bool | None:
    try:
        return same_disk_devs(os.stat(path).st_dev, os.stat(data_dir).st_dev)
    except OSError:
        return None
