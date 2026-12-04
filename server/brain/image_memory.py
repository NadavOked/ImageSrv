"""#3185 (section 7): what the server learned about an image is kept when the image is deleted, in summary.

The knowledge about an image (compression, how much it holds, the smallest disk it fits) lives in its manifest on disk, and
goes with the folder when the image is deleted (principle 3: the disk is the truth for images). Before the delete the console
sums it into ``brain_memory`` (``image/<id>``, source ``image_manifest``), so an image deleted a year ago is still an entity
the brain and the console can ask about. Not in the manifest, so not here: the preparation time of a broadcast and the result
of the boot check (#2526) -- they have no source yet, and a value that was not measured is not written (never as 0).
"""

from __future__ import annotations

import logging

from server.brain import memory
from server.db import now_iso
from server.library.imagegeom import _whole

log = logging.getLogger("imagesrv.brain")
SOURCE = "image_manifest"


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


def remember_deleted(conn, manifest: dict) -> bool:
    """Sum the manifest of an image that is about to be deleted. ``False`` = it was not remembered (logged by
    ``memory.remember``); the caller says so, and the delete still goes on (the operator asked for it)."""
    image_id = manifest.get("id")
    if not isinstance(image_id, str) or not image_id:
        log.warning("brain: an image without an id was deleted and could not be remembered")
        return False
    nums, texts = summarize(manifest)
    # replace: the same id uploaded again and deleted again is other files, so the summary is of the last one
    return memory.remember(conn, "image", image_id, SOURCE, nums, texts, at=now_iso(), replace=True)
