# tools_disk.sh -- #649 domain disk: the wipe-before-handover tools.
# POSIX sh (busybox ash). Sourced by tools.sh; safe alone in tests.
#
# #1050: only the ids Nadav chose in server/tools_catalog.json live here --
# the twelve read-only inspection tools of the original module were removed,
# not hidden. The framework (tools.sh) already refuses destroy without the
# machine name; the gate below repeats it with the same name so the module
# is safe when called alone.

tools_disk_list() {
    cat <<'EOF'
disk-blkdiscard|wipe|מחיקת SSD מהירה (TRIM לכל הבלוקים)|destroy|disk:הדיסק למחיקה|מוחק SSD ב-TRIM לכל הבלוקים, לפני מסירת מחשב או החזרה למעבדה.
disk-hdparm-erase|wipe|מחיקה מאובטחת ATA (hdparm)|destroy|disk:הדיסק למחיקה|מוחק ברמת הבקר בדיסק ישן (לא NVMe), כשדרושה מחיקה חזקה יותר מ-TRIM.
disk-nvme-format|wipe|פורמט NVMe עם SES=1|destroy|disk:דיסק NVMe למחיקה|מוחק נתוני משתמש בדיסק NVMe, לפני מסירה כשהדיסק הוא NVMe.
disk-dd-zero|wipe|דריסה באפסים (dd) — גיבוי איטי|destroy|disk:הדיסק למחיקה|דורס באפסים כשאין TRIM (דיסק מכני); איטי, גיבוי לשיטות המהירות.
disk-wipefs-all|wipe|מחיקת חתימות מערכת קבצים|destroy|disk:הדיסק למחיקה|מוחק חתימות כדי שהדיסק ייראה בלי מערכת קבצים, בלי למחוק את כל הנתונים.
EOF
}

_tools_disk_host() {
    if [ -n "${MACHINE_NAME:-}" ]; then printf '%s\n' "$MACHINE_NAME"
    else hostname 2>/dev/null || printf 'unknown\n'; fi
}

_tools_disk_confirm_ok() {
    _exp=$(_tools_disk_host)
    [ -n "$1" ] && [ "$1" = "$_exp" ]
}

_tools_disk_need() {
    command -v "$1" >/dev/null 2>&1 && return 0
    {
        printf '=== כלי חסר: %s ===\nלא נבדק — הבינארי אינו ב-PATH.\n\nמה זה אומר\n' "$1"
        printf 'אין תוצאה תקינה. חסר %s — ראה docs/tools/disk.md.\n' "$1"
    } > "$2"
    return 2
}

