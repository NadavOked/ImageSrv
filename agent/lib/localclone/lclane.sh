# lclane.sh -- #2032: a local clone whose targets each read the source on their own.
# POSIX sh (busybox ash).
#
# The shared stream (lccopy.sh) reads the source once and fans it out: the slowest
# target sets the pace for all of them (an SSD that takes 240MB/s beside a HDD that
# takes 100MB/s: both at 100). When the source cannot seek (rotational=0: SSD, NVMe)
# more readers cost nothing, and each target gets a reader of its own -- a "lane":
# its own partclone -c, its own fanout and its own run files in $LC/run/lane.<target>/
# (LC_LANE says where; lc_stream and lc_stream_any read it). A lane ends when its
# target has the whole disk, and the parent verifies it then (lc_finish, one lane at a
# time, the others still copying): the fast drawer turns green while the slow one goes on.
#
# A rotational source -- or one whose kind could not be read -- keeps the shared stream:
# several readers on a HDD jump the head and slow everyone (owner 22/10). The choice is
# automatic and logged. LC_READERS=shared|each forces it, for measuring (#2032 B).

LC_READERS="${LC_READERS:-auto}"
LC_LANE_POLL_S="${LC_LANE_POLL_S:-1}"

_lc_lanes_note() {
    # $1 = why. The record of how the source is read ($LC/run/stream, lc_stream_note's file) says "lanes" when each
    # target reads it on its own -- the metal measurement (#2032 B) reads this file to know which run it is looking at.
    printf 'lanes|%s
' "$1" > "$LC/run/stream" 2>/dev/null || log "local clone stream: $LC/run/stream not written"
}

lc_readers() {
    # $1 = source disk, $2 = live targets. Sets LC_MODE (each|shared): positive evidence
    # for "each" only -- a kind that was not read is not "an SSD" (principle 5).
    LC_MODE=shared
    _ly_rot=$(cat "$SYSROOT/sys/block/$1/queue/rotational" 2>/dev/null)
    if [ "${LC_EXP_DIRECT:-0}" = 1 ]; then log "local clone: a measurement run -- the shared stream"; return 0; fi
    if [ "$2" -lt 2 ]; then return 0; fi   # one target: nothing to separate
    case "$LC_READERS" in
        shared) log "local clone: LC_READERS=shared -- one shared stream"; return 0 ;;
        each) log "local clone: LC_READERS=each -- each target reads the source on its own (source rotational=${_ly_rot:-unreadable})"; LC_MODE=each
              _lc_lanes_note "source $1: LC_READERS=each forced, rotational=${_ly_rot:-unreadable} -- each of the $2 targets reads it on its own"; return 0 ;;
    esac
    case "$_ly_rot" in
        0) log "local clone: source $1 is not rotational -- each of the $2 targets reads it on its own (#2032)"; LC_MODE=each
           _lc_lanes_note "source $1 is not mechanical (rotational=0) -- each of the $2 targets reads it on its own" ;;
        1) log "local clone: source $1 is rotational -- one shared stream: readers on a HDD jump the head and slow each other (#2032)" ;;
        *) log "local clone: the kind of source $1 was not read (rotational=${_ly_rot:-unreadable}) -- one shared stream (#2032)" ;;
    esac
}

lc_copy_dispatch() {
    # $@ = targets; _lk_m, _lk_src from lc_copy. 0 = every partition was streamed,
    # 1 = no target left, 2 = stopped -- as lc_copy.
    _ly_n=0; LC_LANES=1   # the buffer budget of lc_stream divides by this: lanes set it, nobody else may inherit it
    for _ly_t in "$@"; do [ "$(cat "$RUN_DIR/targets/$_ly_t/state" 2>/dev/null)" = failed ] || _ly_n=$((_ly_n + 1)); done
    lc_readers "$_lk_src" "$_ly_n"
    if [ "$LC_MODE" = each ]; then lc_lanes "$_ly_n" "$@"; else _lc_copy_parts "$@"; fi
}

