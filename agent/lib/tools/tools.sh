# tools.sh -- the IT toolbox framework (#649, domain 1). POSIX sh (busybox ash).
#
# The contract (issue #649, Nadav 17/09): every agent/lib/tools_<domain>.sh
# defines tools_<domain>_list (one line per tool: id|domain|title|risk|args,
# risk = ro / rw / destroy) and tools_<domain>_run <id> [arg]. This file loads
# them, unifies the list, guards rw/destroy behind the confirm window's machine name (an API guard: the operator types nothing, #1270)
# BEFORE any module runs, and owns the output file $RUN_DIR/tool-<id>.out.
#
# Return codes of tools_run (the GUI shows each one differently):
#   0 ran, nothing wrong   1 ran, found a problem   2 could not check (orange,
#   never green -- principle 5)   3 confirm did not match the machine name
#   4 unknown tool / bad id
#
# Two built-in tools ride in the framework so the screen is usable before the
# domain modules land: sysinfo (dmidecode) and smart-health (smartctl -H per
# disk). They are listed only when their binary is really packed.
#
# #1050: the selection the operator saved in the console is the allow-list.
# It rides in the initrd as /etc/imagesrv/tools-selection.json (toolbins.sh
# reads it), and an id that is not in it is neither listed nor run -- a
# built-in included. No file = nothing offered, said once on stderr.

TOOLS_LOADED=""
TOOLS_DOMAINS=""
TOOLS_SELECTED=""

tools_load() {
    # Source agent/lib/tools_*.sh once. None today: the framework works with
    # zero modules and the screen says so. Lazy, not at source time -- the
    # agent sources this file for the load gate (#84) and must stay inert.
    [ -z "$TOOLS_LOADED" ] || return 0
    TOOLS_LOADED=1; TOOLS_DOMAINS=""
    . "${LIB_DIR:-/usr/lib/imagesrv}/toolbins.sh"
    . "${LIB_DIR:-/usr/lib/imagesrv}/tooldest.sh"   # #2804: destination, source, partitions
    . "${LIB_DIR:-/usr/lib/imagesrv}/toolmany.sh"   # #3995: several disks at once; tools_busy
    TOOLS_SELECTED=$(tools_selection_ids) || TOOLS_SELECTED=""
    for _tf in "${LIB_DIR:-/usr/lib/imagesrv}"/tools_*.sh; do
        [ -f "$_tf" ] || continue                  # unmatched glob = the literal
        _td=${_tf##*/tools_}; _td=${_td%.sh}
        case "$_td" in ''|*[!a-z0-9_]*) printf 'tools: bad module name %s\n' "$_tf" >&2; continue ;; esac
        . "$_tf"
        TOOLS_DOMAINS="$TOOLS_DOMAINS $_td"
    done
}

tools_id_ok() {
    # The id becomes a file name: letters, digits, _ and - only, no slash.
    case "$1" in ''|*[!A-Za-z0-9_-]*) return 1 ;; esac
}

tools_selected() {
    # $1 = id -> rc 0 only when the selection file names it (#1050). The
    # list is newline separated, so the match is on a whole line.
    case "
$TOOLS_SELECTED
" in *"
$1
"*) return 0 ;; esac
    return 1
}

tools_machine_name() {
    # The name the confirm window sends for rw/destroy (never typed, #1270): the server's name for
    # this machine when the caller knows it, else the kernel hostname. Empty
    # is allowed here -- tools_run then refuses everything (fail closed).
    if [ -n "${MACHINE_NAME:-}" ]; then printf '%s\n' "$MACHINE_NAME"; else hostname 2>/dev/null; fi
}

# --- the two built-ins ---------------------------------------------------------

tools_core_list() {
    command -v dmidecode >/dev/null 2>&1 &&
        printf 'sysinfo|hw|זיהוי המחשב: יצרן, דגם, מספר סידורי, BIOS|ro|\n'
    command -v smartctl >/dev/null 2>&1 &&
        printf 'smart-health|disk|בריאות SMART של כל דיסק|ro|\n'
    return 0
}

