"""#3627: which manifest rows are LV streams. A leaf, so `library.imagegeom` (itself a leaf, #2531) can tell an LV row from a
partition of the disk without importing another `library` module."""
from __future__ import annotations

LVM_FIRST_INDEX = 129            # a GPT has 128 entries; the volumes start above them


def is_virtual(part: object) -> bool:
    """A row that is an LV stream, not a partition of the disk."""
    index = part.get("index") if isinstance(part, dict) else None
    return type(index) is int and index >= LVM_FIRST_INDEX
