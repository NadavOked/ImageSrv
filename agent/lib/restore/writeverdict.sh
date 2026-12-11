# writeverdict.sh -- #3655 (A5, epic #3653): "this disk is slow" is the brain's word. POSIX sh (busybox ash).
#
# write_speed_verdict (writecheck.sh) used to compare each measured disk to the floor, and to half the median of the
# other disks of its kind, itself. Now it asks the server (POST /api/v1/agent/write-verdict, server/brain/writejudge.py):
# the agent reports what it measured -- the number, the kind, the floor that applies to this disk -- and carries out the
# word it gets back. When the brain gives a word the agent compares NOTHING: no second calculation beside it.
#
# No word = the comparison the agent always had (_wc_slow_why, writecheck.sh): an old server, a server that did not
# answer, the shadow mode (the default: the server only writes the row down and says nothing), a word that is not
# OK or SLOW-with-a-reason. "No answer" is never "fine" (principle 5): a slow disk stays slow. A failed call is not
# repeated for every disk of the round: wv.down says so for WV_DOWN_S. The log lines go to stderr: stdout is the answer
# (the caller reads it with $(...), and `log` also writes to the console's stdout).

WV_DOWN_S="${WV_DOWN_S:-120}"

_wv_down() {   # 0 = a call failed lately: do not ask again now
    read -r _wd_t 2> /dev/null < "$RUN_DIR/wv.down" || return 1
    case "$_wd_t" in ''|*[!0-9]*) return 1 ;; esac
    [ $(($(date +%s) - _wd_t)) -lt "$WV_DOWN_S" ]
}

_wv_ask() {
    # $1 = disk, $2 = every measured disk ("dev mbps kind" per line), $3 = the floor, $4 = an HDD's floor (switch on), $5 = its note.
    # 0 = the brain said OK (nothing on stdout) or SLOW (the reason on stdout); 1 = no word.
    _wa_l=$(printf '%s' "$2" | awk -v d="$1" '$1 == d'); [ -n "$_wa_l" ] || return 1
    _wa_m=$(echo "$_wa_l" | cut -d' ' -f2); _wa_k=$(echo "$_wa_l" | cut -d' ' -f3)
    _wa_f=$3; [ "${WC_HDD:-}:$_wa_k" != "on:מכני" ] || _wa_f=${4:-0}   # the floor _wc_slow_why would meet this disk with
    _wa_s=""; if command -v disk_serial > /dev/null 2>&1; then _wa_s=$(disk_serial "$1" 2> /dev/null); fi
    printf '%s' "$2" | jq -Rn --arg mac "$MAC" --arg hdd "${WC_HDD:-}" --arg d "$1" --arg m "$_wa_m" --arg k "$_wa_k" --arg f "$_wa_f" \
        --arg n "${5:-}" --arg s "$_wa_s" '[inputs | split(" ") | select(length >= 3 and .[0] != $d) | {dev: .[0], mbps: (.[1] | tonumber), kind: .[2]}] as $p
        | {mac: $mac, hdd: $hdd, disk: ({dev: $d, mbps: ($m | tonumber), kind: $k, floor: ($f | tonumber), note: $n}
            + (if $s == "" then {} else {serial: $s} end)), peers: $p}' > "$RUN_DIR/wv.req" 2> /dev/null || return 1
    http_post_json "$SERVER/api/v1/agent/write-verdict" "$RUN_DIR/wv.req" > "$RUN_DIR/wv.resp" 2> /dev/null || {
        date +%s > "$RUN_DIR/wv.down"; log "$1: write verdict: the server did not answer -- the agent's own comparison" >&2; return 1; }
    rm -f "$RUN_DIR/wv.down"
    _wa_v=$(jq -r '.verdict | objects | .verdict | strings' "$RUN_DIR/wv.resp" 2> /dev/null)
    case "$_wa_v" in
        OK) log "$1: write verdict: the brain says OK" >&2; return 0 ;;
        SLOW) _wa_r=$(jq -r '.verdict.reason | strings | select(length > 0)' "$RUN_DIR/wv.resp" 2> /dev/null)
            [ -n "$_wa_r" ] || return 1
            printf '%s' "$_wa_r"; return 0 ;;
    esac
    return 1
}

wv_slow_why() {
    # The same arguments and the same answer as _wc_slow_why: why the disk is slow, or nothing. Always 0.
    if ! _wv_down; then
        _wv_out=$(_wv_ask "$@") && { printf '%s' "$_wv_out"; return 0; }
        log "$1: write verdict: no word from the brain -- the agent's own comparison" >&2
    fi
    _wc_slow_why "$@"
}
