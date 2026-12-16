# lccopy.sh -- #1322 local clone: the copy itself. The source is read ONCE
# per partition and fanned out to every target in parallel -- the drawers
# pipeline (fanout, one ring per target), with partclone reading a local partition
# as the source. POSIX sh (busybox ash).
#
#   partclone -c <source part> > src.fifo          (used blocks only; an
#     unknown filesystem goes through partclone.dd -- the whole partition)
#   fanout -H sha.out -P bytes.<idx> <buffer> t1/feed t2/feed ... < src.fifo
#   per target: fanout -H <its sha.out> <buf> relay < feed  (hashes, forwards; 1MiB pipe)
#               partclone -r -O <target part> < relay
#
# The evidence for one target and one partition is four records, all of
# which must agree (the lesson of verdict.sh, #440/#520/#527): fanout said
# "ok", partclone exited 0, the target relay (fanout) exited 0, and the xxh64 of what
# the target pipeline consumed equals the xxh64 of what was read from the
# source. A failing target fails alone; the source failing fails every one.
# #2023: opt-in inline full read-back; otherwise the after-copy check (#1805).

# LC_STALL_S (a test's override) or DISK_STALL_S (timing.sh): the console's drawer_disk_wait_seconds if an answer brought it, else 120 -- Nadav 18/11, was 300; read at use, an answer can come later

_lc_gpt_why() {
    # #1455: apply_gpt's own steps (zap, the one table call, rereadpt) log their cause
    # but set no PLAN_ERROR; the card then said only "not written". The log's
    # last lines name the step and sgdisk's/blockdev's own words.
    [ -n "${PLAN_ERROR:-}" ] && { printf '%s
' "$PLAN_ERROR"; return; }
    printf 'טבלת המחיצות לא נכתבה: %s
' "$(grep -v 'WWN not compared' "$LOG_FILE" 2>/dev/null | tail -n 3 | tr '
' ' ' | sed -e 's/\[[0-9][0-9]:[0-9][0-9]:[0-9][0-9]\( rtc\)\{0,1\}\] //g' -e 's/[0-9A-Fa-f]\{8\}-[0-9A-Fa-f]\{4\}-[0-9A-Fa-f]\{4\}-[0-9A-Fa-f]\{4\}-[0-9A-Fa-f]\{12\}/<guid>/g' | cut -c1-240)"   # #2834: it reaches the server's journal -- no GUID of the source (-u/-U); #3850: and no "[HH:MM:SS rtc]" stamp eating the 240 characters; #2529: and not the WWN's "not compared" note, which says nothing of the cause
}

lc_prepare_target() {
    # $1 = target, $2 = manifest. The table exactly as on the source (GUIDs
    # included), grown to a larger disk -- run_restore_drawers' own sequence.
    target_set "$1" writing
    lc_hdd_gate "$1" || return 1   # X16 (#3064): an HDD with "HDD support" off, before anything is written
    disk_fits "$1" "$2" || return 1
    if command -v lc_resume_arm >/dev/null 2>&1; then lc_resume_arm "$1"; fi   # #2528: the table now on it, before apply_gpt rewrites it (lcresume.sh)
    if ! apply_gpt "$1" "$2"; then
        fail_written_target "$1" "$(_lc_gpt_why)"; return 1
    fi
    if ! EXPAND_OVERRIDE=auto expand_last "$1" "$2"; then   # #2405: not a quiet way back when D:/E: would arrive shrunk
        EXPAND_OVERRIDE=auto expand_fallback "$1" "$2" || { fail_written_target "$1" "$(_lc_gpt_why)"; return 1; }
    fi
    # #1798: the source's names come back only after the copy and the grow (finish_grow) -- until then the mark
    reread_table "$DEVROOT/$1" \
        || { fail_written_target "$1" "הקרנל לא קרא את הטבלה החדשה"; return 1; }
    if command -v lc_resume_decide >/dev/null 2>&1; then lc_resume_decide "$1"; fi   # #2528: the same table as the one it carried = cut in this clone
}

# ‏#1438: ‏xxh64 בתוך fanout, לא md5sum/sha256sum בתהליך משלו. על מחשב שיכפול 2
# (i5-650) הצינור pv|tee|md5sum|fanout נתן 84MB/s על 4GiB: ה-CPU ‏21% פנוי
# ו-34% sys, כל תהליך 5-10% — המחיר הוא מספר התהליכים והקפיצות בין צינורות,
# לא הגיבוב (גיבוב יחיד: 87; ‏partclone -c לבדו: 170). לכן fanout מגבב
# ומונה בעצמו (‏-H, ‏-P). הגיבוב משווה את מה שנקרא למה שכל יעד לקח (שגיאת
# העברה), לא מגן מתוקף. ראיה = 16 תווי hex קטנים בדיוק; כל דבר אחר = לא חושב.
_lc_hash_ok() { case "$1" in *[!0-9a-f]*|'') return 1 ;; esac; [ "${#1}" -eq 16 ]; }

