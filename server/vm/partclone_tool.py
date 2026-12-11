"""הכלי של partclone לפי מערכת הקבצים (#2531: עלה; `library.usedbackfill` לא מייבא את `vmdisk`)."""

from __future__ import annotations


def partclone_for_fs(fs: str) -> str:
    """`partclone_for_fs` של `agent/lib/restore/restore.sh`."""
    if fs == "ntfs":
        return "partclone.ntfs"
    if fs in ("vfat", "fat", "fat32", "fat16"):
        return "partclone.fat"
    if fs in ("ext4", "ext3", "ext2"):
        return "partclone.ext4"
    if fs == "btrfs":
        return "partclone.btrfs"
    if fs == "xfs":
        return "partclone.xfs"      # #3415
    return "partclone.dd"