_tools_dmi_field() {
    # $1 = dmidecode -s keyword, $2 = Hebrew label. A failed dmidecode is a
    # failed check (rc 2), an empty answer is "not reported" -- two states.
    _v=$(dmidecode -s "$1" 2>/dev/null) || { printf '%s: לא הצלחנו לבדוק (dmidecode נכשל)\n' "$2"; return 2; }
    _v=$(printf '%s' "$_v" | head -n 1 | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    case "$_v" in
        ''|"To be filled by O.E.M."|"Default string"|"Not Specified"|"System Product Name")
            printf '%s: לא דווח על ידי הקושחה\n' "$2" ;;
        *) printf '%s: %s\n' "$2" "$_v" ;;
    esac
}

tools_core_sysinfo() {
    _rc=0
    _tools_dmi_field system-manufacturer 'יצרן' || _rc=2
    _tools_dmi_field system-product-name 'דגם' || _rc=2
    _tools_dmi_field system-serial-number 'מספר סידורי' || _rc=2
    _tools_dmi_field baseboard-product-name 'לוח אם' || _rc=2
    _tools_dmi_field bios-vendor 'יצרן BIOS' || _rc=2
    _tools_dmi_field bios-version 'גרסת BIOS' || _rc=2
    _tools_dmi_field bios-release-date 'תאריך BIOS' || _rc=2
    printf '\nמה זה אומר: המספר הסידורי הוא מה שמזהה את המחשב מול היצרן והאחריות; גרסת ה-BIOS ותאריכה אומרים אם יש עדכון קושחה שטרם הותקן.\n'
    return $_rc
}

tools_core_smart_health() {
    # smartctl -H per whole disk. Exit code bits (smartctl(8)): 1/2 = could
    # not open / identify (unchecked, rc 2), 8 = SMART overall-health FAILED.
    # Worst verdict wins for the return code: a failed disk (1) over an
    # unchecked one (2) over clean (0) -- and the text lists every disk.
    _fail=0; _unk=0; _n=0
    for _p in "${SYSROOT:-}"/sys/block/*; do
        [ -e "$_p" ] || continue
        _d=${_p##*/}
        case "$_d" in sd*|nvme*|hd*|vd*|mmcblk*) ;; *) continue ;; esac
        case "$_d" in nvme*p[0-9]*|mmcblk*p[0-9]*) continue ;; esac
        _n=$((_n + 1))
        _model=$(sed 's/^[[:space:]]*//;s/[[:space:]]*$//' "$_p/device/model" 2>/dev/null)
        [ -n "$_model" ] || _model='דגם לא ידוע'
        _sout=$(touch_run "B-HW-08.$_d" smartctl -H -n standby "/dev/$_d" 2>&1); _src=$?   # #3118: rc and seconds per disk
        if [ $((_src & 8)) -ne 0 ]; then
            printf '/dev/%s (%s): נכשל -- הדיסק עצמו מדווח על כשל SMART. להחליף לפני שמשתמשים בו.\n' "$_d" "$_model"; _fail=1
        elif [ "$_src" -eq 2 ] && printf '%s' "$_sout" | grep -qi standby; then
            printf '/dev/%s (%s): not checked (standby) -- the disk was not woken for SMART.\n' "$_d" "$_model"; _unk=1
        elif [ $((_src & 3)) -ne 0 ]; then
            printf '/dev/%s (%s): לא הצלחנו לבדוק -- smartctl לא הצליח לקרוא את הדיסק (rc %s). זה לא "תקין".\n' "$_d" "$_model" "$_src"; _unk=1
        else
            printf '/dev/%s (%s): תקין -- SMART overall-health PASSED\n' "$_d" "$_model"
        fi
    done
    [ "$_n" -gt 0 ] || { printf 'לא נמצאו דיסקים ב-/sys/block -- לא הצלחנו לבדוק.\n'; return 2; }
    printf '\nמה זה אומר: PASSED הוא הדיווח של הדיסק על עצמו, לא ערובה; כשל ב-SMART הוא ראיה מספקת להחלפה.\n'
    [ "$_fail" = 1 ] && return 1
    [ "$_unk" = 1 ] && return 2
    return 0
}

tools_core_run() {
    case "$1" in
        sysinfo) tools_core_sysinfo ;;
        smart-health) tools_core_smart_health ;;
        *) return 4 ;;
    esac
}

# --- the unified list, and the guarded run ---------------------------------------

