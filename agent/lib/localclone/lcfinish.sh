# lcfinish.sh -- #5228: lc_finish and _lc_wait_stream, moved out of lccopy.sh (300-line wall) with no change. POSIX sh (busybox ash).

lc_finish() {
    # $1 = manifest, $2.. = targets. The table read back, the data read back
    # against the source (#1805), then the grown filesystem follows its
    # partition (finish_grow, best-effort as in a round).
    _lf_m="$1"; shift; [ "$#" -gt 0 ] || return 0   # #2032: the lanes verified theirs already
    for _lf_t in "$@"; do
        [ "$(cat "$RUN_DIR/targets/$_lf_t/state")" = failed ] && continue
        target_set "$_lf_t" verifying
        lc_table_check "$_lf_t" "$_lf_m" \
            || fail_written_target "$_lf_t" "טבלת המחיצות שנקראה בחזרה מהיעד אינה זהה למקור: $LC_ERROR"
    done
    readback_local "$_lf_m" "$(cat "$LC/run/src" 2>/dev/null)" "$@"   # one that fails fails alone
    [ "$?" -ne 127 ] || _fail_alive "$*" "האימות אחרי הכתיבה לא רץ — readback.sh לא נטען"   # missing is not "verified"
    for _lf_t in "$@"; do   # #1798: a failed read-back keeps the mark; the source's names replace it only after the grow
        [ "$(cat "$RUN_DIR/targets/$_lf_t/state")" = failed ] && continue; assert_target "$_lf_t" || continue   # #2429: the copy's own writes
        lc_unhibernate_target "$_lf_t" "$_lf_m"; _lf_u=$?   # #2009: on the copy, before its grow; 1 = failed by name
        [ "$_lf_u" = 0 ] || { [ "$_lf_u" = 1 ] || fail_written_target "$_lf_t" "מצב ההשהיה של Windows בעותק לא נבדק (rc=$_lf_u)"; continue; }
        lc_raw_nogrow "$_lf_t" "$_lf_m"; finish_grow "$_lf_t" "$LC/run/entries" "$_lf_m" || continue
        [ "$(cat "$RUN_DIR/targets/$_lf_t/state")" != "done" ] || lc_ntfs_note "$_lf_t" "$_lf_m"   # #2009: orange, not green
        _lf_n=$(lc_raw_note "$_lf_t" "$_lf_m"); _lf_e=$(cat "$RUN_DIR/targets/$_lf_t/error" 2>/dev/null)   # #2017: orange, why raw
        [ -z "$_lf_n" ] || target_set "$_lf_t" "done" "$_lf_n${_lf_e:+ · $_lf_e}"
    done
}

_lc_wait_stream() {
    # $1 = pid of the stream, $2 = its counter file. Watches the source counter: a slow disk delays,
    # a stopped stream ends here. A stop request (Esc → "עצור") ends the
    # source reader; everything downstream then sees EOF. 2 = stopped,
    # 1 = stalled, 0 = the stream ended by itself.
    _lw_seen=""; _lw_still=0; _lw_rc=0
    while kill -0 "$1" 2>/dev/null; do
        if command -v watchdog_beat >/dev/null 2>&1; then watchdog_beat; fi
        _nap "$1"   # 18/10: a second at most, and back the moment the stream ends (was sleep 1)
        if [ -f "$LC/stop.req" ] && [ "$_lw_rc" = 0 ]; then
            log "local clone: stop requested -- ending the source reader"
            kill "$(cat "${LC_LANE:-$LC/run}/src.pid" 2>/dev/null)" 2>/dev/null; _lw_rc=2
        fi
        _lw_now=$(_last_number "$2")
        if [ "$_lw_now" != "$_lw_seen" ]; then _lw_seen=$_lw_now; _lw_still=0; continue; fi
        _lw_still=$((_lw_still + 1))
        if [ "$_lw_still" -ge "${LC_STALL_S:-${DISK_STALL_S:-120}}" ] && [ "$_lw_rc" = 0 ]; then
            log "local clone: no progress for ${LC_STALL_S:-${DISK_STALL_S:-120}} s -- ending the source reader"
            kill "$(cat "${LC_LANE:-$LC/run}/src.pid" 2>/dev/null)" 2>/dev/null; _lw_rc=1
        fi
    done
    wait_pid "$1" "$WAIT_HELPER_S" "הזרם של המחיצה"
    return "$_lw_rc"
}
