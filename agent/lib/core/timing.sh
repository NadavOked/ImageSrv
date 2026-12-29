# timing.sh -- the console's wait and power-off times, applied by the agent
# (#2056, #2059; interfaces.md: lost_wait_seconds / idle_poweroff_seconds /
# end_poweroff_seconds in the hello answer, applied_timing in the hello).
# POSIX sh (busybox ash).
#
# Every hello answer of a registered machine carries the three numbers. Each
# one that is a whole number in its range (the twins of RANGES in
# server/agent/timing.py -- a test compares) is applied, and the next hello
# says so in applied_timing -- that one and nothing else (principle 5): a value
# that did not come, is out of range or was not applied is absent there. Not
# applied = the agent's own constant (waits.sh, idle.sh) -- never 0, never
# "forever" -- with a log line when that changes, not one per hello.
#
#   lost_wait_seconds     -> DRAWER_HOLD_S (drawerhold.sh, #3140): how long a cloner
#                            whose last drawer was pulled stays in the round for it.
#                            Its own: 180, the server's default. (Until 18/11 it also
#                            raised the stream ceiling to its value + 120; it no longer
#                            does -- drawer_net_wait_seconds is that ceiling's setting.)
#   drawer_net_wait_seconds  -> the stream stall ceiling WAIT_STREAM_STALL_S and
#                            the HTTP stream's own ceiling (STREAM_STALL_TIMEOUT,
#                            restore.sh): how long a drawer that waits for the NETWORK
#                            waits before it gives up. Nadav 18/11: 120.
#   drawer_disk_wait_seconds -> DISK_STALL_S, and with it fanout's
#                            FANOUT_STALL_EVICT_MS and chunkcast's CHUNKCAST_WRITE_STALL_MS
#                            (both exported, in ms): how long a drawer that waits for its
#                            DISK waits before it is failed. Nadav 18/11: 120.
#                            #5022: chunkrecv.sh / chunkfetch.sh also hand CHUNKCAST_WRITE_STALL_MS to
#                            `chunkcast recv|apply` as --evict-ms (the flag beats the env, #3671): the
#                            value is still the server's answer above -- the brain's rule K-EVICT
#                            (server/brain/evictceil.py) only records what it would give, in shadow.
#   idle_poweroff_seconds -> IDLE_POWEROFF_S (idle.sh: idle_check)
#   end_poweroff_seconds  -> END_POWEROFF_S  (idle.sh: end_countdown)
#
# A variable the environment set (the tests' short ceilings) wins and is not
# reported -- the server's value was not applied. That is read HERE, at load,
# so imagesrv-agent sources this file before waits.sh, restore.sh and idle.sh
# fill the variables in (a test holds the order). Left alone on purpose:
# WAIT_DRAWER_S -- a drawer's drain; no server waits on it. The local clone's
# stall ceiling (lccopy.sh) is DISK_STALL_S since 18/11: the setting if an answer
# brought it, else 120 (a local clone may have no server at all).
#
# The disk ceiling's own default (120, none said = this) lives HERE and not in
# waits.sh (at its 300-line wall; and it is not a WAIT_* a shell function waits on): it is exported into the environment of fanout and chunkcast, which read
# it there. A value the environment already holds (the tests') wins, as above.

TIMING_ENV="${WAIT_STREAM_STALL_S:+net }${STREAM_STALL_TIMEOUT:+net }${IDLE_POWEROFF_S:+idle }${END_POWEROFF_S:+end }${DRAWER_HOLD_S:+hold }${DISK_STALL_S:+disk }${FANOUT_STALL_EVICT_MS:+disk }${CHUNKCAST_WRITE_STALL_MS:+disk }"
DISK_STALL_S="${DISK_STALL_S:-120}"
: "${FANOUT_STALL_EVICT_MS:=$((DISK_STALL_S * 1000))}" "${CHUNKCAST_WRITE_STALL_MS:=$((DISK_STALL_S * 1000))}"
export FANOUT_STALL_EVICT_MS CHUNKCAST_WRITE_STALL_MS
TIMING_APPLIED=""   # "<field>":N,... -- what the last answer applied
TIMING_SAID=""      # the last log line, so it is written once per change

_timing_int() {
    # $1 = value, $2/$3 = the range. The rule of timing.parse: digits only, no
    # leading 0 (ash reads 020 as octal), at most 5 digits, inside the range.
    case "$1" in ''|0*|*[!0-9]*|??????*) return 1 ;; esac
    [ "$1" -ge "$2" ] && [ "$1" -le "$3" ]
}

_timing_pick() {
    # $1 = the field, $2 = the answer, $3/$4 = its range, $5 = its name in
    # TIMING_ENV. Sets _tp to the server's value when it is applied ("" = not)
    # and adds it to TIMING_APPLIED; appends the field's state to _tp_line.
    _tp=""; _tp_v=$(json_get "$2" ".$1")
    case " $TIMING_ENV " in
        *" $5 "*) _tp_why="set in the environment" ;;
        *) if [ "$_tp_v" = null ]; then _tp_why="not in the answer"
           elif _timing_int "$_tp_v" "$3" "$4"; then _tp=$_tp_v; _tp_why=""
           else _tp_why="'$_tp_v' is not $3-$4"; fi ;;
    esac
    if [ -n "$_tp" ]; then
        TIMING_APPLIED="${TIMING_APPLIED:+$TIMING_APPLIED,}\"$1\":$_tp"
        _tp_line="$_tp_line $1=$_tp;"
    else
        _tp_line="$_tp_line $1: the agent's own ($_tp_why);"
    fi
}