tools_list() {
    # id|domain|title|risk|args[|what], built-ins first, then every module in
    # load order. A line without its four leading fields is dropped and said on
    # stderr, not folded into a nameless row. #2804: a tool that saves files
    # is not listed at all when this machine has nowhere to save them
    # (Nadav 31/10: missing, not grey) -- named once on stderr.
    tools_load
    _tlnd=""; tooldest_root || _tlnd=1; _tlh=""
    for _tp in core $TOOLS_DOMAINS; do
        _tlh="$_tlh$("tools_${_tp}_list" 2>/dev/null | while IFS= read -r _tl; do
            IFS='|' read -r _id _dom _title _risk _ <<EOF
$_tl
EOF
            if ! tools_id_ok "$_id" || [ -z "$_dom" ] || [ -z "$_title" ] || [ -z "$_risk" ]; then
                printf 'tools: %s: malformed line dropped: %s\n' "$_tp" "$_tl" >&2
            elif ! tools_selected "$_id"; then
                :
            elif [ -n "$_tlnd" ] && tooldest_needs "$_id"; then
                printf ' %s' "$_id"
            else
                printf '%s\n' "$_tl" >&3
            fi
        done)"
    done 3>&1
    [ -z "$_tlh" ] || printf 'tools: not offered -- %s:%s\n' "$TD_WHY" "$_tlh" >&2
}

_tools_find() {
    # $1 = id -> TOOL_PROVIDER, TOOL_LINE, TOOL_RISK; rc 1 when unknown.
    TOOL_PROVIDER=""; TOOL_LINE=""; TOOL_RISK=""
    for _tp in core $TOOLS_DOMAINS; do
        _hit=$("tools_${_tp}_list" 2>/dev/null | awk -F'|' -v id="$1" '$1 == id { print; exit }')
        [ -n "$_hit" ] || continue
        TOOL_PROVIDER=$_tp; TOOL_LINE=$_hit
        TOOL_RISK=$(printf '%s' "$_hit" | cut -d'|' -f4)
        return 0
    done
    return 1
}

tools_run() {
    # tools_run <id> [arg] [confirm]. The confirm check for rw/destroy runs
    # here, before the module is even called -- the guard lives in the
    # framework, a module cannot forget it. The confirm is still handed on:
    # the modules gate again with it (#1050). Output: $RUN_DIR/tool-<id>.out.
    _id=$1; _arg=${2:-}; _confirm=${3:-}
    tools_load
    tools_id_ok "$_id" || return 4
    _tools_find "$_id" || return 4
    tools_selected "$_id" || { log "tool $_id refused: not in the server's selection"; return 4; }
    mkdir -p "$RUN_DIR" 2>/dev/null
    if tools_busy; then   # #2804 (mockup 14): the toolbox is off while a disk here is written
        printf 'לא הורץ: המחשב כותב עכשיו לדיסק. הכלים זמינים כשהכתיבה מסתיימת.\n' > "$RUN_DIR/tool-$_id.out"
        log "tool $_id refused: a disk of this machine is being written"; return 2
    fi
    case "$TOOL_RISK" in
        ro) ;;
        *)  # rw, destroy -- and any risk word this file does not know reads
            # as destroy: an unknown label must not open a door (principle 5).
            _name=$(tools_machine_name)
            if [ -z "$_name" ] || [ "$_confirm" != "$_name" ]; then
                log "tool $_id ($TOOL_RISK) refused: confirmation does not match the machine name"
                return 3
            fi ;;
    esac
    _out="$RUN_DIR/tool-$_id.out"
    log "tool $_id ($TOOL_RISK) running via $TOOL_PROVIDER${_arg:+ with arg $_arg}"
    { case "$_arg" in *,*) tools_run_many "$_id" "$_arg" "$_confirm" "$TOOL_LINE" ;; *) "tools_${TOOL_PROVIDER}_run" "$_id" "$_arg" "$_confirm" ;; esac; } > "$_out" 2>&1   # #3995: a comma = several disks
    _rc=$?
    log "tool $_id finished rc=$_rc"
    return $_rc
}

# --- the kiosk side (guibridge.sh dispatches here) ----------------------------------

