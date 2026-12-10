#!/bin/sh
# gui-bridge.sh -- the install GUI's only door to the engine (#1190 part 2).
# POSIX sh (busybox ash). The native GUI fork/execs this with ONE action in
# argv and a JSON object on stdin (the form as the person filled it), and
# reads key=value lines from stdout -- the same exchange main.c already
# uses for --auth-cmd. Exit 0 = the call itself worked (validation errors are
# data: errors.<field>=...); non-zero = the bridge could not do its job, and
# the GUI says "the installer is not available (<action>)", never "ok".
#
#   inventory      disk= lines (imagesrv-install --inventory) + nic= lines
#                  + virt= and raid_default= (#1989) + lab_overlay= (#1412)
#   validate       the form (+ step) -> errors.<field>=... or nothing
#   apply          writes the answers (0600), starts the engine, job=
#   progress       the engine's state file, plus output= for the log tail
#   check-primary  GET https://<primary>:7700/api/interserver/v1/alive (#1310);
#                  green only with name + fingerprint of the key TLS showed
#   finish         what the done screen shows after a reboot-less handoff
#   eject          eject the install medium (reported, never fatal)
#   reboot         reboot -f; only the GUI's "restart" (button/countdown, #1250)
#   boot-local     eject + reboot, for a disk that already carries ImageSrv
#
# No jq-less JSON parsing: jq is in the image (agent/ uses it). Every value
# the GUI sends is read with `jq -r`, never eval'd.
set -u
LC_ALL=C; export LC_ALL

