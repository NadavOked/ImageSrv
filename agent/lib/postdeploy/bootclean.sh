# bootclean.sh -- the operator's approval to delete dead Boot#### entries reaches the machine (#2231).
# POSIX sh (busybox ash). Loaded after bootorphans.sh and bootlist.sh.
#
# The console records "delete these numbers" for a machine; the hello answer carries it:
#   "boot_clean": {"id": "bc_ab12", "nums": ["0003", "0004"]}
# bootclean_take (main loop, right after the answer is read) does it ONCE per id, and the outcome
# goes back in every later hello as "boot_clean_done" (bootclean_json) until the next request:
#   {"id":"bc_ab12","state":"cleaned"|"partial"|"none"|"refused"|"failed",
#    "deleted":["0003"],"revived":["0004"],"reason":"..."}
#
# The approval is the list, nothing more: the agent never deletes an entry the console did not
# name. And the console's word that an entry was dead is not trusted -- the table is read FRESH
# (bootorphans_scan), and a number that is no longer dead (the disk came back, the firmware
# re-read it) is "revived" and stays. What is still dead goes to bootorphans_clean, which checks
# again, deletes, reads the table back and keeps PXE first. A scan that could not look is
# "refused", never "delete anyway" (principle 5).

_bk_say() {
    # $1 = id, $2 = state, $3 = deleted (words), $4 = revived (words), $5 = reason
    _bk_d=""; for _bk_x in $3; do _bk_d="${_bk_d:+$_bk_d,}\"$_bk_x\""; done
    _bk_r=""; for _bk_x in $4; do _bk_r="${_bk_r:+$_bk_r,}\"$_bk_x\""; done
    printf '{"id":"%s","state":"%s","deleted":[%s],"revived":[%s],"reason":"%s"}\n' \
        "$1" "$2" "$_bk_d" "$_bk_r" "$(json_escape "$5")" > "$RUN_DIR/bootclean.result.new" &&
        mv "$RUN_DIR/bootclean.result.new" "$RUN_DIR/bootclean.result.json"
    rm -f "$RUN_DIR/bootlist.cache"      # the next hello tells the table as it is now
    log "boot clean $1: $(cat "$RUN_DIR/bootclean.result.json" 2>/dev/null)"
}

_bk_run() {
    # $1 = id, then the numbers.
    _bk_id=$1; shift
    _bk_want=""
    for _bk_n in "$@"; do
        case "$_bk_n" in [0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]) ;; *) _bk_say "$_bk_id" refused "" "" "bad_number"; return 0 ;; esac
        _bk_n=$(printf '%s' "$_bk_n" | tr 'a-f' 'A-F')
        case " $_bk_want " in *" $_bk_n "*) ;; *) _bk_want="${_bk_want:+$_bk_want }$_bk_n" ;; esac
    done
    [ -n "$_bk_want" ] || { _bk_say "$_bk_id" refused "" "" "no_numbers"; return 0; }
    bootorphans_scan                                    # FRESH: the console's list is not evidence
    _bk_st=$(json_get "$RUN_DIR/bootorphans.json" ".state")
    case "$_bk_st" in
        found|none) ;;
        *) _bk_say "$_bk_id" refused "" "" "not checked: $(json_get "$RUN_DIR/bootorphans.json" ".reason") ($_bk_st)"; return 0 ;;
    esac
    _bk_still=""; _bk_alive=""
    for _bk_n in $_bk_want; do
        grep -q "^$_bk_n|" "$RUN_DIR/bootorphans.list"; _bk_g=$?
        case "$_bk_g" in
            0) _bk_still="${_bk_still:+$_bk_still }$_bk_n" ;;
            1) _bk_alive="${_bk_alive:+$_bk_alive }$_bk_n" ;;
            *) _bk_say "$_bk_id" refused "" "" "the fresh list could not be read (grep rc=$_bk_g)"; return 0 ;;
        esac
    done
    [ -n "$_bk_still" ] || { _bk_say "$_bk_id" none "" "$_bk_alive" "none of them is dead now"; return 0; }
    # shellcheck disable=SC2086 # the numbers are validated words
    bootorphans_clean $_bk_still; _bk_rc=$?
    if [ "$_bk_rc" -eq 0 ]; then
        _bk_state=cleaned; [ -z "$_bk_alive" ] || _bk_state=partial
        _bk_say "$_bk_id" "$_bk_state" "$_bk_still" "$_bk_alive" ""
    else
        _bk_why=$(json_get "$RUN_DIR/bootorphans-clean.json" '.reason // .error')
        _bk_say "$_bk_id" "$(json_get "$RUN_DIR/bootorphans-clean.json" .state)" "" "$_bk_alive" "$_bk_why"
    fi
    return 0
}

bootclean_take() {
    # $1 = the hello answer (RESP). Nothing to do unless it carries a request this machine has not run.
    _bk_i=$(json_get "$1" ".boot_clean.id")
    case "$_bk_i" in null|"") return 0 ;; *[!A-Za-z0-9_-]*) log "boot clean: an id that is not a token is ignored"; return 0 ;; esac
    [ "$(cat "$RUN_DIR/bootclean.id" 2>/dev/null)" != "$_bk_i" ] || return 0
    printf '%s\n' "$_bk_i" > "$RUN_DIR/bootclean.id" || return 0   # first: a crash in the middle is not a second try -- the operator asks again
    _bk_w=$(json_get "$1" '(.boot_clean.nums // []) | map(tostring) | join(" ")')
    [ "$_bk_w" != null ] || { _bk_say "$_bk_i" refused "" "" "the request has no list of numbers"; return 0; }
    # A word of the list is never a glob -- and only the splitting runs with globbing off: the scan
    # below needs it (it walks /sys/class/block/*/partition).
    set -f
    # shellcheck disable=SC2086
    set -- $_bk_w
    set +f
    _bk_run "$_bk_i" "$@"
}

bootclean_json() {
    # The hello fragment: the last outcome, until the next request replaces it.
    [ -s "$RUN_DIR/bootclean.result.json" ] || return 0
    printf ',"boot_clean_done":%s' "$(cat "$RUN_DIR/bootclean.result.json")"
}
