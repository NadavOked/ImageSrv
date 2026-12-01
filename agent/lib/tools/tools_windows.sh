#!/bin/sh
# Offline Windows local-account recovery (#649, domain 4).
#
# #1050: only the two ids Nadav chose in server/tools_catalog.json remain
# (win-users, win-blank-password); the six offline diagnostics of the
# original module were removed, not hidden.

tools_windows_list() {
    cat <<'EOF'
win-users|windows|רשימת משתמשי Windows|ro|part:איזו מחיצה היא Windows?|מציגה משתמשים מקומיים ומצב נעילה, בלי לעלות ווינדוס, כשמישהו נעול מחוץ לחשבון.
win-blank-password|windows|איפוס סיסמה מקומית|destroy|winuser:איזו מחיצה היא Windows?|מאפס סיסמה מקומית לריקה, כשסטודנט או מרצה נעולים ואין אדמין אחר.
EOF
}

_win_out() { printf '%s/tool-%s.out' "${RUN_DIR:?RUN_DIR is required}" "$1"; }
_win_meaning() { printf '\nמה זה אומר: %s\n' "$1"; }
_win_missing() { printf 'לא ניתן לבדוק: הכלי %s חסר.\n' "$1"; _win_meaning 'הבדיקה לא בוצעה; אין כאן תוצאת הצלחה.'; }
_win_need() { command -v "$1" >/dev/null 2>&1 || { _win_missing "$1"; return 2; }; }
_win_confirm() {
    _expected=${MACHINE_NAME:-$(hostname 2>/dev/null)}
    [ -n "$_expected" ] && [ "$1" = "$_expected" ] && return 0
    printf 'סירוב: פעולה הרסנית; לא אושרה בחלון האישור (הכפתור האדום).\n'
    _win_meaning 'דבר לא נמח ולא שונה.'
    return 3
}
_win_file() { [ -f "$1" ] || { printf 'לא ניתן לבדוק: הקובץ לא נמצא: %s\n' "$1"; _win_meaning 'נדרש נתיב אחר או פתיחת הצפנה.'; return 2; }; }

