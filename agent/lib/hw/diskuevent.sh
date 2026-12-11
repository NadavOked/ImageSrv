# diskuevent.sh -- kernel-driven drawer inventory refresh (#1971).
# POSIX sh (busybox ash).

disk_uevent_start() {
    [ "$D_ROLE" = cloner ] || return 0
    [ -n "${_disk_uevent_pid:-}" ] && kill -0 "$_disk_uevent_pid" 2>/dev/null && return 0
    # #3127 (B-SYS-12): when the listener ends, one line says how long it lived and how it ended (the next call restarts it)
    ( bg_detach_fds; touch_run B-SYS-12.uevent imagesrv-uevent "$GUI_DIR/disk-event" ) >> "$LOG_FILE" 2>&1 &
    _disk_uevent_pid=$!
}
