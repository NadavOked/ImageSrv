# lcresume.sh -- #2528: a local clone cut by a hard power-off goes on from what is already on its targets. POSIX sh (busybox ash).
#
# Nothing is kept for it: $RUN_DIR is tmpfs and went with the power (as in the round, restore/resume.sh). The state is the target
# DRIVE: its table -- with the #1798 mark "the write did not finish" and the source's disk GUID -- and its bytes. Three steps:
#   1. lc_resume_arm, before apply_gpt rewrites the table: a drive that carries the mark has its table kept, to compare.
#   2. lc_resume_decide, after the new table is on it: the same table fingerprint (disk GUID, drive size, every partition's
#      start/end/type/name). Equal = cut in THIS clone: same source, same layout, same drive. Different, or not read = written
#      from the start, said in the log by name (another source, a replaced drive, another layout).
#   3. lc_resume_split, per partition, before its stream: the source's partition and the armed target's are read the same way
#      (the SOURCE's block map, `fanout --readback -x`: the XXH64 of every 4MiB), a sample first, then all of it. Only an identical
#      list takes the partition off the stream (granularity: a partition). Anything else -- differs, a read that failed, did not
#      end, or vouches for nothing -- is streamed as before. The log of an earlier run is not believed: it is gone.
# Not covered: an MBR source (lcmbr.sh copies the whole disk raw) -- it is written from the start.

_rzf_print() {   # $1 = disk. The table as sgdisk prints it, without the device's name. 1 = not read
    _rzf_p=$(sgdisk -p "$DEVROOT/$1" 2>> "$LOG_FILE") || return 1
    printf '%s\n' "$_rzf_p" | awk '/^Disk identifier/ { g = $NF } /^Disk \/.*sectors/ { s = $3 }
        $1 ~ /^[0-9]+$/ { $1 = $1; r = r $0 "\n"; n++ }
        END { if (g == "" || s == "" || n == 0) exit 1; printf "%s %s\n%s", g, s, r }'
}

lc_resume_arm() {   # $1 = target. Always 0
    _rza_d="$RUN_DIR/targets/$1"; rm -f "$_rza_d/lc_resume" "$_rza_d/lc_fp.old"
    _rza_s=$(writemark_state "$1")
    [ "$_rza_s" = incomplete ] || { [ "$_rza_s" != unchecked ] || log "היעד $1: סימן הכתיבה לא נקרא -- נכתב מההתחלה (#2528)"; return 0; }
    if ! _rzf_print "$1" > "$_rza_d/lc_fp.old" 2>> "$LOG_FILE" || [ ! -s "$_rza_d/lc_fp.old" ]; then
        rm -f "$_rza_d/lc_fp.old"; log "היעד $1: הטבלה שעליו לא נקראה -- נכתב מההתחלה (#2528)"
    fi
    return 0
}

lc_resume_decide() {   # $1 = target, its new table written and read by the kernel. Always 0
    _rzd_d="$RUN_DIR/targets/$1"; [ -s "$_rzd_d/lc_fp.old" ] || return 0
    _rzd_old=$(cat "$_rzd_d/lc_fp.old"); rm -f "$_rzd_d/lc_fp.old"
    if ! _rzd_new=$(_rzf_print "$1" 2>> "$LOG_FILE") || [ -z "$_rzd_new" ]; then
        log "היעד $1: הטבלה החדשה לא נקראה להשוואה -- נכתב מההתחלה (#2528)"
    elif [ "$_rzd_old" != "$_rzd_new" ]; then
        log "היעד $1: נושא סימן כתיבה שלא הושלמה, אבל הטבלה שעליו אינה של ההעתקה הזו (מקור אחר, פריסה אחרת או דיסק בגודל אחר) -- נכתב מההתחלה (#2528)"
    else
        : > "$_rzd_d/lc_resume"
        log "היעד $1: נושא את הסימן ואת הטבלה של ההעתקה הזו -- כל מחיצה תיבדק מול המקור, ורק מה שאינו זהה ייכתב (#2528)"
    fi
    return 0
}

