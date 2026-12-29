"""הליבה של גיבוב הקריאה-חזרה (#2531: עלה, כדי ש-`library.chunkformat` לא ייבא את `readbackhash`, שמייבא את `chunkformat`). `agent.readbackhash` מייצא מחדש את כל השמות."""

from __future__ import annotations

import logging
import shutil
import socket
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

from server.library.usedbackfill import HEADER_SIZE, parse_header

log = logging.getLogger("imagesrv.readbackhash")

CHUNK = 4 * 1024 * 1024      # how much is read at a time
CHUNK_BYTES = 4 * 1024 * 1024  # a chunk of the data stream -- fanout.c RB_CHUNK, the same number
STALL_S = 300.0          # zstd שלא נתן בייט כל הזמן הזה (מיקום רשת שנפל) — נהרג
INTERVAL_S = 600.0       # מעבר על הספרייה לפחות פעם בעשר דקות
_BM_BIT = 1              # partclone.h: BM_BIT = 0x01
MAX_BITMAP = 1 << 31     # bytes -- fanout.c's own ceiling (readback())
MAX_BLOCK = 64 << 20     # bytes -- likewise
DECOMPRESS = ("zstd", "-dc", "--")
#: ברזל 20/10 (#1864): הגיבוב רץ עם הסבב והשידור הואט ~20%. עכשיו בעדיפות
#: הכי נמוכה של המעבד ושל הדיסק — ובנוסף נעצר כשיש עבודה (`busy`, למטה).
IDLE_PRIORITY = ("nice", "-n", "19", "ionice", "-c", "3")
PAUSE_RETRY_S = 30.0     # הושהה בגלל עבודה פעילה: בודקים שוב בעוד חצי דקה, לא בעוד עשר
STOP_EVERY_S = 2.0       # כל כמה זמן, תוך כדי קריאה, שואלים אם צריך לפנות את השרת



class Underived(Exception):
    """אין ראיה לגיבוב — הסיבה בהודעה. ערך לא נרשם."""


class BadImage(Underived):
    """הבדיקה **רצה**, והקובץ אינו מה שהוא חייב להיות: zstd סירב לו, כותרת partclone או
    ה-CRC של המפה אינם תקינים, הזרם נגמר לא במקום, הפריימים אינם פריימי חתיכות. זו ראיה
    חיובית לקובץ פגום — לא "לא הצלחנו לבדוק" (עיקרון 5; סקירת 12/11, 2-ד). מי שגוזר
    אינדקס רושם אותה כ-`index_error`, והאימג' אינו מופץ. `Underived` לבדו נשאר למה
    שלא רץ: הפורס לא עלה, נהרג על תקיעה, או שהשרת פינה את הדרך."""


class Paused(Exception):
    """השרת עסוק (שידור, קליטה, העברה, סבב של אימג' אחר): הגיבוב פינה את
    הדרך. **אינו כישלון** — האימג' לא נרשם ב-`tried`, ויחזור כשהשרת שקט.
    `values` = מה שכבר גובב לפני ההשהיה (נרשם, לא נזרק)."""

    def __init__(self, reason: str, values: dict | None = None) -> None:
        super().__init__(reason)
        self.reason, self.values = reason, values or {}


def decompress_cmd(which=shutil.which) -> tuple[str, ...]:
    """zstd בעדיפות הסרק של המעבד והדיסק (nice 19, ionice idle) כשהכלים קיימים;
    בלעדיהם — zstd לבדו, ובקול (ביומן): הגיבוב עדיין נעצר כשיש עבודה."""
    if which("nice") and which("ionice"):
        return (*IDLE_PRIORITY, *DECOMPRESS)
    log.warning("readback digest: nice/ionice missing -- zstd runs at normal priority")
    return DECOMPRESS


_M = (1 << 64) - 1
_P1, _P2, _P3 = 11400714785074694791, 14029467366897019727, 1609587929392839161
_P4, _P5 = 9650029242287828579, 2870177450012600261


