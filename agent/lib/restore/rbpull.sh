# rbpull.sh -- #4687: a drawer PULLED as the read-back begins, and back before the ceiling, is read back again.
# POSIX sh (busybox ash).
#
# VM lab s10 (02/12, 03/12): the drive is pulled when the read-back starts and pushed back 3 or 10 seconds later. The
# read-back fails on the spot (the flush is refused: "no evidence the disk kept what was written") -- right, principle 4 --
# and nobody looked for the disk again: drawer_back (drawerback.sh) looks at the round's fixed points and its last one,
# `all`, is BEFORE the read-back; drawer_hold (#3140) is a pass's. The disk came back, the machine had already said failed,
# and the round ended with no room_done. A drawer pulled in the middle of the write was forgiven (D25, #3064); one pulled a
# few seconds later, with every byte already written, was not.
#
# rb_pull_again, called by drawers.sh right after readback_drawers, with the drawers the read-back BEGAN with:
#   1. the ones that failed in it and whose disk LEFT -- its node is gone from sysfs, or another disk is under its name
#      (the evidence drawer_left_mark takes, drawerplug.sh) -- are marked `pulled`. A disk that still answers under its name
#      failed its read-back for a reason of its own: nothing is waited for, it stays failed by the read-back's words;
#   2. the machine stays in the round up to DRAWER_HOLD_S -- the server's lost_wait, as in drawerhold.sh -- and looks for them
#      by serial and size (drawer_back all). A drawer found is bound again and has nothing to complete: it ended every partition;
#   3. the ones that are back are read back, alone and in FULL whatever the round's mode is (the kernel dropped writes with the
#      node: a sample would not vouch for them) -- the others keep the verdict they have -- and judged as any drawer is: a
#      second failure is final. Not back in time, or back as another disk (another serial: not taken): it stays failed.

_rp_mark() {   # $1 = target. 0 = it failed (in the read-back) and its disk has left the system: marked `pulled`
    _rp_t="$RUN_DIR/targets/$1"
    [ "$(cat "$_rp_t/state" 2> /dev/null)" = failed ] && [ ! -f "$_rp_t/pulled" ] || return 1
    [ ! -f "$_rp_t/foreign" ] && [ ! -f "$_rp_t/back_failed" ] && [ -f "$_rp_t/bound" ] || return 1
    if [ -e "$SYSROOT/sys/block/$1" ]; then
        _rp_s=$(disk_serial "$1"); [ -n "$_rp_s" ] && [ "$_rp_s" != "$(target_bound_serial "$1")" ] || return 1
    else   # the flush's `dd of=` makes a plain file where the node was (lab s10: blockdev "Inappropriate ioctl"): never a node, and not the disk's
        [ ! -f "$DEVROOT/$1" ] || rm -f "$DEVROOT/$1"
    fi
    : > "$_rp_t/pulled"
    log "$1: failed in the read-back, and its disk has left the system -- pulled, and waited for (#4687)"
}

_rp_pending() {   # $@ = the targets marked. 0 = one still waits for its disk (drawer_waits): not back, not another disk, not failed on its return
    for _rp_p in "$@"; do drawer_waits "$_rp_p" && return 0; done
    return 1
}

rb_pull_again() {   # $1 = manifest, $2 = server, $3 = image, $4.. = the disks the read-back began with; the round's list is _disks (drawers.sh)
    # 0 = a drawer that was pulled in the read-back is back and was read back again. 1 = none was pulled, or none came back in time
    _rp_m=$1; _rp_srv=$2; _rp_img=$3; shift 3
    [ "${STREAM_MODE:-}" = chunk ] || return 1
    _rp_marked=""; for _rp_d in "$@"; do if _rp_mark "$_rp_d"; then _rp_marked="$_rp_marked $_rp_d"; fi; done
    [ -n "$_rp_marked" ] || return 1
    _rp_max="${DRAWER_HOLD_S:-180}"; _rp_t0=$(date +%s)
    log "readback:${_rp_marked} pulled while it was read -- the machine stays in the round up to ${_rp_max}s for it"
    while :; do
        _chunk_beat
        round_closed && return 1
        # shellcheck disable=SC2086 # a word list; drawer_back leaves the list with a renamed drawer in _disks
        drawer_back all "" "$_rp_srv" "$_rp_img" $_disks
        # shellcheck disable=SC2086
        _rp_pending $_rp_marked || break
        [ $(( $(date +%s) - _rp_t0 )) -lt "$_rp_max" ] || { log "readback: not back in ${_rp_max}s -- it stays failed"; break; }
        sleep "$CHUNK_ASK_POLL_S"
    done
    _rp_back=""   # a drawer joined by drawer_back is `writing`; every other one of the round is `verifying` (or out)
    for _rp_d in $_disks; do [ "$(cat "$RUN_DIR/targets/$_rp_d/state" 2> /dev/null)" != writing ] || _rp_back="$_rp_back $_rp_d"; done
    [ -n "$_rp_back" ] || return 1
    log "readback:${_rp_back} back after the pull -- read back again, every chunk"
    # a sample proves nothing about writes the kernel dropped with the node: the manifest says `full` for this pass. Not made = the
    # manifest itself, and readback_drawers fails the drawers by its own words if it cannot be read (principle 5)
    mkdir -p "$RUN_DIR/readback"; _rp_full="$RUN_DIR/readback/manifest.full.json"
    if jq '.readback_mode = "full"' "$_rp_m" > "$_rp_full" 2>> "$LOG_FILE" && [ -s "$_rp_full" ]; then _rp_m=$_rp_full; fi
    stage_at "$_rp_back" readback 2> /dev/null
    # shellcheck disable=SC2086
    RB_SERVER=$_rp_srv RB_IMAGE=$_rp_img readback_drawers "$_rp_m" $_rp_back
    return 0
}