case "$0" in */*) BRIDGE_DIR=${0%/*} ;; *) BRIDGE_DIR=. ;; esac
BRIDGE_DIR=$(CDPATH="" cd "$BRIDGE_DIR" && pwd) || exit 2
ENGINE="${ENGINE:-$BRIDGE_DIR/imagesrv-install}"
RUN_DIR="${RUN_DIR:-/run/imagesrv}"
STATE_FILE="${STATE_FILE:-$RUN_DIR/install.state}"
ANSWERS="${ANSWERS:-$RUN_DIR/answers}"
ENGINE_LOG="${ENGINE_LOG:-$RUN_DIR/install.log}"
DHCP_DIR="${DHCP_DIR:-$RUN_DIR/dhcp}"
SYSROOT="${SYSROOT:-}"
MEDIA_FILE="${MEDIA_FILE:-$RUN_DIR/install-media}"
CDROM="${CDROM:-/cdrom}"   # imagesrv-installer's mount point of the install medium
# #1310: the last GREEN check (url/name/version/fingerprint). Only this file
# puts primary_fingerprint into the answers -- never the form the GUI sent.
PRIMARY_CHECK="${PRIMARY_CHECK:-$RUN_DIR/primary-check}"
# #2144: the engine's clock check (installer/lib/clock.sh); no file = not checked.
CLOCK_FILE="${CLOCK_FILE:-$RUN_DIR/clock-check}"
PRIMARY_ALIVE_PATH=/api/interserver/v1/alive
# shellcheck source=installer/lib/answers.sh
. "$BRIDGE_DIR/lib/answers.sh"   # normalize_primary_url -- one rule, engine and GUI
# shellcheck source=installer/lib/fielderrors.sh
. "$BRIDGE_DIR/lib/fielderrors.sh"   # field_for_code, he_for_code (#1503)
# shellcheck source=installer/lib/raid.sh
. "$BRIDGE_DIR/lib/raid.sh"          # virt_kind, raid_default, raid_eligible_count (#1989)
# shellcheck source=installer/lib/nics.sh
. "$BRIDGE_DIR/lib/nics.sh"          # nic_rows, nic_model (#2096) -- the inventory's nic= lines

ACTION=${1:-}; [ -n "$ACTION" ] || { echo 'usage: gui-bridge.sh <action> < form.json' >&2; exit 2; }
INPUT=$(cat)
[ -n "$INPUT" ] || INPUT='{}'
command -v jq >/dev/null 2>&1 || { echo 'gui-bridge: jq is missing from this image' >&2; exit 3; }

field() { printf '%s' "$INPUT" | jq -r --arg k "$1" '.[$k] // "" | tostring' 2>/dev/null; }
# One line per key, always: a value never carries a line break to the GUI (#1310).
emit() { printf '%s=%s\n' "$1" "$(printf '%s' "$2" | tr '\r\n' '  ')"; }

# --- the form -> an answers file (never printed; the password stays in the file) --
write_answers() {
    _wa_out=$1; _wa_if=$(field interface); _wa_mac=
    [ -n "$_wa_if" ] && _wa_mac=$(nic_mac "$_wa_if")   # nics.sh: an unreadable address is empty, and the log says so (#3131)
    _wa_user=$(field admin_user); [ -n "$_wa_user" ] || _wa_user="admin"
    umask 077
    {
        emit disk "$(field disk)"
        emit role "$(field role)"
        _wa_purl=; _wa_pfp=
        if [ "$(field role)" = secondary ]; then
            _wa_purl=$(normalize_primary_url "$(field primary_url)") || _wa_purl=$(field primary_url)
            # The record is exactly two lines, url= then fingerprint=; an extra
            # or repeated key is not a green check (#1310).
            [ "$(wc -l < "$PRIMARY_CHECK" 2>/dev/null)" = 2 ] && [ "$(sed -n 1p "$PRIMARY_CHECK")" = "url=$_wa_purl" ] \
                && _wa_pfp=$(sed -n '2s/^fingerprint=\([0-9a-f]\{64\}\)$/\1/p' "$PRIMARY_CHECK")
        else
            _wa_purl=$(field primary_url)
        fi
        emit primary_url "$_wa_purl"
        emit primary_fingerprint "$_wa_pfp"
        emit servers_if "$_wa_if"
        emit servers_mac "$_wa_mac"
        emit servers_mode "$(field mode)"
        if [ "$(field mode)" = static ]; then
            emit servers_addr "$(field address)"; emit servers_mask "$(field netmask)"
            emit servers_gw "$(field gateway)"; emit servers_dns "$(field dns)"
        else
            emit servers_addr ''; emit servers_mask ''; emit servers_gw ''; emit servers_dns ''
        fi
        emit hostname "$(field hostname)"
        emit timezone "$(field timezone)"
        emit ntp_servers "$(field ntp_servers)"   # #2144: empty = automatic
        emit clock_manual "$(field clock_manual)"   # #2765: empty = a time source; else the time, and no time server
        emit backup_time "$(field backup_time)"; emit backup_reserve_gb "$(field backup_reserve_gb)"   # #1956
        emit backup_enabled "$(field backup_enabled)"   # #2865: empty = on; false = "בלי גיבוי כרגע"
        emit admin_user "$_wa_user"
        # Before the admin screen the password is legitimately empty; the engine's
        # own check ("admin_pass must not be empty") belongs to step 4+, not to
        # a disk/role/network validation. A placeholder keeps the dry-run honest
        # for every other field; apply always sends the real one.
        secret_answer admin_pass password; secret_answer root_pass root_password   # #1632: root's too
        # #1989: the GUI's RAID choice; a form without one is "no RAID".
        _wa_raid=$(field raid_level); _wa_spares=$(field raid_spares)
        emit raid_level "${_wa_raid:-none}"; emit raid_disks "$(field raid_disks)"; emit raid_spares "${_wa_spares:-0}"
    } > "$_wa_out"
}

secret_answer() { if [ -n "$(field "$2")" ] || [ "${_wa_placeholder:-0}" = 0 ]; then emit "$1" "$(field "$2")"; else emit "$1" "not-yet-asked-1!"; fi; }
pw_errors() {   # #1632: one rule for both passwords -- the field, its confirmation, the mismatch line
    _pe_p=$(field "$1"); _pe_c=$(field "$2"); _pe_bad=0
    [ "${#_pe_p}" -ge 8 ] || { emit "errors.$1" 'לפחות 8 תווים'; _pe_bad=1; }
    case "$_pe_p" in *[A-Za-z]*) ;; *) emit "errors.$1" 'נדרשת לפחות אות אחת'; _pe_bad=1 ;; esac
    case "$_pe_p" in *[0-9]*) ;; *) emit "errors.$1" 'נדרשת לפחות ספרה אחת'; _pe_bad=1 ;; esac
    case "$_pe_p" in *[!A-Za-z0-9]*) ;; *) emit "errors.$1" 'נדרש לפחות תו מיוחד אחד'; _pe_bad=1 ;; esac
    [ "$_pe_p" = "$_pe_c" ] || { emit "errors.$2" "$3"; _pe_bad=1; }
    return $_pe_bad
}
password_errors() { pw_errors password password_confirm 'הסיסמאות שהזנת אינן תואמות'; _pr_bad=$?
    pw_errors root_password root_password_confirm 'סיסמאות ה-root שהזנת אינן תואמות' || _pr_bad=1; return $_pr_bad; }

# Run the engine's own validation (--dry-run: no command touches a disk) on
# the form as an answers file; the first failure names the field.
engine_validate() {
    _ev_tmp="$RUN_DIR/validate.$$"; write_answers "$_ev_tmp"
    _ev_err=$("$ENGINE" "$_ev_tmp" --dry-run --state "$RUN_DIR/validate.state.$$" 2>&1 >/dev/null); _ev_rc=$?
    rm -f "$_ev_tmp" "$RUN_DIR/validate.state.$$"
    [ "$_ev_rc" -eq 0 ] && return 0
    _ev_code=$(printf '%s\n' "$_ev_err" | sed -n 's/^installer: \[\([a-z-]*\)\].*/\1/p' | head -n1)
    _ev_msg=$(printf '%s\n' "$_ev_err" | sed -n 's/^installer: \[[a-z-]*\] //p' | head -n1)
    [ -n "$_ev_msg" ] || _ev_msg=$(printf '%s\n' "$_ev_err" | tail -n1)
    printf 'gui-bridge: validation [%s] %s\n' "${_ev_code:-unknown}" "$_ev_msg" >&2   # the English line is the log
    emit "errors.$(field_for_code "${_ev_code:-unknown}")" "$(he_for_code "${_ev_code:-unknown}")"
    return 1
}

