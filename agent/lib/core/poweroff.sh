# poweroff.sh -- arm_wol, safe_poweroff, finish_and_stop (split out of common.sh, #3127).
# common.sh sources this file, so everything that loads common.sh alone keeps them.
# POSIX sh (busybox ash). No bashisms.

#: מה עושים כשמשימה הסתיימה בהצלחה. **בלי override מפורש הברירה נגזרת
#: מהתפקיד**: תחנת כיתה מאתחלת, בנייה/שיכפול מתכבים — מגירה מוחלפת
#: במכונה כבויה (נספח א׳), ולכן כיבוי הוא השלב הבא של הסבב ולא כשל.
#: אבל במעבדה מרוחקת אין מי שידליק, ולכן כלי התכנאי כותב `reboot`
#: מפורש. הערך נכתב בזמן בניית ה-initramfs (`--after-task`) ואינו מגיע
#: משורת הפקודה של הקרנל — שם מותר רק `imagesrv.server`
#: ו-`imagesrv.mode` (עיקרון 2).
arm_wol() {
    # Read back the NIC state: a successful set alone is not evidence (#587).
    command -v ethtool >/dev/null 2>&1 || {
        log "wol: ethtool unavailable -- no interface armed"
        return 1
    }
    _wol_supported=0
    _wol_failed=0
    for _wol_path in "${SYSROOT:-}/sys/class/net/"*; do
        [ -e "$_wol_path" ] || continue
        _wol_n=${_wol_path##*/}
        [ "$_wol_n" = lo ] && continue
        [ -d "$_wol_path/wireless" ] && continue
        if ! _wol_info=$(ethtool "$_wol_n" 2>/dev/null); then
            log "wol: $_wol_n -- cannot read capabilities"
            _wol_failed=$((_wol_failed + 1))
            continue
        fi
        case "$(printf '%s\n' "$_wol_info" | awk '/Supports Wake-on:/ {print $3}')" in
            *g*) _wol_supported=$((_wol_supported + 1)) ;;
            *) log "wol: $_wol_n -- MagicPacket unsupported"; continue ;;
        esac
        if ! ethtool -s "$_wol_n" wol g >/dev/null 2>&1; then
            log "wol: $_wol_n -- arming command failed"
            _wol_failed=$((_wol_failed + 1))
            continue
        fi
        if ! _wol_info=$(ethtool "$_wol_n" 2>/dev/null); then
            log "wol: $_wol_n -- cannot read back arming"
            _wol_failed=$((_wol_failed + 1))
            continue
        fi
        case "$(printf '%s\n' "$_wol_info" | awk '/^[[:space:]]*Wake-on:/ {print $2}')" in
            *g*) log "wol: $_wol_n armed" ;;
            *) log "wol: $_wol_n -- arming did not take"; _wol_failed=$((_wol_failed + 1)) ;;
        esac
    done
    [ "$_wol_supported" -gt 0 ] && [ "$_wol_failed" -eq 0 ]
}

# wol_prearm <why> (#5591): arm_wol ahead of an exit that does not go through safe_poweroff -- init's fail(), the watchdog's
# reboot, die_local, and the agent's start (kill -9 reached `reboot -f` and the machine never woke: no arm_wol on that road).
# Best effort and never fatal: the exit it precedes must happen. Said either way -- "not armed" is not "armed".
command -v log >/dev/null 2>&1 || log() { echo "$*" >&2; }   # init's fail() and the watchdog's shell have no common.sh
wol_prearm() {
    if arm_wol; then log "${1:-exit}: wake-on-LAN armed ahead of the exit"
    else log "${1:-exit}: wake-on-LAN NOT armed ahead of the exit -- the machine may stay off until the power button"; fi
    return 0
}

# #3127 (B-SYS-03/04): the log says what the power path did, its exit code and how long it took.
# _pw_secs <start-epoch>: whole seconds since then, "?" when either clock read failed -- never a made-up 0.
_pw_secs() {
    [ -n "$1" ] && _pw_n=$(date +%s 2>/dev/null) && [ -n "$_pw_n" ] && echo $((_pw_n - $1)) || echo "?"
}

