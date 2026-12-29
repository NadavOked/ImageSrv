"""הפצה ישירה במנוע החתיכות (#3161): המקור הוא דיסק במחשב בנייה, והשולח הוא מחשב הבנייה.

עד #3161 להפצה ישירה (`direct.py`, #715) היה שולח משלה: למנוע החתיכות (`chunksend.py`) נחוצים
קובץ ואינדקס בשרת, ובהפצה ישירה האימג' אינו נכתב בשרת (הכרעת נדב, 12/09). כאן השרת נשאר
המתזמר היחיד -- אותו `ChunkEngine`, אותה התייצבות ב-`chunk-pass`, אותו שלב השלמה, אותו
יומן -- ושלושה דברים באים מהמקור:

1. **האינדקס ופריים הראש.** מחשב הבנייה חותך את הדיסק לחתיכות כבר בקריאה הראשונה שלו
   (`chunkcut`, XXH64 לכל 4MiB), ומעלה לכאן, **לפני המניפסט**, את האינדקס של כל מחיצה ואת
   פריים הראש שלה. המניפסט מתקבל רק אם ה-XXH64 של כל אינדקס שהועלה הוא ה-`index_xxh64` שהמניפסט
   חותם עליו (`seal`); המקלטים בודקים את אותו דבר בעצמם, ואת הראש מול האינדקס. מה שנשמר כאן הוא
   מאות KB, לא אימג': `LiveStore`, בתיקייה ליד ה-DB ולעולם לא בספרייה.
2. **השידור.** במקום להריץ `chunkcast send`, המנוע מקבל מ-`runner` "תהליך" מרוחק (`RemoteSend`):
   הזמנה אחת למעבר אחד (מחיצה, מעבר, קצב, רשימת חתיכות). מחשב הבנייה רואה אותה ב-hello שהוא ממילא
   שולח, מריץ `chunkcast send --stdin` על קריאה נוספת של הדיסק, ומדווח את קוד היציאה. מקור
   שהפסיק לדווח הוא מעבר שנכשל, בשמו -- לעולם לא מעבר ש"כנראה הצליח" (עיקרון 5).
3. **ההשלמה.** אין קובץ בשרת. בזמן המעבר כל חתיכה חסרה, גם למחשב אחד, משודרת שוב מהמקור
   (`repair.plan(threshold=1)`), שקורא אותה ממקומה בדיסק ולא את המחיצה כולה. אחרי המעבר -- מגירה
   שחזרה, מחשב שדיווח באיחור -- `fetch` של חתיכות שלמות מועבר מכאן לשרת הפריימים של המקור
   (`file_response`, `_relay`; #3209). השרת מעביר ואינו מחזיק.

#3173: זה הנתיב היחיד של הפצה ישירה.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from server.agent import readbackhash
from server.core.logtext import one_line
from server.library import chunkformat
from server.library.images import streamed_partitions
from server.core import ports as product_ports   # #3871
from server.rounds import chunklog, direct_live, earlymanifest
from server.rounds.direct_live import INDEX_MAX   # noqa: F401  (#2531: defined in the leaf; the name stays here)

if TYPE_CHECKING:
    from server.rounds.chunksend import ChunkEngine

log = logging.getLogger("imagesrv.directchunk")

#: במניפסט החי: המקור העלה אינדקס (ולמחיצת partclone גם ראש) לכל מחיצה בזרם, וכולם תאמו למניפסט.
#: מפתח שמתחיל בקו תחתון אינו מוגש למקלטים (`image_manifest`).
MARK = "_chunk_index"
#: תקרות ההעלאה. אינדקס: 36 בתים לחתיכה בערך, כלומר 64MiB הם מחיצה של כ-7TB. ראש: מפת הסיביות
#: של מחיצה בת 2TB עם בלוקים של 4KiB היא 61MB לפני דחיסה.
HEAD_MAX = 64 << 20
#: כמה העלאות (אינדקס או ראש) נקראות בו בזמן. מקור אחד מעלה אחת אחרי השנייה, וסבב חדר אחד פעיל בכל רגע;
#: בלי התקרה הזו 32 העלאות של 63MiB מחזיקות 2GiB בלי שאף אחת חורגת מהתקרה שלה (סקירת Codex על #3216).
#: הגוף עצמו נכתב לקובץ זמני בתיקיית האחסון, ולא לזיכרון: מה שמוחזק הוא MAX_UPLOADS קבצים של עד 64MiB.
MAX_UPLOADS = 2
SPOOL_PREFIX = ".upload-"
#: כמה מחכים למקור שהפסיק לדווח באמצע מעבר, מעבר ל"המתנה למחשב שהתנתק": התקרה היא החלטה של המוח
#: (`server/brain/ceilings.py`, B3687, #3687) והשרת מוסר אותה ל-`silence` של `DirectChunks`; אין כאן עותק של המספר.
#: הקוד שהמנוע מקבל ממעבר מרוחק שנכשל. הקוד של `chunkcast` עצמו נמצא בסיבה.
REMOTE_FAILED = 1
#: #3209: כמה מחכים למחשב הבנייה כשהשרת מעביר אליו בקשה לחתיכות בודדות (חיבור, ושתיקה בין שני חלקים).
RELAY_TIMEOUT_S = 30
RELAY_PIECE = 1 << 16
#: סקירת האבטחה של #3216: שרת הפריימים עונה רק למי שמחזיק את האסימון של הסבב, לא למי ש"בא מהכתובת הנכונה".
#: האסימון נולד בשרת, נוסע למחשב הבנייה בתשובה ל-hello, וחוזר בכותרת הזו בכל בקשה שהשרת מעביר.
SERVE_TOKEN_HEADER = "X-Imagesrv-Serve-Token"
#: #4318: ASCII digits, at most 18 of them -- `int()` of a longer run raises ValueError (a 500 on a Range header), and a chunk offset
#: past 10**18 is not a partition anyone has.
_RANGE = re.compile(r"bytes=(\d{1,18})-(\d{1,18})", re.ASCII)
#: #4318: a partition's number is 1..128 (the GPT limit; `capture_detail` and `progress_view` hold the same). An upload under any other
#: number is refused before its body is read: each distinct number would otherwise keep a placeholder and an index of up to 64MiB.
MAX_PART = 128
#: #5006 (cond. 12): how many segments (or `segments_ready` questions) one source address may take in a second. A receiver pulls
#: by `segments_ready`, never by polling; this is the ceiling for one that does anyway. Per client address: the lease behind it
#: is the machine (`source_gate`), and one cloner's drawers share it.
SEGMENT_GETS_PER_S = 20
#: #5006: the HTTP answer for each refusal of the segment intake (`SegmentError.code`). `conflict`, `hole`, `chain`... fail the task.
SEGMENT_STATUS = {"bad_image": 400, "bad_header": 400, "too_big": 413, "too_many": 413, "over_total": 413, "hole": 409,
                  "sealed": 409, "conflict": 409, "failed": 409, "no_chain": 400, "chain": 400, "full": 503}

_xxh64_new = None
_KEPT = re.compile(r"p(\d+)\.(?:part\.idx|b3|head)")


def xxh64_hex(data: bytes) -> str:
    """ה-XXH64 של `data`, כמו `fanout --xxh64` בסוכן (16 ספרות hex)."""
    global _xxh64_new
    if _xxh64_new is None:
        _xxh64_new = readbackhash.xxh64_factory()
    digest = _xxh64_new()
    digest.update(data)
    return digest.hexdigest()


class RateCap:
    """#5006 (cond. 12): at most `limit` takes per `window` seconds for each key -- a ceiling per source, not a queue."""

    def __init__(self, limit: int, window: float = 1.0, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window, self.clock = limit, window, clock
        self._seen: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        with self._lock:
            if len(self._seen) > 256:               # a key of every address ever seen does not grow without end
                self._seen = {k: v for k, v in self._seen.items() if v and now - v[-1] < self.window}
            hits = [t for t in self._seen.get(key, []) if now - t < self.window]
            if len(hits) >= self.limit:
                self._seen[key] = hits
                return False
            hits.append(now)
            self._seen[key] = hits
            return True


def _not_kept(part: int, what: str, exc: OSError) -> str:
    """The reason a stored upload was not kept. The system's text (a path in the server, a strerror) goes to the server log:
    this sentence is what the build machine is answered and what `tasks.error` shows (#3891, SECURITY.md)."""
    log.warning("direct chunks: partition %s: the %s was not kept: %s", part, what, one_line(f"{type(exc).__name__}: {exc}"))
    return f"partition {part}: the server could not keep the {what} -- the details are in the server log"


class LiveStore:
    """מה שמחשב הבנייה העלה לאימג' חי: לכל מחיצה אינדקס, ראש, ומציין-מקום בגודל קובץ המחיצה.

    המציין (`p<n>.part`) אינו מחזיק בייט של נתונים -- הוא קובץ דליל באורך `file_zbytes`, כדי
    ש-`chunkformat.read_index` (אותו קורא שבו המנוע בודק אימג' מהספרייה) ימצא אינדקס עקבי לידו.
    השמות נגזרים ממספר המחיצה בלבד: שם קובץ מהמניפסט אינו הופך לנתיב."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def _dir(self, image_id: str) -> Path:
        if not direct_live.is_live_id(image_id):
            raise ValueError("not a live image id")
        return self.root / image_id

    def part_path(self, image_id: str, part: int) -> Path:
        return self._dir(image_id) / f"p{int(part)}.part"

    def sweep(self, ended: Callable[[str], bool]) -> None:
        """מוחק את התיקיות של אימג'ים חיים שהסבב שלהם **הסתיים במפורש** (`ended(image_id)`), ורק אותן.

        עד הסקירה של #3216 הניקוי היה "כל מה שאינו האימג' של ההעלאה הנוכחית": העלאה של משימה שבוטלה,
        שהגוף שלה הסתיים אחרי שנפתח הסבב הבא, מחקה את האינדקסים של הסבב החדש. מי שמעלה אינו ראיה למי חי."""
        if not self.root.is_dir():
            return
        for entry in self.root.iterdir():
            if direct_live.is_live_id(entry.name) and ended(entry.name):
                shutil.rmtree(entry, ignore_errors=True)

    def spool(self) -> Path:
        """קובץ זמני להעלאה אחת, בתיקיית האחסון (אותה מערכת קבצים: המעבר למקומו הוא rename)."""
        self.root.mkdir(parents=True, exist_ok=True)
        return self.root / f"{SPOOL_PREFIX}{secrets.token_hex(8)}"

    def clear_spool(self) -> None:
        """בעליית השרת: העלאה שנקטעה באמצע אינה משאירה קובץ. אף העלאה אינה רצה עדיין."""
        if self.root.is_dir():
            for left in self.root.glob(f"{SPOOL_PREFIX}*"):
                left.unlink(missing_ok=True)

    @staticmethod
    def _place(raw: bytes | Path, target: Path) -> None:
        if isinstance(raw, Path):
            os.replace(raw, target)
        else:
            target.write_bytes(raw)

    def put_index(self, image_id: str, part: int, raw: bytes | Path) -> str | None:
        """None = נשמר; אחרת למה לא. האינדקס נבדק כאן מול עצמו (`parse_index`), ומול המניפסט ב-`seal`.
        `raw` הוא הגוף עצמו, או הקובץ הזמני שהוא נכתב אליו (ואז הוא עובר למקומו ב-rename)."""
        try:
            text = raw.read_bytes() if isinstance(raw, Path) else raw
            index = chunkformat.parse_index(text.decode("ascii"))
        except OSError as exc:
            return _not_kept(part, "chunk index", exc)           # the spooled body could not be read back
        except (UnicodeDecodeError, chunkformat.IndexProblem) as exc:
            return f"partition {part}: not a format-2 chunk index ({exc})"
        del text
        folder = self._dir(image_id)
        placeholder = self.part_path(image_id, part)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"p{part}.head").unlink(missing_ok=True)   # an index again: its head again
            (folder / f"p{part}.b3").unlink(missing_ok=True)     # #3332: and its BLAKE3 list again
            with placeholder.open("wb") as f:
                f.truncate(index.file_zbytes)
            self._place(raw, chunkformat.index_path(placeholder))
        except OSError as exc:
            # a size no file system holds, a full disk: said, and the index is not there (`seal` then refuses)
            chunkformat.index_path(placeholder).unlink(missing_ok=True)
            return _not_kept(part, "chunk index", exc)
        return None

    def put_b3(self, image_id: str, part: int, raw: bytes | Path) -> str | None:
        """#3332: the partition's BLAKE3 list (chunkcut's `<index>.b3`): 32 bytes for each chunk of its index,
        uploaded after it. Checked here against the index's length, and against the manifest's `chunk_b3` in `seal`."""
        index = self.index(image_id, part)
        if index is None:
            return f"partition {part}: the BLAKE3 list came before its chunk index"
        try:
            size = raw.stat().st_size if isinstance(raw, Path) else len(raw)
            if size != 32 * index.chunks:
                return f"partition {part}: {size} bytes are not the BLAKE3 list of {index.chunks} chunks"
            self._place(raw, self._dir(image_id) / f"p{int(part)}.b3")
        except OSError as exc:
            return _not_kept(part, "BLAKE3 list", exc)
        return None

    def b3_bytes(self, image_id: str, part: int) -> bytes | None:
        try:
            return (self._dir(image_id) / f"p{int(part)}.b3").read_bytes()
        except (OSError, ValueError):
            return None

    def put_head(self, image_id: str, part: int, raw: bytes | Path) -> str | None:
        index = self.index(image_id, part)
        if index is None:
            return f"partition {part}: the head came before its chunk index"
        try:
            if isinstance(raw, Path):
                size = raw.stat().st_size
                with raw.open("rb") as f:
                    magic = f.read(4)
            else:
                size, magic = len(raw), raw[:4]
            if index.kind != "partclone" or size != index.head_zbytes or magic != chunkformat.ZSTD_MAGIC:
                return (f"partition {part}: {size} bytes are not the head frame its index describes"
                        f" ({index.kind}, {index.head_zbytes} bytes)")
            self._place(raw, self._dir(image_id) / f"p{part}.head")
        except OSError as exc:
            return _not_kept(part, "head frame", exc)
        return None

    def put_head_open(self, image_id: str, part: int, raw: bytes | Path, header: dict) -> str | None:
        """#5006: the head of a partition whose index is still growing. There is no index file to check it against yet
        (it is made at `seal`), so it is checked against the header the stream was opened with -- the length, the zstd magic and
        the XXH64 (`head_xxh64`; design cond. 4: the head is checked against the header before the first chunk)."""
        try:
            digest = readbackhash.xxh64_factory()()
            if isinstance(raw, Path):
                size = raw.stat().st_size
                with raw.open("rb") as f:
                    magic = f.read(4)
                    f.seek(0)
                    while block := f.read(1 << 20):
                        digest.update(block)
            else:
                size, magic = len(raw), raw[:4]
                digest.update(raw)
            if header["kind"] != "partclone" or size != header["head_zbytes"] or magic != chunkformat.ZSTD_MAGIC:
                return (f"partition {part}: {size} bytes are not the head frame its stream header describes"
                        f" ({header['kind']}, {header['head_zbytes']} bytes)")
            if digest.hexdigest() != header["head_xxh64"]:
                return f"partition {part}: the head frame is not the one its stream header names (head_xxh64)"
            folder = self._dir(image_id)
            folder.mkdir(parents=True, exist_ok=True)
            self._place(raw, folder / f"p{int(part)}.head")
        except OSError as exc:
            return _not_kept(part, "head frame", exc)
        return None

    def park_head(self, image_id: str, part: int) -> Path | None:
        """#5006: `put_index` throws the head away (an index again: its head again). A stream's head came before its index
        existed, so it is moved aside while the index is made, and put back through `put_head`. None = there is none."""
        head = self._dir(image_id) / f"p{int(part)}.head"
        if not head.is_file():
            return None
        parked = head.with_name(head.name + ".keep")
        os.replace(head, parked)
        return parked

    def index_bytes(self, image_id: str, part: int) -> bytes | None:
        try:
            return chunkformat.index_path(self.part_path(image_id, part)).read_bytes()
        except (OSError, ValueError):
            return None

    def index(self, image_id: str, part: int) -> chunkformat.Index | None:
        try:
            return chunkformat.read_index(self.part_path(image_id, part))
        except ValueError:
            return None

    def head(self, image_id: str, part: int) -> bytes | None:
        try:
            return (self._dir(image_id) / f"p{int(part)}.head").read_bytes()
        except (OSError, ValueError):
            return None

    def held(self, image_id: str) -> dict[int, int]:
        """#4416: partition number -> bytes kept for it (index, BLAKE3 list, head). The sparse placeholder is not counted."""
        sizes: dict[int, int] = {}
        try:
            for entry in self._dir(image_id).iterdir():
                m = _KEPT.fullmatch(entry.name)
                if m:
                    sizes[int(m.group(1))] = sizes.get(int(m.group(1)), 0) + entry.stat().st_size
        except (OSError, ValueError):
            pass
        return sizes

    def cap_refusal(self, image_id: str, part: int, incoming: int, total_max: int) -> str | None:
        """#4416: None = this upload may be kept. A new partition past `MAX_SERVED_PARTITIONS`, or a total of kept bytes
        past `total_max`, is refused by name (principle 5), and the caller fails the task."""
        held = self.held(image_id)
        if part not in held and len(held) >= MAX_SERVED_PARTITIONS:
            return (f"partition {part}: a direct send serves at most {MAX_SERVED_PARTITIONS} partitions and"
                    f" {len(held)} are already uploaded")
        if sum(held.values()) + incoming > total_max:
            return (f"partition {part}: the uploads of this image would pass {total_max} bytes"
                    f" ({sum(held.values())} kept, {incoming} arriving)")
        return None

    def uploaded(self, image_id: str) -> bool:
        try:
            return any(self._dir(image_id).glob("p*.part.idx"))
        except (OSError, ValueError):
            return False


#: #3871 (נדב 19/11, 20/11): שרתי הפריימים של המקור, פורט TCP לכל מחיצה **לפי הסדר שבו המחיצות נשלחות** -- הראשונה
#: ב-`serve_port() + 1`, השנייה ב-+2, ובייצור 7720..7729 (`server/core/ports.py`). הבסיס נגזר מפורט המנוע, כדי ששרת עם
#: `--sender-portbase` (הסימולציה, חבילת הטסטים) לא ייגע בפורט של הייצור.
SERVE_OFFSET = product_ports.DIRECT_FIRST - 1 - product_ports.TRIDENT_DATA
#: יותר מחיצות לשלוח מזה -- אין לכולן פורט בטווח: מסורב, ולא גולש לטווח של הכיתות.
MAX_SERVED_PARTITIONS = product_ports.DIRECT_COUNT


def serve_ports(manifest: dict, base: int) -> dict[int, int]:
    """#3871: מחיצה (`index`) -> הפורט של שרת הפריימים שלה, לפי סדר השליחה (סדר המחיצות בזרם במניפסט, כמו
    שהמנוע שולח אותן). השרת הוא שקובע, ומחשב הבנייה מקבל את המיפוי כמו שהוא (`chunk.serve_ports`) ואינו מחשב לבד."""
    # beyond the range, none: such a manifest is refused at `seal` (`partition_refusal`), and nothing spills into the classrooms'
    return {part["index"]: base + 1 + k for k, part in enumerate(streamed_partitions(manifest)) if k < MAX_SERVED_PARTITIONS}


def partition_refusal(manifest: dict) -> str | None:
    """#3871: יותר מחיצות לשלוח משיש פורטים בטווח -- הסיבה; None = לכל אחת יש פורט."""
    count = len(streamed_partitions(manifest))
    if count > MAX_SERVED_PARTITIONS:
        first = product_ports.DIRECT_FIRST
        return (f"הפצה ישירה מגישה עד {MAX_SERVED_PARTITIONS} מחיצות, פורט לכל אחת ({first}-{first + MAX_SERVED_PARTITIONS - 1}),"
                f" ובאימג' הזה {count} מחיצות לשלוח. דבר לא שודר")
    return None


def seal(store: LiveStore, image_id: str, manifest: dict) -> str | None:
    """נקרא כשהמניפסט החי מגיע. None = מתקבל; אחרת הסיבה שהוא מסורב.

    מקור שלא העלה דבר (סוכן שלפני #3161) אינו מסומן, והגל שלו מסורב בשמו (`refusal`).
    מקור שהעלה -- **כל** מחיצה בזרם חייבת אינדקס שה-XXH64 שלו הוא ה-`index_xxh64` שבמניפסט, וראש
    כשיש לה מפה. העלאה חלקית אינה "אין העלאה": היא מניפסט שמסורב בשמו. `readback_chunks` -- מספר
    החתיכות שהמנוע והיומן נשענים עליו -- חייב להסכים עם האינדקס כשהמקור דיווח אותו, ונרשם ממנו כשלא."""
    if not store.uploaded(image_id):
        return None
    refused = partition_refusal(manifest)
    if refused is not None:
        return refused
    for part in streamed_partitions(manifest):
        n = part["index"]
        raw, index = store.index_bytes(image_id, n), store.index(image_id, n)
        if raw is None or index is None:
            return f"partition {n}: its chunk index was not uploaded before the manifest"
        if xxh64_hex(raw) != part.get("index_xxh64"):
            return f"partition {n}: the uploaded chunk index is not the one the manifest signs (index_xxh64)"
        if index.kind == "partclone" and store.head(image_id, n) is None:
            return f"partition {n}: its head frame was not uploaded before the manifest"
        # #3332: the receivers write nothing without the BLAKE3 list -- uploaded, and the one the manifest names
        listed = store.b3_bytes(image_id, n)
        if listed is None:
            return f"partition {n}: its BLAKE3 list was not uploaded before the manifest"
        tool = readbackhash.b3_tool()
        if tool is None:
            return f"partition {n}: the server has no chunkcast with b3list -- the BLAKE3 list cannot be checked"
        try:
            got = readbackhash.b3_hex(listed, tool)
        except readbackhash.B3Problem as exc:
            return f"partition {n}: the BLAKE3 list was not checked ({exc})"
        if got != part.get("chunk_b3"):
            return f"partition {n}: the uploaded BLAKE3 list is not the one the manifest names (chunk_b3)"
        told = part.get("readback_chunks")
        if told is not None and (type(told) is not int or told != index.chunks):
            return f"partition {n}: readback_chunks is {told!r}, and its chunk index holds {index.chunks}"
        part["readback_chunks"] = index.chunks
    manifest[MARK] = True
    return None


class LiveLibrary:
    """הספרייה כפי שמנוע החתיכות והיומן שלו קוראים אותה, עם האימג' החי של הפצה ישירה לצידה.

    אימג' חי "נמצא" רק אחרי `seal`: מניפסט בלי הסימן עוד לא נחתם, ולמנוע אין מה לחפש בו."""

    def __init__(self, library, conn, store: LiveStore):
        self.library, self.conn, self.store = library, conn, store

    def __getattr__(self, name):
        return getattr(self.library, name)

    def get(self, image_id: str) -> dict | None:
        if not direct_live.is_live_id(image_id):
            return self.library.get(image_id)
        manifest = direct_live.live_manifest(self.conn, image_id)
        return manifest if manifest is not None and manifest.get(MARK) is True else None

    def file_path(self, image_id: str, filename: str) -> Path | None:
        if not direct_live.is_live_id(image_id):
            return self.library.file_path(image_id, filename)
        manifest = self.get(image_id)
        part = next((p for p in streamed_partitions(manifest) if p["file"] == filename), None) if manifest else None
        return self.store.part_path(image_id, part["index"]) if part is not None else None


@dataclass
class Order:
    """מעבר אחד שהמנוע ביקש מהמקור."""
    seq: int
    image_id: str
    part: int
    round: int
    kbps: int
    write_kbps: int
    to: str
    key: str
    chunks: str | None              # "A-B,C-D" למעבר השלמה; None = כל המחיצה
    beat: float                     # מתי המקור נשמע לאחרונה (שעון מונוטוני)
    state: str = "pending"          # pending / sending / done / failed / cancelled
    code: int | None = None
    failure: str | None = None
    finished: threading.Event = field(default_factory=threading.Event)

    def public(self) -> dict:
        group, _, port = self.to.rpartition(":")
        return {"seq": self.seq, "part": self.part, "pass": self.round, "kbps": self.kbps,
                "write_kbps": self.write_kbps, "group": group, "port": int(port), "key": self.key,
                "chunks": self.chunks is not None}


class RemoteSend:
    """מה ש-`ChunkEngine` מחזיק במקום `Popen` כשהשולח הוא מחשב הבנייה. אותן ארבע פעולות."""

    pid = None

    def __init__(self, owner: "DirectChunks", order: Order):
        self.owner, self.order = owner, order

    @property
    def failure(self) -> str | None:
        return self.order.failure

    def poll(self) -> int | None:
        return self.order.code if self.order.finished.is_set() else None

    def wait(self, timeout: float | None = None) -> int:
        """קוד היציאה של המעבר. מקור ששתק מעבר לתקרה הוא מעבר שנכשל, ולא המתנה בלי סוף."""
        order = self.order
        deadline = None if timeout is None else self.owner.clock() + timeout
        while not order.finished.wait(self.owner.poll_s):
            now = self.owner.clock()
            ceiling = self.owner.silence()
            if now - order.beat > ceiling:
                self.owner.finish(order, "failed", REMOTE_FAILED, (
                    f"מחשב הבנייה הפסיק לדווח באמצע השידור של מחיצה {order.part} (מעבר {order.round}):"
                    f" {int(ceiling)} שניות בלי דיווח"))
            elif deadline is not None and now > deadline:
                raise TimeoutError
        return order.code if order.code is not None else REMOTE_FAILED

    def terminate(self) -> None:
        self.owner.finish(self.order, "cancelled", -15, None)

    kill = terminate


class DirectChunks:
    """המצב של הפצה ישירה במנוע החתיכות: מה שהמקור העלה, וההזמנה הפתוחה אליו."""

    def __init__(self, conn, root: Path, *, engine_on: Callable[[], bool], silence: Callable[[], float],
                 clock: Callable[[], float] = time.monotonic, poll_s: float = 0.5,
                 stream_index: Callable[[], bool] | None = None):
        from server.rounds import indexsegments   # noqa: PLC0415
        self.conn, self.store = conn, LiveStore(root)
        #: #5006 (cond. 8): the mode in which an index grows in segments and the manifest carries `index_chain`. Not the default:
        #: `server.app` reads the setting `direct_stream_index`; `apply`, neighbours, P2P and a drawer that comes back keep the
        #: hard anchor (`index_xxh64`) either way.
        self.stream_index = stream_index or (lambda: False)
        self.open_indexes = indexsegments.OpenIndexes()
        #: #5519 (cond. 4): the layout of the live image, sent before any stream opens. In memory, like the open indexes.
        self.early = earlymanifest.EarlyManifests()
        self.segment_rate = RateCap(SEGMENT_GETS_PER_S, 1.0, clock)
        self.engine_on, self.silence, self.clock, self.poll_s = engine_on, silence, clock, poll_s
        self.engine: ChunkEngine | None = None  # ה-`ChunkEngine`; `server.app` מחבר אותו אחרי שנבנה
        self.index_max, self.head_max = INDEX_MAX, HEAD_MAX     # תקרות ההעלאה, בבתים
        self.max_uploads = MAX_UPLOADS
        #: #4416: all that one live image keeps (indexes, BLAKE3 lists, heads) -- `INDEX_MAX` is for one upload only
        self.total_max = MAX_SERVED_PARTITIONS * (2 * INDEX_MAX + HEAD_MAX)
        self._uploads = 0                       # העלאות שהגוף שלהן נקרא עכשיו
        #: האימות מחדש של המשימה, הכתיבה והניקוי הם פעולה אחת: סבב שהתחלף ביניהם אינו נמחק ואינו נכתב
        self.store_lock = threading.Lock()
        self._lock = threading.Lock()
        self._order: Order | None = None
        self._seq = 0
        #: אסימון אחד לכל סבב חי (לפי `image_id`): מה ששרתי הפריימים של מחשב הבנייה דורשים. בזיכרון בלבד --
        #: אתחול של השרת מכשיל את הסבב ממילא (#3094), ואסימון ישן אינו חוזר לאף סבב.
        self._serve_tokens: dict[str, str] = {}
        self.store.clear_spool()
        self.store.sweep(self.round_ended)


    # --- #5006: an index that grows in segments ---------------------------------------

    def sweep_open(self) -> None:
        """The open indexes of a round that ended are not kept (they are memory): called when a new stream opens."""
        for image_id in self.open_indexes.images():
            if self.round_ended(image_id):
                self.open_indexes.forget(image_id)
        for image_id in self.early.images():
            if self.round_ended(image_id):
                self.early.forget(image_id)

    def _open_index(self, image_id: str, part: int):
        if not self.stream_index() or not direct_live.is_live_id(image_id):
            return None
        return self.open_indexes.get(image_id, int(part))

    def segments_state(self, image_id: str, part: int) -> Response:
        """`segments_ready` (cond. 10): HTTPS only, in the answer to a receiver that asks -- never in an ANNOUNCE, which is
        unsigned. The header comes with it: the receiver computes `chain_0` from it, and not from anything else."""
        index = self._open_index(image_id, part)
        if index is None:
            return _error(404, "no index is growing for this partition", "no_segments")
        return JSONResponse({"ok": True, "segments_ready": index.ready(), "header": index.header, "sealed": index.sealed,
                             "failed": index.failed})

    def early_response(self, image_id: str) -> Response:
        """#5521 (cond. 4 of #4280): the early manifest of a live image -- the layout the receiver reads BEFORE its GPT is written,
        while the final manifest is not there (it stays 404 until the stream closes: cond. 7). The body that was kept, plus the image's `id` (the
        final manifest is stamped with it too): the route that took it (`put_early`) refused every late field, and the final
        manifest must equal it field by field."""
        early = self.early.get(image_id) if self.stream_index() and direct_live.is_live_id(image_id) else None
        if early is None:
            return _error(404, "no early manifest for this image", "no_early")
        return JSONResponse({**early, "id": image_id})      # as the final manifest is stamped (`direct.py`): the receiver checks the id

    def segment_response(self, image_id: str, part: int, seq: int) -> Response:
        """The bytes of segment `seq`, as kept. The receiver keeps them once and computes the chain from the same copy
        (cond. 2); this server never tells it a `chain_k` to believe (cond. 1)."""
        index = self._open_index(image_id, part)
        if index is None:
            return _error(404, "no index is growing for this partition", "no_segments")
        if index.failed is not None:
            return _error(409, "the stream of this partition failed -- no segment is served", "stream_failed")
        if not 0 <= seq < index.ready():
            return _error(404, "this segment has not arrived", "not_ready")
        return Response(content=index.segments[seq], media_type="application/octet-stream")

    def seal(self, image_id: str, manifest: dict) -> str | None:
        """The manifest of a live image arrived: None = accepted, else why not. One door for both anchors -- the whole index
        uploaded before the manifest (`index_xxh64`, `seal` below), or the index that grew in segments (`index_chain`)."""
        refused = self._seal_streamed(image_id, manifest)
        refused = refused or seal(self.store, image_id, manifest)
        if refused is not None:
            self.open_indexes.forget(image_id)
            self.early.forget(image_id)
        return refused

    def _seal_streamed(self, image_id: str, manifest: dict) -> str | None:
        from server.rounds import indexsegments   # noqa: PLC0415
        parts = streamed_partitions(manifest)
        chained = [p for p in parts if p.get("index_chain") is not None]
        opened = self.open_indexes.parts_of(image_id)
        if not chained and not opened:
            return None                             # the whole-index road: nothing here is about it
        if not self.stream_index():
            return "the manifest carries index_chain, and this server does not take an index in segments (the mode is off)"
        if not chained:
            return ("indexes were opened in segments for this image and the manifest has no index_chain: a stream is never"
                    " sealed against the hard anchor (no downgrade)")
        with self.store_lock:
            early = self.early.get(image_id)       # #5519 (cond. 4): the layout came first, and the manifest is it, field by field
            if early is None:
                return "the manifest closes a stream and no early manifest (the layout) came before it"
            why = earlymanifest.layout_mismatch(early, manifest)
            if why is not None:
                return why
            why, sealed = indexsegments.seal_manifest(self.open_indexes, image_id, manifest)
            if why is not None:
                return why
            for part in parts:
                n = part["index"]
                opened_index = self.open_indexes.get(image_id, n)
                made = indexsegments.rebuild(opened_index.header, sealed[n]) if opened_index is not None else "not open"
                if isinstance(made, str):
                    return f"partition {n}: {made}"
                text, b3 = made
                parked = self.store.park_head(image_id, n)
                problem = self.store.put_index(image_id, n, text) or self.store.put_b3(image_id, n, b3)
                if problem is None and parked is not None:
                    problem = self.store.put_head(image_id, n, parked)
                if problem is not None:
                    return problem
                # the hard anchor of the sealed index, from the bytes the chain was verified over: a drawer that comes back, a
                # neighbour and `apply` read the sealed file by it. The stream's receivers compare `index_chain`, not this.
                part["index_xxh64"] = xxh64_hex(text)
        return None

    # --- ההעלאות של המקור -------------------------------------------------------

    def round_ended(self, image_id: str) -> bool:
        """הסבב של האימג' החי הזה הסתיים במפורש: יש לו שורה, והיא אינה `active` -- או שאין לו שורה כלל.
        בלי DB (בדיקות שבונות את המצב ביד) אין ראיה שמשהו הסתיים, ולכן דבר אינו נמחק."""
        if self.conn is None:
            return False
        row = self.conn.execute("SELECT state FROM room_rounds WHERE image_id = ? ORDER BY created_at DESC LIMIT 1",
                                (image_id,)).fetchone()
        return row is None or row["state"] != "active"

    def still_open(self, task_id: str) -> bool:
        """המשימה עדיין פתוחה והסבב שלה עדיין פעיל -- **עכשיו**, לא כשהבקשה התחילה. גוף של העלאה יכול
        להיקרא דקות, ובינתיים המפעיל ביטל את הסבב ופתח אחר."""
        row = self.conn.execute(
            "SELECT t.state AS task, r.state AS round FROM tasks t LEFT JOIN room_rounds r"
            " ON r.source_task_id = t.id WHERE t.id = ?", (task_id,)).fetchone()
        return row is not None and row["task"] in ("pending", "running") and row["round"] == "active"

    def begin_upload(self) -> bool:
        """False = כבר נקראות `max_uploads` העלאות, והגוף של זו אינו נקרא."""
        with self._lock:
            if self._uploads >= self.max_uploads:
                return False
            self._uploads += 1
            return True

    def end_upload(self) -> None:
        with self._lock:
            self._uploads -= 1

    # --- מי משדר --------------------------------------------------------------

    def wants(self, session_id: str) -> bool:
        """הגל הזה הוא הפצה ישירה שיוצאת במנוע החתיכות: המתג דלוק, והמקור העלה אינדקס לכל מחיצה.

        #5601: ובמצב הקטעים גם לפני שיש מניפסט סופי, כשיש מניפסט מוקדם (`early_offer`). **רק** כל עוד אין מניפסט חי: משהגיע
        אחד, החלטה אחת כמו תמיד -- הוא חתום (`MARK`) או שאינו."""
        if not self.engine_on() or not direct_live.is_direct_wave(self.conn, session_id):
            return False
        row = self.conn.execute("SELECT image_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
        manifest = direct_live.live_manifest(self.conn, row["image_id"]) if row is not None else None
        if manifest is None:
            return row is not None and self.early_offer(row["image_id"])
        return manifest.get(MARK) is True

    def early_offer(self, image_id: str) -> bool:
        """#5601 (cond. 4 of #4280): the engine may offer itself for a live image that has no manifest yet -- the mode is on, the
        source sent its layout (`early`), and the round of the image is still active. Any other state is what it always was: no
        offer, the receiver stays on the road of today (principle 1). The offer is not a wave: the wave starts when the round
        does (`source_ready`), which is still the final manifest."""
        return (self.stream_index() and direct_live.is_live_id(image_id) and self.early.has(image_id)
                and not self.round_ended(image_id))

    def refusal(self, session_id: str) -> str | None:
        """למה גל ישיר אינו יוצא כשהמקור לא העלה אינדקסים: נכשל בשמו, לא בשקט."""
        if not self.engine_on() or self.wants(session_id):
            return None
        return ("מחשב הבנייה לא העלה אינדקס חתיכות למחיצות שלו — הסוכן שלו ישן."
                " יש לעדכן את אימג' הסוכן ולהפיץ שוב. דבר לא שודר")

    def runner(self, inner: Callable[[list[str]], chunklog.SendProcess] | None) -> Callable[[list[str]], chunklog.SendProcess]:
        """ה-`runner` של המנוע: פקודה על קובץ של אימג' חי הופכת להזמנה למקור; כל פקודה אחרת רצה כאן.

        **ברירת המחדל של "כאן" היא `chunklog.run_process`**, התהליך שמנוע החתיכות כותב בו את הלוג שהוא עצמו קורא
        (`chunklog.log_path`). בייצור `inner` הוא `None`, ובעבר זו נפלה ל-`run_process` של השולח הישן:
        הפלט של `chunkcast send` נכתב ל-`partition_log` והמנוע קרא קובץ אחר (#3340)."""
        local = inner or chunklog.run_process

        def run(cmd: list[str]) -> chunklog.SendProcess:
            path = Path(cmd[cmd.index("--file") + 1])
            if path.parent.parent != self.store.root:
                return local(cmd)
            return RemoteSend(self, self._issue(path.parent.name, cmd))

        return run

    def _issue(self, image_id: str, cmd: list[str]) -> Order:
        def arg(name: str) -> str:
            return cmd[cmd.index(name) + 1]

        chunks = None
        if "--chunks-file" in cmd:              # the engine removes the file after the pass: read now
            chunks = Path(arg("--chunks-file")).read_text(encoding="ascii").strip()
        with self._lock:
            self._seq += 1
            order = self._order = Order(self._seq, image_id, int(arg("--part")), int(arg("--pass")),
                                        int(arg("--kbps")), int(arg("--write-kbps")), arg("--to"),
                                        arg("--session"), chunks, self.clock())
        return order

    def finish(self, order: Order, state: str, code: int, failure: str | None) -> None:
        with self._lock:
            if order.finished.is_set():
                return
            order.state, order.code, order.failure = state, code, failure
            order.finished.set()

    # --- מה שהמקור רואה ומדווח ---------------------------------------------------

    def task_fields(self, task: dict, block: dict) -> dict:
        """מה שנוסף ל-`task.direct` של מחשב הבנייה (ממשק 3).

        לפני המניפסט: `engine` לבדו -- "העלה אינדקסים". אחריו, לגל של המנוע: גם `chunk` עם
        ההזמנה הפתוחה (`order`) ועם `done` כשהמנוע סיים את כל המחיצות. #5601: במצב הקטעים, אחרי שהמקור שלח את
        הפריסה (מניפסט מוקדם), גם לפני המניפסט הסופי: `chunk` עם `serve_ports` ו-`serve_token`, ו-`order` ריק עד שהמנוע מתחיל."""
        image_id, session_id = task.get("image_id"), block.get("session_id")
        if not direct_live.is_live_id(image_id) or self.engine is None:
            return {}
        # a wave the engine already runs stays its wave: a switch turned off in the middle changes the NEXT one
        status = self.engine.status()
        ours = session_id is not None and status is not None and status["session_id"] == session_id
        manifest = direct_live.live_manifest(self.conn, image_id)
        if not ours:
            if not self.engine_on():
                return {}
            # #5601: with the layout sent first (the mode on), the invitation is the whole block -- ports and token -- and not only
            # "upload indexes": the source opens its streams under it. No final manifest and no layout: as it always was.
            if manifest is None and not self.early_offer(image_id):
                return {"engine": "chunk"}
            if session_id is None or not self.wants(session_id):
                return {}
        if manifest is None:
            manifest = self.early.get(image_id)         # the layout: `serve_ports` reads the partitions' order from it
        return {"engine": "chunk", "chunk": {
            # #3209, #3871: the port of each partition's frame server (TCP), in the order the partitions are sent -- the
            # source listens where it is told, and computes nothing itself. JSON keys are strings: the partition's index
            "serve_ports": ({str(n): port for n, port in serve_ports(manifest, self.serve_port()).items()}
                            if manifest is not None else {}),
            # the frame servers answer only a request that carries it (the review of #3216). Not a log line, not an argv
            "serve_token": self.serve_token(image_id),
            "order": self.order_for(image_id),
            "done": bool(ours and status is not None and status["state"] == "done"),
            "error": status["error"] if ours and status is not None else None}}

    def order_for(self, image_id: str) -> dict | None:
        """ההזמנה הפתוחה של האימג' החי, כפי שהמקור רואה אותה -- או None. מי ששואל חי: השאלה היא דופק."""
        with self._lock:
            order = self._order
            if order is None or order.image_id != image_id or order.finished.is_set():
                return None
            order.beat = self.clock()
            return order.public()

    def serve_port(self) -> int:
        """הבסיס של שרתי הפריימים במחשב הבנייה (`chunkcast serve`): המחיצה ה-k שנשלחת ב-בסיס+k (`serve_ports`, #3871)."""
        engine = self.engine
        if engine is None:
            raise RuntimeError("the chunk engine is not attached yet (`server.app` attaches it after it is built)")
        return engine.port + SERVE_OFFSET

    def serve_token(self, image_id: str) -> str:
        """האסימון של הסבב של האימג' החי הזה: אקראי, נוצר בבקשה הראשונה, ואותו אסימון לכל ה-hello של הסבב.
        אסימונים של סבבים שהסתיימו נזרקים כאן, כדי שהמילון אינו גדל."""
        stale = [k for k in list(self._serve_tokens) if k != image_id and self.round_ended(k)]
        with self._lock:
            for k in stale:
                self._serve_tokens.pop(k, None)
            return self._serve_tokens.setdefault(image_id, secrets.token_hex(16))

    def source_addr(self, image_id: str, part: int) -> tuple[str, int] | None:
        """(כתובת, פורט) של שרת הפריימים של המחיצה במחשב הבנייה -- רק כשהסבב של האימג' עדיין פעיל,
        והכתובת היא זו שה-hello האחרון של המקור הגיע ממנה. None = אין ממי לבקש."""
        row = self.conn.execute(
            "SELECT n.ip FROM room_rounds r JOIN net_devices n ON n.mac = r.source_mac"
            " WHERE r.image_id = ? AND r.state = 'active' ORDER BY r.created_at DESC LIMIT 1", (image_id,)).fetchone()
        try:
            manifest = direct_live.live_manifest(self.conn, image_id) if row is not None else None
            port = serve_ports(manifest, self.serve_port()).get(int(part)) if manifest is not None else None
            if port is None:                    # #3871: the mapping the source got has no port for it = none to ask
                return None
            return (str(ipaddress.ip_address(row["ip"])), port)
        except (TypeError, ValueError):
            return None

    def chunks_of(self, image_id: str, seq: int) -> str | None:
        with self._lock:
            order = self._order
            return (order.chunks if order is not None and order.image_id == image_id
                    and order.seq == seq and not order.finished.is_set() else None)

    def sent(self, image_id: str, body: dict) -> dict:
        """דיווח המקור על מעבר: `sending` (דופק), `done` או `failed`. הזמנה שאינה הפתוחה: `stale`."""
        seq, state = body.get("seq"), body.get("state")
        if type(seq) is not int or state not in ("sending", "done", "failed"):
            raise ValueError("seq and state (sending, done, failed) are required")
        with self._lock:
            order = self._order
            if order is None or order.image_id != image_id or order.seq != seq or order.finished.is_set():
                return {"ok": True, "stale": True}
            order.beat = self.clock()
            if state == "sending":
                order.state = "sending"
                return {"ok": True}
        code = body.get("rc")
        code = code if type(code) is int else REMOTE_FAILED
        if state == "done" and code == 0:
            self.finish(order, "done", 0, None)
        else:
            why = body.get("error")
            why = why.strip()[:300] if isinstance(why, str) and why.strip() else "מחשב הבנייה לא נתן סיבה"
            self.finish(order, "failed", REMOTE_FAILED,
                        f"השידור ממחשב הבנייה נכשל במחיצה {order.part} (מעבר {order.round}, קוד {code}): {why}")
        return {"ok": True}

    # --- מה שהמקלטים מורידים -----------------------------------------------------

    def _sealed(self, image_id: str) -> dict | None:
        manifest = direct_live.live_manifest(self.conn, image_id)
        return manifest if manifest is not None and manifest.get(MARK) is True else None

    def b3_response(self, image_id: str, part: int) -> Response:
        """#3332: the BLAKE3 list the source uploaded, once its manifest named it (`seal`)."""
        raw = self.store.b3_bytes(image_id, part) if self._sealed(image_id) is not None else None
        if raw is None:
            return _error(404, "no BLAKE3 list for this partition", "no_b3")
        return Response(content=raw, media_type="application/octet-stream")

    def index_response(self, image_id: str, part: int) -> Response:
        raw = self.store.index_bytes(image_id, part) if self._sealed(image_id) is not None else None
        if raw is None:
            return _error(404, "no chunk index for this partition", "no_index")
        return PlainTextResponse(raw)

    def file_response(self, image_id: str, filename: str, wanted: str | None) -> Response:
        """הקובץ של מחיצה חיה אינו בשרת. פריים הראש כן (המקור העלה אותו), ומוגש מכאן. טווח של **חתיכות
        שלמות** מועבר למחשב הבנייה, שקורא אותן מהדיסק שלו (#3209): כך `fetch` של מגירה שחזרה, או של מחשב
        שדיווח אחרי שהמחיצה נסגרה, מושלם גם בהפצה ישירה. כל בקשה אחרת נענית 404 בשמה, ולעולם לא באפסים."""
        manifest = self._sealed(image_id)
        part = (next((p for p in streamed_partitions(manifest) if p["file"] == filename), None)
                if manifest is not None else None)
        found = _RANGE.fullmatch(wanted.strip()) if isinstance(wanted, str) else None
        index = self.store.index(image_id, part["index"]) if part is not None else None
        if part is None or index is None or found is None or int(found[1]) > int(found[2]):
            return _error(404, "a direct send keeps no partition file on the server -- only its head frame, and"
                               " whole chunks by an exact Range, which the build machine reads", "no_file")
        first, last = int(found[1]), int(found[2])
        if last < index.head_zbytes:
            head = self.store.head(image_id, part["index"])
            if head is None:
                return _error(404, "the head frame of this partition is not on the server", "no_file")
            return Response(head[first:last + 1], status_code=206, media_type="application/octet-stream",
                            headers={"Content-Range": f"bytes {first}-{last}/{index.file_zbytes}"})
        starts = {offset for offset, _zbytes, _xxh in index.rows}
        ends = {offset + zbytes - 1 for offset, zbytes, _xxh in index.rows}
        if first not in starts or last not in ends:
            return _error(404, "this Range is not whole chunks of the partition's index", "no_file")
        return self._relay(image_id, part["index"], first, last, index.file_zbytes)

    def _relay(self, image_id: str, part: int, first: int, last: int, whole: int) -> Response:
        """הבקשה כמו שהיא, אל שרת הפריימים של המקור, והתשובה כמו שהיא חזרה -- בחלקים, לא בזיכרון. המקלט בודק כל
        חתיכה מול האינדקס בעצמו, ולכן מה שעובר כאן אינו מאומן ואינו צריך להיות. מקור שאינו עונה: 502 בשמו."""
        where = self.source_addr(image_id, part)
        if where is None:
            return _error(502, "the build machine of this direct send is not there to read the chunks from",
                          "source_unreachable")
        link = http.client.HTTPConnection(where[0], where[1], timeout=RELAY_TIMEOUT_S)
        try:
            link.request("GET", "/", headers={"Range": f"bytes={first}-{last}",
                                              SERVE_TOKEN_HEADER: self.serve_token(image_id)})
            answer = link.getresponse()
            length = int(answer.getheader("Content-Length") or -1)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            link.close()
            # #3891: the exception's text goes to the server log, the answer is our sentence (CodeQL py/stack-trace-exposure)
            log.warning("direct chunks of %s: the build machine did not give them: %s", one_line(image_id),
                        one_line(f"{type(exc).__name__}: {exc}"))
            return _error(502, "the build machine did not give the chunks -- the details are in the server log",
                          "source_unreachable")
        if answer.status != 206 or length != last - first + 1:
            link.close()
            return _error(502, f"the build machine answered {answer.status} with {length} bytes for"
                               f" {last - first + 1}", "source_refused")

        def pieces():
            try:
                while piece := answer.read(RELAY_PIECE):
                    yield piece
            finally:
                link.close()

        return StreamingResponse(pieces(), status_code=206, media_type="application/octet-stream",
                                 headers={"Content-Range": f"bytes {first}-{last}/{whole}",
                                          "Content-Length": str(length)})


def _error(status: int, message: str, code: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, "code": code}, status_code=status)


async def _capped(request: Request, limit: int) -> bytes | None:
    """גוף קטן (דיווח של מעבר), בזיכרון -- או None כשהוא ארוך מהתקרה (נעצר שם, ואינו נקרא עד סופו)."""
    got = bytearray()
    async for piece in request.stream():
        got += piece
        if len(got) > limit:
            return None
    return bytes(got)


async def _spooled(request: Request, limit: int, path: Path) -> bool:
    """גוף של העלאה, לקובץ `path` ולא לזיכרון. False = ארוך מהתקרה: נעצר שם, והקורא מוחק את הקובץ."""
    size = 0
    with path.open("wb") as out:
        async for piece in request.stream():
            size += len(piece)
            if size > limit:
                return False
            out.write(piece)
    return True


def add_routes(router, ctx, task_for, fail, identity_gate, restore_gate) -> None:
    """הנתיבים של המקור, על ה-router של `direct.py`: אותו אסימון משימה ואותו שער זהות כמו המניפסט."""

    def gate(task_id: str, request: Request, where: str):
        row = task_for(task_id, request)
        refused = identity_gate(ctx, row["mac"], request, where)
        live = getattr(ctx, "direct_chunk", None)
        if refused is None and live is None:
            refused = _error(404, "this server has no chunk engine for a direct send", "no_engine")
        return row, live, refused

    async def upload(task_id: str, part: int, request: Request, what: str):
        row, live, refused = await run_in_threadpool(gate, task_id, request, f"direct-{what}")
        if refused is not None:
            return refused
        if not 1 <= part <= MAX_PART:
            problem = f"partition {part}: not a partition number (1..{MAX_PART}) -- nothing was read"
            await run_in_threadpool(fail, task_id, problem, row["mac"])
            return _error(400, problem, "bad_part")
        # the body is read only by a holder of a slot, and into a file: neither one upload nor many hold memory
        if not live.begin_upload():
            return _error(429, f"{live.max_uploads} uploads are being read already -- try again", "busy")
        spooled = None
        try:
            try:
                spooled = live.store.spool()
            except OSError as exc:              # #4318: the slot is given back below, whatever happens here
                log.warning("direct chunks: no file for an upload: %s", one_line(f"{type(exc).__name__}: {exc}"))
                return _error(507, "the server could not make room for the upload -- the details are in the server log",
                              "no_spool")
            limit = live.index_max if what in ("index", "b3") else live.head_max
            if not await _spooled(request, limit, spooled):
                return _error(413, f"the {what} is larger than {limit} bytes", "too_large")
            return await run_in_threadpool(_store, task_id, row, live, part, spooled, what)
        finally:
            live.end_upload()
            if spooled is not None:
                spooled.unlink(missing_ok=True)     # kept = moved to its place already; anything else is not left behind

    def _store(task_id: str, row: dict, live: "DirectChunks", part: int, spooled: Path, what: str):
        with live.store_lock:
            # the task was open when the request began; its body may have taken minutes, and the round may be another's now
            if not live.still_open(task_id):
                return _error(409, "the task of this upload is no longer open -- nothing was kept", "task_closed")
            if direct_live.live_manifest(ctx.conn, row["image_id"]) is not None:
                return _error(409, "the manifest of this task was already accepted: it signs what was uploaded"
                                   " before it", "sealed")
            live.store.sweep(live.round_ended)  # only rounds that ended -- never "whatever is not this upload's"
            put = {"index": live.store.put_index, "b3": live.store.put_b3}.get(what, live.store.put_head)
            streaming = live.open_indexes.get(row["image_id"], part)          # #5006: this partition's index grows in segments
            problem = live.store.cap_refusal(row["image_id"], part, spooled.stat().st_size, live.total_max)
            if streaming is not None and what != "head":
                problem = f"partition {part}: its index grows in segments -- a whole {what} is not taken for it"
            elif streaming is not None and problem is None:                     # its head is checked against the stream header
                problem = live.store.put_head_open(row["image_id"], part, spooled, streaming.header)
            else:
                problem = problem or put(row["image_id"], part, spooled)
        if problem:
            fail(task_id, problem, row["mac"])
            raise HTTPException(400, problem)
        return {"ok": True}

    @router.put("/{task_id}/index/{part}")
    async def put_index(task_id: str, part: int, request: Request):
        return await upload(task_id, part, request, "index")

    @router.put("/{task_id}/b3/{part}")
    async def put_b3(task_id: str, part: int, request: Request):
        return await upload(task_id, part, request, "b3")      # #3332

    @router.put("/{task_id}/head/{part}")
    async def put_head(task_id: str, part: int, request: Request):
        return await upload(task_id, part, request, "head")

    # --- #5006: an index that grows in segments (the same token, the same identity gate: condition 9) ----------------

    def refuse(task_id: str, row: dict, status: int, problem: str, code: str, *, failing: bool = True, hidden: bool = False):
        if failing:
            fail(task_id, problem, row["mac"])
        if hidden:      # #3891: the text of an exception goes to the log and the task's reason; the answer is the code's name
            log.warning("direct stream index refused (%s): %s", code, one_line(problem))
            problem = f"the stream of the index refused this ({code}) -- the details are in the server log"
        return _error(status, problem, code)

    def closed(task_id: str, row: dict, live: "DirectChunks"):
        """The task is no longer open, or the manifest was accepted already: a segment of either is nothing to keep."""
        if not live.still_open(task_id):
            return _error(409, "the task of this upload is no longer open -- nothing was kept", "task_closed")
        if direct_live.live_manifest(ctx.conn, row["image_id"]) is not None:
            return _error(409, "the manifest of this task was already accepted: no segment is taken after it", "sealed")
        return None

    def stream_gate(task_id: str, request: Request, where: str):
        row, live, refused = gate(task_id, request, where)
        if refused is None and not live.stream_index():
            refused = _error(404, "this server does not take an index in segments (the mode is off)", "no_stream_index")
        return row, live, refused

    @router.put("/{task_id}/manifest-early")
    async def put_early(task_id: str, request: Request):
        """#5519 (cond. 4 of #4280): the layout of the live image -- the manifest without what the data decides -- before any
        stream opens. Final: the same body is the same, another fails the task. The restore gate runs on it now."""
        row, live, refused = await run_in_threadpool(stream_gate, task_id, request, "direct-manifest-early")
        if refused is not None:
            return refused
        raw = await _capped(request, earlymanifest.EARLY_MAX)
        if raw is None:
            return await run_in_threadpool(refuse, task_id, row, 413, f"the early manifest is over {earlymanifest.EARLY_MAX}"
                                           " bytes", "too_big")
        return await run_in_threadpool(_early_put, task_id, row, live, raw)

    def _early_put(task_id: str, row: dict, live: "DirectChunks", raw: bytes):
        from server.core import finite_json   # noqa: PLC0415
        try:
            manifest = finite_json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return refuse(task_id, row, 400, "the early manifest is not valid JSON", "bad_early")
        problem = earlymanifest.early_refusal(manifest) or restore_gate(ctx.conn, task_id, manifest)
        if problem is not None:
            return refuse(task_id, row, 400, problem, "bad_early")
        image_id = row["image_id"]
        with live.store_lock:
            if (shut := closed(task_id, row, live)) is not None:
                return shut
            live.sweep_open()
            answer = live.early.put(image_id, manifest, started=bool(live.open_indexes.parts_of(image_id)))
        if answer in ("stored", "same"):
            return {"ok": True, "status": answer}
        why = {"late": "a stream of this image opened before its layout: the early manifest comes first",
               "changed": "the early manifest was sent again with another body: it is final",
               "full": f"{earlymanifest.IMAGES_MAX} images hold an early manifest already"}[answer]
        return refuse(task_id, row, 503 if answer == "full" else 409, why, f"early_{answer}")

    @router.put("/{task_id}/segments/{part}")
    async def open_segments(task_id: str, part: int, request: Request):
        """Open the stream of one partition: the body is the index header (`indexsegments.header_from_json`), and `chain_0` is
        committed to it, to the image and to the partition. The header is final: opened again with another, the task fails."""
        from server.rounds import indexsegments   # noqa: PLC0415
        row, live, refused = await run_in_threadpool(stream_gate, task_id, request, "direct-segments-open")
        if refused is not None:
            return refused
        if not 1 <= part <= MAX_PART:
            return await run_in_threadpool(refuse, task_id, row, 400, f"partition {part}: not a partition number (1..{MAX_PART})"
                                           " -- nothing was read", "bad_part")
        raw = await _capped(request, 4096)
        try:
            header, why = indexsegments.header_from_json(json.loads(raw.decode("utf-8")) if raw is not None else None)
        except (ValueError, UnicodeDecodeError, RecursionError):
            header, why = None, "the header is not valid JSON"
        if header is None:
            return await run_in_threadpool(refuse, task_id, row, 400, f"partition {part}: {why}", "bad_header")
        return await run_in_threadpool(_segment_open, task_id, row, live, part, header)

    def _segment_open(task_id: str, row: dict, live: "DirectChunks", part: int, header: dict):
        from server.rounds import indexsegments   # noqa: PLC0415
        image_id, index = row["image_id"], None
        refused: tuple[int, str, str] | tuple[int, str, str, bool] | None = None
        with live.store_lock:
            if (shut := closed(task_id, row, live)) is not None:
                return shut
            live.sweep_open()
            have = live.open_indexes.parts_of(image_id)
            if not live.early.has(image_id):
                refused = (409, "no_early", f"partition {part}: a stream opens after the layout (the early manifest), and none"
                                            " was sent for this image")
            elif part not in have and len(have) >= MAX_SERVED_PARTITIONS:
                refused = (409, "full", f"partition {part}: a direct send serves at most {MAX_SERVED_PARTITIONS} partitions"
                                        f" and {len(have)} streams are open already")
            elif live.store.index_bytes(image_id, part) is not None:
                refused = (409, "uploaded", f"partition {part}: its whole index was uploaded already -- it does not stream"
                                            " one as well")
            else:
                try:
                    index = live.open_indexes.open(image_id, part, header)
                except indexsegments.SegmentError as exc:
                    refused = (SEGMENT_STATUS.get(exc.code, 400), exc.code, f"partition {part}: {exc}", True)
                else:
                    if index.header != header:
                        refused = (409, "header_changed", f"partition {part}: the stream was opened again with another header"
                                                          " -- it is final")
        if refused is not None:             # the task is failed outside the lock, as `_store` does
            return refuse(task_id, row, refused[0], refused[2], refused[1], hidden=len(refused) > 3)
        return {"ok": True, "segments_ready": index.ready() if index is not None else 0}

    @router.put("/{task_id}/segments/{part}/{seq}")
    async def put_segment(task_id: str, part: int, seq: int, request: Request):
        """One segment: the answer is the server's `ack` (design 4.4) -- the sender sends a chunk only after the segment it
        belongs to has been taken. A contradiction (`seq` again with other bytes), a hole or a cap fails the task by name."""
        from server.rounds import indexsegments   # noqa: PLC0415
        row, live, refused = await run_in_threadpool(stream_gate, task_id, request, "direct-segment")
        if refused is not None:
            return refused
        raw = await _capped(request, indexsegments.SEGMENT_MAX)
        if raw is None:
            return await run_in_threadpool(refuse, task_id, row, 413, f"partition {part}: segment {seq} is over"
                                           f" {indexsegments.SEGMENT_MAX} bytes", "too_big")
        return await run_in_threadpool(_segment_put, task_id, row, live, part, seq, raw)

    def _segment_put(task_id: str, row: dict, live: "DirectChunks", part: int, seq: int, raw: bytes):
        from server.rounds import indexsegments   # noqa: PLC0415
        refused = status = None
        with live.store_lock:
            if (shut := closed(task_id, row, live)) is not None:
                return shut
            try:
                status = live.open_indexes.put(row["image_id"], part, seq, raw)
            except indexsegments.SegmentError as exc:
                refused = exc
            opened = live.open_indexes.get(row["image_id"], part)
            ready = opened.ready() if opened is not None else 0
        if refused is not None:
            # a segment of a stream that is sealed or failed already is not "a new failure": only the rest fail the task
            return refuse(task_id, row, SEGMENT_STATUS.get(refused.code, 400), f"partition {part}: {refused}", refused.code,
                          failing=refused.code not in ("sealed", "failed"), hidden=True)
        return {"ok": True, "status": status, "segments_ready": ready}

    @router.get("/{task_id}/chunks/{seq}")
    def get_chunks(task_id: str, seq: int, request: Request):
        row, live, refused = gate(task_id, request, "direct-chunks")
        if refused is not None:
            return refused
        text = live.chunks_of(row["image_id"], seq)
        if text is None:
            return _error(404, "no open repair pass with this number", "no_order")
        return PlainTextResponse(text + "\n")

    @router.post("/{task_id}/chunk-sent")
    async def chunk_sent(task_id: str, request: Request):
        row, live, refused = await run_in_threadpool(gate, task_id, request, "direct-chunk-sent")
        if refused is not None:
            return refused
        raw = await _capped(request, 65536)
        try:
            body = json.loads(raw.decode("utf-8")) if raw is not None else None
            if not isinstance(body, dict):
                raise ValueError("the body is not a JSON object")
            # the engine's thread takes the verdict from here and fails the wave by name (`send_failed`)
            return live.sent(row["image_id"], body)
        except (ValueError, UnicodeDecodeError, RecursionError) as exc:
            # #3891: json's text (or ours) to the server log; the answer says what was expected (CodeQL py/stack-trace-exposure)
            log.warning("direct chunk-sent refused: %s", one_line(exc))
            return _error(400, "the body is not a chunk-sent report (an object with seq and state) -- the details are in"
                               " the server log", "bad_chunk_sent")
