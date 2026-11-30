"""#4242: מפענח ה-PNG וספירת הצבעים של טסטי הגואי -- אותה תשובה בדיוק, בלי לולאה על כל בייט.

``_png_rgb`` ו-``_count_color`` ב-``test_cloner_gui.py`` רצו בפייתון טהור בייט אחר בייט, ובתמונה של 1280x800 תחת coverage
(רסיס 3.13) כל טסט של ``test_gui_takes_the_verdict_3666`` לקח יותר מ-10 דקות. המהירות לא נבדקת כאן (מדידת זמן היא
טסט שבור): נבדקת **התשובה**, מול המפענח הישן כמו שהיה (``_oracle_*``), על תמונה שיש בה את חמשת סוגי הסינון,
RGB ו-RGBA, וצבעים בדיוק על קצה הסף ומעבר לו.
"""

from __future__ import annotations

import random
import struct
import zlib
from pathlib import Path

import pytest

import png_pixels
from native import native_required
from test_cloner_gui import _count_color, _png_rgb

@pytest.fixture(params=["c", "python"], autouse=True)
def decoder(request, monkeypatch):
    """Both decoders answer every test below: the C one (when this machine can build it) and the pure-Python fallback."""
    if request.param == "python":
        monkeypatch.setattr(png_pixels, "_c_unfilter", lambda: None)
    elif png_pixels._c_unfilter() is None:
        if native_required():
            pytest.fail("IMAGESRV_REQUIRE_NATIVE is on and the C decoder of tests/png_pixels.py did not build (no gcc?)")
        pytest.skip("תחנת פיתוח בלבד: אין gcc, ולכן אין מסלול C (מסלול הפייתון נבדק)")
    return request.param


# ---- the old algorithm, verbatim in behaviour: the oracle --------------------------------------------------------------


def _oracle_unfilter(raw: bytes, width: int, height: int, ch: int) -> bytes:
    stride = width * ch
    out, prev, p = bytearray(), bytearray(stride), 0
    for _y in range(height):
        ft = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        for x in range(stride):
            a = line[x - ch] if x >= ch else 0
            b = prev[x]
            c = prev[x - ch] if x >= ch else 0
            if ft == 1:
                line[x] = (line[x] + a) & 0xFF
            elif ft == 2:
                line[x] = (line[x] + b) & 0xFF
            elif ft == 3:
                line[x] = (line[x] + ((a + b) >> 1)) & 0xFF
            elif ft == 4:
                pp = a + b - c
                pa, pb, pc = abs(pp - a), abs(pp - b), abs(pp - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 0xFF
        out += line; prev = line
    return bytes(out)


def _oracle_count(px, ch, rgb, tol=26) -> int:
    r0, g0, b0 = rgb
    n = 0
    for i in range(0, len(px), ch):
        if abs(px[i] - r0) <= tol and abs(px[i + 1] - g0) <= tol and abs(px[i + 2] - b0) <= tol:
            n += 1
    return n


# ---- a PNG writer that applies every filter type in the forward direction --------------------------------------------

def _paeth(a: int, b: int, c: int) -> int:
    pp = a + b - c
    pa, pb, pc = abs(pp - a), abs(pp - b), abs(pp - c)
    return a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)


def _filter_row(ft: int, row: bytes, prev: bytes, ch: int) -> bytes:
    out = bytearray()
    for x, v in enumerate(row):
        a = row[x - ch] if x >= ch else 0
        b = prev[x]
        c = prev[x - ch] if x >= ch else 0
        pred = (0, a, b, (a + b) >> 1, _paeth(a, b, c))[ft]
        out.append((v - pred) & 0xFF)
    return bytes(out)


def _write_png(path: Path, width: int, height: int, ch: int, pixels: bytes, filters: list[int]) -> None:
    stride = width * ch
    raw, prev = bytearray(), bytes(stride)
    for y in range(height):
        row = pixels[y * stride:(y + 1) * stride]
        ft = filters[y % len(filters)]
        raw += bytes([ft]) + _filter_row(ft, row, prev, ch)
        prev = row

    def chunk(typ: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + typ + body + struct.pack(">I", zlib.crc32(typ + body))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6 if ch == 4 else 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw)))
                     + chunk(b"IEND", b""))


