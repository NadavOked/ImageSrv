# toolmany.sh -- #3995: one destroy tool on several disks at once, and whether a
# disk is being written right now (tools_busy). Split out of
# tooldest.sh (the 300-line wall); loaded right after it by tools_load and by
# the agent's load gate. POSIX sh (busybox ash). Named like toolbins.sh -- not a
# tools_*.sh domain module.

# --- "the button is off while writing" (mockup 14) -------------------------------------

tools_busy() {
    # rc 0 = a disk of this machine is being written: a local clone copying /
    # shrinking / verifying, or a round's drawer in any state but a final
    # one. A state that cannot be read counts as writing (fail closed).
    case "$(cat "${LC:-$RUN_DIR/lc}/phase" 2>/dev/null)" in copying|shrinking|verifying) return 0 ;; esac
    for _tbs in "$RUN_DIR"/targets/*/state; do
        [ -e "$_tbs" ] || continue
        case "$(cat "$_tbs" 2>/dev/null)" in done|failed|skipped|cancelled) ;; *) return 0 ;; esac
    done
    return 1
}

# --- several disks in one run (#3995, mockup 9 of package B) ---------------------------------
# tools_run_many <id> <sda,sdb as /dev/..,/dev/..> <confirm> <the tool's list line>: only a destroy tool whose
# input is a disk (a comma anywhere else is refused, rc 2 -- never run on a guess). Every disk runs the module
# itself, at the same time, in its own RUN_DIR (the module writes tool-<id>.out there); the clone stick's list is
# copied into each, so its refusal holds. One disk failing or unchecked does not stop the others. The text is
# per disk; the rc is the worst: 1 a disk failed, else 2 one could not be checked (a run that left no rc is that
# too, never a success), else 0.
tools_run_many() {
    _tm_id=$1; _tm_conf=$3
    case "$(printf '%s' "$4" | cut -d'|' -f4,5)" in destroy\|disk:*) ;;
        *) printf 'ריצה על כמה דיסקים נתמכת רק בכלי מחיקה שבוחר דיסק. לא הורץ דבר.\n'; return 2 ;; esac
    _tm_n=0; _tm_dev=""; _tm_pids=""; _tm_old=$IFS; IFS=,; set -- $2; IFS=$_tm_old
    for _tm_d in "$@"; do   # first every one is checked and prepared -- a bad one stops the run before any starts
        _tm_nm=${_tm_d#/dev/}
        case "$_tm_d:$_tm_nm" in /dev/*:?*) ;; *) printf 'סירוב: "%s" אינו התקן. לא הורץ דבר.\n' "$_tm_d"; return 2 ;; esac
        case "$_tm_nm" in *[!a-z0-9]*) printf 'סירוב: "%s" אינו דיסק. לא הורץ דבר.\n' "$_tm_d"; return 2 ;; esac
        case "$_tm_dev " in *" $_tm_d "*) continue ;; esac   # a disk named twice runs once
        _tm_dev="$_tm_dev $_tm_d"; _tm_n=$((_tm_n + 1))
        _tm_dir="$RUN_DIR/multi-$_tm_id-$_tm_n"; rm -rf "$_tm_dir"
        mkdir -p "$_tm_dir" || { printf 'סירוב: אי אפשר ליצור תיקייה לריצה. לא הורץ דבר.\n'; return 2; }
        if [ -e "$RUN_DIR/usb-media.disks" ]; then
            cp "$RUN_DIR/usb-media.disks" "$_tm_dir/" || { printf 'סירוב: רשימת הדיסק-און-קי לא הועתקה. לא הורץ דבר.\n'; return 2; }
        fi
    done
    [ "$_tm_n" -gt 0 ] || { printf 'לא נבחר דיסק. לא הורץ דבר.\n'; return 2; }
    _tm_i=0
    for _tm_d in $_tm_dev; do
        _tm_i=$((_tm_i + 1)); _tm_dir="$RUN_DIR/multi-$_tm_id-$_tm_i"
        ( bg_detach_fds; RUN_DIR=$_tm_dir; export RUN_DIR; "tools_${TOOL_PROVIDER}_run" "$_tm_id" "$_tm_d" "$_tm_conf" > "$_tm_dir/stdout" 2>&1
          printf '%s\n' "$?" > "$_tm_dir/rc.tmp"; mv "$_tm_dir/rc.tmp" "$_tm_dir/rc" ) &
        _tm_pids="$_tm_pids $!"
    done
    # No bare wait (test_timeouts): each disk's wrapper writes its rc atomically when its tool is done, so the end of the run is
    # "every disk has its rc, or its job is gone". Past WAIT_TOOLS_MULTI_S the jobs are killed and a disk without an rc is a failed disk, by name below.
    _tm_t=0; _tm_left=1
    while [ "$_tm_t" -lt "${WAIT_TOOLS_MULTI_S:-43200}" ]; do
        _tm_left=0; _tm_k=0
        for _tm_p in $_tm_pids; do   # a disk is done when its rc exists, or its job is gone without one (killed: reported below as not checked)
            _tm_k=$((_tm_k + 1))
            if [ ! -e "$RUN_DIR/multi-$_tm_id-$_tm_k/rc" ] && kill -0 "$_tm_p" 2>/dev/null; then _tm_left=1; fi
        done
        [ "$_tm_left" = 1 ] || break
        sleep 1; _tm_t=$((_tm_t + 1))
    done
    if [ "$_tm_left" = 1 ]; then
        log "tool $_tm_id: not every disk finished within ${WAIT_TOOLS_MULTI_S:-43200}s -- the rest are stopped and reported as not done"
        for _tm_p in $_tm_pids; do kill -9 "$_tm_p" 2>/dev/null; done
    fi
    _tm_ok=0; _tm_unk=0; _tm_bad=0; _tm_i=0
    for _tm_d in $_tm_dev; do
        _tm_i=$((_tm_i + 1)); _tm_dir="$RUN_DIR/multi-$_tm_id-$_tm_i"; _tm_nm=${_tm_d#/dev/}
        _tm_rc=$(cat "$_tm_dir/rc" 2>/dev/null); case "$_tm_rc" in ''|*[!0-9]*) _tm_rc=2 ;; esac
        _tm_model=$(tr -d '\r\n' < "${SYSROOT:-}/sys/block/$_tm_nm/device/model" 2>/dev/null | sed 's/[[:space:]]*$//')
        _tm_last=$(cat "$_tm_dir/tool-$_tm_id.out" "$_tm_dir/stdout" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 1)
        case "$_tm_rc" in
            0) _tm_w='הסתיים'; _tm_ok=$((_tm_ok + 1)) ;;
            2) _tm_w='לא הצלחנו לבדוק'; _tm_unk=$((_tm_unk + 1)) ;;
            *) _tm_w='נכשל'; _tm_bad=$((_tm_bad + 1)) ;;
        esac
        printf 'דיסק %s%s: %s. %s\n' "$_tm_nm" "${_tm_model:+ ($_tm_model)}" "$_tm_w" "$_tm_last"
    done
    printf '\nסיכום: %s דיסקים — %s הסתיימו, %s לא נבדקו, %s נכשלו.' "$_tm_n" "$_tm_ok" "$_tm_unk" "$_tm_bad"
    [ $((_tm_unk + _tm_bad)) -eq 0 ] || printf ' דיסק שנכשל או לא נבדק לא עצר את האחרים.'
    printf '\n'
    [ "$_tm_bad" -eq 0 ] || return 1
    [ "$_tm_unk" -eq 0 ] || return 2
}