timing_take() {
    # $1 = the hello answer (read_answer, every answer). The agent's own values
    # are what the variables hold before the first one.
    : "${TIMING_OWN_STALL:=$WAIT_STREAM_STALL_S}" "${TIMING_OWN_IDLE:=$IDLE_POWEROFF_S}" "${TIMING_OWN_END:=$END_POWEROFF_S}" "${TIMING_OWN_HOLD:=${DRAWER_HOLD_S:-180}}" "${TIMING_OWN_DISK:=$DISK_STALL_S}"
    TIMING_APPLIED=""; _tp_line=""
    # #3140: how long a cloner whose last drawer was pulled waits for it (drawerhold.sh) is the server's wait for a machine
    _timing_pick lost_wait_seconds "$1" 180 1800 hold
    case " $TIMING_ENV " in *" hold "*) ;; *) DRAWER_HOLD_S=${_tp:-$TIMING_OWN_HOLD} ;; esac
    _timing_pick drawer_net_wait_seconds "$1" 30 900 net
    case " $TIMING_ENV " in
        *" net "*) ;;
        *) WAIT_STREAM_STALL_S=${_tp:-$TIMING_OWN_STALL}; STREAM_STALL_TIMEOUT=$WAIT_STREAM_STALL_S ;;
    esac
    _timing_pick drawer_disk_wait_seconds "$1" 30 900 disk
    case " $TIMING_ENV " in
        *" disk "*) ;;
        *) DISK_STALL_S=${_tp:-$TIMING_OWN_DISK}; FANOUT_STALL_EVICT_MS=$((DISK_STALL_S * 1000))
           CHUNKCAST_WRITE_STALL_MS=$FANOUT_STALL_EVICT_MS; export FANOUT_STALL_EVICT_MS CHUNKCAST_WRITE_STALL_MS ;;
    esac
    _timing_pick idle_poweroff_seconds "$1" 60 3600 idle
    IDLE_POWEROFF_S=${_tp:-$TIMING_OWN_IDLE}
    _timing_pick end_poweroff_seconds "$1" 10 300 end
    END_POWEROFF_S=${_tp:-$TIMING_OWN_END}
    wait_ceilings_take "$1"   # #3658: defined below, called by now
    _tp_line="timing:$_tp_line net ceiling ${WAIT_STREAM_STALL_S}s, disk ceiling ${FANOUT_STALL_EVICT_MS}ms"
    [ "$_tp_line" = "$TIMING_SAID" ] && return 0
    TIMING_SAID=$_tp_line
    log "$_tp_line"
}

timing_json() {
    # build_hello's fragment: what the last answer applied. {} before the first
    # answer and when nothing was -- present, so the server's record is replaced.
    printf ',"applied_timing":{%s}' "$TIMING_APPLIED"
    # #5103: the wait ceilings, ["own constant", "applied", "b"|"o"] each -- absent before the first answer (nothing to say)
    [ -z "$WAITCEIL_REPORT" ] || printf ',"applied_wait":{%s}' "$WAITCEIL_REPORT"
}

# --- #3658: the brain's wait ceilings (A16/A20/A14, epic #3653) ----------------------------------------------------
# "The time ran out, so it failed" is a decision, and it is the brain's: the hello answer carries `wait_ceilings`
# (server/brain/waitceil.py, rule K-WAIT) and timing_take applies it (wait_ceilings_take, below). Every ceiling in the
# table keeps the value it always had in waits.sh / discard.sh / common.sh: that is what the agent holds when nobody
# decides (an old server, a rule that fell, a value that is not a whole number in its range) -- never 0, never "for ever".
# The two drawer waits (net / disk, 120 s) are the USER's settings (#3675), with their own fields, applied above.
# A variable the environment set (the tests' short ceilings) wins and is not applied -- read at load, like TIMING_ENV
# (HTTP_STALL_TIMEOUT is filled by common.sh before this file: HTTP_STALL_ENV is its marker).
#
# THE REGISTRY. A WAIT_*_S variable that is neither in the table nor on a "no-decision" line here is a timer that decides
# on its own: tests/test_wait_ceilings_3658.py fails on it.
#
# no-decision: WAIT_POLL_S -- how often the waits sample; a rate, not a verdict
# no-decision: WAIT_STREAM_STALL_S -- the user's setting drawer_net_wait_seconds (timing_take applies it)
# no-decision: WAIT_BOOTORPHANS_S -- how long the dead Boot#### question stays open for the operator (#3673): the lifetime of a question the hello offers, not a wait the agent spends
# no-decision: WAIT_TOOLS_MULTI_S -- the outer bound of a wipe the operator started on several disks (#3995): its length is the disks' size, not a health verdict the brain could judge; at the bound the jobs are stopped and named failed
# no-decision: WAIT_TOOL_STALL_S -- how long a recovery tool the operator started (photorec, #2804) may run with nothing read and nothing logged before it is named hung: a property of that tool's output, not of the network or the disks the brain judges

