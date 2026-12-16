"""#5519 (child of #5196, condition 4 of #4280): the layout of a live image, committed before its data.

A drawer writes the GPT (destructive) before the final manifest exists. In the mode where an index grows in segments the final
manifest closes the index (`index_chain`), but nothing bound the LAYOUT -- partitions, file systems, types -- to anything that
came before the data: a source could open its streams, send the data, and end with another layout. So the layout is sent first,
as an early manifest, and the final one must be the same in every field it carries.

What this file decides, each pinned by a test:

- **The early manifest is the layout, and only that.** It is the final manifest minus what cannot be known before the data:
  `LATE_TOP` and `LATE_PART` (the hash of the compressed file, its size, the BLAKE3 anchor, both index anchors, the read-back list's four numbers). One of them in
  an early manifest is a manifest that claims to know what it cannot -- refused by name.
- **It is final.** The same body again is the same early manifest; another body is a contradiction (the route fails the task).
- **It comes first.** After a stream opened, none is taken (`started`); and a stream does not open without one (the route).
- **The final manifest is the early one, field by field.** `layout_mismatch`: the final manifest without the late fields
  is equal to the early one -- a field that changed, one that was added, one that is gone, a partition that was added or is
  missing, all by name. Values are compared as JSON text, so `true` is not `1` and `1` is not `1.0`.

Not here (the rest of #5196): the source that sends it (`capturesink.sh`, #5134) and the receiver that reads it before it writes
the GPT. Nothing is served from here: the early manifest is kept in memory, as the open indexes are, and a restarted server
knows none of them (the sender starts again).
"""

from __future__ import annotations

import copy
import json
import threading

from server.library.capture_ident import SAFE_FILE
from server.library.images import streamed_partitions

#: the largest early manifest, in bytes (a final manifest of a disk of 128 partitions is a few tens of KiB).
EARLY_MAX = 1 << 20
#: how many live images may hold an early manifest at once. One round is live at a time; this is a ceiling, not a plan.
IMAGES_MAX = 16
#: manifest fields that exist only once the data was cut or sent.
LATE_TOP = frozenset({"total_compressed_bytes"})
#: partition fields that exist only once the data was cut or sent. `index_xxh64` is the server's (it derives it at `seal`).
#: #5521 (item 3 of #5196): `readback_*` are what a direct source (`CAPTURE_SINK=discard`) writes after the cut, from the index it cut
#: (`rb_capture_json`, `readbacklc.sh` -- the XXH64 of the chunk list, its chunks, its data bytes, the chunk size): a final manifest of a
#: real source carries them, so without them here it would fail the layout check on the first real run ("partition N: readback_xxh64
#: differs from the early manifest").
LATE_PART = frozenset({"sha256", "chunk_b3", "index_chain", "index_xxh64",
                       "readback_xxh64", "readback_chunks", "readback_bytes", "readback_chunk_bytes"})


def _canon(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def early_refusal(manifest: object) -> str | None:
    """Why this is not an early manifest, or `None`. Not the restore gate (`direct.restore_gate`): the shape only."""
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        return "early manifest: schema must be 1"
    for key in sorted(LATE_TOP & manifest.keys()):
        return f"early manifest: {key} cannot be known before the data -- it belongs to the final manifest"
    parts = manifest.get("partitions")
    if not isinstance(parts, list) or not parts:
        return "early manifest: it has no partitions"
    seen: set[int] = set()
    for part in parts:
        if not isinstance(part, dict) or not isinstance(part.get("index"), int) or isinstance(part["index"], bool):
            return "early manifest: a partition entry is malformed"
        n = part["index"]
        if n in seen:
            return f"early manifest: partition {n} is listed twice"
        seen.add(n)
        for key in sorted(LATE_PART & part.keys()):
            return f"early manifest: partition {n}: {key} cannot be known before the data -- it belongs to the final manifest"
        name = part.get("file")
        if name is not None and (not isinstance(name, str) or not SAFE_FILE.fullmatch(name)):
            return f"early manifest: partition {n}: file name is not a partition file name"
    if not streamed_partitions(manifest):
        return "early manifest: it has no streamed partition"
    return None


def _layout(manifest: dict) -> tuple[dict[str, object], dict[int, dict[str, object]]] | None:
    top = {k: v for k, v in manifest.items() if k not in LATE_TOP and k != "partitions"}
    parts: dict[int, dict[str, object]] = {}
    for part in manifest.get("partitions") or []:
        if not isinstance(part, dict) or not isinstance(part.get("index"), int) or part["index"] in parts:
            return None
        parts[part["index"]] = {k: v for k, v in part.items() if k not in LATE_PART}
    return top, parts


def _same(a: dict, b: dict, key: str) -> bool:
    """The field is in both or in neither, and its JSON text is the same."""
    return (key in a) == (key in b) and _canon(a.get(key)) == _canon(b.get(key))


def layout_mismatch(early: dict, final: dict) -> str | None:
    """`None` = the final manifest, without the late fields, is the early one. Else the first difference, by name."""
    left, right = _layout(early), _layout(final)
    if left is None or right is None:
        return "the manifest's partitions are malformed: the layout cannot be compared with the early manifest"
    for key in sorted(set(left[0]) | set(right[0])):
        if not _same(left[0], right[0], key):
            return f"the manifest differs from the early manifest in {key}"
    for n in sorted(set(left[1]) | set(right[1])):
        if n not in right[1]:
            return f"partition {n} is in the early manifest and not in this one"
        if n not in left[1]:
            return f"partition {n} is not in the early manifest"
        for key in sorted(set(left[1][n]) | set(right[1][n])):
            if not _same(left[1][n], right[1][n], key):
                return f"partition {n}: {key} differs from the early manifest"
    return None


class EarlyManifests:
    """The early manifest of each live image, in memory. `put` answers `stored`, `same`, `changed`, `late` or `full`."""

    def __init__(self) -> None:
        self._by_image: dict[str, tuple[str, dict]] = {}
        self._lock = threading.Lock()

    def put(self, image_id: str, manifest: dict, *, started: bool) -> str:
        """`started` = a stream of this image is open already: the layout did not come first."""
        text = _canon(manifest)
        with self._lock:
            have = self._by_image.get(image_id)
            if have is not None:
                return "same" if have[0] == text else "changed"
            if started:
                return "late"
            if len(self._by_image) >= IMAGES_MAX:
                return "full"
            self._by_image[image_id] = (text, copy.deepcopy(manifest))
            return "stored"

    def get(self, image_id: str) -> dict | None:
        with self._lock:
            have = self._by_image.get(image_id)
            return copy.deepcopy(have[1]) if have is not None else None

    def has(self, image_id: str) -> bool:
        with self._lock:
            return image_id in self._by_image

    def forget(self, image_id: str) -> None:
        with self._lock:
            self._by_image.pop(image_id, None)

    def images(self) -> list[str]:
        with self._lock:
            return list(self._by_image)
