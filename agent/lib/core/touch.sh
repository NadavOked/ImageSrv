# touch.sh -- the touch map's measurement (#3118): one line per touched thing, with a value.
# POSIX sh (busybox ash). Sourced by common.sh and by init, so it is there wherever log() is.
#
#   [HH:MM:SS] touch <ID>: rc=<n> ms=<n>[ <note>]
#
# <ID> is the touch map's id (B-DSK-16 ...), optionally `.<what>` after it, so
# `grep 'touch B-'` on agent.log is the whole list. ms is the /proc/uptime delta -- the clock
# the other measurements here use (#2852: `date` can be stepped mid-run), 10 ms resolution.
# A clock that cannot be read, or runs backwards, is `ms=unknown` and never 0: "not measured"
# is not "instant" (principle 5).
# The line goes to the agent log only: it is evidence for the tail the server keeps, not a
# console message -- and a caller's `>> "$LOG_FILE" 2>&1` on a touch_run line must not duplicate it.
# Not re-entrant (POSIX sh has no `local`): a touch_run whose command itself calls touch_run reports the
# inner one's start time. No site nests them.
#
#   touch_run <ID> <command...>   run it exactly as written, log rc+ms, return its rc
#   touch_begin / touch_end <ID> <rc> [note...]   for a flow that is not one command
#   touch_lap_reset / touch_lap_begin / touch_lap_end <rc> / touch_lap_say <ID>
#       a repeated call (a periodic fsync): ONE line at the end -- calls, failed, ms_total,
#       ms_max, unmeasured -- not one line per call

touch_clock() {
    # sets _tm to ms since boot, or empty
    _tm=
    IFS=' .' read -r _tc_s _tc_c _ 2>/dev/null < "${SYSROOT:-}/proc/uptime" || return 0   # 2>/dev/null FIRST: a failed open reports before later redirects apply
    case "$_tc_s$_tc_c" in ''|*[!0-9]*) return 0 ;; esac
    _tm=$((_tc_s * 1000 + 1${_tc_c} * 10 - 1000))
}

_touch_line() {
    _tl_ts=$(date -u +%H:%M:%S 2>/dev/null || echo "--:--:--")
    { echo "[$_tl_ts] touch $*" >> "${LOG_FILE:-${RUN_DIR:-/run/imagesrv}/agent.log}"; } 2>/dev/null   # #5469: the group, so a failed open stays quiet (a redirect on the command reports before a later 2> applies)
}

_touch_emit() {
    # $1 id, $2 rc, $3 start ms (may be empty), rest = note
    _te_id=$1; _te_rc=$2; _te_t0=$3; shift 3
    touch_clock
    if [ -n "$_te_t0" ] && [ -n "$_tm" ] && [ "$_tm" -ge "$_te_t0" ]; then _te_ms=$((_tm - _te_t0)); else _te_ms=unknown; fi
    _touch_line "$_te_id: rc=$_te_rc ms=$_te_ms${*:+ $*}"
}

touch_run() {
    _tr_id=$1; shift
    touch_clock; _tr_t0=$_tm
    "$@" && _tr_rc=0 || _tr_rc=$?
    _touch_emit "$_tr_id" "$_tr_rc" "$_tr_t0"
    return "$_tr_rc"
}

touch_begin() { touch_clock; TOUCH_T0=$_tm; }

touch_end() {
    _tn_id=$1; _tn_rc=$2; shift 2
    _touch_emit "$_tn_id" "$_tn_rc" "${TOUCH_T0:-}" "$@"
    TOUCH_T0=
}

touch_lap_reset() { TOUCH_N=0; TOUCH_BAD=0; TOUCH_SUM=0; TOUCH_MAX=0; TOUCH_UNK=0; }

touch_lap_begin() { touch_clock; _tp_t0=$_tm; }

touch_lap_end() {
    # $1 = the lapped command's rc. A lap whose clock cannot be read is unmeasured, not 0 ms.
    touch_clock
    TOUCH_N=$((TOUCH_N + 1)); [ "$1" = 0 ] || TOUCH_BAD=$((TOUCH_BAD + 1))
    if [ -n "$_tp_t0" ] && [ -n "$_tm" ] && [ "$_tm" -ge "$_tp_t0" ]; then
        _tp_ms=$((_tm - _tp_t0)); TOUCH_SUM=$((TOUCH_SUM + _tp_ms)); [ "$_tp_ms" -le "$TOUCH_MAX" ] || TOUCH_MAX=$_tp_ms
    else TOUCH_UNK=$((TOUCH_UNK + 1)); fi
}

touch_lap_say() {
    _touch_line "$1: calls=$TOUCH_N failed=$TOUCH_BAD ms_total=$TOUCH_SUM ms_max=$TOUCH_MAX unmeasured=$TOUCH_UNK"
}