tools_gui_list() {
    # $GUI_DIR/tools: first line machine=<name the confirm window sends>, then
    # the tools_list rows. Atomic, like every file the GUI polls. #2804: and
    # the partition picker's $GUI_DIR/tool-parts (tooldest.sh); a picker that
    # could not be read is no file and a log line, never a failed list.
    { printf 'machine=%s\n' "$(tools_machine_name)"; tools_list; } > "$GUI_DIR/tools.next" &&
        mv "$GUI_DIR/tools.next" "$GUI_DIR/tools" || return 1
    tools_gui_parts || log "tool-list: the partitions could not be read -- no $GUI_DIR/tool-parts"; command -v tools_gui_winparts >/dev/null 2>&1 && { tools_gui_winparts || log "tool-list: no Windows scan -- no $GUI_DIR/tool-winparts"; }   # #3058/#3993
    tools_photorec_prev || log "tool-list: an unfinished photorec run could not be looked up -- no $GUI_DIR/photorec-prev"
}

# synchronous, except the photorec wizard (an arg with ':'): that runs in the background (tools_gui_bg below), so the
# record loop stays free for "tool-stop" and the progress file -- on the cloner too, whose dispatch calls this.
tools_gui_run() {
    case "$1" in
        "tool-run|photorec|"*:*) tools_gui_bg "$1" ;;
        *) tools_gui_prep "$1" && tools_gui_exec ;;
    esac
}

tools_gui_prep() {
    # $1 = the record token: tool-run|<id>|<arg>|<confirm>. The old result is
    # removed first so the GUI never reads a stale one as this run's; the new
    # one is id|rc|<path>|<seq>, seq strictly increasing per kiosk session.
    # Sets _id/_arg/_confirm/_seq for tools_gui_exec. A refusal returns 1 here,
    # in the kiosk loop, so gui_records still toasts it.
    # #1303: the GUI hides the button on menu_tools=0, but a record can still
    # arrive; the gate is here. Off (v1) or unreadable = no run, no result.
    tools_on || { log "tool-run refused: the toolbox is off in this edition"; return 1; }
    _tok=$1
    IFS='|' read -r _ _id _arg _confirm _ <<EOF
$_tok
EOF
    tools_id_ok "$_id" || return 1
    case "$_arg" in *[!A-Za-z0-9_./:@,-]*) return 1 ;; esac   # ',' = #3995: several disks
    rm -f "$GUI_DIR/tool-result" || return 1
    _seq=$(cat "$GUI_DIR/tool-seq" 2>/dev/null); case "$_seq" in ''|*[!0-9]*) _seq=0 ;; esac
    _seq=$((_seq + 1)); printf '%s\n' "$_seq" > "$GUI_DIR/tool-seq" || return 1
    # The name the server registered for this machine (station.json is the
    # kiosk's own fresh copy of /agent/state); absent = hostname fallback.
    MACHINE_NAME=$(jq -r '.name // empty' "$GUI_DIR/station.json" 2>/dev/null | tr -d '\r')
    export MACHINE_NAME
}

tools_gui_exec() {
    # Returns 0 whenever a result was written -- a tool's own rc is a result,
    # not a failed action (gui_records would toast it as one).
    tools_run "$_id" "$_arg" "$_confirm"
    _rc=$?
    # photorec: what it left unfinished is looked up again BEFORE the result lands, so the next open offers "המשך"
    [ "$_id" != photorec ] || tools_photorec_prev || log "tool-run: photorec-prev could not be refreshed"
    printf '%s|%s|%s|%s\n' "$_id" "$_rc" "$RUN_DIR/tool-$_id.out" "$_seq" > "$GUI_DIR/tool-result.next" &&
        mv "$GUI_DIR/tool-result.next" "$GUI_DIR/tool-result"
}

# #3057: a tool runs for minutes to hours (ddrescue, nwipe). In the kiosk's record loop it blocked every other
# record, `touch` included, and the machine powered itself off mid-run. Now the loop starts it and moves on.
# tool.running holds the job's pid; idle_exempt (idle.sh) reads it, so a running tool is activity, as a write is.
# A dead pid (a killed kiosk) is no tool: the clock runs again, and no result is invented.
tools_running() {
    [ -s "$RUN_DIR/tool.running" ] || return 1
    IFS= read -r _tr_pid < "$RUN_DIR/tool.running" && [ -n "$_tr_pid" ] && kill -0 "$_tr_pid" 2>/dev/null
}

tools_gui_bg() {
    tools_running && { log "tool-run refused: a tool is already running"; return 1; }
    tools_gui_prep "$1" || return 1
    ( bg_detach_fds; tools_gui_exec || log "tool $_id: the result record was not written"; rm -f "$RUN_DIR/tool.running" ) &
    printf '%s\n' "$!" > "$RUN_DIR/tool.running"
}
