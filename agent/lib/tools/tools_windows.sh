#!/bin/sh
# Offline Windows local-account recovery (#649, domain 4).
#
# #1050: only the two ids Nadav chose in server/tools_catalog.json remain
# (win-users, win-blank-password); the six offline diagnostics of the
# original module were removed, not hidden.

tools_windows_list() {
    cat <<'EOF'
win-users|windows|רשימת משתמשי Windows|ro||מציגה משתמשים מקומיים ומצב נעילה, בלי לעלות ווינדוס, כשמישהו נעול מחוץ לחשבון.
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

_win_sam_scan() {
    # #3993: nobody types a path to SAM -- the installs are found. Every partition blkid calls ntfs is asked, read only
    # (ntfscat), for its \Windows\System32\config\SAM, kept under $RUN_DIR. Sets _wf (found: "<dev>|<file>" words),
    # _wn (the NTFS partitions asked) and _wu (partitions blkid could not read: unknown, never "no Windows there").
    _wf=; _wn=; _wu=
    for _wp in "${SYSROOT:-}"/sys/block/*/*/partition; do
        [ -f "$_wp" ] || continue
        _wd=${_wp%/partition}; _wd=${_wd##*/}
        _wt=$(blkid -s TYPE -o value "/dev/$_wd" 2>/dev/null); _wr=$?
        case "$_wr" in 0) ;; 2) continue ;; *) _wu="$_wu /dev/$_wd"; continue ;; esac   # 2 = blkid read it and found no filesystem
        [ "$_wt" = ntfs ] || continue
        _wn="$_wn /dev/$_wd"; _wo="$RUN_DIR/sam.$_wd"
        if ntfscat -f "/dev/$_wd" /Windows/System32/config/SAM > "$_wo" 2>/dev/null && [ -s "$_wo" ]; then _wf="$_wf /dev/$_wd|$_wo"
        else rm -f "$_wo"; fi
    done
}

_win_users_auto() {   # the SAM files hold password hashes: they live only for this run
    _win_users_scan; _wa=$?; rm -f "$RUN_DIR"/sam.*; return "$_wa"
}

_win_users_scan() {
    _win_need ntfscat || return 2; _win_need blkid || return 2; _win_scan_rc=0; _win_sam_scan
    if [ -z "$_wf" ]; then
        printf 'לא ניתן לבדוק: לא נמצא קובץ SAM במחשב הזה.\nמחיצות NTFS שנבדקו:%s\nמחיצות שלא נקראו:%s\n' "${_wn:- אין}" "${_wu:- אין}"
        _win_meaning 'לא נמצאה התקנת Windows שאפשר לקרוא; זו אינה הוכחה שאין כזו (דיסק מוצפן, hibernation, או מחיצה שלא נקראה).'; return 2
    fi
    for _wi in $_wf; do
        printf '=== משתמשים מקומיים ב-Windows, במחיצה %s ===\n' "${_wi%%|*}"
        chntpw -l "${_wi#*|}" 2>&1 || { printf 'קריאת SAM נכשלה במחיצה %s.\n' "${_wi%%|*}"; _win_scan_rc=2; }
    done
    if [ -n "$_wu" ]; then printf '\nמחיצות שלא נקראו (ייתכן שיש בהן Windows נוסף):%s\n' "$_wu"; _win_scan_rc=2; fi
    [ "$_win_scan_rc" = 0 ] || { _win_meaning 'חלק מהבדיקה לא בוצע; הרשימה למעלה אינה כל המשתמשים במחשב.'; return 2; }
    _win_meaning 'אלה חשבונות SAM מקומיים; Microsoft Account, PIN ו-Windows Hello אינם סיסמאות SAM.'
}

