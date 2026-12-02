# smartdtype.sh -- רמז סוג התקן (`-d`) לדיסק שמאחורי גשר USB (#2560).
# POSIX sh (busybox ash).
#
# גשר USB-SATA/SCSI מחזיר "אין SMART" שנראה כמו דיסק בלי נתונים. `smartctl --scan-open`
# מפרט רק התקן שנפתח *בפועל* עם הסוג שהוא מדפיס (`/dev/sdb -d sat # ...`), ולכן
# הרמז הוא ראיה חיובית ולא ניחוש. אין שורה לדיסק = אין רמז (יציאה 1, פלט ריק):
# הקורא נשאר עם "לא הצליח לפתוח", בשם, ולא מנחש `sat`.

smart_dtype() {
    # $1 = שם הדיסק (sdb). מדפיס את המילה שאחרי -d, ומחזיר 0; אחרת 1.
    _sy_f="${TMPDIR:-/tmp}/smartdtype.$$.$1"; [ -d "${RUN_DIR:-}" ] && _sy_f="$RUN_DIR/smartdtype.$1"   # same placement as probe.sh's own temp files
    capped_run "${SMARTCTL_MAX_S:-30}" "$_sy_f" "${SMARTCTL:-smartctl}" --scan-open; _sy_rc=$?
    _sy_t=$(awk -v d="$DEVROOT/$1" '$1 == d && $2 == "-d" { print $3; exit }' "$_sy_f" 2>/dev/null); rm -f "$_sy_f"
    [ "$CAPPED_TIMED_OUT" != 1 ] && [ "$_sy_rc" = 0 ] || return 1
    case "$_sy_t" in ''|*[!a-z0-9,+]*) return 1 ;; esac
    printf '%s' "$_sy_t"
}