_lc_target_pipeline() {
    # $1 = target, $2 = fs, $3 = idx. Reads its fifo, hashes what it takes,
    # writes the partition. Every exit code is caught on its own: busybox ash
    # has no pipefail (#527).
    _lt_t="$RUN_DIR/targets/$1"; _lt_node=$(partition_node "$1" "$3"); _lt_pcl=$(partclone_for_fs "$2")
    (
        # ‏#1438: fanout מגבב ומעביר ל-partclone (צינור 1MB) במקום tee של busybox,
        # שמעתיק 1KB בכל קריאה. נמדד במחשב שיכפול 2: ‏195 → 246MB/s (בלי גיבוב: 258).
        # shellcheck disable=SC2046 # partclone_mode flags are a word list
        { if [ "${LC_INLINE:-0}" = 1 ]; then
              rb_inline_restore "$1" "$3" "$_lt_node" < "$_lt_t/relay"
          else
              "$_lt_pcl" $(partclone_mode "$_lt_pcl" -r) -s - -O "$_lt_node" \
                  -L "$_lt_t/partclone.log" < "$_lt_t/relay" 2>> "$LOG_FILE"
          fi
          echo "$?" > "$_lt_t/pipeline.rc"; } &
        _lt_pp=$!
        # shellcheck disable=SC2016 # $$ is sh -c's own. #2045: reader.pid = the feed's reader, drawer_watch (verdict.sh) kills it
        sh -c 'echo "$$" > "$1"; shift; exec "$@"' fanout "$_lt_t/reader.pid" fanout -H "$_lt_t/sha.out" 16777216 \
            "$_lt_t/relay" < "$_lt_t/feed" > "$_lt_t/relay.out" 2>> "$LOG_FILE"
        echo "$?" > "$_lt_t/tee.rc"   # ‏rc של הממסר: 0 רק אם partclone לקח הכול
        wait_pid "$_lt_pp" "${LC_INLINE_WAIT:-$WAIT_DRAWER_S}" "הכתיבה ליעד $1 (מחיצה $3)" \
            || echo "$WAIT_TIMED_OUT" > "$_lt_t/pipeline.rc"
    ) &
    echo "$!" > "$_lt_t/pipeline.pid"
}