# #1412: what the ISO says of its own initrd -- build-iso.sh writes lab_overlay
# (true only with --lab). lab / clean from a JSON boolean only; no file, bad
# JSON, no key or any other type is "unchecked", never clean (principle 5).
lab_overlay_state() {
    _lo=$(jq -r 'if (.lab_overlay | type | IN("boolean")) then (if .lab_overlay then "lab" else "clean" end)
                 else "unchecked" end' "$CDROM/imagesrv-iso.json" 2>/dev/null) || _lo=unchecked
    case "$_lo" in lab|clean) printf '%s' "$_lo" ;; *) printf unchecked ;; esac
}

do_inventory() {
    _di_inv=$("$ENGINE" --inventory) || { echo 'gui-bridge: engine inventory failed' >&2; return 4; }
    printf '%s
' "$_di_inv"
    nic_rows
    # #1989: virtual servers get no RAID (the host does it); metal gets the
    # default for its count of suitable disks (2 -> raid1, 3 -> raid5, 4+ -> raid10).
    _di_virt=$(virt_kind); _di_n=$(printf '%s
' "$_di_inv" | raid_eligible_count)
    emit virt "$_di_virt"; emit raid_default "$(raid_default "$_di_n" "$_di_virt")"
    emit lab_overlay "$(lab_overlay_state)"
    _di_role=standalone; _di_if=
    for _d in "$SYSROOT"/sys/class/net/*; do _n=${_d##*/}; [ "$_n" = lo ] && continue
        [ -r "$DHCP_DIR/$_n" ] && grep -q '^state=lease$' "$DHCP_DIR/$_n" && { _di_if=$_n; break; }; done
    emit role "$_di_role"; emit primary_url ''; emit interface "$_di_if"; emit mode dhcp
    emit hostname imagesrv-server; emit timezone Asia/Jerusalem; emit admin_user admin
}