_tools_disk_dev_ok() {
    # #2431: a whole disk the kernel lists, by its plain name -- never a path
    # around /dev (../), a partition, loop/dm/ram/md/optical, or the clone stick.
    case "$1" in /dev/*) ;; *) return 1 ;; esac
    _tdn=${1#/dev/}
    case "$_tdn" in ''|*[!a-z0-9]*|loop*|ram*|zram*|md*|sr*|fd*|nbd*) return 1 ;; esac
    [ -d "${SYSROOT:-}/sys/block/$_tdn" ] || return 1
    # grep: 0 = the clone stick (refuse), 1 = not listed, 2 = no list (not
    # booted from the stick) -- named, not `! grep` (#231).
    if grep -qx "$_tdn" "${RUN_DIR:-/nonexistent}/usb-media.disks" 2>/dev/null; then
        return 1
    fi
    return 0
}

_tools_disk_ident() {   # $1 = /dev/<disk>: model, serial and size -- what is about to be erased
    _tdb="${SYSROOT:-}/sys/block/${1#/dev/}"
    _tds=$(cat "$_tdb/size" 2>/dev/null); case "$_tds" in ''|*[!0-9]*) _tds=0 ;; esac
    # device/serial is NVMe only: disk_serial (diskinfo.sh) reads SATA too; alone (tests), the file
    if command -v disk_serial >/dev/null 2>&1; then _tdr=$(disk_serial "${1#/dev/}"); else _tdr=$(tr -d '\r\n' 2>/dev/null < "$_tdb/device/serial"); fi
    printf 'הדיסק: %s · סידורי %s · %s בתים\n' "$(tr -d '\r\n' 2>/dev/null < "$_tdb/device/model")" "$_tdr" "$((_tds * 512))"
}

_tools_disk_failed() {   # $1 = the step, $2 = its exit code, $3 = what it means -> rc 1, never the success words
    printf '\n%s נכשל (rc %s).\n' "$1" "$2"
    _tools_disk_means "${3:-ההתקן לא נמחק במלואו. אין לראות בו דיסק נקי.}"
    return 1
}

_tools_disk_bad_dev() {
    {
        printf '=== התקן לא חוקי ===\nהארגומנט %s אינו /dev/... תקין.\n\nמה זה אומר\n' "${1:-"(ריק)"}"
        printf 'לא הורצה פעולה. ספק /dev/sda או /dev/nvme0n1.\n'
    } > "$2"
    return 2
}

_tools_disk_means() { printf '\nמה זה אומר\n%s\n' "$1"; }

# $1=out $2=action text $3=confirm → 0 or 3
_tools_disk_destroy_gate() {
    _host=$(_tools_disk_host)
    {
        printf '=== פעולה הרסנית ===\n%s\n' "$2"
        _tools_disk_ident "$_arg"
        printf 'יימחק לצמיתות על ההתקן. אין שחזור.\nהאישור הוא הכפתור האדום בחלון האישור. מכונה: %s\n' "$_host"
    } > "$1"
    if ! _tools_disk_confirm_ok "${3:-}"; then
        printf '\nסורב — לא אושר בחלון האישור.\n' >> "$1"
        _tools_disk_means 'לא בוצעה מחיקה. האישור הוא הכפתור האדום בחלון האישור.' >> "$1"
        return 3
    fi
    return 0
}

# #2233: is the disk in use -- a partition mounted, active swap, or a holder (md/dm/LVM)
# on the disk or on one of its partitions? $1 = disk name (sda). rc 0 = free: all three
# sources were read and none names it; 1 = in use (prints which); 2 = a source could not
# be read (prints which) -- "could not check" is not "free" (principle 5).
_tools_disk_in_use() {
    _tdu_r=${SYSROOT:-}; _tdu_b="$_tdu_r/sys/block/$1"
    [ -d "$_tdu_b/holders" ] || { printf '/sys/block/%s/holders לא נקרא\n' "$1"; return 2; }
    for _tdu_f in mounts swaps; do
        [ -r "$_tdu_r/proc/$_tdu_f" ] || { printf '/proc/%s לא נקרא\n' "$_tdu_f"; return 2; }
    done
    # a mounted path may be a symlink (by-uuid, /dev/mapper): resolve it to the kernel name
    for _tdu_f in mounts swaps; do
        while read -r _tdu_dev _tdu_at _tdu_rest; do
            case "$_tdu_dev" in /dev/*) ;; *) continue ;; esac
            _tdu_n=$(readlink -f "$_tdu_r$_tdu_dev" 2>/dev/null) || _tdu_n=$_tdu_dev
            _tdu_n=${_tdu_n##*/}
            if [ "$_tdu_n" = "$1" ] || [ -d "$_tdu_b/$_tdu_n" ]; then
                if [ "$_tdu_f" = mounts ]; then printf '%s מעוגן ב-%s\n' "$_tdu_dev" "$_tdu_at"
                else printf '%s הוא swap פעיל\n' "$_tdu_dev"; fi
                return 1
            fi
        done < "$_tdu_r/proc/$_tdu_f" || { printf '/proc/%s נפתח ונכשל בקריאה\n' "$_tdu_f"; return 2; }
    done
    for _tdu_h in "$_tdu_b"/holders/* "$_tdu_b"/*/holders/*; do
        [ -e "$_tdu_h" ] || [ -L "$_tdu_h" ] || continue
        printf '%s מוחזק על ידי %s (md/dm/LVM)\n' "$1" "${_tdu_h##*/}"; return 1
    done
    return 0
}

