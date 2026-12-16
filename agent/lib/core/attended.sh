# attended.sh -- hello while the agent waits for a person (#906).
#
# A question on the screen (a drawer's RAID/split question, the end of a
# capture...) blocks until the operator answers. Nothing else sends hello
# in that time: `last_seen` freezes, the console draws the machine as not
# seen, and the monitor -- the one thing the operator needs to read the question from his desk -- is refused
# (403) past ONLINE_SECONDS. Measured 16/09 on cloner 2.
#
# The wait itself is not shortened (Nadav: cloning is always with a person).
# The machine only keeps saying, at the hold beat's rate, "I am here, and I
# am waiting for you: <question>" -- interfaces.md section 2, `waiting_for`
# and `prompt`. A hello without the fields clears the prompt on the server.
#
# POSIX sh (busybox ash): no `read -t`, no job control. The beat is a
# background subshell started before the wait and killed after it. Its
# only children are `curl` (bounded by HTTP_TIMEOUT) and `sleep`; there is
# no stream under it to orphan. Every descriptor of the subshell goes to
# /dev/null: the caller runs inside `$( )`, and an inherited stdout would
# keep that capture open until the last `sleep` ended.

#: Same rate as HOLD_BEAT_S -- the other wait-for-a-person -- and never
#: faster than the idle poll ladder's first rung (poll.sh).
ATTENDED_BEAT_S="${ATTENDED_BEAT_S:-10}"

attended_hello() {
    # $1 = the question on the screen ("" = plain heartbeat, as hold_beat
    # always sent). Non-joining, like hold_beat: a waiting machine does not
    # ask into a wave. The answer is discarded -- the main loop's
    # response.json must not change under a running task.
    [ -z "${GAP_TRACE:-}" ] || log "gap: attended_hello build begin" >&2   # #3524: smartgate.sh sets it for the one hello between confirmed and writing
    _ah_body=$(build_hello false) || return 1
    [ -z "${GAP_TRACE:-}" ] || log "gap: attended_hello build end bg: probe=$([ -e "$RUN_DIR/probe.json.running" ] && echo running || echo -) netprobe=$([ -s "$RUN_DIR/netprobe.json" ] && echo cached || echo none)" >&2
    if [ -n "${1:-}" ]; then
        _ah_body="${_ah_body%\}},\"waiting_for\":\"operator\",\"prompt\":\"$(json_escape "$1")\"}"
    fi
    # #1367 (Nadav 14/10): a local copy writing on this machine is said, so the
    # console warns before a power-off that would leave the targets broken.
    if [ -f "${LC:-/nonexistent}/screen" ] && lc_copy_busy; then
        _ah_body="${_ah_body%\}},\"local_clone\":\"copying\"}"
    fi
    printf '%s' "$_ah_body" > "$RUN_DIR/attended.json" || return 1
    http_post_json "$SERVER/api/v1/agent/hello" "$RUN_DIR/attended.json" > "$RUN_DIR/attended.resp"; _ah_rc=$?
    [ -z "${GAP_TRACE:-}" ] || log "gap: attended_hello post end rc=$_ah_rc" >&2
    [ "$_ah_rc" = 0 ] || return 1
    attended_keep "$RUN_DIR/attended.resp"
    if command -v lc_report_resend >/dev/null; then lc_report_resend; fi   # #1913: the server answers again
    return 0
}

attended_keep() {
    # #1367: $1 = the beat's answer. Two things in it outlive the beat:
    # * power_action (#980) is handed out ONCE -- this answer is the only one
    #   that will carry it. Kept whole in power.resp for whoever waits to act
    #   on it (localclone.sh); the waits that do not read it lose nothing they
    #   did not lose before.
    # * the round's state, for the screen in front of the person (lcgui.sh):
    #   attended.round, "" when it cannot be read -- never "none" by default.
    case "$(jq -r '.power_action // empty' "$1" 2>/dev/null)" in
        poweroff|reboot) cp "$1" "$RUN_DIR/power.resp.next" && mv "$RUN_DIR/power.resp.next" "$RUN_DIR/power.resp"
            # a copy blocks the screen's loop: a power request the operator
            # CONFIRMED over it is carried out from here (localclone.sh)
            if [ "$(jq -r '.power_confirmed // false' "$1" 2>/dev/null)" = true ] && lc_copy_busy; then
                lc_power_during_copy
            fi ;;
    esac
    if command -v interrupt_keep >/dev/null; then interrupt_keep "$1"; fi   # #2528: the round's question was answered elsewhere
    if command -v ask_keep >/dev/null; then ask_keep "$1"; fi   # #3654: the brain's questions about this machine, as of this beat
    _ak_s=$(jq -er '.session.state // "none"' "$1" 2>/dev/null) || _ak_s=""
    printf '%s\n' "$_ak_s" > "$RUN_DIR/attended.round.next" && mv "$RUN_DIR/attended.round.next" "$RUN_DIR/attended.round"
}

