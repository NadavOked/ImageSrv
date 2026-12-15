# drawerhold.sh -- a cloner whose LAST live drawer was pulled waits for it, for a while (#3140).
# POSIX sh (busybox ash).
#
# VM lab 14/11 (room_75941455, MC4): one drawer failed the write check and the other, the last, was pulled and
# pushed back 22 seconds later. The machine left the round 10 seconds after the pull -- chunkrecv.sh found no
# drawer alive and returned -- and the drawer came back to nobody: its completion (#3112, drawerback.sh) never ran.
# A cloner with a second live drawer saw the same pull and the same return end whole. Whether a pulled drawer was
# forgiven depended on the drawer NEXT to it.
#
# Now, when no drawer is alive and one was PULLED (`pulled`, verdict.sh -- the one failure that can undo itself: not a
# write error, not a disk that is not the one chosen, not a completion that already failed), the machine stays in the
# round for DRAWER_HOLD_S. The ceiling is the server's: lost_wait_seconds, applied as every wait of timing.sh -- the
# server says how long it waits for a machine, as for one that went silent. Meanwhile:
#
#   - the server is told once, as at the end of any pass, that every target here is failed. The wave does not wait for
#     a machine with nothing more to say, and does not call it silent either;
#   - the watchdog is fed and the close of the round is heard, as in every wait of chunkrecv.sh;
#   - drawerback.sh looks for the drawer by its serial, every CHUNK_ASK_POLL_S. Found, it completes in the
#     BACKGROUND, as in #3112. There is no neighbour to carry the stream, so the machine waits here for that
#     completion to end -- and joins the next partition level with the round, like any drawer (drawer_back before).
#
# Not back in time, or back as another disk: the machine fails as it did before -- by the ceiling now, and by name.

_dh_pulled() {   # $@ = disks. 0 = one is out because it was PULLED, and drawer_back may still find it (the same tests as _db_found)
    for _dh_p in "$@"; do
        _dh_t="$RUN_DIR/targets/$_dh_p"
        [ "$(cat "$_dh_t/state" 2>/dev/null)" = failed ] && [ -f "$_dh_t/pulled" ] || continue
        [ ! -f "$_dh_t/foreign" ] && [ ! -f "$_dh_t/back_failed" ] || continue
        _dh_k=$(cat "$_dh_t/bound" 2>/dev/null) || continue
        _dh_k=${_dh_k%|*}
        case "$_dh_k" in '|'*|*'|') continue ;; esac   # no serial or no size: nothing to know it by
        return 0
    done
    return 1
}

_dh_mark() {   # $1 = disk: what its completion has done so far -- the plan position and the sectors the kernel counts written. Same text = no progress
    printf '%s/%s' "$(cat "$RUN_DIR/targets/$1/counter.index" 2>/dev/null)" "$(awk '{ print $7 }' "$SYSROOT/sys/block/$1/stat" 2>/dev/null)"
}

# #4641 (F5): the wait of drawer_back (drawerback.sh) for the completions in the background had no clock: it ended when they ended, or the
# server closed the round -- and a completion stuck on a disk is neither. The clock measures NO PROGRESS, not the total (waits.sh,
# wait_progress: a slow disk goes on, a stuck one does not): DRAWER_FILL_STALL_S with no change in what _dh_mark says of any disk waited
# for (the plan position and the sectors the kernel counts written). NOT the files of back.<d>: chunkwatch rewrites dmesg.chunkwatch
# there every few seconds, so a writer stopped with `kill -STOP` looked alive for ever (measured 12/12, lab-A). Past it, or when the round
# closed, the completion is stopped and fails BY NAME.
_dh_marks() { _dw_n=""; for _dw_d in "$@"; do _dw_n="$_dw_n $(_dh_mark "$_dw_d")"; done; }

_dh_clock() { _dh_marks "$@"; _dw_m=$_dw_n; _dw_t0=$(date +%s); }   # $@ = the disks waited for: the clock starts with what they have done so far

_dh_stuck() {   # $@ = the disks waited for. 0 = stop waiting (_dw_why says why); 1 = go on
    _dw_why=""; round_closed && { _dw_why="השרת סגר את הסבב לפני שההשלמה של המגירה הסתיימה"; return 0; }
    _dh_marks "$@"
    if [ "$_dw_n" != "$_dw_m" ]; then _dw_m=$_dw_n; _dw_t0=$(date +%s); return 1; fi
    [ $(( $(date +%s) - _dw_t0 )) -ge "${DRAWER_FILL_STALL_S:-$((WAIT_DRAWER_S + WAIT_STREAM_STALL_S))}" ] || return 1
    _dw_why="ההשלמה של המגירה לא התקדמה ${DRAWER_FILL_STALL_S:-$((WAIT_DRAWER_S + WAIT_STREAM_STALL_S))} שניות"
}