_rzr_start() {   # $1 = out, $2 = fs, $3 = the source's partition (the block map), $4 = node to read, $5 = bytes, $6.. = fanout's flags. _rzr_pid; fanout's own rc in $1.rc
    _rzr_o=$1; _rzr_fs=$2; _rzr_map=$3; _rzr_node=$4; _rzr_b=$5; shift 5; rm -f "$_rzr_o" "$_rzr_o.rc" "$_rzr_o.err"
    _rzr_pc=$(partclone_for_fs "$_rzr_fs"); _rzr_i=""; [ "$_rzr_fs" != ntfs ] || _rzr_i="-I"
    (   bg_detach_fds   # #3548: first in every background subshell (tests/test_bg_scan_3802.py)
        # partclone dies of EPIPE once fanout has the map (readback.sh): fanout's code is the evidence, not its
        if [ "$_rzr_pc" = partclone.dd ]; then
            fanout --readback "$@" "$_rzr_node" "$_rzr_b" < /dev/null > "$_rzr_o" 2> "$_rzr_o.err"; echo "$?" > "$_rzr_o.rc"
        else
            # shellcheck disable=SC2086 # -I is a word or nothing
            "$_rzr_pc" -c $_rzr_i -s "$_rzr_map" -L "$_rzr_o.pcl" < /dev/null 2>> "$_rzr_o.err" | fanout --readback "$@" "$_rzr_node" > "$_rzr_o" 2>> "$_rzr_o.err"
            echo "$?" > "$_rzr_o.rc"
        fi ) &
    _rzr_pid=$!
}

_rzw_wait() {   # $@ = pids. 0 = they ended on their own. 1 = a stop request or the ceiling: they are killed, nothing they said is evidence
    _rzw_t=0
    while :; do
        _rzw_on=""; for _rzw_p in "$@"; do kill -0 "$_rzw_p" 2>/dev/null && { _rzw_on=$_rzw_p; break; }; done
        [ -n "$_rzw_on" ] || return 0
        if command -v watchdog_beat >/dev/null 2>&1; then watchdog_beat; fi
        if [ -f "$LC/stop.req" ] || [ "$_rzw_t" -ge $(( ${LC_RESUME_WAIT_S:-${WAIT_READBACK_S:-7200}} * 10 )) ]; then
            for _rzw_p in "$@"; do kill "$_rzw_p" 2>/dev/null; done; return 1
        fi
        _nap "$_rzw_on"; _rzw_t=$((_rzw_t + ${_nap_t:-10}))   # tenths of a second, as _nap counts
    done
}

