"""#5001: קליטה שנקטעה לא מעלה שוב מחיצות שכבר הועלו ואומתו (ברמת מחיצה, לא בלוק).

**איפה זה נשמר.** משימת קליטה שנשתקה (ניתוק רשת, כיבוי; `silent_tasks`) מוחקת את
אזור הביניים שלה, וכל מה שהועלה אבד. מעכשיו המחיצות **שהושלמו ואומתו** עוברות
לאזור המשך, `.resume-<mac>-<hash של סידורי הדיסק>`, ושם הן נשארות `RESUME_TTL_S`.
כל כשל אחר -- אימות שנכשל, המקום נגמר, ביטול -- ממשיך למחוק הכול (`capture._fail`).

**מה נחשב שלם.** קובץ **עם** `.upload-sha256` שהשרת כתב בסוף העלאה מוצלחת, וש-sha256
שהשרת מחשב עכשיו מהקובץ תואם אותו. מחיצה שהייתה באמצע העלאה אין לה רשומה, ולכן אינה
נשמרת; "לא ידוע אם שלם" אינו "שלם" (עיקרון 5).

**הקשירה.** MAC וסידורי הדיסק של המשימה (`tasks.disk_serial`). אין סידורי -- לא שומרים,
כי המשך על דיסק שהוחלף הוא בדיוק מה ש-#2448/#2458 מגנים עליו.

**איך ממשיכים.** הסוכן קורא את הדיסק ודוחס כרגיל, אבל מחיצה שהשרת מחזיק אינה נשלחת: הוא
מחשב את ה-sha256 שלה בעצמו, ו-`adopt` מעביר את הקובץ של השרת למשימה החדשה רק כש-sha256
של הסוכן, הרשומה וקריאה חוזרת של הקובץ **כולם שווים**. אחרת הקובץ נמחק והקליטה הבאה
מעלה את המחיצה מחדש. השרת לא סומך על ה-sha של הסוכן."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

#: כמה זמן מחיצה שנשמרה נשארת (שניות). אחרי כן היא נמחקת, גם אם איש לא שאל עליה.
RESUME_TTL_S = 12 * 3600
RESUME_PREFIX = ".resume-"
META = "resume.json"
#: אותו שם כמו `capture.UPLOAD_SHA` ו-`capture.SAFE_FILE` (יש בדיקה); לא מיובאים, כי `capture` מייבא מכאן.
UPLOAD_SHA = ".upload-sha256"
SAFE_FILE = re.compile(r"^p\d+\.[a-z]+\.pcl\.zst$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CHUNK = 1 << 20


def resume_dir(root: str | Path, mac: str, serial: object) -> Path | None:
    """אזור ההמשך של (מכונה, דיסק). None = אין סידורי או MAC תקין, ולכן אין מה לקשור."""
    digits = re.sub(r"[^0-9a-f]", "", str(mac).lower())
    if len(digits) != 12 or not isinstance(serial, str) or not serial.strip():
        return None
    key = hashlib.sha256(serial.encode("utf-8")).hexdigest()[:16]
    return Path(root) / f"{RESUME_PREFIX}{digits}-{key}"


def _inside(base: Path, name: str) -> Path | None:
    """`base/name` after normalisation, or None when it would leave `base`."""
    root = os.path.normpath(base)
    full = os.path.normpath(os.path.join(root, name))
    return Path(full) if full.startswith(root + os.sep) else None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _record(path: Path) -> str | None:
    try:
        text = path.with_name(path.name + UPLOAD_SHA).read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return text if SHA256.fullmatch(text) else None


def _meta(folder: Path) -> dict | None:
    try:
        meta = json.loads((folder / META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) else None


def expired(folder: Path, now: float | None = None) -> bool:
    """אזור שלא נקרא (meta חסר או פגום) נחשב פג -- לא נשמר לנצח בלי ראיה."""
    meta = _meta(folder)
    kept_at = meta.get("kept_at") if meta else None
    if kept_at is None or type(kept_at) not in (int, float):
        return True
    return (time.time() if now is None else now) - kept_at >= RESUME_TTL_S


def _usable(root, mac: str, serial: object, now: float | None) -> Path | None:
    """האזור של (מכונה, דיסק) אם הוא קיים, נושא את אותה זהות ולא פג. פג או זר -- נמחק."""
    folder = resume_dir(root, mac, serial)
    if folder is None or not folder.is_dir():
        return None
    meta = _meta(folder)
    if expired(folder, now) or meta is None or meta.get("mac") != mac or meta.get("serial") != serial:
        shutil.rmtree(folder, ignore_errors=True)
        return None
    return folder


def keep(root: str | Path, staging: Path, mac: str, serial: object,
         now: float | None = None) -> list[str]:
    """מעביר מאזור הביניים של משימה שנשתקה את המחיצות השלמות; מחזיר את שמותיהן.

    לא נוגע ב-`staging` עצמו (הקורא מוחק אותו אחר כך). קובץ בלי רשומה, או שה-sha256 שחושב
    עכשיו שונה ממנה, נשאר מאחור ונמחק עם האזור."""
    folder = resume_dir(root, mac, serial)
    if folder is None:
        return []
    complete: list[tuple[Path, str]] = []
    try:
        names = sorted(os.listdir(staging))
    except OSError:
        return []
    for name in names:
        if not SAFE_FILE.fullmatch(name):
            continue
        source = staging / name
        recorded = _record(source)
        try:
            if recorded is not None and source.is_file() and _sha256(source) == recorded:
                complete.append((source, recorded))
        except OSError:
            continue
    if not complete:
        return []
    folder.mkdir(exist_ok=True)
    for source, recorded in complete:
        os.replace(source, folder / source.name)
        (folder / (source.name + UPLOAD_SHA)).write_text(recorded + "\n", encoding="ascii")
    (folder / META).write_text(json.dumps(
        {"mac": mac, "serial": serial, "kept_at": time.time() if now is None else now}), encoding="utf-8")
    return [source.name for source, _ in complete]


def offer(root: str | Path, mac: str, serial: object, now: float | None = None) -> dict[str, str]:
    """{שם קובץ: sha256} של מה שהשרת מחזיק לדיסק הזה. ריק = אין, פג, או זהות אחרת."""
    folder = _usable(root, mac, serial, now)
    if folder is None:
        return {}
    have: dict[str, str] = {}
    for name in sorted(os.listdir(folder)):
        if SAFE_FILE.fullmatch(name) and (folder / name).is_file():
            recorded = _record(folder / name)
            if recorded is not None:
                have[name] = recorded
    return have


def adopt(root: str | Path, staging: Path, mac: str, serial: object, name: str, agent_sha: str,
          now: float | None = None) -> int | None:
    """מעביר מחיצה שנשמרה אל אזור הביניים של המשימה החדשה; מחזיר את גודלה, או None כשלא אומצה.

    הכרעה: sha256 של הסוכן, הרשומה, וקריאה חוזרת של הקובץ עכשיו -- שלושתם שווים. אחרת
    הקובץ נמחק (הקליטה הבאה מעלה אותו מחדש), ולא נשאר "בערך זהה"."""
    folder = _usable(root, mac, serial, now)
    if folder is None or not SAFE_FILE.fullmatch(name) or not SHA256.fullmatch(agent_sha or ""):
        return None
    # CodeQL py/path-injection: the joined path, normalised, must stay inside its folder (the check the analysis recognises).
    source = _inside(folder, name)
    folder_sha = _inside(folder, name + UPLOAD_SHA)
    target = _inside(staging, name)
    target_sha = _inside(staging, name + UPLOAD_SHA)
    if source is None or folder_sha is None or target is None or target_sha is None:
        return None
    recorded = _record(source)
    try:
        actual = _sha256(source) if recorded is not None and source.is_file() else None
        if actual is not None and actual == recorded == agent_sha:
            staging.mkdir(parents=True, exist_ok=True)
            size = source.stat().st_size
            os.replace(source, target)
            target_sha.write_text(actual + "\n", encoding="ascii")
            folder_sha.unlink(missing_ok=True)
            return size
    except OSError:
        return None
    source.unlink(missing_ok=True)
    folder_sha.unlink(missing_ok=True)
    return None