_dh_abandon() {   # $@ = disks: each completion still on is stopped (its writer too) and its drawer fails by name, once -- _dw_why
    for _da_d in "$@"; do
        [ -f "$RUN_DIR/targets/$_da_d/catchup" ] && [ ! -f "$RUN_DIR/targets/$_da_d/late" ] || continue
        drawer_catchup_stop "$_da_d"; : > "$RUN_DIR/targets/$_da_d/back_failed"
        fail_written_target "$_da_d" "המגירה חזרה, ו$_dw_why"
    done
}

_dh_finish() {   # $@ = disks: waits for each completion in the background to end (not for it to be read, only for its process)
    # #3660 (F6 of #4641): the wait had no clock. A completion that hangs (a fetch with no byte, a neighbour that went quiet)
    # held the machine here for ever -- with the watchdog fed by this very loop. Now it has the drain ceiling of the drawer
    # (WAIT_DRAWER_S, the brain's, K-WAIT) **without progress**: a completion that moves is not cut, however long it takes.
    # At the ceiling it is stopped (drawer_catchup_stop), not tried again (`back_failed`), and failed by name.
    for _dh_f in "$@"; do
        read -r _dh_pid _ 2>/dev/null < "$RUN_DIR/targets/$_dh_f/catchup" || continue
        _dh_m=$(_dh_mark "$_dh_f"); _dh_at=$(date +%s)
        while kill -0 "$_dh_pid" 2>/dev/null; do
            _chunk_beat; round_closed && return 1
            _dh_n=$(_dh_mark "$_dh_f")
            if [ "$_dh_n" != "$_dh_m" ]; then _dh_m=$_dh_n; _dh_at=$(date +%s)
            elif [ $(( $(date +%s) - _dh_at )) -ge "${WAIT_DRAWER_S:-300}" ]; then
                log "$_dh_f: its completion in the background made no progress in ${WAIT_DRAWER_S:-300}s -- stopped, and the drawer fails by name (#3660)"
                drawer_catchup_stop "$_dh_f"; : > "$RUN_DIR/targets/$_dh_f/back_failed"
                fail_written_target "$_dh_f" "המגירה חזרה, וההשלמה שלה לא התקדמה ${WAIT_DRAWER_S:-300} שניות"
                break
            fi
            sleep 1
        done
    done
    return 0
}

drawer_hold() {   # $1 = partition index, $2 = pass, $3 = server, $4 = image, $5.. = the round's disks (every one out).
    # 0 = a drawer is back and was completed here: _disks is the round's list. 1 = nothing to wait for, or nothing came back in time
    _dh_idx="$1"; _dh_pass="$2"; _dh_srv="$3"; _dh_img="$4"; shift 4
    [ "${STREAM_MODE:-}" = chunk ] && _dh_pulled "$@" || return 1
    _dh_list="$*"; _dh_max="${DRAWER_HOLD_S:-180}"
    log "partition $_dh_idx: no drawer is left and one was pulled -- the machine stays in the round up to ${_dh_max}s for it"
    if _chunk_tell ended "$_dh_pass" "$_dh_idx" "$@"; then
        [ "$(json_get "$CHUNK_DIR/answer.json" ".action")" != closed ] || return 1   # the round is over: nothing to wait for
    else
        log "WARNING: the server did not take the failed targets of partition $_dh_idx -- waiting for the drawer all the same"
    fi
    _dh_t0=$(date +%s)
    while :; do
        _chunk_beat
        round_closed && return 1
        # shellcheck disable=SC2086 # a word list; drawer_back leaves the list with a renamed drawer in _disks
        if drawer_back in "$_dh_idx" "$_dh_srv" "$_dh_img" $_dh_list; then _dh_list="$_disks"; fi
        if _any_alive "$_dh_list"; then
            # shellcheck disable=SC2086
            _dh_finish $_dh_list || return 1
            if ! _any_alive "$_dh_list"; then   # its completion failed -- by name, and not tried again; unless it was PULLED again (#4651)
                # shellcheck disable=SC2086
                _dh_pulled $_dh_list || return 1   # (a spent drawer is `back_failed` by now: drawerback.sh's _db_again)
                log "partition $_dh_idx: the drawer was pulled again while it completed -- a new window of up to ${_dh_max}s for its next return (#4651)"
                _dh_t0=$(date +%s); continue
            fi
            log "partition $_dh_idx: a pulled drawer is back and completed -- the machine is in the round again"
            return 0
        fi
        # shellcheck disable=SC2086
        _dh_pulled $_dh_list || { log "partition $_dh_idx: no pulled drawer that can come back is left"; return 1; }
        [ $(( $(date +%s) - _dh_t0 )) -lt "$_dh_max" ] || { log "partition $_dh_idx: no drawer came back in ${_dh_max}s -- the machine leaves the round"; return 1; }
        sleep "$CHUNK_ASK_POLL_S"
    done
}
