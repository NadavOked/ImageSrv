# diskbusy.sh -- #2233: "is this disk in use?" asked by the write gates of the clone path. POSIX sh (busybox ash).
#
# The toolbox's wipe tools already refuse a disk that is mounted, swap or held (tools_disk.sh _tools_disk_in_use:
# /proc/mounts, /proc/swaps, holders of md/dm/LVM). The same reading, one place, is asked here by the gates that stand
# right before a write: disk_fits (a restore, a local clone, a USB clone -- all three call it) and write_check (its test
# writes). A source that could not be read is "not checked" and the drawer is not written (principle 5).

disk_busy_gate() {
    # $1 = disk (sdb). 0 = free. Otherwise the target is failed by name -- nothing was written -- and 1.
    # The reading is not there at all = "not checked": the same refusal, never a pass.
    _db_rc=0
    if command -v _tools_disk_in_use > /dev/null 2>&1; then _db_why=$(_tools_disk_in_use "$1") || _db_rc=$?
    else _db_why="הקריאה אינה זמינה"; _db_rc=2; fi
    case "$_db_rc" in
        0) return 0 ;;
        1) target_set "$1" failed "הדיסק בשימוש: $_db_why — לא נכתב" ;;
        *) target_set "$1" failed "לא הצלחנו לבדוק אם הדיסק בשימוש: $_db_why — לא נכתב" ;;
    esac
    return 1
}