_lc_wait_stream() {
    # $1 = pid of the stream, $2 = its counter file. Watches the source counter: a slow disk delays,
    # a stopped stream ends here. A stop request (Esc → "עצור") ends the
    # source reader; everything downstream then sees EOF. 2 = stopped,
    # 1 = stalled, 0 = the stream ended by itself.
    _lw_seen=""; _lw_still=0; _lw_rc=0
    while kill -0 "$1" 2>/dev/null; do
        if command -v watchdog_beat >/dev/null 2>&1; then watchdog_beat; fi
        _nap "$1"   # 18/10: a second at most, and back the moment the stream ends (was sleep 1)
        if [ -f "$LC/stop.req" ] && [ "$_lw_rc" = 0 ]; then
            log "local clone: stop requested -- ending the source reader"
            kill "$(cat "${LC_LANE:-$LC/run}/src.pid" 2>/dev/null)" 2>/dev/null; _lw_rc=2
        fi
        _lw_now=$(_last_number "$2")
        if [ "$_lw_now" != "$_lw_seen" ]; then _lw_seen=$_lw_now; _lw_still=0; continue; fi
        _lw_still=$((_lw_still + 1))
        if [ "$_lw_still" -ge "${LC_STALL_S:-${DISK_STALL_S:-120}}" ] && [ "$_lw_rc" = 0 ]; then
            log "local clone: no progress for ${LC_STALL_S:-${DISK_STALL_S:-120}} s -- ending the source reader"
            kill "$(cat "${LC_LANE:-$LC/run}/src.pid" 2>/dev/null)" 2>/dev/null; _lw_rc=1
        fi
    done
    wait_pid "$1" "$WAIT_HELPER_S" "הזרם של המחיצה"
    return "$_lw_rc"
}

# #1442, #1619: the screen's "copied" is the sum of one counter file per
# partition (bytes.<idx>, fanout -P), each only ever grown and never rewritten
# or emptied. There is no base to fold a finished partition into, so no moment
# at which a read sees it twice (base already moved, counter not yet emptied) or
# not at all (a base truncated by `echo >` before it was written).