_rzc_same() {   # $1 = the source's list, $2 = the target's, $3 = full|sample. 0 = the same, and enough of it. 1 = differs (RZ_WHY). 2 = vouches for nothing
    RZ_WHY=""
    for _rzc_f in "$1" "$2"; do
        awk '$1 == "n" && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ { f = 1 } END { exit !f }' "$_rzc_f" 2>/dev/null || { RZ_WHY="הרשימה לא נקראה"; return 2; }
    done
    # whole lines, as strings: a hash such as 954480869382e837 is a number to awk (#1890)
    RZ_WHY=$(awk -v full="$3" 'NR == FNR { s[FNR] = $0; n = FNR; next }
        $0 != s[FNR] { why = ($1 == "c" ? "חתיכה " $2 : "מפת הבלוקים"); exit }
        { m = FNR } $1 == "c" { c++ } $1 == "n" { t = $2 + 0 }
        END { if (why != "") { print why; exit 1 }
              if (m != n) { print "מספר השורות"; exit 1 }
              need = (full == "full") ? t : (t < 3 ? t : 3)
              if (t == 0 || c < need) { print "הרשימה אינה מספיקה כראיה"; exit 2 } }' "$1" "$2")
    return $?
}

lc_resume_split() {   # $1 = idx, $2 = fs, $3 = source disk, $4 = size_bytes, $5.. = targets. LC_RESUME_NEED = those that still need the stream
    _rzs_i=$1; _rzs_fs=$2; _rzs_src=$3; _rzs_z=$4; shift 4; LC_RESUME_NEED=""; _rzs_c=""
    for _rzs_t in "$@"; do
        if [ -e "$RUN_DIR/targets/$_rzs_t/lc_resume" ] && [ "$(cat "$RUN_DIR/targets/$_rzs_t/state" 2>/dev/null)" != failed ]; then _rzs_c="$_rzs_c $_rzs_t"
        else LC_RESUME_NEED="$LC_RESUME_NEED $_rzs_t"; fi
    done
    [ -n "$_rzs_c" ] || return 0
    _rzs_w="${LC_LANE:-$LC/run}/resume"
    mkdir -p "$_rzs_w" || { LC_RESUME_NEED="$LC_RESUME_NEED $_rzs_c"; return 0; }
    _rzs_map=$(lc_src_node "$_rzs_src" "$_rzs_i")
    for _rzs_m in sample full; do
        [ -n "$_rzs_c" ] || break
        _rzs_fl="-x"; [ "$_rzs_m" = full ] || _rzs_fl="-x -s $$ ${RB_PERMILLE:-50}"
        _rzs_so="$_rzs_w/src.$_rzs_i.$_rzs_m"
        # shellcheck disable=SC2086 # fanout's flags are a word list
        _rzr_start "$_rzs_so" "$_rzs_fs" "$_rzs_map" "$_rzs_map" "$_rzs_z" $_rzs_fl; _rzs_pids=$_rzr_pid
        for _rzs_t in $_rzs_c; do
            # shellcheck disable=SC2086
            _rzr_start "$_rzs_w/$_rzs_t.$_rzs_i.$_rzs_m" "$_rzs_fs" "$_rzs_map" "$(partition_node "$_rzs_t" "$_rzs_i")" "$_rzs_z" $_rzs_fl
            _rzs_pids="$_rzs_pids $_rzr_pid"
        done
        # shellcheck disable=SC2086 # a pid list
        _rzw_wait $_rzs_pids; _rzs_wrc=$?
        # shellcheck disable=SC2086
        for _rzs_p in $_rzs_pids; do wait_pid "$_rzs_p" "$WAIT_HELPER_S" "קריאת מחיצה $_rzs_i לבדיקת ההמשך" || :; done
        _rzs_keep=""
        for _rzs_t in $_rzs_c; do
            _rzs_o="$_rzs_w/$_rzs_t.$_rzs_i.$_rzs_m"
            if [ "$_rzs_wrc" != 0 ]; then _rzs_why="הקריאה לא הסתיימה (עצירה או תקרת זמן)"
            elif [ "$(cat "$_rzs_so.rc" 2>/dev/null)" != 0 ]; then _rzs_why="קריאת המקור נכשלה ($(grep 'fanout: readback' "$_rzs_so.err" 2>/dev/null | tail -n 1 | cut -c1-120))"
            elif [ "$(cat "$_rzs_o.rc" 2>/dev/null)" != 0 ]; then _rzs_why="הקריאה מהיעד נכשלה ($(grep 'fanout: readback' "$_rzs_o.err" 2>/dev/null | tail -n 1 | cut -c1-120))"
            else _rzc_same "$_rzs_so" "$_rzs_o" "$_rzs_m" && _rzs_why="" || _rzs_why="$RZ_WHY"; fi
            if [ -z "$_rzs_why" ]; then _rzs_keep="$_rzs_keep $_rzs_t"
            else log "מחיצה $_rzs_i: ב-$_rzs_t היא לא נקלטה כמות שהיא ($_rzs_m: $_rzs_why) -- נכתבת מחדש (#2528)"; LC_RESUME_NEED="$LC_RESUME_NEED $_rzs_t"; fi
        done
        _rzs_c=$_rzs_keep
    done
    for _rzs_t in $_rzs_c; do   # every chunk of the partition read back from the drive, and each the source's
        log "מחיצה $_rzs_i: ב-$_rzs_t היא זהה למקור בכל החתיכות -- לא נכתבת שוב (#2528)"
        if ntfs_boot_target "$_rzs_t" "$_rzs_i" "$_rzs_fs"; then   # what lc_judge does after a partition's evidence
            target_partition_done "$_rzs_t"; echo "$_rzs_i" >> "$RUN_DIR/targets/$_rzs_t/lc_ok"
            [ ! -d "$LC/run/inline" ] || echo ok > "$LC/run/inline/$_rzs_t.$_rzs_i.result"   # the inline read-back's word: the check above was the whole partition
        else fail_written_target "$_rzs_t" "$NTFS_BOOT_ERROR"; fi
    done
    if [ -z "$LC_RESUME_NEED" ]; then   # no stream will count this partition for the screen (an LVM volume is in .lvm.volumes, #5231)
        _rzs_u=$(jq -r --argjson i "$_rzs_i" '(.partitions + (.lvm.volumes // []))[] | select(.index == $i) | .used_bytes // empty' "${LC_LANE:-$LC/run}/manifest.json" 2>/dev/null)
        case "$_rzs_u" in ''|*[!0-9]*) ;; *) echo "$_rzs_u" > "${LC_LANE:-$LC/run}/bytes.$_rzs_i" ;; esac
    fi
    return 0
}
