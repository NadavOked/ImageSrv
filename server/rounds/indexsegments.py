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

Slice 3 adds `seal_manifest`: the manifest of the live image closes every partition's index (one anchor, no downgrade).

Slice 4 (#5006, the server's half) connects it: the routes (`directchunk.add_routes`: `PUT .../segments/<part>` opens a stream,
`PUT .../segments/<part>/<seq>` is the `ack`; `api.py`: `GET images/live_.../segments/<part>[/<seq>]` behind `source_gate`),
`DirectChunks.seal` (one door for `index_xxh64` and `index_chain`), `header_from_json` and `rebuild` below, and the mode flag
(the setting `direct_stream_index`, OFF unless it is `true`). A segment is a row to a chunk: `<offset> <zbytes> <xxh64> <blake3>`
(cond. 5: the XXH64 of a chunk never arrives without its BLAKE3). The header a stream opens with carries `file_zbytes` 0
(#5130): the server derives the real value in `rebuild`.

What is NOT here (stays open in #5006, see its comment): the receiver (`chunkcast recv`/`chunkrecv.sh`: `open` mode, pulling,
a chunk without a row takes no slot, the chain it computes itself, closing a drawer on positive evidence), the sender
(`chunkcut`/`chunkcast send`: segments and `ack` before a chunk; the ANNOUNCE id cannot be `index_xxh64` of an index that is
not whole yet) and the measurement on iron. The early manifest (cond. 4) is `earlymanifest.py` (#5519): its server half; the
source that sends it and the receiver that reads it before the GPT are still open (#5196).
"""

from __future__ import annotations

import threading
from collections.abc import Mapping

from server.library import chunkformat
from server.library.images import IMAGE_FORMAT, streamed_partitions
from server.rounds import direct_live, indexchain
from server.rounds.direct_live import INDEX_MAX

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
        if not direct_live.is_live_id(image_id):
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

    def parts_of(self, image_id: str) -> list[int]:
        """The partitions of this live image that have an open index (sealed or not): a sender serves at most
        `MAX_SERVED_PARTITIONS` of them, and the route counts them before it opens one more."""
        with self._lock:
            return sorted(p for (img, p) in self._open if img == image_id)

    def images(self) -> list[str]:
        with self._lock:
            return sorted({img for (img, _p) in self._open})

    def forget(self, image_id: str) -> int:
        """A finished or failed send: everything of that image goes. Returns how many indexes were dropped."""
        with self._lock:
            gone = [k for k in self._open if k[0] == image_id]
            for k in gone:
                del self._open[k]
            return len(gone)


def header_from_json(body: object) -> tuple[dict[str, object] | None, str | None]:
    """The index header a sender opens a partition's stream with (`PUT .../segments/<part>`): `(header, None)`, or `(None, why)`.

    Exactly `indexchain.HEADER_FIELDS`, with the types `chunkformat.parse_index` gives them. For a `raw` partition the head
    fields are `0` and `head_xxh64` is the string `-` (the same text the index file has): chain_0 hashes the text of each
    field, so the sender and the receivers must spell them alike. Nothing is allocated from it here (`OpenIndex` bounds
    `chunks` before it allocates).

    **`file_zbytes` is `0` (#5130, security review of #4385, condition 3).** A sender that streams cannot know it before the
    disk is compressed, so the stream opens with `0` and `chain_0` is committed to that `0`; any other value is refused, so
    there is one convention and no value the sender chooses. The real value is `head_zbytes` plus the sum of the rows'
    `zbytes`, which `chunkformat.parse_index` forces (the frames are contiguous from `head_zbytes`), so it is a function of
    bytes the chain is already committed to; `rebuild` derives it and never takes it from here."""
    if not isinstance(body, dict):
        return None, "the header is not a JSON object"
    extra = sorted(set(body) - set(indexchain.HEADER_FIELDS))
    if extra:
        return None, f"the header has fields that are not part of it: {', '.join(extra)}"
    header: dict[str, object] = {}
    for name in indexchain.HEADER_FIELDS:
        value = body.get(name)
        if name in ("kind", "head_xxh64"):
            if not isinstance(value, str):
                return None, f"the header's {name} is not a string"
        elif not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return None, f"the header's {name} is not a non-negative integer"
        header[name] = value
    if header["file_zbytes"] != 0:
        return None, (f"the header's file_zbytes is {header['file_zbytes']}, not 0: the stream opens with 0 and the server derives"
                      " the real value from the rows (#5130)")
    if header["kind"] not in ("partclone", "raw"):
        return None, f"the header's kind is {header['kind']!r}"
    if header["chunk_bytes"] != chunkformat.CHUNK_BYTES:
        return None, f"the header's chunk_bytes is {header['chunk_bytes']}, not {chunkformat.CHUNK_BYTES}"
    raw = header["kind"] == "raw"
    if raw != (header["head_xxh64"] == "-") or (raw and (header["head_bytes"] or header["head_zbytes"])):
        return None, "a raw partition has no head (head_bytes, head_zbytes 0 and head_xxh64 '-'); a partclone one has"
    if not raw and (len(str(header["head_xxh64"])) != 16 or not set(str(header["head_xxh64"])) <= set("0123456789abcdef")):
        return None, "the header's head_xxh64 is not 16 lowercase hex digits"
    return header, None


def rebuild(header: Mapping[str, object], index_bytes: bytes) -> tuple[bytes, bytes] | str:
    """The two files a sealed stream is, from the segment bytes the chain was verified over: `(index file, BLAKE3 list)`,
    or why not (a reason, in a string). A segment is ASCII, a line to a chunk -- `<offset> <zbytes> <xxh64> <blake3 hex>` --
    so a chunk's XXH64 and its BLAKE3 can only arrive together (condition 5: never the XXH64 alone, #3332). The index file is
    then checked by `chunkformat.parse_index`, the one reader the engine uses, against the header it was opened with.

    `file_zbytes` is not taken from the header (#5130): the header a stream opens with carries `0`, which `chain_0` is
    committed to, and the value written here is `head_zbytes` plus the sum of the rows' `zbytes` -- the only one
    `parse_index` accepts for these rows, and so a function of the bytes the chain was verified over. A header that
    carries anything else is refused by name: the chain would then be committed to a value the file does not say."""
    head_zbytes = header["head_zbytes"]
    if header["file_zbytes"] != 0 or not isinstance(head_zbytes, int) or isinstance(head_zbytes, bool):
        return "the header this stream was opened with does not carry file_zbytes 0 and an integer head_zbytes"
    try:
        text = index_bytes.decode("ascii")
    except UnicodeDecodeError:
        return "the segments are not ASCII"
    if not text.endswith("\n"):
        return "the last segment does not end with a newline"
    rows, b3, file_zbytes = [], bytearray(), head_zbytes
    for k, line in enumerate(text[:-1].split("\n")):
        fields = line.split(" ")
        if len(fields) != 4:
            return f"chunk {k}: a row is offset, length, XXH64 and BLAKE3 -- {len(fields)} fields"
        offset, zbytes, xxh, digest = fields
        if len(digest) != 64 or not set(digest) <= set("0123456789abcdef"):
            return f"chunk {k}: no BLAKE3 for it (a chunk is never written on its XXH64 alone)"
        if not (zbytes.isascii() and zbytes.isdigit() and len(zbytes) <= 18):
            return f"chunk {k}: the length {zbytes!r} is not a plain decimal number"
        file_zbytes += int(zbytes)
        rows.append(f"{offset} {zbytes} {xxh}\n")
        b3 += bytes.fromhex(digest)
    if len(rows) != header["chunks"]:
        return f"the segments hold {len(rows)} chunks and the header says {header['chunks']}"
    head = (f"{chunkformat.INDEX_MAGIC} {IMAGE_FORMAT} {header['kind']} {header['chunk_bytes']} {header['head_bytes']}"
            f" {header['head_zbytes']} {header['head_xxh64']} {header['data_bytes']} {header['chunks']}"
            f" {file_zbytes}\n")
    full = head + "".join(rows)
    try:
        chunkformat.parse_index(full)
    except chunkformat.IndexProblem as exc:
        return f"the segments are not a consistent chunk index ({exc})"
    return full.encode("ascii"), bytes(b3)


def seal_manifest(indexes: OpenIndexes, image_id: str, manifest: dict) -> tuple[str | None, dict[int, bytes]]:
    """The manifest of a live image has arrived (slice 3, conditions 6 and 8; nothing calls this yet, as with the rest of the file):
    close the open index of EVERY streamed partition against its `index_chain`. `(None, {partition: index bytes})` = accepted;
    `(why, {})` = refused, and the caller fails the task by name, as it does for a manifest that `directchunk.seal` refuses.

    Decided here, each pinned by a test:

    - **One anchor.** A partition carries `index_chain` (this mode) or `index_xxh64` (a library image, or a live image whose
      indexes were uploaded whole) -- never both. Both is a manifest that does not say which of them it signs.
    - **No downgrade.** A streamed partition with no `index_chain` is refused: a manifest cannot turn an open index into one
      nobody checks. A partition nobody opened an index for is refused too.
    - **Every partition is looked at before any is sealed**, so a partition that cannot be sealed (an anchor missing, nothing
      opened, a stream that failed) is named without having closed its neighbours; only the chain itself is compared in
      the second pass, by `OpenIndex.seal`, which computes it from the segments it kept."""
    if not direct_live.is_live_id(image_id):
        return f"{image_id!r} is not a live image: index_chain is only for live images", {}
    parts = streamed_partitions(manifest)
    if not parts:
        return "the manifest has no streamed partition", {}
    taken: list[tuple[int, OpenIndex, str]] = []
    for part in parts:
        n = part["index"]
        chain = part.get("index_chain")
        if part.get("index_xxh64") is not None and chain is not None:
            return f"partition {n}: carries index_xxh64 and index_chain -- one anchor only", {}
        if not isinstance(chain, str) or not chain:
            return f"partition {n}: its index grew in segments and the manifest has no index_chain (no downgrade)", {}
        index = indexes.get(image_id, n)
        if index is None:
            return f"partition {n}: no index was opened for it before the manifest", {}
        if index.failed is not None or index.sealed:
            return f"partition {n}: its index {'already failed: ' + index.failed if index.failed else 'is already sealed'}", {}
        taken.append((n, index, chain))
    sealed: dict[int, bytes] = {}
    for n, index, chain in taken:
        try:
            sealed[n] = index.seal(chain)
        except SegmentError as exc:
            return f"partition {n}: {exc}", {}
    return None, sealed