lc_stream() {
    # $1 = idx, $2 = fs, $3 = source, $4.. = targets. 0 = at least one target
    # took the partition, 1 = none did, 2 = stopped.
    [ "${LC_EXP_DIRECT:-0}" = 1 ] && { lc_exp_direct "$@"; return; }   # lctune.sh: a measurement, never "ok"
    _ls_i="$1"; _ls_fs="$2"; _ls_src="$3"; shift 3
    _ls_r="${LC_LANE:-$LC/run}"; _ls_pcl=$(partclone_for_fs "$_ls_fs"); _ls_feeds=""
    LC_INLINE=0; LC_INLINE_WAIT=$WAIT_DRAWER_S
    if command -v rb_inline_select >/dev/null 2>&1; then rb_inline_select "$_ls_i" "$_ls_fs" "$_ls_src" "$@"; fi
    for _ls_t in "$@"; do
        _ls_d="$RUN_DIR/targets/$_ls_t"
        [ "$(cat "$_ls_d/state")" = failed ] && continue; assert_target "$_ls_t" || continue   # #2429: before its fifo
        rm -f "$_ls_d/feed" "$_ls_d/feed.bytes" "$_ls_d/relay" "$_ls_d/relay.bytes" "$_ls_d/relay.out" \
              "$_ls_d/sha.out" "$_ls_d/pipeline.rc" "$_ls_d/tee.rc" "$_ls_d/pipeline.pid" "$_ls_d/reader.pid"
        mkfifo "$_ls_d/feed" "$_ls_d/relay" || { fail_written_target "$_ls_t" "מחיצה $_ls_i: mkfifo נכשל"; continue; }
        target_counter "$_ls_t" "$_ls_d/feed.bytes"
        echo "$_ls_i" > "$_ls_d/lc_part"
        _lc_target_pipeline "$_ls_t" "$_ls_fs" "$_ls_i"
        _ls_feeds="$_ls_feeds $_ls_d/feed"
    done
    [ -n "$_ls_feeds" ] || return 1
    rm -f "$_ls_r/src.fifo" "$_ls_r/src.pid" "$_ls_r/sha.out" "$_ls_r/src.rc" "$_ls_r/fanout.rc" "$_ls_r/fanout.out" "$_ls_r/partclone.err"
    _ls_raw="$_ls_r/bytes.$_ls_i"; : > "$_ls_raw"; echo "$_ls_i|copy" > "$_ls_r/cur"
    mkfifo "$_ls_r/src.fifo" || return 1
    # ntfs: -I, as in capture -- the read is read-only, and an identical copy
    # carries the source's own state (a fast-started Windows resumes the same).
    _ls_ign=""; [ "$_ls_fs" = ntfs ] && _ls_ign="-I"
    # ‏#1438: בלי checksum של partclone (‏-a0) — ה-xxh64 כבר משווה מקור ליעד. נמדד
    # על מחשב שיכפול 2: ‏108 → 157MB/s. ה-r- קורא את מצב ה-checksum מהכותרת.
    # חוצץ 512KB (‏-z): ‏160 → 170MB/s, ‏1MB נמדד פעמיים (160/160); 4MB ‏114, ‏16MB ‏106.
    [ "$_ls_pcl" = partclone.dd ] || _ls_ign="$_ls_ign -a0 -z ${LC_SRC_Z:-524288}"   # lctune.sh
    # #1466: a partition shrunk through a RAM view is read from the view (lc_src_node).
    # #2017: the operator's "continue anyway" (lcraw.sh) reads through bad sectors: zeros, counted.
    # #2158: direct -- via the page cache one bad sector zeroed the kernel's read unit (4096 on 6.18), not bs
    rm -f "$_ls_r/rescue.err" "$_ls_r/rescue.map"
    (
        if [ "${LC_RESCUE:-0}" = 1 ]; then
            # #2527: rescuecat, not dd -- the same O_DIRECT read, and the unread ranges in a map (lcraw.sh)
            rescuecat read -s "$(lc_src_node "$_ls_src" "$_ls_i")" -b "$LC_RESCUE_BS" -m "$_ls_r/rescue.map" -n 1                 -L "${LC_RESCUE_MAXRUN:-67108864}" > "$_ls_r/src.fifo" 2> "$_ls_r/rescue.err" &
        else
            # shellcheck disable=SC2046 # partclone_mode flags are a word list
            "$_ls_pcl" $(partclone_mode "$_ls_pcl" -c) $_ls_ign -s "$(lc_src_node "$_ls_src" "$_ls_i")" \
                -L "$_ls_r/partclone.log" > "$_ls_r/src.fifo" 2>> "$_ls_r/partclone.err" &
        fi
        echo "$!" > "$_ls_r/src.pid"; wait "$!"; echo "$?" > "$_ls_r/src.rc"
    ) &
    # ‏#1438: fanout מגבב (‏-H, רק בסוף זרם שנקרא כולו) ומונה (‏-P, פורמט pv -n)
    # בעצמו. sha.out נמחק למעלה — קובץ ממחיצה קודמת היה ראיה כוזבת.
    # shellcheck disable=SC2086 # the feed list is a word list on purpose
    ( fanout -H "$_ls_r/sha.out" -P "$_ls_raw" "$(_fanout_buffer "$(( $(echo "$_ls_feeds" | wc -w) * ${LC_LANES:-1} ))")" \
        $_ls_feeds < "$_ls_r/src.fifo" > "$_ls_r/fanout.out" 2>> "$LOG_FILE"
      echo "$?" > "$_ls_r/fanout.rc" ) &
    # #2045 (metal D2): a pulled drawer is out in seconds, by name, as in a round (#1598) -- not after
    # 45 s of a held stream (fanout's BLOCK_EVICT_MS) as a "stalled" found only when the partition ends.
    _ls_fp=$!; drawer_watch "$_ls_fp" "$_ls_i" "$*" & _ls_wp=$!
    _lc_wait_stream "$_ls_fp" "$_ls_raw"; _ls_w=$?
    wait_pid "$_ls_wp" "$WAIT_HELPER_S" "מעקב המגירות (מחיצה $_ls_i)" || :
    # The stream is over: a target whose fifo never got a writer (fanout that
    # did not start, #49) is released now, not after a drawer's ceiling.
    for _ls_f in $_ls_feeds; do unblock_fifo "$_ls_f"; done
    for _ls_t in "$@"; do
        _ls_pf="$RUN_DIR/targets/$_ls_t/pipeline.pid"
        [ -f "$_ls_pf" ] && [ ! -f "$RUN_DIR/targets/$_ls_t/dead" ] || continue   # #2045: drawer_watch failed it
        wait_pid "$(cat "$_ls_pf")" "${LC_INLINE_WAIT:-$WAIT_DRAWER_S}" "יעד $_ls_t (מחיצה $_ls_i)" && continue
        unblock_fifo "$RUN_DIR/targets/$_ls_t/feed"
        fail_written_target "$_ls_t" "מחיצה $_ls_i: פג הזמן — היעד הפסיק לכתוב"
    done
    [ ! -f "$_ls_r/partclone.err" ] || cat "$_ls_r/partclone.err" >> "$LOG_FILE"
    _ls_src_rc=$(cat "$_ls_r/src.rc" 2>/dev/null); _ls_sha=$(awk '{print $1}' "$_ls_r/sha.out" 2>/dev/null)
    _ls_why=""
    if [ "$_ls_w" = 2 ]; then _ls_why="השיכפול נעצר באמצע מחיצה $_ls_i — היעד אינו שמיש"
    elif [ "$_ls_w" = 1 ]; then _ls_why="מחיצה $_ls_i: המקור לא התקדם ${LC_STALL_S:-${DISK_STALL_S:-120}} שניות"
    elif [ "$_ls_src_rc" != 0 ] && [ "${LC_RESCUE:-0}" != 1 ] && grep -qE ' ok$| failed empty stream$' "$_ls_r/fanout.out" 2>/dev/null; then
        # #2017: the reader failed and a target took all it gave -- the source, not the targets (lcraw.sh)
        LC_SRC_RC=$_ls_src_rc; [ "$_ls_pcl" = partclone.dd ] && return 4; return 3
    elif [ "$_ls_src_rc" != 0 ] && [ "${LC_RESCUE:-0}" = 1 ]; then   # #2527: the disk stopped answering -- a short stream is no copy
        _ls_why="מחיצה $_ls_i: הדיסק הפסיק להגיב באמצע ההעתקה (rescuecat rc=$_ls_src_rc: $(tail -n 1 "$_ls_r/rescue.err" 2>/dev/null | cut -c1-120)) — היעד אינו שמיש; המקור לא שונה"
    elif [ "$_ls_src_rc" != 0 ]; then _ls_why="מחיצה $_ls_i: קריאת המקור נכשלה (partclone rc=${_ls_src_rc:-לא נרשם}) — המקור לא שונה"
    elif ! _lc_hash_ok "$_ls_sha"; then _ls_why="מחיצה $_ls_i: ה-xxh64 של המקור לא חושב — אין ראיה למה שנקרא"
    fi
    if [ -n "$_ls_why" ]; then
        _fail_alive "$*" "$_ls_why"; echo "$_ls_i|failed" > "$_ls_r/cur"
        [ "$_ls_w" = 2 ] && return 2
        source_failed_beep; return 1   # #2067: the source could not be read -- heard now, not at lc_end after the RAM views are released
    fi
    echo "$_ls_i|$_ls_sha" >> "$_ls_r/source.sha"
    for _ls_t in "$@"; do lc_judge "$_ls_t" "$_ls_i" "$_ls_sha" "$_ls_fs"; done
    echo "$_ls_i|done" > "$_ls_r/cur"
    _any_alive "$*"
}

