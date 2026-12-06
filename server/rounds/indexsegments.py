"""#4282 (slice 2, shadow mode): the server's side of an index that grows in segments -- intake, immutability, `seal()`.

Design: `docs/design/direct-streaming-index-4280.md`, conditions 7, 8, 10 (the count only) and 12 of the security review
(#4385); the chain itself is slice 1 (`indexchain.py`, #4425). **Nothing calls this yet**: there is no route, the manifest
and `LiveStore` are untouched, and a direct send still waits for the whole index as it does today. This is the state
machine that a route will be a thin layer over, with the rules fixed and tested first.

What is kept apart (condition 7): an index that is still growing is an `OpenIndex`, in memory, under its own class. It is
never a file in `LiveStore`, it never reaches `MARK`, `LiveLibrary.get`, `file_response` or `_relay`, and it has no
`index_xxh64`. Only `seal()` can end its life, and it ends it with the bytes and the chain it computed itself.

The rules, each of which a test pins:

- **A segment is final (cond. 8).** The same `seq` with the same bytes is the same segment and changes nothing; the same `seq`
  with other bytes is a contradiction -- the stream FAILS (named), and so does everything after it. A hole in `seq` is refused
  and not stored. After `seal` nothing is accepted (the route answers 409, as today).
- **`seal()` computes by itself (cond. 8).** It chains the segments it kept, from `chain_0` of the live image, the partition and
  the header (`indexchain`), and compares to the `index_chain` the manifest carries. Missing `index_chain` = refused (no
  downgrade); not equal = the stream fails by name. A refusal never leaves a "sealed" index.
- **Live images only (cond. 8).** `index_chain` is for `live_...`; a library image id is refused here.
- **Caps (cond. 12):** the size of a segment, the number of segments of a partition, the bytes of ALL the open indexes of one
  image (not of one upload: `INDEX_MAX` is per upload today, #4416), and `chunks` of the header at most `INDEX_MAX / 36`
  *before* anything is allocated for it. Past a cap the segment is refused, the stream is not failed by it (a retry of a
  smaller one is a different question, the route's) -- except that the total is the image's, so the refusal is named.

What is NOT here (stays open in #4282): the route and its gate (cond. 9), `segments_ready` in the HTTPS answer only (cond. 10),
the receiver's pull, `deferred` and slots (cond. 11), the sender's `ack` before sending a chunk, the manifest's `index_chain`
and the mode flag, rows of two lines per chunk (cond. 5), closing a drawer on positive evidence (cond. 6), the early manifest
(cond. 4) and the documents (cond. 13: they change with the code that changes the behaviour, not before).
"""

from __future__ import annotations

import threading
from collections.abc import Mapping

from server.rounds import direct, indexchain
from server.rounds.directchunk import INDEX_MAX

#: the largest segment, in bytes. A segment of 256 chunks is ~9 KiB (36 bytes a chunk plus the BLAKE3 rows); this leaves room.
#: A start value (`source = estimate`): the brain calibrates it from real sends.
SEGMENT_MAX = 256 << 10
#: the most segments one partition may have. At 256 chunks a segment this is 4 TiB of 4 MiB chunks.
SEGMENTS_MAX = 4096
#: the share of the live image's bytes that all its open indexes together may hold: an upload's cap (`INDEX_MAX`).
IMAGE_BYTES_MAX = INDEX_MAX
#: bytes an index costs per chunk (design, section 5, cond. 12): `chunks` of a header is at most `INDEX_MAX / ROW_BYTES`.
ROW_BYTES = 36
#: how many (image, partition) indexes may be open at once. A sender opens one per partition of the one live image.
OPEN_MAX = 64


class SegmentError(Exception):
    """A refusal, by name. `code` is for the route's answer: `bad_image`, `bad_header`, `too_big`, `too_many`, `over_total`,
    `hole`, `sealed`, `conflict` (the stream failed), `no_chain`, `chain` (the stream failed), `failed`, `full`."""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code