do_validate() {
    _dv_step=$(field step); _dv_bad=0
    case "$_dv_step" in
        ''|5) engine_validate || _dv_bad=1; password_errors || _dv_bad=1 ;;
        4) password_errors || _dv_bad=1 ;;
        *) _wa_placeholder=1; engine_validate || _dv_bad=1; _wa_placeholder=0 ;;
    esac
    return 0
}

do_apply() {
    if [ -s "$STATE_FILE" ] && grep -qE '^state=(partitioning|bootstrap|packages|bootloader|finishing)$' "$STATE_FILE"; then
        emit job running; return 0
    fi
    engine_validate || return 0
    password_errors || return 0
    mkdir -p "$RUN_DIR" && write_answers "$ANSWERS" || { echo 'gui-bridge: cannot write the answers' >&2; return 4; }
    printf 'state=partitioning\npct=0\ntitle=starting\n' > "$STATE_FILE"
    rm -f "$CLOCK_FILE"   # #2144: a previous attempt's answer is not this one's
    INSTALL_LOG="$ENGINE_LOG"; export INSTALL_LOG   # C-SYS-06 (#3131): the engine copies this log to the server (finish.sh keep_install_log)
    ( CLOCK_FILE="$CLOCK_FILE" "$ENGINE" "$ANSWERS" --state "$STATE_FILE" > "$ENGINE_LOG" 2>&1 ) &
    emit job "$!"
}

# #2809: "Input/output error" (mke2fs on metal, #2775) is the drive, its cable or its
# port answering -- not the installer. A failed install says so in Hebrew, and the
# line is always in the technical details: the tail alone had cut it off. Control
# characters (mke2fs's backspace progress) are dropped; they drew as boxes.
IO_ERROR_HE='שגיאת כתיבה לדיסק. ייתכן שהדיסק, הכבל או השקע תקולים. נסו כבל, שקע או דיסק אחר.'
log_clean() { sed 's/\x1b\[[0-9;]*m//g' | tr -d '\000-\010\013-\037\177'; }

do_progress() {
    [ -r "$STATE_FILE" ] || { emit state ready; return 0; }
    cat "$STATE_FILE"
    [ -r "$ENGINE_LOG" ] || return 0
    _dp_io=$(grep -F 'Input/output error' "$ENGINE_LOG" | tail -n 1)
    if [ -n "$_dp_io" ] && grep -qx 'state=failed' "$STATE_FILE"; then emit error "$IO_ERROR_HE"; fi
    {
        if [ -n "$_dp_io" ] && ! tail -n 20 "$ENGINE_LOG" | grep -qF "$_dp_io"; then printf '%s\n' "$_dp_io"; fi
        tail -n 20 "$ENGINE_LOG"
    } | log_clean | sed 's/^/output=/'
    return 0
}

# #1310 (Nadav 12/10, option A): the secondary's one call to the primary --
# "are you there?". Green = HTTP 200 + exactly {name, version, fingerprint}
# + that fingerprint is the SHA-256 of the key TLS showed. Anything else is
# red with its reason, never green (principle 5); each check first forgets
# the previous green.
check_fail() { rm -f "$_cp_tmp".*; emit ok 0; emit error "$1"; return 0; }

