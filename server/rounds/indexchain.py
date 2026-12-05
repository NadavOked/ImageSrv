"""#4282 (slice 1, shadow mode): the index chain of a direct send, computed and checked by the receiver itself.

Design: `docs/design/direct-streaming-index-4280.md`, conditions 1-3 and 8 of the security review (#4385). **Nothing in
the stream calls this yet.** It is a pure function, so that the rule is fixed and tested before any chunk depends on it.

What the chain is and is not (condition 1): it *detects*, after the fact, a source that contradicted itself. It does not
*prevent* anything while a chunk is being written -- that is the TLS and the identity of the channel, as today. So the
caller never hands this module a `chain_k` that came from the server with the segment: a value from the same sender as
the bytes is not evidence about them. The caller gives the bytes it received, and the one value it was told at the
end (`index_chain` of the manifest), and this module computes the rest by itself.

    chain_0 = BLAKE3(DOMAIN_HEAD || fields of the live image, the partition and the index header)    (condition 3)
    chain_k = BLAKE3(DOMAIN_SEG  || chain_(k-1) || seq || len || bytes of the segment)

`chain_0` is committed to the image, the partition and the header, so a segment stream cannot be moved to another image
or partition, or under another header, and each step carries `seq` and the length, so segments cannot be swapped,
dropped, repeated or cut short and still land on the same last value.
"""

from __future__ import annotations

import struct
from collections.abc import Mapping, Sequence

DOMAIN_HEAD = b"imagesrv/direct-index-chain/v1/head\x00"
DOMAIN_SEG = b"imagesrv/direct-index-chain/v1/segment\x00"
#: The index header fields `chain_0` is committed to (`chunkformat.Index`, `docs/architecture/interfaces.md`).
HEADER_FIELDS = ("kind", "chunk_bytes", "head_bytes", "head_zbytes", "head_xxh64", "data_bytes", "chunks", "file_zbytes")
DIGEST = 32


class ChainProblem(ValueError):
    """The input cannot be chained at all (a field missing, a segment out of order). The text says which."""


# ---- BLAKE3, the reference algorithm (pure Python): the server has no BLAKE3 library, only `chunkcast b3sum`.
# The segments are small (a few KiB of index rows), so speed is not the point; the tests pin it to published vectors.
_IV = (0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A, 0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19)
_PERM = (2, 6, 3, 10, 7, 0, 4, 13, 1, 11, 12, 5, 9, 14, 15, 8)
_CHUNK_START, _CHUNK_END, _PARENT, _ROOT = 1, 2, 4, 8
_M32 = 0xFFFFFFFF


def _rotr(x: int, n: int) -> int:
    return ((x >> n) | (x << (32 - n))) & _M32


def _g(s: list[int], a: int, b: int, c: int, d: int, mx: int, my: int) -> None:
    s[a] = (s[a] + s[b] + mx) & _M32
    s[d] = _rotr(s[d] ^ s[a], 16)
    s[c] = (s[c] + s[d]) & _M32
    s[b] = _rotr(s[b] ^ s[c], 12)
    s[a] = (s[a] + s[b] + my) & _M32
    s[d] = _rotr(s[d] ^ s[a], 8)
    s[c] = (s[c] + s[d]) & _M32
    s[b] = _rotr(s[b] ^ s[c], 7)


def _compress(cv: Sequence[int], words: Sequence[int], counter: int, block_len: int, flags: int) -> list[int]:
    s = list(cv) + list(_IV[:4]) + [counter & _M32, (counter >> 32) & _M32, block_len, flags]
    m = list(words)
    for rnd in range(7):
        _g(s, 0, 4, 8, 12, m[0], m[1])
        _g(s, 1, 5, 9, 13, m[2], m[3])
        _g(s, 2, 6, 10, 14, m[4], m[5])
        _g(s, 3, 7, 11, 15, m[6], m[7])
        _g(s, 0, 5, 10, 15, m[8], m[9])
        _g(s, 1, 6, 11, 12, m[10], m[11])
        _g(s, 2, 7, 8, 13, m[12], m[13])
        _g(s, 3, 4, 9, 14, m[14], m[15])
        if rnd < 6:
            m = [m[i] for i in _PERM]
    for i in range(8):
        s[i] ^= s[i + 8]
        s[i + 8] ^= cv[i]
    return s


def _words(block: bytes) -> list[int]:
    return list(struct.unpack("<16I", block.ljust(64, b"\x00")))