class PyXxh64:
    """XXH64, זרע 0, מהתיאור הציבורי — המימוש המבוקר כשאין `xxhash64` בקרנל.
    איטי (Python): לבדיקות ולשרת בלי המודול; הקרנל הוא הדרך הרגילה."""

    def __init__(self) -> None:
        self.v = [(_P1 + _P2) & _M, _P2, 0, (-_P1) & _M]
        self.tail, self.total = b"", 0

    @staticmethod
    def _round(acc: int, lane: int) -> int:
        acc = (acc + lane * _P2) & _M
        return (((acc << 31) | (acc >> 33)) & _M) * _P1 & _M

    def update(self, data) -> None:
        data = self.tail + bytes(data)
        self.total += len(data) - len(self.tail)
        v1, v2, v3, v4 = self.v
        r = self._round
        end = len(data) - len(data) % 32
        for off in range(0, end, 32):
            a, b, c, d = struct.unpack_from("<QQQQ", data, off)
            v1, v2, v3, v4 = r(v1, a), r(v2, b), r(v3, c), r(v4, d)
        self.v = [v1, v2, v3, v4]
        self.tail = data[end:]

    def intdigest(self) -> int:
        def rol(x, n):
            return ((x << n) | (x >> (64 - n))) & _M
        v1, v2, v3, v4 = self.v
        if self.total >= 32:
            h = (rol(v1, 1) + rol(v2, 7) + rol(v3, 12) + rol(v4, 18)) & _M
            for v in (v1, v2, v3, v4):
                h = ((h ^ self._round(0, v)) * _P1 + _P4) & _M
        else:
            h = (_P5) & _M
        h = (h + self.total) & _M
        t, i = self.tail, 0
        while i + 8 <= len(t):
            h ^= self._round(0, struct.unpack_from("<Q", t, i)[0])
            h = (rol(h, 27) * _P1 + _P4) & _M
            i += 8
        if i + 4 <= len(t):
            h ^= (struct.unpack_from("<I", t, i)[0] * _P1) & _M
            h = (rol(h, 23) * _P2 + _P3) & _M
            i += 4
        while i < len(t):
            h ^= (t[i] * _P5) & _M
            h = (rol(h, 11) * _P1) & _M
            i += 1
        h ^= h >> 33
        h = (h * _P2) & _M
        h ^= h >> 29
        h = (h * _P3) & _M
        h ^= h >> 32
        return h

    def hexdigest(self) -> str:
        return f"{self.intdigest():016x}"


class KernelXxh64:
    """XXH64 של הקרנל (AF_ALG `xxhash64`, כמו sha256 של fanout). הקרנל מחזיר
    את המספר little-endian; `hexdigest` כמו `%016llx` של fanout."""

    def __init__(self, tfm) -> None:
        self.op, _ = tfm.accept()

    def update(self, data) -> None:
        self.op.sendall(data, socket.MSG_MORE)

    def hexdigest(self) -> str:
        self.op.send(b"")
        digest = self.op.recv(8)
        self.op.close()
        if len(digest) != 8:
            raise Underived(f"the kernel gave {len(digest)} of 8 xxhash64 bytes")
        return f"{int.from_bytes(digest, 'little'):016x}"


B3_EMPTY = "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262"   # BLAKE3 of nothing (the spec's vector)
#: the answer of `b3_tool`: `[path]` for good, `[None]` = "no tool" -- which is believed only for `B3_RETRY_S`.
_B3_TOOL: list = []
#: [when `b3_tool` itself said "no tool"]. Empty beside a `[None]` = the answer was put there, not found (tests): final.
_B3_MISSED: list = []
#: how long "no tool" stands before it is asked again. A server whose chunkcast is built after the process started
#: (a deploy that builds it last, `tools/server-tools-build.sh` run by hand) must not need a restart to see it.
B3_RETRY_S = 30.0