# $1 = /dev/<disk>, $2 = out file. 0 = free; 2 = refused, nothing ran (said in $2).
_tools_disk_free() {
    _tdf_rc=0; _tdf_why=$(_tools_disk_in_use "${1#/dev/}") || _tdf_rc=$?
    [ "$_tdf_rc" -ne 0 ] || return 0
    if [ "$_tdf_rc" -eq 1 ]; then
        printf '=== הדיסק בשימוש ===\n%s\n\nמה זה אומר\nלא הורצה פעולה: מחיקה של דיסק מעוגן, swap או מוחזק הורסת מערכת שרצה. פנה את הדיסק ונסה שוב.\n' "$_tdf_why"
    else
        printf '=== לא נבדק אם הדיסק בשימוש ===\n%s\n\nמה זה אומר\nלא הורצה פעולה: "לא הצלחנו לבדוק" אינו "פנוי".\n' "$_tdf_why"
    fi > "$2"
    return 2
}

# Require binary + device; writes $_out on failure. Returns 2 on failure.
# $2 = ro: a read-only tool -- the in-use gate (#2233) is for what writes.
_tools_disk_prep() {
    _tools_disk_need "$1" "$_out" || return 2
    _tools_disk_dev_ok "$_arg" || { _tools_disk_bad_dev "$_arg" "$_out"; return 2; }
    [ "${2:-}" = ro ] || _tools_disk_free "$_arg" "$_out" || return 2
    return 0
}

# B-DSK-49 (#3125): a wipe says how long it ran. 2 and 3 are "refused, nothing ran" (no gate passed, no tool started):
# no seconds for that. A clock that cannot be read is "לא נמדד", never 0 -- an unmeasured wipe is not a fast one.
tools_disk_run() {
    _tdr_t0=$(date +%s) || _tdr_t0=
    _tools_disk_run_tool "$@"; _tdr_rc=$?
    case "$_tdr_rc" in 2|3) return "$_tdr_rc" ;; esac
    _tdr_t1=$(date +%s) || _tdr_t1=
    if [ -n "$_tdr_t0" ] && [ -n "$_tdr_t1" ]; then _tdr_how="$((_tdr_t1 - _tdr_t0)) שניות"; else _tdr_how='לא נמדד'; fi
    printf '
משך: %s
' "$_tdr_how" >> "${RUN_DIR:?}/tool-${1:-}.out"
    return "$_tdr_rc"
}

