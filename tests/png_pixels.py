"""פיקסלים מצילום מסך של הגואי, מהר (#4242).

``test_cloner_gui._png_rgb`` ו-``_count_color`` רצו בפייתון טהור בייט אחר בייט. בתמונה של 1280x800 זה כ-4 שניות ועוד
כ-1.5 לספירה, ותחת coverage (רסיס 3.13) כל אחד משני הטסטים של ``test_gui_takes_the_verdict_3666`` לקח יותר מ-10 דקות.

* ``count_color`` -- טבלת ``translate`` לכל ערוץ ו-AND של מספרים שלמים: אפס לולאות פייתון, והתשובה זהה.
* ``unfilter`` -- ביטול הסינון בפונקציית C של 25 שורות, שמתקמפלת פעם אחת לתהליך עם ``gcc`` (שהטסטים האלה צריכים בכל
  מקרה, כדי לבנות את הגואי) וטעונה ב-``ctypes``. בלי ``gcc``, או אם הקומפילציה נכשלה, נשאר המסלול בפייתון
  (``_unfilter_py``) שנותן **בדיוק** את אותן תשובות -- ``tests/test_png_pixels_4242.py`` בודק את שני המסלולים מול
  המפענח הישן.
"""

from __future__ import annotations

import ctypes
import functools
import shutil
import subprocess
import tempfile
from itertools import accumulate
from pathlib import Path

_C_SRC = r"""
#include <stdint.h>
static int paeth(int a, int b, int c) {
    int pa = b > c ? b - c : c - b, pb = a > c ? a - c : c - a, d = a + b - 2 * c, pc = d < 0 ? -d : d;
    return (pa <= pb && pa <= pc) ? a : (pb <= pc ? b : c);
}
/* raw: height rows of (1 filter byte + stride bytes); out: height * stride. Filter types other than 1-4 copy the row. */
void unfilter(const uint8_t *raw, uint8_t *out, long width, long height, int ch) {
    long stride = width * ch;
    for (long y = 0; y < height; y++) {
        const uint8_t *in = raw + y * (stride + 1);
        int ft = *in++;
        uint8_t *o = out + y * stride, *up = y ? o - stride : 0;
        for (long x = 0; x < stride; x++) {
            int a = x >= ch ? o[x - ch] : 0, b = up ? up[x] : 0, c = (up && x >= ch) ? up[x - ch] : 0, v = in[x];
            if (ft == 1) v += a; else if (ft == 2) v += b; else if (ft == 3) v += (a + b) >> 1; else if (ft == 4) v += paeth(a, b, c);
            o[x] = (uint8_t)v;
        }
    }
}
"""


@functools.lru_cache(maxsize=1)
def _c_unfilter():
    """The compiled ``unfilter`` or None (no gcc, no shared libraries here, a failed build): the Python path then answers."""
    gcc = shutil.which("gcc") or shutil.which("cc")
    if not gcc:
        return None
    try:
        work = Path(tempfile.mkdtemp(prefix="png_pixels_"))
        (work / "u.c").write_text(_C_SRC, encoding="utf-8")
        built = subprocess.run([gcc, "-O2", "-shared", "-fPIC", "-o", str(work / "u.so"), str(work / "u.c")],
                               capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        if built.returncode != 0:
            return None
        fn = ctypes.CDLL(str(work / "u.so")).unfilter
    except (OSError, subprocess.SubprocessError):
        return None
    fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_long, ctypes.c_int]
    fn.restype = None
    return fn


def _add_mod256(a: bytes, b: bytes) -> bytes:
    """Byte-wise a + b mod 256 of two equal-length buffers with no Python loop (SWAR on one big int: the low 7 bits add with
    no carry into the next byte, the top bit is an xor with the carry)."""
    n = len(a)
    low, high = int.from_bytes(b"\x7f" * n, "little"), int.from_bytes(b"\x80" * n, "little")
    x, y = int.from_bytes(a, "little"), int.from_bytes(b, "little")
    return (((x & low) + (y & low)) ^ ((x ^ y) & high)).to_bytes(n, "little")


def _unfilter_row(ft: int, line: bytes, prev: bytes, ch: int) -> bytes:
    """One PNG row. Up is one big-int add and Sub a running sum per channel (both in C); Average and Paeth read the pixel
    just decoded, so they stay a loop -- per channel, with no indexes."""
    if ft == 2:
        return _add_mod256(line, prev)
    out = bytearray(line)
    for c in range(ch):
        cur = line[c::ch]
        if ft == 1:
            out[c::ch] = bytes(map((255).__and__, accumulate(cur)))
        elif ft == 3:
            a, res = 0, bytearray()
            for x, b in zip(cur, prev[c::ch]):
                a = (x + ((a + b) >> 1)) & 0xFF
                res.append(a)
            out[c::ch] = res
        elif ft == 4:
            a = cc = 0
            res = bytearray()
            for x, b in zip(cur, prev[c::ch]):
                d1, d2 = b - cc, a - cc          # |p-a| = |b-c|, |p-b| = |a-c|, |p-c| = |a+b-2c|
                pa, pb, pc = abs(d1), abs(d2), abs(d1 + d2)
                a = (x + (a if (pa <= pb and pa <= pc) else (b if pb <= pc else cc))) & 0xFF
                cc = b
                res.append(a)
            out[c::ch] = res
    return bytes(out)


def _unfilter_py(raw: bytes, width: int, height: int, ch: int) -> bytes:
    stride = width * ch
    rows, prev, p = [], bytes(stride), 0
    for _y in range(height):
        ft = raw[p]; p += 1
        prev = _unfilter_row(ft, raw[p:p + stride], prev, ch); p += stride
        rows.append(prev)
    return b"".join(rows)


def unfilter(raw: bytes, width: int, height: int, ch: int) -> bytes:
    """The pixels of a PNG's decompressed IDAT data (``height`` rows of a filter byte and ``width * ch`` bytes)."""
    fn = _c_unfilter()
    if fn is None or len(raw) < height * (width * ch + 1):
        return _unfilter_py(raw, width, height, ch)
    out = ctypes.create_string_buffer(width * ch * height)
    fn(raw, out, width, height, ch)
    return out.raw


def count_color(px, ch: int, rgb, tol: int = 26) -> int:
    """How many pixels of ``px`` (``ch`` bytes each) have every one of R, G, B within ``tol`` of ``rgb``. A 0/1 ``translate`` table
    per channel, ANDed as big ints, then the set bits are counted."""
    n = len(px) // ch
    acc = -1
    for c, v in enumerate(rgb):
        table = bytes(1 if abs(i - v) <= tol else 0 for i in range(256))
        acc &= int.from_bytes(bytes(px[c:n * ch:ch]).translate(table), "little")
    return acc.bit_count()