do_check_primary() {
    rm -f "$PRIMARY_CHECK"
    _cp_url=$(normalize_primary_url "$(field primary_url)") || {
        emit ok 0; emit error 'כתובת לא תקינה: הקלד את כתובת ה-IP (או השם) של השרת הראשי'; return 0; }
    _cp_host=${_cp_url#https://}; _cp_host=${_cp_host%:7700}
    mkdir -p "$RUN_DIR" || { echo 'gui-bridge: cannot create the run dir' >&2; return 4; }
    _cp_tmp="$RUN_DIR/check.$$"; _cp_t0=$(date +%s) || _cp_t0=
    curl -k -sS --max-time 5 -o "$_cp_tmp.body" -w '%{http_code}\n%{certs}' \
        "$_cp_url$PRIMARY_ALIVE_PATH" > "$_cp_tmp.meta" 2> "$_cp_tmp.err"
    _cp_rc=$?; _cp_t1=$(date +%s) || _cp_t1=; _cp_took='?'
    case "$_cp_t0$_cp_t1" in ''|*[!0-9]*) ;; *) [ -z "$_cp_t0" ] || [ -z "$_cp_t1" ] || _cp_took=$((_cp_t1 - _cp_t0)) ;; esac
    printf 'gui-bridge: check-primary %s:7700 curl rc=%s after %s s\n' "$_cp_host" "$_cp_rc" "$_cp_took" >&2   # C-NET-03 (#3118): rc and time; an unreadable clock is ?, not 0
    case "$_cp_rc" in
        0) _cp_why= ;;
        6) _cp_why="השם $_cp_host לא נפתר לכתובת (DNS). הקלד את כתובת ה-IP של השרת הראשי" ;;
        7) _cp_why="אין נתיב אל $_cp_host בפורט 7700: בדוק את הכתובת, ושחומת האש של אתר זה מתירה יציאה אליה"
           grep -qi refused "$_cp_tmp.err" && _cp_why="$_cp_host דחה את החיבור בפורט 7700 (refused): השרת הראשי אינו מאזין שם, או שחומת האש של האתר הראשי אינה מעבירה את 7700 אליו" ;;
        28) _cp_why="אין תשובה מ-$_cp_host בפורט 7700 תוך 5 שניות (timeout): חומת אש חוסמת בשקט, או שהכתובת שגויה" ;;
        35|53|54|58|59|60|66|80|83|90|91) _cp_why="מו\"מ ה-TLS עם $_cp_host:7700 נכשל (curl $_cp_rc): בפורט הזה עונה משהו שאינו השרת הראשי" ;;
        52|56) _cp_why="$_cp_host:7700 סגר את החיבור בלי תשובה: זה אינו שרת ImageSrv ראשי" ;;
        *) _cp_why="בדיקת החיבור אל $_cp_host:7700 נכשלה (curl $_cp_rc)" ;;
    esac
    [ -z "$_cp_why" ] || { check_fail "$_cp_why"; return 0; }
    _cp_code=$(head -n1 "$_cp_tmp.meta")
    [ "$_cp_code" = 200 ] || { check_fail "$_cp_host:7700 ענה HTTP $_cp_code: זה אינו שרת ImageSrv ראשי (או גרסה ישנה בלי בדיקת חיבור)"; return 0; }
    jq -e '(type | IN("object")) and (keys | IN(["fingerprint", "name", "version"]))
           and (.name | type | IN("string")) and (.name | test("^.{1,63}$") and (test("[[:cntrl:]]") | not))
           and (.fingerprint | type | IN("string")) and (.fingerprint | test("^[0-9a-f]{64}$"))
           and (.version | type | IN("string", "null")) and ((.version // "v") | test("^[A-Za-z0-9._+-]{1,64}$"))' "$_cp_tmp.body" >/dev/null 2>&1 \
        || { check_fail "$_cp_host:7700 ענה, אבל לא בתשובת השרת הראשי (name/version/fingerprint): זה אינו שרת ImageSrv ראשי"; return 0; }
    _cp_name=$(jq -r '.name' "$_cp_tmp.body"); _cp_ver=$(jq -r '.version // ""' "$_cp_tmp.body")
    _cp_fp=$(jq -r '.fingerprint' "$_cp_tmp.body")
    # The key TLS really showed (the first certificate curl printed). Each
    # step is checked: a failed openssl must not hash an empty input.
    sed -n '/-----BEGIN CERTIFICATE-----/,/-----END CERTIFICATE-----/p' "$_cp_tmp.meta" > "$_cp_tmp.pem"
    openssl x509 -in "$_cp_tmp.pem" -pubkey -noout > "$_cp_tmp.pub" 2> "$_cp_tmp.err" \
        && openssl pkey -pubin -in "$_cp_tmp.pub" -outform DER -out "$_cp_tmp.der" 2> "$_cp_tmp.err" \
        && _cp_seen=$(sha256sum < "$_cp_tmp.der") \
        || { check_fail "לא ניתן לקרוא את התעודה ש-$_cp_host:7700 הציג (openssl), ולכן החיבור לא אומת"; return 0; }
    _cp_seen=${_cp_seen%% *}
    [ "${#_cp_seen}" -eq 64 ] && [ "$_cp_seen" = "$_cp_fp" ] \
        || { check_fail "טביעת האצבע בתשובה אינה של התעודה ש-$_cp_host:7700 הציג: זה אינו השרת הראשי"; return 0; }
    printf 'url=%s\nfingerprint=%s\n' "$_cp_url" "$_cp_fp" > "$PRIMARY_CHECK" \
        || { check_fail 'לא ניתן לשמור את תוצאת הבדיקה'; return 0; }
    rm -f "$_cp_tmp".*
    emit ok 1; emit name "$_cp_name"; emit version "$_cp_ver"; emit fingerprint "$_cp_fp"
}

do_finish() {
    [ -r "$STATE_FILE" ] && cat "$STATE_FILE" || emit state ready
    _df_if=$(sed -n 's/^servers_if=//p' "$ANSWERS" 2>/dev/null | head -n1)
    _df_addr=$(sed -n 's/^servers_addr=//p' "$ANSWERS" 2>/dev/null | head -n1)
    [ -n "$_df_addr" ] || _df_addr=$(sed -n 's/^address=//p' "$DHCP_DIR/$_df_if" 2>/dev/null | head -n1)
    [ -n "$_df_addr" ] && emit console_url "https://${_df_addr%%/*}"
    emit user "$(sed -n 's/^admin_user=//p' "$ANSWERS" 2>/dev/null | head -n1)"
    # #2144: the engine's clock record, or "unchecked" -- a missing or
    # unreadable record is never "synced" (principle 5)
    _df_clock=$(sed -n 's/^clock=//p' "$CLOCK_FILE" 2>/dev/null | head -n1)
    case "$_df_clock" in synced|unsynced|unchecked|manual) ;; *) _df_clock=unchecked ;; esac   # manual: #2765
    emit clock "$_df_clock"
    emit clock_server "$(sed -n 's/^clock_server=//p' "$CLOCK_FILE" 2>/dev/null | head -n1)"
    [ "$_df_clock" = synced ] && emit clock_offset_ms "$(sed -n 's/^clock_offset_ms=\([0-9]*\)$/\1/p' "$CLOCK_FILE" 2>/dev/null | head -n1)"
    return 0
}

do_eject() {
    _de_dev=$(cat "$MEDIA_FILE" 2>/dev/null || printf '')
    [ -n "$_de_dev" ] || { emit ejected 0; emit error 'no install medium recorded'; return 0; }
    umount /cdrom 2>/dev/null
    if eject "$_de_dev" 2>/dev/null; then emit ejected 1; else emit ejected 0; emit error "eject $_de_dev failed (remove the medium by hand)"; fi
}

case "$ACTION" in
    inventory|interfaces) do_inventory ;;
    validate) do_validate ;;
    apply) do_apply ;;
    progress) do_progress ;;
    check-primary) do_check_primary ;;
    finish) do_finish ;;
    eject) do_eject ;;
    reboot) sync; reboot -f ;;
    boot-local) do_eject; sync; reboot -f ;;
    *) echo "gui-bridge: unknown action $ACTION" >&2; exit 2 ;;
esac