lc_judge() {
    # $1 = target, $2 = idx, $3 = the source's xxh64, $4 = fs. The four records,
    # then the NTFS backup boot sector partclone -r does not write (#1487).
    _lj_d="$RUN_DIR/targets/$1"
    [ "$(cat "$_lj_d/state")" = failed ] && return 0
    if command -v rb_inline_judge >/dev/null 2>&1 && rb_inline_judge "$1" "$2"; then return 0; fi   # #2023
    _lj_line=$(grep -F "$_lj_d/feed " "${LC_LANE:-$LC/run}/fanout.out" 2>/dev/null)
    _lj_rc=$(cat "$_lj_d/pipeline.rc" 2>/dev/null); _lj_tee=$(cat "$_lj_d/tee.rc" 2>/dev/null)
    _lj_sha=$(awk '{print $1}' "$_lj_d/sha.out" 2>/dev/null)
    _lj_at=$(awk -v b="$(target_bytes "$1")" 'BEGIN { printf "%.1f GB", b / 1e9 }')
    _lj_log=$(tail -n 1 "$_lj_d/partclone.log" 2>&1) || _lj_log="(partclone.log לא נקרא: ${_lj_log##*: })"; _lj_log=$(printf %s "$_lj_log" | tr -d '\r')   # B-FIL-01: unreadable is not "said nothing"
    case "$_lj_line" in
        *" ok") ;;
        *" failed "*) fail_written_target "$1" "מחיצה $2: שגיאת כתיבה אחרי $_lj_at$LC_RLM — ${_lj_line#* failed }${_lj_log:+ · $_lj_log}"; return 0 ;;
        *) fail_written_target "$1" "מחיצה $2: אין דיווח מהפיצול לאחר $_lj_at$LC_RLM — אין ראיה שנכתב"; return 0 ;;
    esac
    if [ "$_lj_rc" != 0 ] || [ "$_lj_tee" != 0 ]; then
        fail_written_target "$1" "מחיצה $2: הכתיבה נכשלה אחרי $_lj_at$LC_RLM (partclone rc=${_lj_rc:-לא נרשם}, ממסר rc=${_lj_tee:-לא נרשם})${_lj_log:+ · $_lj_log}"
    elif ! _lc_hash_ok "$_lj_sha"; then
        fail_written_target "$1" "מחיצה $2: ה-xxh64 של מה שהיעד קיבל לא חושב — אין ראיה"
    elif [ "$_lj_sha" != "$3" ]; then
        fail_written_target "$1" "מחיצה $2: xxh64 של מה שהיעד קיבל ($(printf '%.12s' "$_lj_sha")) שונה מהמקור ($(printf '%.12s' "$3"))"
    elif ! ntfs_boot_target "$1" "$2" "$4"; then
        fail_written_target "$1" "$NTFS_BOOT_ERROR"
    else
        target_partition_done "$1"; echo "$2" >> "$_lj_d/lc_ok"
    fi
}