def b3_tool(which=shutil.which, now=time.monotonic) -> str | None:
    """#3332: the `chunkcast` that makes BLAKE3 lists -- or None, said once. It is the one the server sends
    with (tools/server-tools-build.sh); it is believed only when it gives the spec's BLAKE3 of nothing.
    A tool is remembered for good; "none" only for `B3_RETRY_S`: metal-1115-compare, a chunkcast built after the
    server started was not seen until the server was restarted, and every wave failed "no chunkcast" meanwhile."""
    asked_before = bool(_B3_MISSED)
    if _B3_TOOL:
        if _B3_TOOL[0] is not None or not _B3_MISSED or now() - _B3_MISSED[0] < B3_RETRY_S:
            return _B3_TOOL[0]
        _B3_TOOL.clear()
        _B3_MISSED.clear()
    path = which("chunkcast")
    found = None
    if path:
        try:
            done = subprocess.run([path, "b3sum"], input=b"", capture_output=True, timeout=10, check=False)
            found = path if done.returncode == 0 and done.stdout.strip() == B3_EMPTY.encode() else None
        except (OSError, subprocess.SubprocessError):
            found = None
    if found is None:
        (log.debug if asked_before else log.warning)(
            "readback digest: no chunkcast with b3list (%s) -- no BLAKE3 list is made, and no chunk"
            " wave goes out without one", path or "not on PATH")
        _B3_MISSED[:] = [now()]
    _B3_TOOL.append(found)
    return found


class B3Problem(Exception):
    """הרשימה לא נוצרה שלמה -- הסיבה בהודעה. האינדקס עצמו אינו נפגע ממנה."""


def _system_failed(what: str, exc: BaseException) -> str:
    """The system's text (a path in the server, a strerror) goes to the server log. A `B3Problem` reaches a build
    machine (`directchunk.seal`) and the task, so it carries `what` -- our sentence (#5572, SECURITY.md)."""
    log.warning("readback digest: %s: %s: %s", what, type(exc).__name__, exc)
    return f"{what} -- the details are in the server log"


