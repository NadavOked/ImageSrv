"""#4618 (Nadav 03/12): one small picture of a machine's screen for the phone's monitor list.

"A thumbnail that refreshes every 5 seconds and does not take the place of the one viewer; live view only on a
tap." The proxy is the RFB client here (the live view has the browser as the client): after the HMAC handshake of
`monitor.authenticate_machine` it asks for ONE full frame in 8 bits a pixel (BGR233, a quarter of the bytes of
the 32-bit frame the live view gets), shrinks it to `WIDTH` pixels across and hands back a PNG. Standard library
only (zlib), no image package on the server.

Everything that does not read is an error with a name (principle 5): a ServerInit of a size that cannot be a
screen, a rectangle outside the frame, an encoding that was not asked for, a message type that is not RFB.
"""

from __future__ import annotations

import struct
import zlib

#: the picture is 76x48 CSS pixels in the list (remote.css .thumb); 160 across is sharp on a 2x phone screen
WIDTH = 160
#: Nadav 03/12: the list refreshes it every 5 seconds; within that window every phone gets the same picture
SECONDS = 5.0
MAX_SIDE = 8192

#: SetPixelFormat: 8 bpp, depth 8, little endian, true colour, red/green/blue max 7/7/3, shifts 0/3/6 (BGR233)
PIXEL_FORMAT_BGR233 = struct.pack(">BBBBHHHBBB3x", 8, 8, 0, 1, 7, 7, 3, 0, 3, 6)
ENCODING_RAW = 0


class FrameError(Exception):
    """The machine's answer is not a frame we can read -- the text says what."""


async def _exact(reader, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        piece = await reader.read(n - len(out))
        if not piece:
            raise FrameError(f"the monitor closed after {len(out)}/{n} bytes")
        out += piece
    return bytes(out)


async def grab(reader, writer) -> tuple[int, int, bytes]:
    """After SecurityResult OK: ClientInit (shared), ServerInit, one full Raw frame in BGR233.

    Returns (width, height, one byte a pixel). Shared = the live viewer, if there is one, is not disconnected."""
    writer.write(b"\x01")
    await writer.drain()
    width, height = struct.unpack(">HH", await _exact(reader, 4))
    await _exact(reader, 16)                                   # the machine's own pixel format: replaced below
    name_len = struct.unpack(">I", await _exact(reader, 4))[0]
    if name_len > 1024:
        raise FrameError(f"desktop name of {name_len} bytes")
    await _exact(reader, name_len)
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
        raise FrameError(f"a screen of {width}x{height}")
    writer.write(b"\x00\x00\x00\x00" + PIXEL_FORMAT_BGR233)
    writer.write(struct.pack(">BxHi", 2, 1, ENCODING_RAW))
    writer.write(struct.pack(">BBHHHH", 3, 0, 0, 0, width, height))
    await writer.drain()

    frame = bytearray(width * height)
    covered = 0
    while covered < width * height:
        kind = (await _exact(reader, 1))[0]
        if kind == 2:                                          # Bell
            continue
        if kind == 3:                                          # ServerCutText
            length = struct.unpack(">3xI", await _exact(reader, 7))[0]
            if length > 1 << 20:
                raise FrameError(f"clipboard text of {length} bytes")
            await _exact(reader, length)
            continue
        if kind != 0:
            raise FrameError(f"server message type {kind}")
        count = struct.unpack(">xH", await _exact(reader, 3))[0]
        for _ in range(count):
            x, y, w, h, enc = struct.unpack(">HHHHi", await _exact(reader, 12))
            if enc != ENCODING_RAW:
                raise FrameError(f"encoding {enc} that was not asked for")
            if x + w > width or y + h > height:
                raise FrameError(f"a rectangle {w}x{h} at {x},{y} outside {width}x{height}")
            data = await _exact(reader, w * h)
            for row in range(h):
                start = (y + row) * width + x
                frame[start:start + w] = data[row * w:(row + 1) * w]
            covered += w * h
    return width, height, bytes(frame)


def shrink(width: int, height: int, frame: bytes, across: int = WIDTH) -> tuple[int, int, bytes]:
    """Nearest pixel to `across` wide (never wider than the screen), BGR233 to RGB."""
    tw = min(across, width)
    th = max(1, height * tw // width)
    out = bytearray()
    for ty in range(th):
        base = (ty * height // th) * width
        for tx in range(tw):
            p = frame[base + tx * width // tw]
            out += bytes(((p & 7) * 255 // 7, ((p >> 3) & 7) * 255 // 7, ((p >> 6) & 3) * 255 // 3))
    return tw, th, bytes(out)


def png(width: int, height: int, rgb: bytes) -> bytes:
    """An 8-bit RGB PNG, filter 0 on every row."""
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[r * stride:(r + 1) * stride] for r in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