lc_copy() {
    # $1 = manifest, $2 = source, $3.. = targets. 0 = every partition was
    # streamed (some targets may have failed on the way), 1 = no target
    # left, 2 = stopped. The measurement knobs (lctune.sh) hold for the copy only.
    _lk_m="$1"; _lk_src="$2"; shift 2
    if command -v rb_inline_begin >/dev/null 2>&1; then
        rb_inline_begin || { _fail_alive "$*" "$READBACK_NOT_RUN — המצב לא נשמר"; return 1; }
    fi
    lc_tune_begin "$_lk_src" "$@"
    lc_copy_dispatch "$@"; _lk_rc=$?   # lclane.sh: one shared stream, or a lane per target (#2032)
    lc_tune_end "$@"
    return "$_lk_rc"
}

_lc_copy_parts() {
    # $@ = targets; _lk_m, _lk_src from lc_copy.
    manifest_plan_all "$_lk_m" > "${LC_LANE:-$LC/run}/copy.plan" || { _fail_alive "$*" "לא הצלחנו לקרוא את תוכנית המחיצות"; return 1; }   # #5192: and the volumes of an LVM disk
    while IFS='|' read -r _lk_i _lk_g _lk_r _lk_fs _lk_s _lk_z _lk_f _lk_sha _lk_x _lk_u _lk_uuid _lk_a <&3; do
        [ -f "$LC/stop.req" ] && { _fail_alive "$*" "השיכפול נעצר לפני מחיצה $_lk_i — היעד אינו שמיש"; return 2; }
        [ "$_lk_i" -le 128 ] || { restore_lvm_row_gate "$_lk_m" "$@"; _any_alive "$*" || return 1; }   # #5192: the PV head is in; each live target gets its volume nodes, one that cannot fails alone
        if is_swap_partition "$_lk_fs"; then
            for _lk_t in "$@"; do
                [ "$(cat "$RUN_DIR/targets/$_lk_t/state")" = failed ] && continue; assert_target "$_lk_t" || continue   # #2429
                if make_swap "$(partition_node "$_lk_t" "$_lk_i")" "$_lk_uuid"; then echo "$_lk_i" >> "$RUN_DIR/targets/$_lk_t/lc_ok"
                else fail_written_target "$_lk_t" "מחיצה $_lk_i: mkswap נכשל"; fi
            done
            echo "$_lk_i|done" >> "${LC_LANE:-$LC/run}/swaps"
        else
            log "local clone: partition $_lk_i ($_lk_r, $_lk_fs) -> $*"
            LC_RESUME_NEED="$*"; if command -v lc_resume_split >/dev/null 2>&1; then lc_resume_split "$_lk_i" "$_lk_fs" "$_lk_src" "$_lk_z" "$@"; fi   # #2528: what a cut copy already wrote is not written again (lcresume.sh)
            _lk_rc=0
            # shellcheck disable=SC2086 # the targets that still need it: a word list
            [ -z "$LC_RESUME_NEED" ] || { lc_stream_any "$_lk_i" "$_lk_fs" "$_lk_src" $LC_RESUME_NEED; _lk_rc=$?; }   # #2017: raw when it must be (lcraw.sh)
            [ "$_lk_rc" = 2 ] && return 2
        fi
        _any_alive "$*" || return 1
    done 3< "${LC_LANE:-$LC/run}/copy.plan"
}

