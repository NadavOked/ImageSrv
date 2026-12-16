"""#3185 (section 7): what the server learned about an image is kept when the image is deleted, in summary.

The knowledge about an image (compression, how much it holds, the smallest disk it fits) lives in its manifest on disk, and
goes with the folder when the image is deleted (principle 3: the disk is the truth for images). Before the delete the console
sums it into ``brain_memory`` (``image/<id>``, source ``image_manifest``), so an image deleted a year ago is still an entity
the brain and the console can ask about. The preparation time of a broadcast is the time the
server took to prepare the image's index before the wave left (`indexprep`, "מכין את האימג' לשידור"): ``remember_prep`` keeps
it per image, source ``broadcast_prep``, one observation per preparation. Not here: the result of the boot check (#2526) -- it
has no source yet, and a value that was not measured is not written (never as 0).
"""

from __future__ import annotations

import logging

from server.brain import memory
from server.db import now_iso
from server.library.imagegeom import _whole

log = logging.getLogger("imagesrv.brain")
SOURCE = "image_manifest"
PREP_SOURCE = "broadcast_prep"


def summarize(manifest: dict) -> tuple[dict, dict]:
    """``(nums, texts)`` of one manifest. A number the manifest does not carry is ``None`` (not counted), and the
    compression ratio exists only when EVERY partition that has a file also says how much it holds: a BitLocker volume
    (``used_bytes: null``) makes the sum a lower bound, and a ratio from it would be a number that looks measured."""
    parts = [p for p in manifest.get("partitions") or [] if isinstance(p, dict) and p.get("file")]
    used = [_whole(p.get("used_bytes")) for p in parts]
    compressed = _whole(manifest.get("total_compressed_bytes"))
    ratio = None
    if parts and compressed and all(u is not None for u in used):
        ratio = sum(u for u in used if u is not None) / compressed   # the `all` above: every item is an int
    nums = {"compression_ratio": ratio, "total_compressed_bytes": compressed,
            "min_target_bytes": _whole(manifest.get("min_target_bytes")),
            "source_disk_bytes": _whole(manifest.get("source_disk_bytes")), "partitions": float(len(parts))}
    texts = {"name": manifest.get("name"), "created": manifest.get("created"), "os": manifest.get("os"),
             "compression": manifest.get("compression")}
    return nums, {k: v for k, v in texts.items() if isinstance(v, str)}


def remember_deleted(conn, manifest: dict, by: str | None = None) -> bool:
    """Sum the manifest of an image that is about to be deleted. ``by`` = who deleted it (kept as text, for the console's
    "deleted" tab). ``False`` = it was not remembered (logged by ``memory.remember``); the caller says so, and the delete
    still goes on (the operator asked for it)."""
    image_id = manifest.get("id")
    if not isinstance(image_id, str) or not image_id:
        log.warning("brain: an image without an id was deleted and could not be remembered")
        return False
    nums, texts = summarize(manifest)
    if by:
        texts["deleted_by"] = by
    # replace: the same id uploaded again and deleted again is other files, so the summary is of the last one
    return memory.remember(conn, "image", image_id, SOURCE, nums, texts, at=now_iso(), replace=True)


def remember_prep(conn, image_id: str, seconds: float, compressed_bytes: int) -> bool:
    """One preparation of ``image_id`` for a broadcast took ``seconds`` (the index of ``compressed_bytes`` was derived). Added to
    the image's summary, so count, mean, min, max and the last one are kept for good, and it stays after the image is deleted.
    A time that is not a finite number >= 0 is not a measurement and is not written."""
    if not isinstance(image_id, str) or not image_id or not 0 <= seconds < float("inf"):
        log.warning("brain: a preparation time of %r (%r s) was not written", image_id, seconds)
        return False
    return memory.remember(conn, "image", image_id, PREP_SOURCE, {"prep_seconds": float(seconds),
                           "compressed_bytes": float(compressed_bytes) if compressed_bytes > 0 else None}, at=now_iso())


def _last(stats: dict, kind: str, field: str):
    got = (stats.get(kind) or {}).get(field)
    return got.get("last" if kind == "num" else "value") if isinstance(got, dict) else None


def deleted(conn, live_ids=()) -> list[dict]:
    """The "deleted" tab of the image library (#3185, mockup approved 10/12): one row per remembered image, newest first.
    An id that is in the library again (uploaded after it was deleted) is not deleted any more and is not listed. A number
    the summary does not carry is ``None`` -- the console says "unknown", never 0 (a BitLocker volume has no ratio). A summary
    that cannot be read is listed with ``unreadable`` and nothing else: "could not read" is not "nothing was kept".
    Read through ``memory.entities`` and ``memory.summary`` (the one reading point, ``tests/test_brain_memory_3185.py``): an
    image that has only a preparation time (``broadcast_prep``) was never deleted and has no ``image_manifest`` source."""
    live = set(live_ids)
    out = []
    for entity in memory.entities(conn, "image"):
        key = entity["key"]
        got = memory.summary(conn, "image", key).get(SOURCE)
        if key in live or got is None:
            continue
        if got.get("unreadable"):
            out.append({"id": key, "deleted_at": got["last_at"], "unreadable": True})
            continue
        out.append({"id": key, "deleted_at": got["last_at"], "unreadable": False,
                    "name": _last(got, "text", "name"), "os": _last(got, "text", "os"),
                    "deleted_by": _last(got, "text", "deleted_by"),
                    "size_bytes": _last(got, "num", "total_compressed_bytes"),
                    "compression_ratio": _last(got, "num", "compression_ratio"),
                    "min_target_bytes": _last(got, "num", "min_target_bytes")})
    out.sort(key=lambda r: r["id"])                                     # then newest first; equal times keep the id order
    out.sort(key=lambda r: r["deleted_at"] or "", reverse=True)
    return out
