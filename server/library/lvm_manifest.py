"""#3627: the `lvm` section of a manifest -- a Linux disk whose filesystems live in LVM logical volumes.

An LVM image is an ordinary GPT image plus one thing: the partition that holds the physical volume (fs
`LVM2_member`, role `data`) is stored as its first `pe_start` bytes only (the LVM label and metadata, written back
byte for byte), and every logical volume is one more stream with a *virtual* index above 128 -- a row of
`partitions` like any other (file, sha256, index_xxh64, used_bytes, fs), so every consumer of a stream sees it.
What makes it a volume is its entry in `lvm.volumes`: where it lies in the PV, as segments of sectors relative to
the PV partition (so the partition may land anywhere on the target disk). docs/architecture/interfaces.md, "LVM".

The geometry of the disk (fit, overlap, expansion) is the GPT rows alone: `gpt_partitions`. A virtual row's
`start_sector` is relative to its PV and must never be read as a place on the disk.
"""
from __future__ import annotations

LVM_FIRST_INDEX = 129            # a GPT has 128 entries; the volumes start above them
LVM_LAST_INDEX = 255
PV_FS = "LVM2_member"


def is_virtual(part: object) -> bool:
    """A row that is an LV stream, not a partition of the disk."""
    index = part.get("index") if isinstance(part, dict) else None
    return type(index) is int and index >= LVM_FIRST_INDEX


def is_lvm(manifest: dict) -> bool:
    """The manifest has LVM volumes (the server's view and the agent's both keep `lvm.volumes`)."""
    section = manifest.get("lvm")
    return isinstance(section, dict) and bool(section.get("volumes"))


def gpt_partitions(manifest: dict) -> list[dict]:
    """The rows that are partitions of the disk, in the manifest's order."""
    return [p for p in manifest.get("partitions") or [] if isinstance(p, dict) and not is_virtual(p)]


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value) and not any(ord(ch) < 32 or ch == "|" for ch in value)


def _count(value: object) -> bool:
    return type(value) is int and value >= 0


def _segments_problem(label: str, size: object, segments: object, pv_sectors: object) -> str | None:
    if not isinstance(segments, list) or not segments:
        return f"{label} has no segments"
    at = 0
    for seg in segments:
        if not (isinstance(seg, list) and len(seg) == 3 and all(_count(v) for v in seg)) or seg[1] == 0:
            return f"{label} has a malformed segment: {seg!r}"
        if seg[0] != at:
            return f"{label} has a hole or an overlap in its segments at sector {at}"
        at = seg[0] + seg[1]
        if _count(pv_sectors) and seg[2] + seg[1] > pv_sectors:
            return f"{label} reaches past the end of its PV partition"
    if at != size:
        return f"{label}: the segments cover {at} sectors, not the {size!r} it declares"
    return None


def lvm_problem(manifest: dict) -> str | None:
    """Why the `lvm` section (or its absence) makes the manifest unusable -- or None."""
    parts = [p for p in manifest.get("partitions") or [] if isinstance(p, dict)]
    virtual = {p.get("index"): p for p in parts if is_virtual(p)}
    section = manifest.get("lvm")
    if section is None:
        if virtual:
            return "partitions above 128 need an lvm section that says where they lie"
        return None
    if not isinstance(section, dict) or section.get("version") != 1:
        return "lvm section: only version 1 is understood"
    pvs, volumes = section.get("pvs"), section.get("volumes")
    if not isinstance(pvs, list) or not pvs or not isinstance(volumes, list) or not volumes:
        return "lvm section: pvs and volumes must be non-empty lists"
    by_index = {p.get("index"): p for p in parts if not is_virtual(p)}
    pv_ok: set[object] = set()
    for pv in pvs:
        if not isinstance(pv, dict) or not _count(pv.get("pv_index")) \
                or not all(_text(pv.get(k)) for k in ("vg", "vg_uuid", "pv_uuid")) \
                or not all(_count(pv.get(k)) and pv[k] > 0 for k in ("pe_start_sectors", "extent_sectors")):
            return f"lvm section: malformed pv entry: {pv!r}"
        row = by_index.get(pv["pv_index"])
        if row is None or row.get("fs") != PV_FS:
            return f"lvm section: pv_index {pv['pv_index']} is not a {PV_FS} partition of this image"
        pv_ok.add(pv["pv_index"])
    seen: set[object] = set()
    for vol in volumes:
        index = vol.get("index") if isinstance(vol, dict) else None
        if type(index) is not int or not LVM_FIRST_INDEX <= index <= LVM_LAST_INDEX or index in seen:
            return f"lvm section: a volume index must be unique and between {LVM_FIRST_INDEX} and {LVM_LAST_INDEX}: {index!r}"
        seen.add(index)
        if vol.get("pv_index") not in pv_ok or not all(_text(vol.get(k)) for k in ("vg", "lv", "lv_uuid")):
            return f"lvm section: malformed volume {index}"
        row = virtual.get(index)
        if row is None:
            return f"lvm section: volume {index} has no stream row in partitions"
        size = vol.get("size_sectors")
        if not (_count(size) and size > 0) or row.get("size_bytes") != size * 512:
            return f"lvm section: volume {index} size differs from its stream row"
        pv_row = by_index[vol["pv_index"]]
        pv_sectors = pv_row.get("size_bytes") // 512 if _count(pv_row.get("size_bytes")) else None
        problem = _segments_problem(f"lvm section: volume {index}", size, vol.get("segments"), pv_sectors)
        if problem:
            return problem
    if seen != set(virtual):
        return f"lvm section: stream rows {sorted(set(virtual) - seen)} have no volume"
    return None