lc_finish() {
    # $1 = manifest, $2.. = targets. The table read back, the data read back
    # against the source (#1805), then the grown filesystem follows its
    # partition (finish_grow, best-effort as in a round).
    _lf_m="$1"; shift; [ "$#" -gt 0 ] || return 0   # #2032: the lanes verified theirs already
    for _lf_t in "$@"; do
        [ "$(cat "$RUN_DIR/targets/$_lf_t/state")" = failed ] && continue
        target_set "$_lf_t" verifying
        lc_table_check "$_lf_t" "$_lf_m" \
            || fail_written_target "$_lf_t" "טבלת המחיצות שנקראה בחזרה מהיעד אינה זהה למקור: $LC_ERROR"
    done
    readback_local "$_lf_m" "$(cat "$LC/run/src" 2>/dev/null)" "$@"   # one that fails fails alone
    [ "$?" -ne 127 ] || _fail_alive "$*" "האימות אחרי הכתיבה לא רץ — readback.sh לא נטען"   # missing is not "verified"
    for _lf_t in "$@"; do   # #1798: a failed read-back keeps the mark; the source's names replace it only after the grow
        [ "$(cat "$RUN_DIR/targets/$_lf_t/state")" = failed ] && continue; assert_target "$_lf_t" || continue   # #2429: the copy's own writes
        lc_unhibernate_target "$_lf_t" "$_lf_m"; _lf_u=$?   # #2009: on the copy, before its grow; 1 = failed by name
        [ "$_lf_u" = 0 ] || { [ "$_lf_u" = 1 ] || fail_written_target "$_lf_t" "מצב ההשהיה של Windows בעותק לא נבדק (rc=$_lf_u)"; continue; }
        lc_raw_nogrow "$_lf_t" "$_lf_m"; finish_grow "$_lf_t" "$LC/run/entries" "$_lf_m" || continue
        [ "$(cat "$RUN_DIR/targets/$_lf_t/state")" != "done" ] || lc_ntfs_note "$_lf_t" "$_lf_m"   # #2009: orange, not green
        _lf_n=$(lc_raw_note "$_lf_t" "$_lf_m"); _lf_e=$(cat "$RUN_DIR/targets/$_lf_t/error" 2>/dev/null)   # #2017: orange, why raw
        [ -z "$_lf_n" ] || target_set "$_lf_t" "done" "$_lf_n${_lf_e:+ · $_lf_e}"
    done
}