_tools_disk_run_tool() {
    _id=${1:-}; _arg=${2:-}; _confirm=${3:-}
    _out="${RUN_DIR:?}/tool-${_id}.out"
    : > "$_out"

    case "$_id" in
    disk-blkdiscard)
        _tools_disk_prep blkdiscard || return 2
        _tools_disk_destroy_gate "$_out" \
            "blkdiscard על $_arg — TRIM לכל הבלוקים (SSD/NVMe)." "$_confirm" || return 3
        { printf '\n--- blkdiscard ---\n'; blkdiscard "$_arg" 2>&1 || _tools_disk_failed blkdiscard $? || return 1
          _tools_disk_means 'discard הושלם. בקרים ישנים: העדף nvme format / hdparm.'; } >> "$_out"
        return 0 ;;
    disk-hdparm-erase)
        _tools_disk_prep hdparm || return 2
        _tools_disk_destroy_gate "$_out" \
            "hdparm SECURITY ERASE על $_arg — מחיקת כל תוכן SATA." "$_confirm" || return 3
        {
            printf '\n--- security-set-pass + security-erase ---\n'
            hdparm --user-master u --security-set-pass NULL "$_arg" 2>&1 ||
                _tools_disk_failed security-set-pass $? 'לא נקבעה סיסמה ולא בוצעה מחיקה.' || return 1
            hdparm --user-master u --security-erase NULL "$_arg" 2>&1; _tde=$?
            if [ "$_tde" -eq 0 ]; then
                _tools_disk_means 'הבקר דיווח מחיקה. גשרי USB-SATA לעיתים מתעלמים.'; return 0
            fi
            # #2431: the NULL password stays after a failed erase -- the disk locks at power-off
            if hdparm --user-master u --security-disable NULL "$_arg" 2>&1; then
                _tools_disk_failed security-erase "$_tde" 'הדיסק לא נמחק. הסיסמה הוסרה — הדיסק לא יינעל.'
            else
                _tools_disk_failed security-erase "$_tde" "הדיסק לא נמחק והסיסמה NULL נשארה: הוא יינעל אחרי כיבוי. לפתיחה: hdparm --user-master u --security-unlock NULL $_arg ואז --security-disable NULL."
            fi
        } >> "$_out" ;;
    disk-nvme-format)
        _tools_disk_prep nvme || return 2
        _tools_disk_destroy_gate "$_out" \
            "nvme format --ses=1 על $_arg — User Data Erase." "$_confirm" || return 3
        { printf '\n--- nvme format --ses=1 ---\n'; nvme format "$_arg" --ses=1 2>&1 || _tools_disk_failed 'nvme format' $? || return 1
          _tools_disk_means 'SES=1 מוחק נתוני משתמש. SES=2 לא נבחר (לא תמיד נתמך).'; } >> "$_out"
        return 0 ;;
    disk-dd-zero)
        _tools_disk_prep dd || return 2
        _tools_disk_destroy_gate "$_out" \
            "dd if=/dev/zero of=$_arg — דריסת כל הסקטורים (איטי)." "$_confirm" || return 3
        # #2431: to the disk's own size, in two exact counts -- a dd that runs off the
        # end of a device ends ENOSPC (rc 1), which is evidence of nothing; conv=fsync: on the
        # disk before rc 0 (busybox dd has it -- hibernation.sh, splash.sh), not in the page cache
        _tds=$(cat "${SYSROOT:-}/sys/block/${_arg#/dev/}/size" 2>/dev/null); case "$_tds" in ''|*[!0-9]*) _tds=0 ;; esac
        { printf '\n--- dd bs=16M ---\n'; [ "$_tds" -gt 0 ] || _tools_disk_failed 'גודל הדיסק (sysfs)' 2 || return 1
          [ $((_tds / 32768)) -eq 0 ] || dd if=/dev/zero of="$_arg" bs=16M count=$((_tds / 32768)) conv=notrunc,fsync 2>&1 || _tools_disk_failed dd $? || return 1
          [ $((_tds % 32768)) -eq 0 ] || dd if=/dev/zero of="$_arg" bs=512 seek=$((_tds / 32768 * 32768)) count=$((_tds % 32768)) conv=notrunc,fsync 2>&1 || _tools_disk_failed dd $? || return 1
          _tools_disk_means 'נדרס באפסים. על SSD עדיפים blkdiscard/nvme format.'; } >> "$_out"
        return 0 ;;
    disk-wipefs-all)
        _tools_disk_prep wipefs || return 2
        _tools_disk_destroy_gate "$_out" \
            "wipefs -a על $_arg — מחיקת חתימות FS/RAID (לא כל התוכן)." "$_confirm" || return 3
        { printf '\n--- wipefs -a ---\n'; wipefs -a "$_arg" 2>&1 || _tools_disk_failed 'wipefs -a' $? || return 1
          _tools_disk_means 'חתימות הוסרו; לשכתוב מלא — dd/SE/nvme.'; } >> "$_out"
        return 0 ;;
    *)
        { printf '=== כלי לא מוכר: %s ===\n' "$_id"
          _tools_disk_means 'המזהה אינו ב-tools_disk_list.'; } > "$_out"
        return 2 ;;
    esac
}