# #3058: the operator picks a PARTITION (/dev/sdXN), not a typed SAM path. The partition is mounted by ntfs-3g
# (read-only for listing; read-write only when ntfs-3g.probe says it is clean -- a hibernated / Fast Startup /
# dirty volume is refused, never forced), the SAM is found under Windows/System32/config, and the partition is
# unmounted on EVERY exit; an unmount that fails is a failure, not a quiet success (principle 5).
WIN_MNT=""
_win_node() { case "$1" in /dev/*) _wn=${1#/dev/}; case "$_wn" in ''|*[!a-zA-Z0-9]*) return 1 ;; esac; [ -d "${SYSROOT:-}/sys/class/block/$_wn" ] ;; *) return 1 ;; esac; }
_win_mount() {   # $1=ro|rw $2=node -> WIN_SAM
    _win_node "$2" || { printf 'לא ניתן לבדוק: %s אינה מחיצה.\n' "$2"; _win_meaning 'נדרשת מחיצת NTFS אחרת.'; return 2; }
    _win_need ntfs-3g || return 2; _win_need ntfs-3g.probe || return 2
    ntfs-3g.probe --readwrite "$2" >/dev/null 2>&1 </dev/null; _wp=$?
    case "$_wp:$1" in
        0:*|14:ro|15:ro) ;;
        14:rw|15:rw) printf 'סירוב: Windows במחיצה %s במצב שינה או הפעלה מהירה; לא נכתב דבר.\n' "${2#/dev/}"
            _win_meaning 'ב-Windows: הריצו כמנהל powercfg /h off, כבו, ואז חזרו לכלי.'; return 2 ;;
        *) printf 'לא ניתן לבדוק: ntfs-3g.probe החזיר %s על %s.\n' "$_wp" "$2"; _win_meaning 'לא נכתב ולא נקרא דבר.'; return 2 ;;
    esac
    WIN_MNT="${RUN_DIR:?RUN_DIR is required}/win-mnt"; mkdir -p "$WIN_MNT" || return 2
    ntfs-3g -o "$1,nosuid,nodev" "$2" "$WIN_MNT" </dev/null >/dev/null 2>&1 || { WIN_MNT=""; printf 'לא ניתן לבדוק: עיגון %s נכשל.\n' "$2"; _win_meaning 'ייתכן שהמחיצה מוצפנת או אינה NTFS.'; return 2; }
    WIN_SAM="$WIN_MNT/Windows/System32/config/SAM"
    [ -f "$WIN_SAM" ] || { printf 'לא נמצא Windows במחיצה %s (אין Windows/System32/config/SAM).\n' "${2#/dev/}"; _win_meaning 'בחרו מחיצה אחרת; הכלי לא שינה דבר.'; _win_umount; return 2; }
}
_win_umount() {
    [ -n "$WIN_MNT" ] || return 0
    umount "$WIN_MNT" >/dev/null 2>&1 </dev/null || { printf 'אזהרה: ניתוק המחיצה נכשל; הדיסק עדיין מעוגן ב-%s.\n' "$WIN_MNT"; return 2; }
    rmdir "$WIN_MNT" 2>/dev/null; WIN_MNT=""
}

_win_users() {
    case "$1" in /dev/*)   # #3058: a partition from the picker
        _win_mount ro "$1" || return 2; _win_users_sam "$WIN_SAM"; _wur=$?; _win_umount || _wur=2; return $_wur ;;
    esac
    _win_users_sam "$1"
}
_win_users_sam() {
    _win_need chntpw || return 2; _win_file "$1" || return 2
    printf '=== משתמשים מקומיים ב-Windows ===\nSAM: %s\n' "$1"
    chntpw -l "$1" 2>&1 || { _win_meaning 'קריאת SAM נכשלה; לא ניתן לקבוע אילו משתמשים קיימים.'; return 2; }
    _win_meaning 'אלה חשבונות SAM מקומיים; Microsoft Account, PIN ו-Windows Hello אינם סיסמאות SAM.'
}
_win_blank() {
    _spec=$1; _confirm=$2; _sam=${_spec%%:*}; _user=${_spec#*:}
    [ "$_sam" != "$_spec" ] && [ -n "$_user" ] || { printf 'לא ניתן לבצע: נדרש SAM:path:user.\n'; _win_meaning 'שום דבר לא שונה.'; return 2; }
    case "$_sam" in /dev/*)   # #3058: DEV:USER -- mount read-write (clean volumes only), write, prove the SAM changed, unmount
        _win_confirm "$_confirm" || return 3; _win_need chntpw || return 2; _win_need sha256sum || return 2
        _win_mount rw "$_sam" || return 2
        _wb0=$(sha256sum "$WIN_SAM" | cut -d' ' -f1); _win_blank_sam "$WIN_SAM" "$_user"; _wbr=$?
        if [ "$_wbr" = 0 ]; then
            _wb1=$(sha256sum "$WIN_SAM" | cut -d' ' -f1)
            [ -n "$_wb0" ] && [ "$_wb0" != "$_wb1" ] || { printf 'הכלי דיווח הצלחה אבל ה-SAM בדיסק לא השתנה (sha256 זהה); הסיסמה לא אופסה.\n'; _wbr=2; }
        fi
        _win_umount || _wbr=2; return $_wbr ;;
    esac
    _win_confirm "$_confirm" || return 3; _win_need chntpw || return 2; _win_file "$_sam" || return 2
    _win_blank_sam "$_sam" "$_user"
}
_win_blank_sam() {
    _sam=$1; _user=$2
    _win_need chntpw || return 2
    printf '=== איפוס סיסמה מקומית ===\nאזהרה: הסיסמה המקומית של "%s" תימחק מהקובץ %s.\n' "$_user" "$_sam"
    printf '1\ny\n' | chntpw -u "$_user" "$_sam" 2>&1 || { _win_meaning 'הכתיבה ל-SAM נכשלה או לא אומתה.'; return 2; }
    _win_meaning 'הכלי דיווח שסיסמת SAM המקומית נמחקה; זה לא מאפס Microsoft Account, PIN או Hello.'
}

tools_windows_run() {
    _id=$1; _arg=${2-}; _confirm=${3-}; mkdir -p "$RUN_DIR"; _out=$(_win_out "$_id")
    case "$_id" in
        win-users) _win_users "$_arg" >"$_out" 2>&1 ;;
        win-blank-password) _win_blank "$_arg" "$_confirm" >"$_out" 2>&1 ;;
        *) printf 'לא ניתן לבצע: כלי Windows לא מוכר.\n' >"$_out"; _win_meaning 'לא בוצעה פעולה.' >>"$_out"; return 2 ;;
    esac
}