lc_lanes() {
    # $1 = how many lanes, $2.. = targets. A lane is the whole partition loop for one
    # target, in the background; a lane's last word is its lane.rc (written last, by mv).
    LC_LANES=$1; shift; _ly_left=""; rm -f "$LC/run/lanes" "$LC/run/finished"
    for _ly_t in "$@"; do
        [ "$(cat "$RUN_DIR/targets/$_ly_t/state" 2>/dev/null)" = failed ] && continue
        _ly_d="$LC/run/lane.$_ly_t"; rm -rf "$_ly_d"
        # its own copy of the plan: a raw mark (lcraw.sh) is this target's, not its neighbour's
        { mkdir -p "$_ly_d" && cp "$_lk_m" "$_ly_d/manifest.json"; } || { fail_written_target "$_ly_t" "תיקיית העבודה של היעד לא נוצרה — לא נכתב"; continue; }
        echo "$_ly_t" >> "$LC/run/lanes"
        ( LC_LANE=$_ly_d; PREP_TAG=".$_ly_t"; LC_LANE_PEERS=$*; _lc_copy_parts "$_ly_t"; echo "$?" > "$_ly_d/lane.rc.tmp" && mv "$_ly_d/lane.rc.tmp" "$_ly_d/lane.rc" ) &
        _ly_left="$_ly_left $_ly_t:$!"
    done
    _ly_any=1; _ly_stop=0
    while [ -n "$_ly_left" ]; do
        if command -v watchdog_beat >/dev/null 2>&1; then watchdog_beat; fi
        _ly_next=""
        for _ly_e in $_ly_left; do
            _ly_t=${_ly_e%%:*}; _ly_d="$LC/run/lane.$_ly_t"; _ly_alive=0
            _lc_lane_alive "${_ly_e#*:}" && _ly_alive=1   # before the file: a lane that ended has written it
            if [ -f "$_ly_d/lane.rc" ]; then
                _ly_rc=$(cat "$_ly_d/lane.rc"); wait_pid "${_ly_e#*:}" "$WAIT_HELPER_S" "local clone lane $_ly_t" || :   # it has written its word: this only reaps it
                case "$_ly_rc" in
                    0) _ly_any=0; lc_lane_finish "$_ly_t" || _ly_stop=1 ;;
                    2) _ly_stop=1 ;;
                    1) echo "$_ly_t" >> "$LC/run/finished" ;;   # no target left on this lane: nothing to verify
                    *) fail_written_target "$_ly_t" "הזרם של היעד הסתיים בקוד לא מוכר (${_ly_rc:-ריק})"; echo "$_ly_t" >> "$LC/run/finished" ;;
                esac
            elif [ "$_ly_alive" = 1 ]; then _ly_next="$_ly_next $_ly_e"
            else
                wait_pid "${_ly_e#*:}" "$WAIT_HELPER_S" "local clone lane $_ly_t" || :   # gone or a zombie: reaps it at once
                log "local clone: the lane of $_ly_t ended without a word"
                _lc_lane_stop "$_ly_t" "$_ly_d"   # first: what it left may still write, and the failed mark wipes the table under it
                fail_written_target "$_ly_t" "הזרם של היעד נעלם בלי דיווח — אין ראיה שנכתב"; echo "$_ly_t" >> "$LC/run/finished"
            fi
        done
        _ly_left=$_ly_next; [ -z "$_ly_left" ] || sleep "$LC_LANE_POLL_S"
    done
    LC_LANES=1
    if [ "$_ly_stop" = 1 ]; then return 2; fi
    return "$_ly_any"
}