_win_users() {
    _win_need chntpw || return 2
    case "${1:-}" in
        '') _win_users_auto; return $? ;;   # #3993: no argument = the installs are found, not named
        /dev/*)   # #3058: a partition from the picker -- mounted read-only, listed, unmounted
            _win_mount ro "$1" || return 2; _win_users_sam "$WIN_SAM"; _wur=$?; _win_umount || _wur=2; return $_wur ;;
    esac
    _win_users_sam "$1"
}
_win_users_sam() {
    _win_file "$1" || return 2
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

# #3993: "set a new password" (Nadav 01/12, "both": beside clearing, behind the same red window). The new password is a
# FILE ($RUN_DIR/winpw.new, one line, deleted on every exit), never an argument and never printed. Debian 13's chntpw
# (140201) has no such menu entry -- measured 01/12 -- so the tool asks the binary it has (a quit-only run) and, when
# the menu does not offer "set new", REFUSES and touches nothing: "could not do it", never green (principle 5).
# The write path below is held against a fake chntpw only; a real SAM and a chntpw that has the entry are metal.
_win_setpw() {   # $1 = DEV:USER, $2 = the confirmation
    _wsd=${1%%:*}; _wsu=${1#*:}
    case "$_wsd" in /dev/*) [ -n "$_wsu" ] && [ "$_wsu" != "$1" ] || _wsd= ;; *) _wsd= ;; esac
    [ -n "$_wsd" ] || { printf 'לא ניתן לבצע: נדרש DEV:USER.\n'; _win_meaning 'שום דבר לא שונה.'; return 2; }
    _win_confirm "$2" || return 3; _win_need chntpw || return 2; _win_need sha256sum || return 2
    _wsf="${RUN_DIR:?RUN_DIR is required}/winpw.new"
    [ -s "$_wsf" ] || { printf 'לא ניתן לבצע: לא נמסרה סיסמה חדשה.\n'; _win_meaning 'שום דבר לא שונה.'; return 2; }
    printf 'אזהרה: סיסמה חדשה מוחקת את הסיסמאות והמפתחות השמורים של "%s" (דפדפן, Wi-Fi, הצפנת קבצים). ניקוי סיסמה אינו מוחק אותם.\n' "$_wsu"
    _win_mount rw "$_wsd" || { rm -f "$_wsf"; return 2; }
    _win_setpw_sam "$WIN_SAM" "$_wsu" "$_wsf"; _wsr=$?
    rm -f "$_wsf"; _win_umount || _wsr=2; return $_wsr
}
_win_setpw_sam() {   # $1 = SAM, $2 = user, $3 = the password file
    case $(printf 'q\nn\n' | chntpw -u "$2" "$1" 2>&1) in *"set new"*) ;; *)
        printf 'לא ניתן לבצע: ה-chntpw שבקובץ ההרצה אינו מציע "קבע סיסמה חדשה" (בגרסת Debian 140201 יש רק ניקוי).\n'
        _win_meaning 'הסיסמה לא שונתה ולא נכתב דבר. ניקוי סיסמה זמין.'; return 2 ;; esac
    _ws0=$(sha256sum "$1" | cut -d' ' -f1)
    { printf '2\n'; cat "$3"; printf 'y\n'; } | chntpw -u "$2" "$1" >/dev/null 2>&1 || { _win_meaning 'הכתיבה ל-SAM נכשלה או לא אומתה.'; return 2; }
    _ws1=$(sha256sum "$1" | cut -d' ' -f1)
    [ -n "$_ws0" ] && [ "$_ws0" != "$_ws1" ] || { printf 'הכלי דיווח הצלחה אבל ה-SAM בדיסק לא השתנה (sha256 זהה); הסיסמה לא שונתה.\n'; return 2; }
    _win_meaning 'הכלי כתב סיסמה חדשה ל-SAM; ההתחברות עם הסיסמה החדשה לא נבדקה (Microsoft Account, PIN ו-Hello אינם סיסמאות SAM).'
}

# #3058 + #3993: the reset's picker offers only the partitions a Windows install was FOUND on -- the same read-only ntfscat
# scan `win-users` runs with no argument. $GUI_DIR/tool-winparts = those rows of tool-parts, same format. No file = not
# read (a binary missing, tool-parts missing, or nothing found while some partition could not be asked: unknown, never
# "none"); an empty file = every NTFS partition was asked and none had a SAM, which is still not proof (an encrypted disk).
tools_gui_winparts() {
    rm -f "$GUI_DIR/tool-winparts"
    tools_selected win-blank-password || return 0
    [ -f "$GUI_DIR/tool-parts" ] || return 1
    command -v ntfscat >/dev/null 2>&1 && command -v blkid >/dev/null 2>&1 || return 1
    _win_sam_scan; rm -f "$RUN_DIR"/sam.*   # the SAM files hold password hashes: only the verdict is kept
    [ -n "$_wf" ] || [ -z "$_wu" ] || return 1
    while IFS='|' read -r _wgp _wgr; do
        case "$_wf" in *" $_wgp|"*) printf '%s|%s\n' "$_wgp" "$_wgr" ;; esac
    done < "$GUI_DIR/tool-parts" > "$GUI_DIR/tool-winparts.next" && mv "$GUI_DIR/tool-winparts.next" "$GUI_DIR/tool-winparts"
}

tools_windows_run() {
    _id=$1; _arg=${2-}; _confirm=${3-}; mkdir -p "$RUN_DIR"; _out=$(_win_out "$_id")
    case "$_id" in
        win-users) _win_users "$_arg" >"$_out" 2>&1 ;;
        win-blank-password)
            case "$_arg" in set:*) _win_setpw "${_arg#set:}" "$_confirm" >"$_out" 2>&1 ;; *) _win_blank "$_arg" "$_confirm" >"$_out" 2>&1 ;; esac ;;
        *) printf 'לא ניתן לבצע: כלי Windows לא מוכר.\n' >"$_out"; _win_meaning 'לא בוצעה פעולה.' >>"$_out"; return 2 ;;
    esac
}