def b3_hex(data: bytes, tool: str) -> str:
    """ה-BLAKE3 של `data` -- של רשימה, למניפסט (`chunkcast b3sum`)."""
    try:
        done = subprocess.run([tool, "b3sum"], input=data, capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise B3Problem(_system_failed("chunkcast b3sum did not run", exc)) from exc
    text = done.stdout.decode("ascii", "replace").strip()
    if done.returncode != 0 or len(text) != 64 or not set(text) <= set("0123456789abcdef"):
        raise B3Problem(f"chunkcast b3sum exited {done.returncode}")
    return text


class B3Lister:
    """#3332: זרם הנתונים → `chunkcast b3list` → 32 בתים לכל CHUNK_BYTES. מה ש-`ChunkLister` מגבב
    ב-XXH64 עובר גם לכאן, באותם גבולות. הפלט לקובץ זמני ולא לצינור (צינור שאיש אינו קורא נחסם)."""

    def __init__(self, tool: str) -> None:
        import tempfile
        self.tool, self.out = tool, tempfile.TemporaryFile()
        self.failed: str | None = None
        self.proc: subprocess.Popen[bytes] | None
        try:
            self.proc = subprocess.Popen([tool, "b3list"], stdin=subprocess.PIPE, stdout=self.out,
                                         stderr=subprocess.DEVNULL)
        except OSError as exc:
            self.proc, self.failed = None, _system_failed("chunkcast b3list did not start", exc)

    def write(self, data) -> None:
        proc = self.proc
        if self.failed is None and proc is not None and proc.stdin is not None:
            try:
                proc.stdin.write(data)
            except (BrokenPipeError, OSError) as exc:
                self.failed = _system_failed("chunkcast b3list stopped taking the stream", exc)

    def kill(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        self.out.close()

    def finish(self, chunks: int) -> tuple[bytes, str]:
        """(הרשימה, ה-BLAKE3 שלה) -- או `B3Problem`."""
        try:
            proc = self.proc
            if self.failed is None and proc is not None:
                try:
                    if proc.stdin is not None:
                        proc.stdin.close()
                except OSError as exc:
                    self.failed = _system_failed("chunkcast b3list did not take the end of the stream", exc)
                try:
                    rc = proc.wait(timeout=600)
                except subprocess.TimeoutExpired as exc:        # its text is the command line, with the tool's path
                    self.failed = _system_failed("chunkcast b3list did not finish", exc)
                else:
                    if rc != 0 and self.failed is None:
                        self.failed = f"chunkcast b3list exited {rc}"
            if self.failed is not None:
                raise B3Problem(self.failed)
            self.out.seek(0)
            data = self.out.read()
            if len(data) != chunks * 32:
                raise B3Problem(f"the BLAKE3 list holds {len(data)} bytes, not {chunks} chunks of 32")
            return data, b3_hex(data, self.tool)
        finally:
            self.kill()


def xxh64_factory():
    """מה שמייצר מגבב XXH64: הקרנל כשאפשר; אחרת המימוש המבוקר — ובקול."""
    try:
        tfm = socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET, 0)
        tfm.bind(("hash", "xxhash64"))
    except (AttributeError, OSError) as exc:
        log.warning("readback digest: no kernel xxhash64 (%s) -- the slow Python XXH64 is used", exc)
        return PyXxh64
    return lambda: KernelXxh64(tfm)


class ChunkLister:
    """זרם הנתונים → רשימת XXH64, חתיכה של CHUNK_BYTES לשורה. `update` כמו
    של hashlib, כך שהקוראים בהמשך הקובץ (`_hash_exact`) אינם משתנים."""

    def __init__(self, new, b3=None) -> None:
        self.new, self.in_chunk, self.total = new, 0, 0
        self.lines: list[str] = []
        self.h = new()
        self.b3 = b3                                    # #3332: a B3Lister, or None

    def update(self, data) -> None:
        if self.b3 is not None:
            self.b3.write(data)
        mv = memoryview(data)
        while len(mv):
            take = min(len(mv), CHUNK_BYTES - self.in_chunk)
            self.h.update(mv[:take])
            mv, self.in_chunk, self.total = mv[take:], self.in_chunk + take, self.total + take
            if self.in_chunk == CHUNK_BYTES:
                self.lines.append(self.h.hexdigest())
                self.h, self.in_chunk = self.new(), 0

    def finish(self) -> tuple[str, int]:
        if self.in_chunk:
            self.lines.append(self.h.hexdigest())
        return "".join(line + "\n" for line in self.lines), self.total


def list_digest(text: str, new) -> str:
    """ה-XXH64 של קובץ הרשימה כמו שהוא — מה ש-`fanout --xxh64 < רשימה` נותן בסוכן."""
    h = new()
    h.update(text.encode("ascii"))
    return h.hexdigest()


def _exact(stream, n: int) -> bytes:
    data = stream.read(n)
    if len(data) != n:
        raise BadImage(f"the stream ended {n - len(data)} bytes early")
    return data


def _hash_exact(stream, n: int, sha) -> None:
    while n > 0:
        data = stream.read(min(n, CHUNK))
        if not data:
            raise BadImage(f"the stream ended {n} bytes early")
        sha.update(data)
        n -= len(data)


def digest_partclone(stream, limit: int | None = None, new=None, b3=None) -> tuple[str, int]:
    """(רשימת XXH64 לחתיכה, בייטים) של הבלוקים שבשימוש בזרם partclone v2 פרוס.

    `limit` = גודל המחיצה במניפסט (`size_bytes`). הכותרת היא קלט: ערכים
    שאינם יכולים להיות של המחיצה הזו נדחים **לפני** שנקרא בייט אחריה —
    אחרת כותרת פגומה הייתה מקצה זיכרון כגודלה ומפילה את מעבר הרקע (סקירת
    אבטחה, #1805). המפה נקראת במנות של CHUNK: CRC ומניין מצטברים."""
    head = _exact(stream, HEADER_SIZE)
    header = parse_header(head)
    if header is None:
        raise BadImage("no valid partclone v2 header")
    image_version = int.from_bytes(head[92:94], "little")
    checksum_mode = int.from_bytes(head[96:98], "little")
    checksum_size = int.from_bytes(head[98:100], "little")
    per_checksum = int.from_bytes(head[100:104], "little")
    if image_version != 2 or head[105] != _BM_BIT:
        raise BadImage(f"image version {image_version}, bitmap mode {head[105]} -- not a v2 bit map")
    total, used, bs = header["total_blocks"], header["used_blocks"], header["block_size"]
    if bs > MAX_BLOCK or (total + 7) // 8 > MAX_BITMAP:
        raise BadImage(f"implausible header: {total} blocks of {bs} bytes")
    if limit is not None and ((total - 1) * bs >= limit or used * bs > limit):
        raise BadImage(f"the header describes {total} blocks of {bs} bytes ({used} used),"
                        f" more than the partition ({limit})")
    left, crc, marked = (total + 7) // 8, 0, 0
    while left:
        chunk = _exact(stream, min(left, CHUNK))
        left -= len(chunk)
        crc = zlib.crc32(chunk, crc)
        if not left and total % 8:            # the bits past the last block are not blocks
            chunk = chunk[:-1] + bytes([chunk[-1] & ((1 << (total % 8)) - 1)])
        marked += int.from_bytes(chunk, "little").bit_count()
    if int.from_bytes(_exact(stream, 4), "little") != crc ^ 0xFFFFFFFF:
        raise BadImage("the bit map failed its CRC")
    if marked != used:
        raise BadImage(f"the bit map marks {marked} blocks, the header {used}")
    cs = checksum_size if checksum_mode else 0
    k = per_checksum if cs else 0
    sha = ChunkLister(new or xxh64_factory(), b3)
    if k:
        left = used
        while left:
            group = min(k, left)
            _hash_exact(stream, group * bs, sha)
            _exact(stream, cs)
            left -= group
    else:
        _hash_exact(stream, used * bs, sha)
    if stream.read(1):
        raise BadImage("bytes after the last block")
    return sha.finish()


def digest_raw(stream, limit: int | None = None, new=None, b3=None) -> tuple[str, int]:
    """(רשימה, בייטים) של זרם partclone.dd פרוס — המחיצה כולה. יותר מ-`limit` = לא של המחיצה."""
    sha, n = ChunkLister(new or xxh64_factory(), b3), 0
    while True:
        data = stream.read(CHUNK)
        if not data:
            return sha.finish()
        sha.update(data)
        n += len(data)
        if limit is not None and n > limit:
            raise BadImage(f"more than the partition ({limit} bytes) to read back")


class _Counting:
    """עוטף את stdout של zstd: מתי זז בייט אחרון (לשומר התקיעה), ופעם
    ב-STOP_EVERY_S שואל את `stop` אם השרת צריך את הדיסק — ואז `Paused`."""

    def __init__(self, raw, stop=None, count=None) -> None:
        # #3137: `count(n)` hears, after every read, how many decompressed bytes were read so far
        self.raw, self.moved, self.stop, self.count = raw, time.monotonic(), stop, count
        self.asked, self.read_bytes = self.moved, 0

    def read(self, n: int) -> bytes:
        now = time.monotonic()
        if self.stop is not None and now - self.asked >= STOP_EVERY_S:
            self.asked = now
            reason = self.stop()
            if reason:
                raise Paused(reason)
        data = self.raw.read(n)
        self.moved = time.monotonic()
        if self.count is not None:
            self.read_bytes += len(data)
            self.count(self.read_bytes)
        return data


def digest_file(path: Path, raw: bool, limit: int | None = None, stop=None, *,
                cmd: tuple[str, ...] | None = None, stall_s: float = STALL_S, new=None,
                count=None, b3=None) -> tuple[str, int]:
    """מפעיל את הפורס על קובץ המחיצה ומגבב. `Underived` על כל דבר שאינו ראיה;
    `Paused` כש-`stop()` אומר שהשרת עסוק (ה-zstd נהרג מיד)."""
    cmd = decompress_cmd() if cmd is None else cmd
    try:
        proc = subprocess.Popen([*cmd, str(path)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as exc:
        log.warning("cannot run %s: %s", cmd[0], exc)       # #3021
        raise Underived(f"לא ניתן להריץ {Path(cmd[0]).name} — הפרטים ביומן השרת") from exc
    stream, done = _Counting(proc.stdout, stop, count), threading.Event()

    stalled = threading.Event()

    def guard() -> None:
        while not done.wait(5.0):
            if time.monotonic() - stream.moved > stall_s:
                stalled.set()
                proc.kill()
                return
    threading.Thread(target=guard, name="readback-hash-guard", daemon=True).start()
    try:
        result = (digest_raw if raw else digest_partclone)(stream, limit, new, b3)
    except BaseException:
        proc.kill()                                # הכרענו לפני EOF: אין טעם לפרוס את השאר
        raise
    finally:
        done.set()
        if proc.stdout is not None:
            proc.stdout.close()
        rc = proc.wait()
    if rc != 0:
        # a decompressor that RAN and refused the file is evidence about the file; one that was
        # killed (a stalled read on a network location, a signal) is a check that did not run
        kind = BadImage if rc > 0 and not stalled.is_set() else Underived
        raise kind(f"{cmd[0]} exited {rc} -- the file did not decompress whole")
    return result