# _pw_sync <label>: sync, and the log line with its rc and seconds. Returns sync's rc.
_pw_sync() {
    _pw_t=$(date +%s 2>/dev/null) || _pw_t=
    sync; _pw_rc=$?
    log "$1: sync rc=$_pw_rc after $(_pw_secs "$_pw_t")s"
    return $_pw_rc
}

safe_poweroff() {
    # Every S5 path ends here. Failure is persisted before the last hello;
    # staying on leaves the ordinary heartbeat another chance if it fails.
    # POWEROFF_WHY names a refusal for a screen to say (#1483): wol|poweroff;
    # power.fail is the one every screen draws (guistate.sh gui_hello_state).
    POWEROFF_WHY=""; rm -f "$RUN_DIR/power.fail" "$RUN_DIR/power.busy"
    if ! arm_wol; then
        printf '%s\n' false > "$RUN_DIR/wol_armed"
        log "wol: not all supported wired interfaces were armed -- not powering off"
        command -V send_hello >/dev/null 2>&1 && send_hello || :
        POWEROFF_WHY=wol; return 1
    fi
    rm -f "$RUN_DIR/wol_armed"
    if [ -n "${2:-}" ]; then "$2" || return 1; fi
    log "${1:-power}: powering off with wake-on-LAN armed"
    # #1569 case 14: the sync can take a while (a dying disk); every screen says so, in the words restore and local clone already use (guistate.sh toast)
    echo "מכבה את המחשב…" > "$RUN_DIR/power.busy" 2>/dev/null || log "${1:-power}: the 'powering off' notice could not be written"
    if [ "${IMAGESRV_TEST:-0}" = 1 ]; then echo "TEST-POWEROFF"; return 0; fi
    _pw_sync "${1:-power}" || :
    _po_t=$(date +%s 2>/dev/null) || _po_t=
    # #1483: -f. PID 1 is agent/init, a shell: busybox poweroff without -f only
    # signals it, the kernel drops the signal, and it exits 0 -- still on.
    poweroff -f
    _po_rc=$?; log "${1:-power}: poweroff -f returned rc=$_po_rc -- the machine is still on (after $(_pw_secs "$_po_t")s)"
    rm -f "$RUN_DIR/power.busy"   # the notice is over: the refusal below replaces it
    echo "המחשב לא כובה: פקודת הכיבוי חזרה (rc=$_po_rc). כבו אותו בכפתור ההפעלה." > "$RUN_DIR/power.fail"
    POWEROFF_WHY=poweroff; return 1
}

finish_and_stop() {
    # הנתיב ניתן להזרקה כדי שטסט יריץ את הפונקציה **הזאת** ולא עותק
    # שלה. טסט שמשכפל את הלוגיקה עובר גם כשהמימוש נסחף.
    _f="${AFTER_TASK_FILE:-/etc/imagesrv/after-task}"
    _after=""
    [ -r "$_f" ] && _after=$(cat "$_f")
    # ערך מפורש (poweroff/reboot) גובר תמיד — זה מה שכלי התכנאי כותב
    # לצי המעבדה (tools/lab/after-task-reboot.sh). בלי ערך מפורש
    # (auto/ריק/חסר) הברירה נגזרת מהתפקיד: תחנת כיתה מאתחלת כי אדם
    # ממתין לידה, ומכונת בנייה/שיכפול מתכבה כי מגירה מוחלפת במכונה
    # כבויה (נספח א׳). כל שאר המצבים — כולל role ריק או לא-מוכר —
    # נופלים לכיבוי, הברירה הבטוחה (עיקרון 1). ה-role הוא D_ROLE,
    # שנקבע ב-read_answer מתשובת ה-hello והוא גלובלי לתהליך.
    case "$_after" in
        reboot|poweroff) ;;
        *)
            case "${D_ROLE:-}" in
                classroom|student) _after=reboot ;;
                *)                  _after=poweroff ;;
            esac
            ;;
    esac
    case "$_after" in
        reboot)
            log "task complete -- rebooting (after-task=reboot)"
            _pw_sync reboot || :
            _po_t=$(date +%s 2>/dev/null) || _po_t=
            reboot -f
            _po_rc=$?; log "reboot -f returned rc=$_po_rc -- the machine is still on (after $(_pw_secs "$_po_t")s)"
            return $_po_rc
            ;;
        *)
            safe_poweroff "task complete"
            ;;
    esac
}