# <field in wait_ceilings> <variable> <lowest> <highest> -- the twin of CEILINGS in server/brain/waitceil.py (a test compares)
WAITCEIL_TABLE="stream_start_s WAIT_STREAM_START_S 60 7200
stream_start_later_s WAIT_STREAM_START_LATER_S 60 7200
drawer_drain_s WAIT_DRAWER_S 30 3600
helper_s WAIT_HELPER_S 5 600
shrink_gui_s WAIT_SHRINK_GUI_S 60 14400
smart_gui_s WAIT_SMART_GUI_S 60 14400
writecheck_s WAIT_WRITECHECK_S 5 600
readback_s WAIT_READBACK_S 600 86400
smartctl_s SMARTCTL_MAX_S 5 35
nvme_s NVME_MAX_S 5 300
discard_s DISCARD_MAX_S 30 3600
http_stall_s HTTP_STALL_TIMEOUT 10 900
drawer_plug_settle_s DRAWER_PLUG_SETTLE_S 5 300
drawer_out_gone_s DRAWER_OUT_GONE_S 5 60
line_word_s PL_WORD_S 5 1800
line_ask_s LINE_WAIT_ASK_S 5 1800
direct_silent_s DIRECT_SILENT_S 10 1800
recv_quiet_grace_s CHUNK_QUIET_GRACE_S 60 7200
recv_ask_s CHUNK_ASK_S 60 7200
recv_server_silent_s CHUNK_SILENT_S 10 3600"

# #3656 PR 2 (A17/A18): the last three are the receiver's (chunkrecv.sh) -- they are DERIVED from the user's net wait, so they have NO value
# here before an answer: undecided = empty, and chunkrecv.sh falls back to the formula it always had (start + stall + drawer, 2*stall + drawer, stall).

WAITCEIL_ENV=""     # the names the environment set before the agent filled them in
WAITCEIL_SAID=""    # the last log line: written once per change
WAITCEIL_REPORT=""  # #5103: the hello's `applied_wait` (timing_json): "<field>":[own,applied,"b"|"o"],... of the last answer
while read -r _wc_f _wc_v _wc_l _wc_h; do
    if [ "$_wc_v" = HTTP_STALL_TIMEOUT ]; then
        [ -z "${HTTP_STALL_ENV:-}" ] || WAITCEIL_ENV="$WAITCEIL_ENV $_wc_v"
    elif eval "[ -n \"\${$_wc_v+x}\" ]"; then
        WAITCEIL_ENV="$WAITCEIL_ENV $_wc_v"
    fi
done <<EOF
$WAITCEIL_TABLE
EOF
WAITCEIL_ENV="$WAITCEIL_ENV "
unset _wc_f _wc_v _wc_l _wc_h

wait_ceilings_take() {
    # $1 = the hello answer. Each ceiling the answer brought as a whole number in its range is
    # applied; any other is the value the agent loaded (the first call remembers it).
    _wt_said=""; _wt_rep=""; _wt_own=""; _wt_now=""
    while read -r _wt_f _wt_v _wt_l _wt_h; do
        case "$WAITCEIL_ENV" in *" $_wt_v "*) continue ;; esac
        eval "[ -n \"\${WAITCEIL_OWN_$_wt_v+x}\" ] || WAITCEIL_OWN_$_wt_v=\$$_wt_v"
        _wt_n=$(json_get "$1" ".wait_ceilings | if type == \"object\" then .$_wt_f | if type == \"number\" and . == floor then tostring else null end else null end")   # a number only: the string "10" is not one
        if _timing_int "$_wt_n" "$_wt_l" "$_wt_h"; then
            eval "$_wt_v=\$_wt_n"; _wt_said="$_wt_said $_wt_f=$_wt_n;"; _wt_src=b
        else
            eval "$_wt_v=\$WAITCEIL_OWN_$_wt_v"; _wt_said="$_wt_said $_wt_f: the agent's own;"; _wt_src=o
        fi
        # #5103: what it holds now and what it held before the brain spoke. Not whole numbers = not reported (the server leaves its row unmeasured)
        eval "_wt_own=\$WAITCEIL_OWN_$_wt_v _wt_now=\$$_wt_v"
        case "$_wt_own" in ''|0*|*[!0-9]*) continue ;; esac
        case "$_wt_now" in ''|0*|*[!0-9]*) continue ;; esac
        _wt_rep="${_wt_rep:+$_wt_rep,}\"$_wt_f\":[$_wt_own,$_wt_now,\"$_wt_src\"]"
    done <<EOF
$WAITCEIL_TABLE
EOF
    WAITCEIL_REPORT=$_wt_rep
    _wt_said="wait ceilings:$_wt_said"
    [ "$_wt_said" = "$WAITCEIL_SAID" ] && return 0
    WAITCEIL_SAID=$_wt_said
    log "$_wt_said"
}