_lc_lane_stop() {
    # $1 = target, $2 = its lane dir. A lane that ended without a word left its children running (no job
    # control: killing the lane reaches none of them). The pids it wrote, and only while its partition was
    # in flight (cur) -- an old pid may be anyone's now: the source reader and the relay's reader end, every
    # stage after them reads EOF and ends, both fifos are released (no reader stays blocked in open), and
    # the writer is waited for -- to a ceiling (wait_pid kills it there), never for ever.
    case "$(cat "$2/cur" 2>/dev/null)" in *'|copy') ;; *) return 0 ;; esac
    _lz_d="$RUN_DIR/targets/$1"
    for _lz_f in "$2/src.pid" "$_lz_d/reader.pid"; do
        _lz_p=$(cat "$_lz_f" 2>/dev/null); case "$_lz_p" in ''|*[!0-9]*) continue ;; esac
        kill "$_lz_p" 2>/dev/null || :
    done
    for _lz_f in feed relay; do [ ! -p "$_lz_d/$_lz_f" ] || unblock_fifo "$_lz_d/$_lz_f"; done
    _lz_p=$(cat "$_lz_d/pipeline.pid" 2>/dev/null); case "$_lz_p" in ''|*[!0-9]*) return 0 ;; esac
    wait_pid "$_lz_p" "${LC_LANE_STOP_S:-$WAIT_HELPER_S}" "local clone: the writer of $1" || :
}

_lc_lane_alive() {
    # $1 = a lane's pid. A lane that was killed (the OOM killer, say) is a zombie until it is waited for, and kill -0
    # says yes to a zombie: without this the parent would wait for ever for a word that never comes.
    kill -0 "$1" 2>/dev/null || return 1
    grep -q '^State:.Z' "/proc/$1/status" 2>/dev/null && return 1   # a zombie is not alive; no /proc entry (grep rc 2) is not a zombie
    return 0
}

lc_lane_finish() {
    # $1 = target whose lane copied every partition: verified now (the table, the read-back
    # against the source, the grow) while the other lanes copy; lanes are taken one by one.
    # A stop that came meanwhile: 2, and the target is failed -- a stopped copy is unusable (lccopy.sh), and
    # lc_lanes then says 2, so lc_run does not verify and grow it afterwards.
    if [ -f "$LC/stop.req" ]; then
        fail_written_target "$1" "השיכפול נעצר לפני האימות — היעד אינו שמיש"; echo "$1" >> "$LC/run/finished"; return 2
    fi
    lc_finish "$LC/run/lane.$1/manifest.json" "$1"; echo "$1" >> "$LC/run/finished"   # the lane's own plan: its raw marks
}

lc_unfinished() {
    # $@ = targets. The ones a lane did not already verify (or all, when there were no lanes).
    for _ly_t in "$@"; do grep -qx "$_ly_t" "$LC/run/finished" 2>/dev/null || printf '%s ' "$_ly_t"; done
}

lc_rescue_ask() {
    # $1 = source, $2 = idx. lcraw.sh's question, asked once per partition: lanes meet the
    # same bad sector together and the screen holds one question at a time. The first lane
    # asks; the others wait for its answer and take it. No answer in time = "" (the caller's
    # own rule: continue by itself).
    if [ -z "${LC_LANE:-}" ]; then _lc_rescue_ask_now "$@"; return; fi
    _ly_a="$LC/run/badsect.$2.answer"; _ly_w=0
    until mkdir "$LC/run/badsect.lock" 2>/dev/null; do
        [ ! -f "$_ly_a" ] || { cat "$_ly_a"; return 0; }
        _ly_w=$((_ly_w + 1)); [ "$_ly_w" -le $((LC_RESCUE_ASK_S + 60)) ] || return 0
        sleep 1
    done
    if [ -f "$_ly_a" ]; then cat "$_ly_a"; else _ly_r=$(_lc_rescue_ask_now "$@"); printf '%s\n' "$_ly_r" > "$_ly_a"; printf '%s\n' "$_ly_r"; fi
    rmdir "$LC/run/badsect.lock" 2>/dev/null
}