class OpenIndex:
    """One partition's index while it grows."""

    def __init__(self, image_id: str, part: int, header: Mapping[str, object]):
        if not direct.is_live_id(image_id):
            raise SegmentError("bad_image", f"{image_id!r} is not a live image: index_chain is only for live images")
        try:
            self.chain_0 = indexchain.chain_0(image_id, part, header)
        except indexchain.ChainProblem as exc:
            raise SegmentError("bad_header", str(exc)) from exc
        chunks = header["chunks"]
        if not isinstance(chunks, int) or isinstance(chunks, bool) or not 0 < chunks <= INDEX_MAX // ROW_BYTES:
            raise SegmentError("bad_header", f"chunks {chunks!r} is not 1..{INDEX_MAX // ROW_BYTES}")
        self.image_id, self.part, self.header = image_id, part, dict(header)
        self.segments: list[bytes] = []
        self.sealed = False
        self.failed: str | None = None

    @property
    def bytes_held(self) -> int:
        return sum(len(s) for s in self.segments)

    def ready(self) -> int:
        """How many segments are in, with no hole before them: the number `segments_ready` will say (over HTTPS only)."""
        return len(self.segments)

    def _fail(self, code: str, text: str) -> SegmentError:
        self.failed = text
        return SegmentError(code, text)

    def put(self, seq: object, data: object, *, others_bytes: int = 0) -> str:
        """Take segment `seq`. Returns `stored` or `same`. `others_bytes` = what the image's other open indexes hold."""
        if self.sealed:
            raise SegmentError("sealed", f"partition {self.part}: the index is sealed, no segment is taken (409)")
        if self.failed is not None:
            raise SegmentError("failed", f"partition {self.part}: the stream already failed: {self.failed}")
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
            raise SegmentError("hole", f"partition {self.part}: segment number {seq!r} is not a non-negative integer")
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise SegmentError("too_big", f"partition {self.part}: segment {seq} is empty or not bytes")
        if len(data) > SEGMENT_MAX:
            raise SegmentError("too_big", f"partition {self.part}: segment {seq} is {len(data)} bytes, over {SEGMENT_MAX}")
        if seq < len(self.segments):
            if self.segments[seq] == bytes(data):
                return "same"
            raise self._fail("conflict", f"partition {self.part}: segment {seq} came again with other bytes -- a source that"
                                         " contradicts itself")
        if seq > len(self.segments):
            raise SegmentError("hole", f"partition {self.part}: segment {seq} came where {len(self.segments)} was expected")
        if len(self.segments) >= SEGMENTS_MAX:
            raise SegmentError("too_many", f"partition {self.part}: over {SEGMENTS_MAX} segments")
        if others_bytes + self.bytes_held + len(data) > IMAGE_BYTES_MAX:
            raise SegmentError("over_total", f"image {self.image_id}: its open indexes would hold over {IMAGE_BYTES_MAX} bytes")
        self.segments.append(bytes(data))
        return "stored"

    def seal(self, index_chain: object) -> bytes:
        """Close the index against the `index_chain` of the manifest. Returns the index bytes (the segments, in order).

        The chain is computed here from the segments kept, never taken from the sender (cond. 1 and 8)."""
        if self.sealed:
            raise SegmentError("sealed", f"partition {self.part}: already sealed")
        if self.failed is not None:
            raise SegmentError("failed", f"partition {self.part}: the stream already failed: {self.failed}")
        why = indexchain.verify_chain(self.image_id, self.part, self.header, list(enumerate(self.segments)),
                                      index_chain if isinstance(index_chain, str) else None)
        if why is not None:
            if not isinstance(index_chain, str) or not index_chain:
                raise SegmentError("no_chain", why)                  # a refusal, not a failure: the manifest may be sent again
            raise self._fail("chain", why)
        self.sealed = True
        return b"".join(self.segments)


class OpenIndexes:
    """Every index that is growing now, by (live image, partition). In memory: a server that restarted knows none of them,
    and the sender starts the stream again."""

    def __init__(self) -> None:
        self._open: dict[tuple[str, int], OpenIndex] = {}
        self._lock = threading.Lock()

    def open(self, image_id: str, part: int, header: Mapping[str, object]) -> OpenIndex:
        with self._lock:
            key = (image_id, part)
            if key in self._open:
                return self._open[key]
            if len(self._open) >= OPEN_MAX:
                raise SegmentError("full", f"over {OPEN_MAX} open indexes")
            self._open[key] = OpenIndex(image_id, part, header)
            return self._open[key]

    def put(self, image_id: str, part: int, seq: object, data: object) -> str:
        with self._lock:
            index = self._open.get((image_id, part))
            if index is None:
                raise SegmentError("bad_header", f"partition {part} of {image_id}: no index was opened for it")
            others = sum(o.bytes_held for (img, p), o in self._open.items() if img == image_id and p != part)
            return index.put(seq, data, others_bytes=others)

    def get(self, image_id: str, part: int) -> OpenIndex | None:
        with self._lock:
            return self._open.get((image_id, part))

    def forget(self, image_id: str) -> int:
        """A finished or failed send: everything of that image goes. Returns how many indexes were dropped."""
        with self._lock:
            gone = [k for k in self._open if k[0] == image_id]
            for k in gone:
                del self._open[k]
            return len(gone)
