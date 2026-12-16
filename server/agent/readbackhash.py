"""הגיבוב לקריאה החוזרת מהדיסק (#1805, CLR-01).

עד #1805 מגירה הייתה `done` לפי ראיה מה**זרם** — ה-sha256 של הבייטים הדחוסים
לפני zstd ו-partclone — ואיש לא קרא את הדיסק. עכשיו הסוכן קורא בחזרה מכל
מחיצה שכתב את הבלוקים שבשימוש (O_DIRECT, `fanout --readback`) ומשווה
לגיבוב **שאינו הזרם**: זה, שהשרת לוקח מהאימג' עצמו כשהוא בספרייה.

**מה מגובב** — "זרם הנתונים": תוכן הבלוקים שבשימוש, לפי סדר הבלוקים, בדיוק
כפי ש-`partclone -r` כותב אותם לדיסק: הזרם הפרוס של המחיצה (`zstd -dc`)
בלי כותרת ה-`image_desc_v2` (110 בייט), בלי מפת הסיביות (וה-CRC-32 שלה) ובלי
סכומי הבדיקה שבין הבלוקים (`checksum_size` בייט אחרי כל `blocks_per_checksum`
בלוקים, ועוד אחד לשארית — `src/main.c` של partclone). מחיצה שנקלטה ב-
`partclone.dd` (אין כותרת) — הזרם הפרוס כולו.

**הכרעת נדב 20/10 (#1864, sha256 של הכול עלה ~8 דק' לסבב של 4 מגירות):** הזרם
נחתך ל-`CHUNK_BYTES` (4MiB), ולכל חתיכה XXH64 (זרע 0) — שורה של 16 ספרות hex.
הרשימה נשמרת **ליד** קובץ המחיצה (`<file>.readback`, `GET …/readback/<index>`),
והמניפסט נושא `readback_xxh64` (ה-XXH64 של קובץ הרשימה עצמו), `readback_chunks`,
`readback_bytes` ו-`readback_chunk_bytes`. הסוכן משווה חתיכה מול חתיכה: מדגם
(ברירת המחדל) או כולן (`readback_full` בהגדרות). XXH64 בקרנל (AF_ALG
`xxhash64`), ובלעדיו — מימוש Python מבוקר (איטי; בקול, ביומן). `readback_sha256`
של מניפסטים קודמים נשאר כמו שהוא (הסוכן עוד מכיר אותו), ואינו מחושב עוד.

**ראיה חיובית בכל שלב** (עיקרון 5): magic/גרסה/endianess/CRC של הכותרת,
CRC-32 של המפה, ספירת הסיביות שווה ל-`usedblocks`, אורך קטע הנתונים שווה
בדיוק למה שהכותרת מצהירה (EOF במקום הצפוי, לא לפניו ולא אחריו), ו-zstd
שיצא 0 (הוא בודק את סכום המסגרת). כל אחד מהם שלא עבר — **אין ערך** במניפסט,
והסוכן מדווח על המחיצה "לא אומת" בשמה; לעולם לא ערך מנוחש.

נכתב למניפסט עצמו (עיקרון 3: הסוכן קורא את המניפסט שהשרת מגיש), ליד
המחיצה: `readback_xxh64` ו-`readback_bytes`. `ImageLibrary.record_index`.

**מתי:** תהליכון רקע אחד (`run_forever`) — בעליית השרת על כל הספרייה (כולל
אימג'ים שנקלטו לפני #1805), ומיד כשאימג' נכנס לספרייה (`kick()` מסוף אימות
הקליטה), ולפחות פעם ב-`INTERVAL_S` (העלאה, ייבוא, סנכרון משני). אימג' ישן
שעוד לא גובב נפרס בינתיים בלי ערך — והסוכן אומר "לא אומת", לא "תקין".

**#2533 — אימג' חתיכות (`image_format` 2):** הרשימה אינה מיוצרת כאן עוד. הסוכן
שקולט חותך את הזרם לפריימים עצמאיים, בונה **אינדקס** (היסט, אורך ו-XXH64 לכל
חתיכה) וחותם עליו במניפסט (`index_xxh64`). התהליכון **גוזר את אותו אינדקס
מהקובץ שבספרייה** (`server/library/chunkformat.py`) ומשווה: תואם — האינדקס נכתב
ליד קובץ המחיצה (`<file>.idx`), ושדות ה-`readback_*` נרשמים מתוכו; אינו תואם —
`index_error` במניפסט, והאימג' אינו מופץ (`images.format_problem`). קובץ
`.readback` נפרד אינו קיים עוד: הרשימה שהסוכן מושך היא העמודה השלישית של
האינדקס. אימג' בפורמט ישן אינו מופץ, ולכן אינו מגובב.

**#3332 — רשימת BLAKE3:** XXH64 מוצא חתיכה פגומה ואינו עוצר חתיכה שנבנתה בכוונה
(XXH64 אינו קריפטוגרפי). באותה פריסה של הקובץ זרם הנתונים עובר גם ל-`chunkcast b3list`
(`B3Lister`), ונוצרת רשימת BLAKE3 -- 32 בתים לחתיכה. היא נכתבת ליד קובץ המחיצה
(`<file>.b3`, `GET …/b3/<index>`), וה-BLAKE3 של הרשימה עצמה נרשם במניפסט
(`chunk_b3`). הסוכן בודק בה כל חתיכה לפני כתיבה, ו**אינו כותב בלעדיה** (נדב 15/11): אימג' קיים
מקבל אותה בגזירה חוזרת ברקע, וגל של אימג' בלי רשימה ממתין לה (`server/rounds/indexprep.py`).
`chunkcast` שאינו מותקן בשרת (או ישן, בלי `b3list`) -- אין רשימה, היומן אומר זאת פעם אחת
(`b3_tool`), וגל של מנוע החתיכות אינו יוצא, בשמו.

הרצה יבשה לאימות במעבדה: `python -m server.agent.readbackhash <תיקיית-אימג'>`.
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from pathlib import Path

from server.core import touch
from server.db import get_setting
from server.library.images import (_whole, carries_a_stream_file, format_problem, guarded_image_path,
                                   has_index_xxh64)
from server.library import chunkformat
from server.library.usedbackfill import captured_raw

from server.agent.readbackhash_core import (  # noqa: F401  (#2531: the core is a leaf; every name stays importable from here)
    B3Lister,
    B3Problem,
    B3_EMPTY,
    B3_RETRY_S,
    BadImage,
    CHUNK,
    CHUNK_BYTES,
    ChunkLister,
    DECOMPRESS,
    IDLE_PRIORITY,
    INTERVAL_S,
    KernelXxh64,
    MAX_BITMAP,
    MAX_BLOCK,
    PAUSE_RETRY_S,
    Paused,
    PyXxh64,
    STALL_S,
    STOP_EVERY_S,
    Underived,
    _BM_BIT,
    _Counting,
    _M,
    _exact,
    _hash_exact,
    b3_hex,
    b3_tool,
    decompress_cmd,
    digest_file,
    digest_partclone,
    digest_raw,
    list_digest,
    xxh64_factory,
)

log = logging.getLogger("imagesrv.readbackhash")


#: #1864 (נדב 20/10): מתג בהגדרות. כבוי (ברירת המחדל) = מדגם; "true" = כל החתיכות.
SETTING = "readback_full"


def mode(conn) -> str:
    """"full" או "sample" — מה שהשרת מוסיף למניפסט שהסוכן מושך (`readback_mode`)."""
    return "full" if get_setting(conn, SETTING) == "true" else "sample"


def parse_setting(value) -> str | None:
    """ערך שהקונסולה שלחה → "true"/"false", או None = נדחה (#1794: אימות בשרת)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if value in ("true", "false") else None


def part_index(image_dir, part: dict):
    """האינדקס שליד קובץ המחיצה (`<file>.idx`, #2533) — או None כשאין אחד שלם
    ועקבי. קובץ המחיצה עבר את `guarded_image_path`."""
    base = guarded_image_path(image_dir, part.get("file"))
    return chunkformat.read_index(base) if base is not None else None


def has_list(image_dir, part: dict) -> bool:
    """יש למחיצה אינדקס שאומת: שדות ה-`readback_*` במניפסט (נרשמים רק כשהאינדקס
    שנגזר תאם ל-`index_xxh64`), ואינדקס ליד הקובץ שמסכים איתם. מניפסט שהועתק
    בלי האינדקס (העברה, ייבוא) — אין, וגוזרים שוב."""
    xxh, chunks = part.get("readback_xxh64"), _whole(part.get("readback_chunks"))
    if not (isinstance(xxh, str) and len(xxh) == 16) or chunks is None:
        return False
    index = part_index(image_dir, part)
    return index is not None and index.chunks == chunks and index.data_bytes == _whole(part.get("readback_bytes"))


def b3_path(image_dir, part: dict):
    """`<file>.b3` -- רשימת ה-BLAKE3 של המחיצה (#3332). None = קובץ המחיצה אינו בטוח."""
    base = guarded_image_path(image_dir, part.get("file"))
    return base.with_name(base.name + ".b3") if base is not None else None


def has_b3(image_dir, part: dict) -> bool:
    """#3332: למחיצה יש רשימת BLAKE3: `chunk_b3` במניפסט, וליד הקובץ רשימה באורך האינדקס.
    ה-BLAKE3 שלה אינו נבדק כאן -- הסוכן בודק אותו בעצמו (chunkcast), ורשימה שאינה היא נכשלת שם בשמה."""
    want, chunks = part.get("chunk_b3"), _whole(part.get("readback_chunks"))
    if not (isinstance(want, str) and len(want) == 64 and set(want) <= set("0123456789abcdef")) or chunks is None:
        return False
    path = b3_path(image_dir, part)
    try:
        return path is not None and not path.is_symlink() and path.is_file() and path.stat().st_size == chunks * 32
    except OSError:
        return False


def b3_bytes(image_dir, part: dict) -> bytes | None:
    """הרשימה, למי שמבקש אותה (`GET …/b3/<index>`). None = אין רשימה מאומתת."""
    if not has_list(image_dir, part) or not has_b3(image_dir, part):
        return None
    try:
        return b3_path(image_dir, part).read_bytes()
    except OSError:
        return None


def list_text(image_dir, part: dict) -> str | None:
    """רשימת ה-readback של המחיצה (שורה לחתיכה) — העמודה השלישית של האינדקס.
    None = אין אינדקס מאומת."""
    if not has_list(image_dir, part):
        return None
    index = part_index(image_dir, part)
    return index.readback_list() if index is not None else None


def _awaits_index(image_dir, part: dict) -> bool:
    """מחיצה של אימג' בפורמט 2 שהאינדקס שלה עוד לא נגזר (ולא נמצא שאינו תואם)."""
    return (isinstance(part, dict) and carries_a_stream_file(part) and has_index_xxh64(part)
            and not part.get("index_error")
            and (not has_list(image_dir, part) or (b3_tool() is not None and not has_b3(image_dir, part))))


def lacks_list(image_dir, part: dict) -> bool:
    """#3502: למחיצה של אימג' בפורמט 2 אין עוד אינדקס או רשימת BLAKE3 -- **בלי קשר לכלי**: `_awaits_index` אינו
    אומר "חסר" כשאין `chunkcast` (אין מה לגזור), וזה בדיוק מה שהמפעיל צריך לראות."""
    return (isinstance(part, dict) and carries_a_stream_file(part) and has_index_xxh64(part)
            and not part.get("index_error")
            and (not has_list(image_dir, part) or not has_b3(image_dir, part)))


def needs_list(manifest: dict) -> bool:
    """רק אימג' שמופץ: פורמט ישן (או אינדקס שכבר נמצא שאינו תואם) אינו מגובב —
    פריסה של 100GB בשביל אימג' שאיש לא יפיץ."""
    if format_problem(manifest) is not None:
        return False
    return any(_awaits_index(manifest.get("_dir") or "", p) for p in manifest.get("partitions") or [])


def derive(manifest: dict, *, digest=None, stop=None, new=None, progress=None) -> tuple[dict, list[str]]:
    """({index: ערך ל-`ImageLibrary.record_index`}, בעיות) למחיצות של אימג' בפורמט 2
    שהאינדקס שלהן עוד לא נגזר. `digest` = `chunkformat.derive_index`. אינדקס שנגזר
    ואינו ה-`index_xxh64` שבמניפסט הוא ערך (`{"error": …}`) **וגם** בעיה.
    `Paused` (עם מה שכבר נגזר) עולה למעלה — אינו בעיה של המחיצה.
    `progress(index, נקראו, מתוך)` (#3137, `tracker`) עובר ל-`digest` כמילת מפתח: רק מי
    שגוזר ב-`chunkformat.derive_index` עצמו מעביר אותו."""
    digest = digest or chunkformat.derive_index
    image_dir = manifest.get("_dir")
    if not image_dir or not manifest.get("_available", True) or format_problem(manifest) is not None:
        return {}, []
    values: dict = {}
    problems: list[str] = []
    for part in manifest.get("partitions") or []:
        if not _awaits_index(image_dir, part):
            continue
        index = part.get("index")
        path = guarded_image_path(image_dir, part.get("file"))
        if path is None:
            problems.append(f"p{index}: file missing or unsafe")
            continue
        size = _whole(part.get("size_bytes"))
        if size is None:
            problems.append(f"p{index}: no size_bytes -- nothing bounds what is read")
            continue
        kw = {} if progress is None else {"progress": lambda done, total, i=index: progress(i, done, total)}
        try:
            with touch.timed("readback derive", part=index) as seen:   # #3124 (A-DSK-28): one line per partition, not per frame (tens of thousands)
                found = (digest(path, captured_raw(part), size, **kw) if stop is None
                         else digest(path, captured_raw(part), size, stop, **kw))
                seen["chunks"], seen["bytes"] = getattr(found, "chunks", None), getattr(found, "data_bytes", None)
        except Paused as exc:
            exc.values = values
            raise
        except BadImage as exc:                   # the check ran: the file is not what was captured
            problems.append(f"p{index}: {exc}")
            values[index] = {"error": str(exc)}
            continue
        except Underived as exc:                  # the check did not run: no verdict, tried again later
            problems.append(f"p{index}: {exc}")
            continue
        if found.data_bytes > size:
            problems.append(f"p{index}: {found.data_bytes} bytes to read back, more than the partition ({size})")
            continue
        new = new or xxh64_factory()
        text = found.render()
        got = list_digest(text, new)
        if got != part["index_xxh64"]:
            why = (f"the index derived from the file (xxh64 {got}) is not the one the capture"
                   f" signed (index_xxh64 {part['index_xxh64']})")
            problems.append(f"p{index}: {why}")
            values[index] = {"error": why}
            continue
        listing = found.readback_list()
        values[index] = {"index": text, "list": listing, "list_xxh64": list_digest(listing, new),
                         "bytes": found.data_bytes}
        b3 = getattr(found, "b3", None)
        if b3 is not None:                        # #3332: (the list, its BLAKE3)
            values[index]["b3"], values[index]["b3_hash"] = b3
        elif getattr(found, "b3_note", None):     # the tool is here and the list did not come out whole: the index
            values[index]["b3_note"] = found.b3_note  # stands (a wave waits for it, #3137), the image stays unverified
            log.warning("readback digest: p%s: no BLAKE3 list -- %s", index, found.b3_note)
    return values, problems


def _order(pending: dict[str, dict], rank: dict[str, str]) -> list[str]:
    """#1864: מי קודם. אימג' שנפתח לו סבב (`kick(image_id)`) — ראשון; אחריו לפי
    השימוש האחרון (סבב/הפצה, `rank` = {image_id: זמן ISO}), מהחדש לישן; מה שלא
    שומש מעולם — בסוף; ובכל דרגה הקטן קודם (`total_compressed_bytes`). אימג'
    גדול שאיש לא פורס אינו עומד לפני האימג' שבסבב."""
    with _LOCK:
        first = [i for i in _PRIORITY if i in pending]
    def size(i: str) -> int:
        return _whole(pending[i].get("total_compressed_bytes")) or 0
    rest = sorted((i for i in pending if i not in first), key=size)
    rest.sort(key=lambda i: rank.get(i) or "", reverse=True)        # stable: size within a rank
    return first + rest


def fill(library, *, digest=None, report=None, tried: dict | None = None,
         busy=None, rank=None, status: dict | None = None) -> list[dict]:
    """מעבר אחד על הספרייה. אימג' אחד שנכשל אינו עוצר את האחרים.

    `tried` = {image_id: חתימת הקבצים} של מה שכבר נוסה ונכשל — לא שוב בכל
    מעבר (פריסה של 100GB כל עשר דקות), אלא רק כשהקבצים השתנו.
    `busy(image_id)` = סיבה (מחרוזת) כשהשרת צריך את הדיסק והמעבד, אחרת None —
    נשאל לפני כל אימג' ופעם ב-STOP_EVERY_S תוך כדי: אימג' שהושהה אינו נכשל.
    `rank()` = {image_id: שימוש אחרון}. `status["paused"]` = הסיבה, כשהושהה."""
    tried = {} if tried is None else tried
    status = {} if status is None else status
    status.pop("paused", None)
    results = []
    pending = {}
    for image_id, manifest in library.scan().items():
        if not needs_list(manifest):
            continue
        if tried.get(image_id) == _stamp(manifest):
            continue
        pending[image_id] = manifest
    try:
        ranks = rank() if rank is not None else {}
    except Exception:                         # noqa: BLE001 — a wrong order is not a reason to stop
        log.exception("readback digest: the last-use order could not be read")
        ranks = {}
    for image_id in _order(pending, ranks):
        manifest = pending[image_id]
        stamp = _stamp(manifest)
        reason = busy(image_id) if busy is not None else None
        if reason:
            status["paused"] = reason
            continue
        if not claim(image_id, manifest):
            continue            # #3137: a wave that waits for this image is deriving it right now
        stop = (lambda i=image_id: busy(i)) if busy is not None else None
        written: dict[int, dict] = {}
        paused = None
        try:
            try:
                values, problems = derive(manifest, digest=digest, stop=stop,
                                          progress=tracker(image_id) if digest is None else None)
            except Paused as exc:
                paused = status["paused"] = exc.reason
                values, problems = exc.values, []
                log.info("readback digest of %s paused: %s", image_id, exc.reason)
            if values:
                done = library.record_index(image_id, values)
                written = {i: values[i] for i in done}
                if not done:
                    problems.append("manifest not updated")
            if paused is None:
                with _LOCK:
                    _PRIORITY.pop(image_id, None)
        except Exception as exc:              # noqa: BLE001 — one image, by name; never "fine", never the end of the pass
            log.exception("readback digest of %s failed: %s", image_id, exc)
            values, problems = {}, ["הגיבוב נכשל — הפרטים ביומן השרת"]       # #3021: הגולמי ב-log.exception
        finally:
            release(image_id)
        notes = [f"p{i}: {v['b3_note']}" for i, v in sorted(values.items()) if isinstance(v, dict) and v.get("b3_note")]
        if problems or notes:
            tried[image_id] = stamp           # #3332: a list that did not come out is not made again every pass
            with _LOCK:
                _FAILED[image_id] = "; ".join(problems + notes)
        elif paused is None:
            with _LOCK:
                _FAILED.pop(image_id, None)
        if not written and not problems:
            continue
        result = {"image_id": image_id, "written": written, "problems": problems}
        results.append(result)
        if report is not None:
            report(result)
    return results


def _stamp(manifest: dict) -> tuple:
    out = []
    for part in manifest.get("partitions") or []:
        path = guarded_image_path(manifest.get("_dir") or "", part.get("file")) \
            if isinstance(part, dict) and carries_a_stream_file(part) else None
        try:
            st = path.stat() if path is not None else None
        except OSError:
            st = None
        out.append((part.get("file") if isinstance(part, dict) else None,
                    st.st_size if st else None, st.st_mtime_ns if st else None))
    return tuple(out)


_KICK = threading.Event()
_LOCK = threading.Lock()
#: #3502: {image_id: הסיבה} לאימג' שהמעבר ברקע ניסה ולא הצליח -- לא נבלע, והבריאות אומרת אותה
#: (`failed()`). נמחק כשהגזירה הצליחה או כשהקבצים השתנו והניסיון נעשה שוב.
_FAILED: dict[str, str] = {}
_PRIORITY: dict[str, None] = {}      # סדר ההכנסה נשמר: הראשון שנפתח לו סבב — ראשון
#: #3137: מי גוזר עכשיו את האינדקס של אימג' — המעבר ברקע (`fill`) או גל שממתין לו
#: (`server.library.indexprep`). אחד בכל פעם: אותו אימג' אינו נפרס פעמיים במקביל.
#: הערך: {מחיצה: [משקל = הבייטים הדחוסים של הקובץ, נקראו, מתוך]}, בשביל `percent`.
_CLAIMED: dict[str, dict[int, list[int]]] = {}


def claim(image_id: str, manifest: dict | None = None) -> bool:
    """True = הקורא גוזר עכשיו את האינדקס של האימג', עד `release`. False = מישהו אחר גוזר אותו."""
    weights: dict[int, list[int]] = {}
    image_dir = (manifest or {}).get("_dir") or ""
    for part in (manifest or {}).get("partitions") or []:
        if not _awaits_index(image_dir, part):
            continue
        path = guarded_image_path(image_dir, part.get("file"))
        try:
            size = path.stat().st_size if path is not None else 0
        except OSError:
            size = 0
        weights[part["index"]] = [max(size, 1), 0, 0]
    with _LOCK:
        if image_id in _CLAIMED:
            return False
        _CLAIMED[image_id] = weights
    return True


def release(image_id: str) -> None:
    with _LOCK:
        _CLAIMED.pop(image_id, None)


def tracker(image_id: str):
    """`progress` של `derive` שכותב ל-`_CLAIMED`, וממנו `percent` קורא."""
    def update(index: int, done: int, total: int) -> None:
        with _LOCK:
            row = _CLAIMED.get(image_id, {}).get(index)
            if row is not None:
                row[1], row[2] = done, total
    return update


def failed() -> dict[str, str]:
    """#3502: {image_id: סיבה} -- מה שהמעבר ברקע ניסה לגזור ולא הצליח, עד שיצליח."""
    with _LOCK:
        return dict(_FAILED)


def percent(image_id: str) -> int | None:
    """כמה מהגזירה של האימג' נעשה (0 עד 99, משוקלל בבייטים הדחוסים של כל מחיצה).
    None = איש אינו גוזר אותו עכשיו."""
    with _LOCK:
        rows = _CLAIMED.get(image_id)
        if rows is None:
            return None
        whole = sum(w for w, _, _ in rows.values())
        got = sum(w * min(1.0, done / total) for w, done, total in rows.values() if total > 0)
    return min(99, int(100 * got / whole)) if whole else 0


def kick(image_id: str | None = None) -> None:
    """המעבר הבא מתחיל עכשיו, לא בעוד עשר דקות: אימג' חדש נכנס לספרייה, או
    (`image_id`, #1864) נפתח לו סבב — והוא עובר לראש התור."""
    if image_id:
        with _LOCK:
            _PRIORITY[image_id] = None
    _KICK.set()


def run_forever(library, *, report=None, interval: float = INTERVAL_S,
                stop: threading.Event | None = None, busy=None, rank=None) -> None:
    """התהליכון: מעבר, ואז המתנה ל-`kick()` או ל-`interval` — או ל-PAUSE_RETRY_S
    כשהמעבר פינה את הדרך לעבודה. חריגה נרשמת ולא עוצרת."""
    tried: dict = {}
    while stop is None or not stop.is_set():
        status: dict = {}
        try:
            fill(library, report=report, tried=tried, busy=busy, rank=rank, status=status)
        except Exception:                       # noqa: BLE001 — תהליכון רקע: נרשם, לא נבלע
            log.exception("readback digest pass failed")
        _KICK.wait(PAUSE_RETRY_S if status.get("paused") else interval)
        _KICK.clear()


def server_busy(conn, engine=None):
    """#1864 (ברזל 20/10): `busy(image_id)` של התהליכון. סיבה = לפנות את הדרך:
    שידור שזורם (`engine` במצב sending או repairing), קליטה או שליחה ישירה שרצות או מאומתות
    (`tasks`), העברה בין אתרים (`storage_transfers`), וסבב פתוח של **אימג' אחר**.
    סבב פתוח של האימג' הזה עצמו, לפני שהשידור התחיל (המכונות עוד עולות), אינו
    עוצר: זה החלון שבו הגיבוב שלו עוד יכול להגיע למניפסט שהסוכן קורא — ואם לא
    הגיע, הסבב "לא אומת", כמו קודם. None = שקט."""
    def busy(image_id: str) -> str | None:
        status = engine.status() if engine is not None else None
        if status and status.get("state") in ("sending", "repairing"):
            return "שידור פעיל"
        if conn.execute("SELECT 1 FROM tasks WHERE state IN ('running', 'verifying') LIMIT 1").fetchone():
            return "קליטה או שליחה ישירה פעילה"
        if conn.execute("SELECT 1 FROM storage_transfers WHERE state IN ('queued', 'sending', 'verifying')"
                        " LIMIT 1").fetchone():
            return "העברה בין אתרים פעילה"
        for table, states in (("sessions", "('open', 'running')"), ("room_rounds", "('active', 'closing')")):
            if conn.execute(f"SELECT 1 FROM {table} WHERE state IN {states} AND image_id != ? LIMIT 1",
                            (image_id,)).fetchone():
                return "סבב פתוח לאימג' אחר"
        return None
    return busy


def last_use(conn):
    """`rank()` של התהליכון: {image_id: הסבב או ההפצה האחרונים שנפתחו לו}."""
    def rank() -> dict[str, str]:
        rows = conn.execute(
            "SELECT image_id, MAX(created_at) AS at FROM (SELECT image_id, created_at FROM room_rounds"
            " UNION ALL SELECT image_id, created_at FROM sessions) GROUP BY image_id").fetchall()
        return {row[0]: row[1] for row in rows}
    return rank


def main(argv: list[str] | None = None) -> int:
    """הרצה יבשה: האינדקס שנגזר מכל מחיצה, מול המניפסט. אינה כותבת דבר."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m server.agent.readbackhash <image_dir>", file=sys.stderr)
        return 2
    image_dir = Path(args[0])
    try:
        manifest = json.loads((image_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read manifest: {exc}", file=sys.stderr)
        return 2
    ok = True
    for part in manifest.get("partitions") or []:
        if not isinstance(part, dict) or not carries_a_stream_file(part):
            continue
        index, name = part.get("index"), part.get("file")
        path = guarded_image_path(image_dir, name)
        try:
            if path is None:
                raise Underived("file missing or unsafe")
            found = chunkformat.derive_index(path, captured_raw(part), _whole(part.get("size_bytes")))
        except Underived as exc:
            ok = False
            print(f"p{index} {name} UNDERIVED: {exc}")
            continue
        got = list_digest(found.render(), xxh64_factory())
        ok = ok and got == part.get("index_xxh64")
        print(f"p{index} {name} index_xxh64={got} chunks={found.chunks} data_bytes={found.data_bytes}"
              f" manifest={part.get('index_xxh64') or 'none'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