def _chunk_output(chunk: bytes, counter: int) -> tuple[list[int], list[int], int, int, int]:
    """(cv, words, counter, block_len, flags) of a chunk's last block: not yet finalized, so it can be the root."""
    cv = list(_IV)
    blocks = [chunk[i:i + 64] for i in range(0, len(chunk), 64)] or [b""]
    for k, block in enumerate(blocks[:-1]):
        cv = _compress(cv, _words(block), counter, 64, _CHUNK_START if k == 0 else 0)[:8]
    flags = _CHUNK_END | (_CHUNK_START if len(blocks) == 1 else 0)
    return cv, _words(blocks[-1]), counter, len(blocks[-1]), flags


def _node(data: bytes, first: int, count: int) -> tuple[list[int], list[int], int, int, int]:
    if count == 1:
        return _chunk_output(data[first * 1024:(first + 1) * 1024], first)
    left = 1 << ((count - 1).bit_length() - 1)          # the largest power of two strictly below `count`
    lcv, lw, lc, lb, lf = _node(data, first, left)
    rcv, rw, rc, rb, rf = _node(data, first + left, count - left)
    lcv = _compress(lcv, lw, lc, lb, lf)[:8]
    rcv = _compress(rcv, rw, rc, rb, rf)[:8]
    return list(_IV), lcv + rcv, 0, 64, _PARENT


def blake3(data: bytes) -> bytes:
    """The 32-byte BLAKE3 hash of `data`."""
    count = max(1, -(-len(data) // 1024))
    cv, words, counter, block_len, flags = _node(data, 0, count)
    out = _compress(cv, words, 0 if count > 1 else counter, block_len, flags | _ROOT)
    return struct.pack("<8I", *out[:8])


# ---- the chain
def _field(value: object) -> bytes:
    raw = str(value).encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def chain_0(image_id: str, part: int, header: Mapping[str, object]) -> bytes:
    """Condition 3: the start of the chain is committed to the live image, the partition and the index header."""
    if not isinstance(image_id, str) or not image_id:
        raise ChainProblem("chain_0: no image id")
    if not isinstance(part, int) or isinstance(part, bool) or part < 0:
        raise ChainProblem(f"chain_0: the partition number {part!r} is not a non-negative integer")
    missing = [name for name in HEADER_FIELDS if header.get(name) is None]
    if missing:
        raise ChainProblem(f"chain_0: the index header has no {', '.join(missing)}")
    return blake3(DOMAIN_HEAD + _field(image_id) + _field(part) + b"".join(_field(header[n]) for n in HEADER_FIELDS))


def chain_step(previous: bytes, seq: int, segment: bytes) -> bytes:
    """One link: the previous value, the number and the length of the segment, and its bytes."""
    if len(previous) != DIGEST:
        raise ChainProblem(f"chain: the previous value is {len(previous)} bytes, not {DIGEST}")
    if not isinstance(segment, (bytes, bytearray)) or not segment:
        raise ChainProblem(f"chain: segment {seq} is empty or not bytes")
    return blake3(DOMAIN_SEG + previous + struct.pack("<QQ", seq, len(segment)) + bytes(segment))


def compute_chain(image_id: str, part: int, header: Mapping[str, object], segments: Sequence[tuple[int, bytes]]) -> str:
    """The last value of the chain, from the segment bytes as received, as 64 lowercase hex digits.

    `segments` is `(seq, bytes)` in arrival order. It must be exactly 0, 1, 2, ... : a hole, a repeat or a swap is a
    `ChainProblem` by name (condition 8), not a different last value that might happen to be ignored."""
    if not segments:
        raise ChainProblem("chain: no segment at all")
    value = chain_0(image_id, part, header)
    for position, (seq, data) in enumerate(segments):
        if seq != position:
            raise ChainProblem(f"chain: segment number {seq} arrived where {position} was expected (a hole, a repeat or"
                               " a swap)")
        value = chain_step(value, seq, data)
    return value.hex()


def verify_chain(image_id: str, part: int, header: Mapping[str, object], segments: Sequence[tuple[int, bytes]],
                 index_chain: str | None) -> str | None:
    """None = the chain this receiver computed equals the `index_chain` of the manifest. Otherwise why not.

    A manifest without `index_chain` is refused (condition 8: no downgrade), and so is anything that cannot be chained:
    "could not check" and "checked, equal" are different answers (principle 5)."""
    if not isinstance(index_chain, str) or not index_chain:
        return "the manifest has no index_chain: a live image without one is refused"
    try:
        mine = compute_chain(image_id, part, header, segments)
    except ChainProblem as exc:
        return str(exc)
    if mine != index_chain:
        return (f"partition {part}: the chain computed from the segments received ({mine[:16]}...) is not the"
                f" index_chain of the manifest ({index_chain[:16]}...)")
    return None