attended_power_check() {
    [ -s "$RUN_DIR/power.resp" ] || return 0
    mv "$RUN_DIR/power.resp" "$RUN_DIR/power.taken" 2>/dev/null || return 0
    _ap_resp="${RESP:-}"; RESP="$RUN_DIR/power.taken"
    power_check || log "power: request received during an attended wait but not executed"
    RESP="$_ap_resp"
}

#: The questions being waited on, innermost first, one per line -- a
#: prompt is one screen line. `attended` keeps it; nobody else reads it.
ATTENDED_NL='
'

attended_secs() {
    # $1 = the variable's name, $2 = its value, $3 = the default. Prints the
    # beat in whole seconds. The loop below counts seconds with `[ -lt ]` and
    # `%`: on "0.2" `[ -lt ]` is not false but an error (rc=2), so the loop
    # never slept and the beat became a hello storm (#1333); "0" did the
    # same, and a bad ask beat killed the beat at its first `%`. Anything but
    # a positive whole number is said on stderr (stdout may be the caller's
    # `$( )`), and the default -- the production rate -- is used.
    case "$2" in
        ''|0*|*[!0-9]*)
            log "attended: $1='$2' is not a whole number of seconds -- using $3" >&2
            echo "$3" ;;
        *) echo "$2" ;;
    esac
}

attended_start() {
    # $1 = the question. A failed beat is not retried faster and not logged
    # per beat: the screen the person is reading must not scroll. It is logged
    # once when the beats stop being answered and once when they are again
    # (B-SYS-13) -- the log file only: this loop's stdout is /dev/null.
    #
    # One beat at a time (#912): a question asked inside another one -- the
    # sign-in inside a menu, say -- replaces the running beat instead of
    # joining it. Two beats would alternate their prompts on the server, and
    # the one that started first would outlive both stops as an orphan
    # (measured 16/09: 6 hellos for 0.7 s of waiting, 3 more after the end).
    attended_stop
    _at_beat=$(attended_secs ATTENDED_BEAT_S "$ATTENDED_BEAT_S" 10)
    _at_agent=$$   # the agent's own shell, also from inside a $( ) (POSIX $$)
    (
        bg_detach_fds   # #3548
        while :; do
            # #1929 (M3): a beat whose agent is gone (kill -9) stops. Orphaned
            # (ppid 1), it went on saying hello and feeding the watchdog's
            # lease for a dead agent -- the machine looked alive, and the
            # watchdog never rebooted it.
            kill -0 "$_at_agent" 2>/dev/null || exit 0
            if command -v watchdog_beat >/dev/null; then watchdog_beat; fi
            if attended_hello "$1"; then
                [ -z "${_at_miss:-}" ] || log "attended: the server answers the beat again ($_at_miss missed)"; _at_miss=
            else
                _at_miss=$((${_at_miss:-0} + 1))
                [ "$_at_miss" != 1 ] || log "WARNING: attended: a beat to the server was not answered -- said once, until one is"
            fi
            _at_t=0
            while [ "$_at_t" -lt "$_at_beat" ]; do
                sleep 1; _at_t=$((_at_t + 1))
            done
        done
    ) < /dev/null > /dev/null 2>&1 &
    ATTENDED_PID=$!
}

attended_stop() {
    [ -n "${ATTENDED_PID:-}" ] || return 0
    kill "$ATTENDED_PID" 2>/dev/null
    # Gone before the next hello is sent, not "told to go": a beat that died a moment later still wrote its
    # last hello after the closing one (the stale prompt back on the server, #5454). SIGTERM ends the
    # subshell at once, so this does not wait for its `sleep`; `|| :` for a caller under `set -e`.
    wait "$ATTENDED_PID" 2>/dev/null || :
    ATTENDED_PID=""
}

attended() {
    # $1 = the question; $2.. = the command that waits for the answer.
    # Its stdout and exit code pass through untouched. When the command
    # returns, the beat of the question this one was asked inside -- if
    # any -- resumes: the person is back at that screen.
    ATTENDED_STACK="$1$ATTENDED_NL${ATTENDED_STACK:-}"
    attended_start "$1"; shift
    "$@"; _at_rc=$?
    attended_stop
    ATTENDED_STACK="${ATTENDED_STACK#*"$ATTENDED_NL"}"
    # #2202: the last question over, one hello WITHOUT the prompt clears it on the server. Until
    # then net_devices.prompt kept the answered question (no other hello before the stream), and
    # it is what holds a wave's sender (server/rounds/prompt_hold.py). stdout: the caller's $( ).
    if [ -n "$ATTENDED_STACK" ]; then attended_start "${ATTENDED_STACK%%"$ATTENDED_NL"*}"
    else attended_hello "" > /dev/null 2>&1 || :; fi
    return "$_at_rc"
}