def _image(width: int, height: int, ch: int, seed: int) -> bytes:
    """Smooth gradients plus noise plus flat runs: the filters see both small and wrap-around (>127) differences."""
    rnd = random.Random(seed)
    out = bytearray()
    for y in range(height):
        for x in range(width):
            for c in range(ch):
                if (x // 7 + y // 5) % 4 == 0:
                    out.append(255 if c == 3 else (x * 37 + y * 11 + c * 90) & 0xFF)   # wraps often
                elif (x // 7 + y // 5) % 4 == 1:
                    out.append(rnd.randrange(256))
                else:
                    out.append(255 if c == 3 else (x + y + c * 60) % 256)
    return bytes(out)


@pytest.mark.parametrize("ch", [3, 4])
@pytest.mark.parametrize("ft", [0, 1, 2, 3, 4])
def test_every_filter_type_is_undone_exactly(tmp_path, ch, ft):
    w, h = 29, 23                       # not a multiple of anything: the odd widths are where an off-by-one in a stride shows
    pixels = _image(w, h, ch, seed=ft * 10 + ch)
    png = tmp_path / "f.png"
    _write_png(png, w, h, ch, pixels, [ft])
    got_w, got_h, got_ch, got = _png_rgb(png)
    assert (got_w, got_h, got_ch) == (w, h, ch)
    assert got == pixels, f"filter type {ft}, {ch} channels: decoded pixels differ from the ones that were encoded"


@pytest.mark.parametrize("ch", [3, 4])
def test_rows_that_mix_all_the_filter_types_match_the_old_decoder(tmp_path, ch):
    w, h = 41, 30
    pixels = _image(w, h, ch, seed=7)
    png = tmp_path / "mix.png"
    _write_png(png, w, h, ch, pixels, [0, 4, 1, 2, 3, 4, 4, 2, 1, 3])      # a row's filter reads the row before it, whatever its type
    raw = zlib.decompress(b"".join(
        png.read_bytes()[i + 4:i + 4 + n] for i, n in _idat_spans(png.read_bytes())))
    assert _png_rgb(png)[3] == _oracle_unfilter(raw, w, h, ch) == pixels


def _idat_spans(data: bytes):
    pos = 8
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        if data[pos + 4:pos + 8] == b"IDAT":
            yield pos + 4, n
        pos += 12 + n


def test_a_real_screenshot_decodes_like_the_old_decoder():
    """The repo's own docs/screenshots (cairo output: Paeth rows included) -- the very kind of file the GUI tests read."""
    png = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / "install-light.png"
    data = png.read_bytes()
    w, h, bitd, ctype = struct.unpack(">IIBB", data[16:26])
    assert bitd == 8 and ctype in (2, 6)
    ch = 4 if ctype == 6 else 3
    raw = zlib.decompress(b"".join(data[i + 4:i + 4 + n] for i, n in _idat_spans(data)))
    got_w, got_h, got_ch, got = _png_rgb(png)
    assert (got_w, got_h, got_ch) == (w, h, ch)
    assert got == _oracle_unfilter(raw, w, h, ch)


@pytest.mark.parametrize("ch", [3, 4])
@pytest.mark.parametrize("tol", [0, 2, 6, 26])
def test_the_colour_count_is_the_old_count(ch, tol):
    rnd = random.Random(tol * 7 + ch)
    target = (200, 40, 10)
    px = bytearray()
    for _ in range(3000):
        # a third of the pixels sit right at the edge of the tolerance, on one channel at a time: below, on and above it
        r, g, b = target
        if rnd.random() < 0.34:
            i = rnd.randrange(3)
            v = [r, g, b]
            v[i] = max(0, min(255, v[i] + rnd.choice((-tol - 1, -tol, tol, tol + 1))))
            r, g, b = v
        elif rnd.random() < 0.5:
            r, g, b = rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)
        px += bytes([r, g, b] + ([rnd.randrange(256)] if ch == 4 else []))
    got = _count_color(bytes(px), ch, target, tol)
    assert got == _oracle_count(px, ch, target, tol)
    assert 0 < got < 3000                  # the sample really has both kinds, so the equality is not 0 == 0


def test_the_count_takes_a_row_slice_too():
    """`_row_frac` hands it one row of a bigger buffer (a bytes slice), and `_png_rgb` hands it bytes: both shapes work."""
    px = bytes([10, 20, 30, 10, 20, 31, 99, 99, 99])
    assert _count_color(px, 3, (10, 20, 30), 0) == 1
    assert _count_color(px, 3, (10, 20, 30), 1) == 2
    assert _count_color(bytearray(px), 3, (10, 20, 30), 1) == 2
