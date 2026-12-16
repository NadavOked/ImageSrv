# lcmbr.sh -- #2018 stage 1: an MBR disk copied whole and raw ("never worse than dd"), and the local clone's use of it. POSIX sh (busybox ash).
#
# lc_mbr_copy <source> <target>: every byte of the source (its size, no more) onto a target of the same size or larger; the
# rest of the target is not touched and not grown. The incomplete-write mark of #2017 (writemark.sh, the disk signature) is
# on the target from the very first write of sector 0 -- the same write that lays the table -- and comes off last, only
# after a full read-back is identical (principle 5: dd's exit code is not evidence). A cut anywhere leaves the mark.
#
# The reason of a refusal or a failure is a TOKEN in $LC_MBR_WHY; _lc_mbr_why_he gives it its sentence.
#   target_smaller | source_small | size_unread | source_incomplete | signature_unread | sector0_write | stream_failed
#   readback_differs | mark_not_cleared | stopped
# 0 = done and verified. Anything else: the target is left MARKED (incomplete) unless nothing was written (the first five).
#
# The data goes, and comes back, in chunks of LC_MBR_CHUNK_MIB (64): the screen has a counter, and a stop is heard between
# two chunks. The caller may set (all optional): LC_MBR_BYTES -- a file that gets the bytes written so far, one number a
# line (appended, never rewritten); LC_MBR_VBYTES -- the same for the read-back; LC_MBR_PHASE -- a file holding copy|verify;
# LC_MBR_STOP -- a file whose existence stops the copy (token "stopped", the target stays marked).
#
# The local clone's use of it (lc_mbr_inv, lc_mbr_measure, lc_mbr_verdict, lc_mbr_run) is called from lcinv.sh, lchdd.sh and
# localclone.sh for a disk with an MBR table. The cards and the words of the screen are the native GUI's (mockup 7, 01/12).

LC_MBR_MARK="${WRITEMARK_MBR_SIG:-49535349}"
LC_MBR_CHUNK_MIB="${LC_MBR_CHUNK_MIB:-64}"
LC_MBR_NOTE="הועתק במצב גולמי (כמו dd) — טבלת MBR"   # the orange line of the approved mockup (item 7, #2018 comment 01/12)

_lm_phase() { [ -z "${LC_MBR_PHASE:-}" ] || echo "$1" > "$LC_MBR_PHASE"; }

_lm_stopped() { [ -n "${LC_MBR_STOP:-}" ] && [ -e "$LC_MBR_STOP" ]; }

_lm_same() {
    # $1 = source node, $2 = target node, $3 = dd block size, $4 = skip (blocks), $5 = bytes. 0 = the same bytes on both (sha256);
    # a read that gave nothing to compare is "not the same" (an empty hash is no match).
    _lm_x=$(dd if="$1" bs="$3" skip="$4" count=$((($5 + $3 - 1) / $3)) 2>> "$LOG_FILE" | head -c "$5" | sha256sum | cut -d' ' -f1)
    _lm_y=$(dd if="$2" bs="$3" skip="$4" count=$((($5 + $3 - 1) / $3)) 2>> "$LOG_FILE" | head -c "$5" | sha256sum | cut -d' ' -f1)
    [ -n "$_lm_x" ] && [ "$_lm_x" = "$_lm_y" ]
}

_lm_sec0() {
    # $1 = disk node. Sector 0 as hex with the signature (bytes 440-443) cut out; "" = not read.
    _lm_h=$(dd if="$1" bs=512 count=1 2>> "$LOG_FILE" | od -An -v -tx1 | tr -d ' \n')
    [ "${#_lm_h}" = 1024 ] || return 1
    printf '%s%s' "$(printf '%s' "$_lm_h" | cut -c1-880)" "$(printf '%s' "$_lm_h" | cut -c889-)"
}

lc_mbr_copy() {
    # $1 = source disk name, $2 = target disk name.
    LC_MBR_WHY=""; _lm_s="$DEVROOT/$1"; _lm_t="$DEVROOT/$2"
    assert_target "$2" || { LC_MBR_WHY=target_not_assigned; return 1; }
    _lm_n=$(blockdev --getsize64 "$_lm_s" 2>> "$LOG_FILE"); _lm_m=$(blockdev --getsize64 "$_lm_t" 2>> "$LOG_FILE")
    case "$_lm_n$_lm_m" in ''|*[!0-9]*) LC_MBR_WHY=size_unread; return 1 ;; esac
    [ "$_lm_n" -gt 1048576 ] || { LC_MBR_WHY=source_small; return 1; }
    [ "$_lm_m" -ge "$_lm_n" ] || { LC_MBR_WHY=target_smaller; return 1; }   # before the first byte: no growing, no cutting
    _lm_sig=$(_wm_sig "$1") || { LC_MBR_WHY=signature_unread; return 1; }
    [ "$_lm_sig" != "$LC_MBR_MARK" ] || { LC_MBR_WHY=source_incomplete; return 1; }   # a half-written disk is never copied as a source
    _lm_f="$RUN_DIR/lcmbr.$2.sec0"   # per target: the targets of one run are copied side by side
    # sector 0 with the MARK in the signature, written whole: no moment of a new table without the mark
    dd if="$_lm_s" bs=512 count=1 of="$_lm_f" 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    _lm_o=""; for _lm_b in $(printf '%s' "$LC_MBR_MARK" | sed 's/../& /g'); do _lm_o="$_lm_o$(printf '\%03o' $((0x$_lm_b)))"; done
    # shellcheck disable=SC2059
    printf "$_lm_o" | dd of="$_lm_f" bs=1 seek=440 count=4 conv=notrunc 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    dd if="$_lm_f" of="$_lm_t" bs=512 count=1 conv=notrunc,fsync 2>> "$LOG_FILE" || { LC_MBR_WHY=sector0_write; return 1; }
    [ "$(_wm_sig "$2")" = "$LC_MBR_MARK" ] || { LC_MBR_WHY=sector0_write; return 1; }   # read back: the mark is really there
    # the rest: sectors 1..2047 (the gap after the MBR: GRUB core.img, vendor tools), then from 1 MiB on, a chunk at a time
    _lm_phase copy
    { dd if="$_lm_s" bs=512 skip=1 count=2047 2>> "$LOG_FILE" | dd of="$_lm_t" bs=512 seek=1 conv=notrunc,fsync 2>> "$LOG_FILE"; } \
        || { LC_MBR_WHY=stream_failed; return 1; }
    _lm_c=$LC_MBR_CHUNK_MIB; _lm_k=1
    while [ $((_lm_k * 1048576)) -lt "$_lm_n" ]; do
        if _lm_stopped; then LC_MBR_WHY=stopped; return 1; fi
        { dd if="$_lm_s" bs=1048576 skip=$_lm_k count="$_lm_c" 2>> "$LOG_FILE" | dd of="$_lm_t" bs=1048576 seek=$_lm_k conv=notrunc,fsync 2>> "$LOG_FILE"; } \
            || { LC_MBR_WHY=stream_failed; return 1; }
        _lm_k=$((_lm_k + _lm_c)); _lm_d=$((_lm_k * 1048576)); [ "$_lm_d" -le "$_lm_n" ] || _lm_d=$_lm_n
        [ -z "${LC_MBR_BYTES:-}" ] || echo "$_lm_d" >> "$LC_MBR_BYTES"
    done
    # the read-back: the bytes of both from sector 1, chunk by chunk (the first one that differs ends it), and sector 0 without its signature
    _lm_phase verify
    if _lm_same "$_lm_s" "$_lm_t" 512 1 $((1048576 - 512)); then _lm_e=ok; else _lm_e=""; fi
    _lm_k=1
    while [ "$_lm_e" = ok ] && [ $((_lm_k * 1048576)) -lt "$_lm_n" ]; do
        if _lm_stopped; then LC_MBR_WHY=stopped; return 1; fi
        _lm_z=$((_lm_n - _lm_k * 1048576)); [ "$_lm_z" -le $((_lm_c * 1048576)) ] || _lm_z=$((_lm_c * 1048576))
        _lm_same "$_lm_s" "$_lm_t" 1048576 $_lm_k "$_lm_z" || _lm_e=""
        _lm_k=$((_lm_k + _lm_c)); [ -z "${LC_MBR_VBYTES:-}" ] || echo "$((_lm_k * 1048576))" >> "$LC_MBR_VBYTES"
    done
    _lm_p=$(_lm_sec0 "$_lm_s"); _lm_q=$(_lm_sec0 "$_lm_t")
    if [ "$_lm_e" != ok ] || [ -z "$_lm_p" ] || [ "$_lm_p" != "$_lm_q" ]; then
        log "$2: the MBR copy of $1 did not read back identical -- the target stays marked incomplete"; LC_MBR_WHY=readback_differs; return 1
    fi
    writemark_mbr_clear "$2" "$_lm_sig" || { LC_MBR_WHY=mark_not_cleared; return 1; }   # the real signature is put back, read back
    rm -f "$_lm_f"
}

# --- the local clone's use of it (#2018 stage 1) -------------------------------------------------------------------------

lc_mbr_inv() {
    # $1 = disk (lc_inv_disk's MBR branch, lcinv.sh). Sets its variables for a whole-disk raw source: no partitions counted,
    # "used" and "need" are the whole disk (the target takes every byte of it), and the mark decides whether it is usable.
    lc_mbr_need "$1" > "$LC/inv/$1.mbr" 2>> "$LOG_FILE" || : > "$LC/inv/$1.mbr"   # the bytes the partitions end at, or empty (not readable: the raw copy only)
    _li_mark=$(writemark_mbr_state "$1"); _li_n=0; _li_used=$_li_size; _li_need=$_li_size
    if [ "$_li_ss" != 512 ]; then _li_why="גודל סקטור ${_li_ss:-לא ידוע} — נתמך 512 בלבד"
    elif [ "$_li_size" -le 1048576 ]; then _li_why="לא הצלחנו לקרוא את גודל הדיסק"
    elif [ "$_li_mark" = incomplete ]; then _li_why=$WRITEMARK_HE
    elif [ "$_li_mark" != clean ]; then _li_why="לא הצלחנו לבדוק אם הכתיבה האחרונה אליו הושלמה"
    else _li_ok=1; fi
}

lc_mbr_measure() {
    # $1 = source (lc_measure's two files): nothing to shrink -- a raw copy needs a target as big as the disk -- and the copy moves all of it.
    mkdir -p "$LC/measure"; echo "none||" > "$LC/measure/$1"; printf '%s|\n' "$(lc_inv_field "$1" 5)" > "$LC/measure/$1.copy"
}

lc_mbr_verdict() {
    # $1 = source (an MBR disk), $2 = target. verdict|need|reason: the whole disk fits, or it is short. Never "shrink", never grown.
    _mv_t=$(lc_inv_field "$2" 5); _mv_n=$(lc_inv_field "$1" 11)
    case "$_mv_t:$_mv_n" in *[!0-9:]*|:*|*:) echo "unchecked||לא הצלחנו למדוד"; return ;; esac
    if [ "$_mv_t" -ge "$_mv_n" ]; then echo "fits|$_mv_n|"; return; fi
    # smaller than the disk: the smart copy (lcmbrsmart.sh) takes the partitioned part only; its size is what inv wrote in <disk>.mbr
    _mv_s=$(cat "$LC/inv/$1.mbr" 2>/dev/null)
    case "$_mv_s" in ''|*[!0-9]*) echo "short|$_mv_n|"; return ;; esac
    if [ "$_mv_t" -ge "$_mv_s" ]; then echo "fits|$_mv_s|"; else echo "short|$_mv_s|"; fi
}

_lc_mbr_why_he() {
    # $1 = a token of $LC_MBR_WHY, or the run's own "stalled"/"died". Before the first byte: "nothing was written".
    case "$1" in
        target_not_assigned) echo "היעד אינו מה שנבדק — לא נכתב דבר" ;;
        target_smaller) echo "היעד קטן מהמקור — לא נכתב דבר" ;;
        source_small|size_unread) echo "לא הצלחנו לקרוא את גודל הדיסק — לא נכתב דבר" ;;
        source_incomplete) echo "הכתיבה האחרונה למקור לא הושלמה — לא נכתב דבר" ;;
        signature_unread) echo "לא הצלחנו לקרוא את חתימת הדיסק — לא נכתב דבר" ;;
        sector0_write) echo "סקטור 0 לא נכתב ליעד" ;;
        stream_failed) echo "ההעתקה נקטעה — היעד אינו שמיש" ;;
        readback_differs) echo "הקריאה בחזרה מהיעד אינה זהה למקור" ;;
        mark_not_cleared) echo "הכתיבה הושלמה, אך הסימון 'כתיבה לא הושלמה' לא הוסר מהדיסק" ;;
        no_partitions|overlap|parts_unread|table_differs) echo "טבלת ה-MBR של המקור אינה ברורה או שונה מהיעד — היעד אינו שמיש" ;;
        stopped) echo "השיכפול נעצר — היעד אינו שמיש" ;;
        stalled) echo "הדיסק לא התקדם ${LC_STALL_S:-${DISK_STALL_S:-120}} שניות — היעד אינו שמיש" ;;
        *) echo "ההעתקה נכשלה — היעד אינו שמיש" ;;
    esac
}

lc_mbr_run() {
    # $1 = source, $2 = targets (words; one that failed already is skipped). lc_run's branch for an MBR source: the whole disk to each
    # target, side by side, raw (lc_mbr_copy). What the screen reads is the GPT copy's: bytes.1 (the slowest target's), total, cur,
    # a target's bytes.0, its state, and the orange line. A target with no progress for the stall ceiling is failed by name.
    _mr_r="$LC/run"; _mr_src=$1; _mr_n=$(lc_inv_field "$1" 5); _mr_live=""; _mr_ok=0; _mr_stall=${LC_STALL_S:-${DISK_STALL_S:-120}}
    echo "$_mr_n" > "$_mr_r/total"; : > "$_mr_r/bytes.1"; echo "1|copy" > "$_mr_r/cur"
    printf '{"schema":1,"scheme":"mbr","sector_size":512,"partitions":[]}\n' > "$_mr_r/manifest.json"
    for _mr_t in $2; do
        _mr_d="$RUN_DIR/targets/$_mr_t"
        [ "$(cat "$_mr_d/state")" != failed ] || continue
        lc_hdd_gate "$_mr_t" || continue   # X16: an HDD with "HDD support" off, before anything is written
        echo "$_mr_n" > "$_mr_d/total"; target_set "$_mr_t" writing; rm -f "$_mr_d"/mbr.*
        ( bg_detach_fds   # #3548
          LC_MBR_BYTES="$_mr_d/bytes.0" LC_MBR_VBYTES="$_mr_d/mbr.v" LC_MBR_PHASE="$_mr_d/mbr.phase" LC_MBR_STOP="$LC/stop.req"
          if [ "$(lc_inv_field "$_mr_t" 5)" -ge "$(lc_inv_field "$_mr_src" 5)" ]; then lc_mbr_copy "$_mr_src" "$_mr_t"; else lc_mbr_smart_copy "$_mr_src" "$_mr_t"; fi; _mr_rc=$?; echo "$LC_MBR_WHY" > "$_mr_d/mbr.why"; echo "$_mr_rc" > "$_mr_d/mbr.rc" ) &
        echo "$!" > "$_mr_d/mbr.pid"; date +%s > "$_mr_d/mbr.at"; echo - > "$_mr_d/mbr.sig"; _mr_live="$_mr_live $_mr_t"
    done
    while :; do
        _mr_any=0; _mr_min=""; _mr_now=$(date +%s)
        for _mr_t in $_mr_live; do
            _mr_d="$RUN_DIR/targets/$_mr_t"
            [ ! -f "$_mr_d/mbr.rc" ] || [ "$(cat "$_mr_d/mbr.rc")" = 0 ] || continue   # a failed target does not hold the bar back
            _mr_b=$(_last_number "$_mr_d/bytes.0"); _mr_b=${_mr_b:-0}
            { [ -n "$_mr_min" ] && [ "$_mr_min" -le "$_mr_b" ]; } || _mr_min=$_mr_b
            [ ! -f "$_mr_d/mbr.rc" ] || continue
            if ! kill -0 "$(cat "$_mr_d/mbr.pid")" 2>/dev/null; then   # gone without an answer: no evidence of a copy
                echo died > "$_mr_d/mbr.why"; echo 1 > "$_mr_d/mbr.rc"; continue
            fi
            _mr_any=1
            _mr_g=$(cat "$_mr_d/bytes.0" "$_mr_d/mbr.v" 2>/dev/null | wc -c)
            if [ "$_mr_g" != "$(cat "$_mr_d/mbr.sig")" ]; then echo "$_mr_g" > "$_mr_d/mbr.sig"; echo "$_mr_now" > "$_mr_d/mbr.at"
            elif [ $((_mr_now - $(cat "$_mr_d/mbr.at"))) -ge "$_mr_stall" ]; then
                log "local clone: $_mr_t: no progress for ${_mr_stall}s -- ending its copy"
                kill "$(cat "$_mr_d/mbr.pid")" 2>/dev/null; echo stalled > "$_mr_d/mbr.why"; echo 1 > "$_mr_d/mbr.rc"; continue
            fi
            [ "$(cat "$_mr_d/mbr.phase" 2>/dev/null)" != verify ] || [ "$(cat "$_mr_d/state")" != writing ] || target_set "$_mr_t" verifying
        done
        _mr_c=$(_last_number "$_mr_r/bytes.1"); [ -z "$_mr_min" ] || [ "${_mr_c:-0}" -ge "$_mr_min" ] || echo "$_mr_min" >> "$_mr_r/bytes.1"
        [ "$_mr_any" = 1 ] || break
        if command -v watchdog_beat >/dev/null 2>&1; then watchdog_beat; fi
        sleep 1
    done
    for _mr_t in $_mr_live; do
        _mr_d="$RUN_DIR/targets/$_mr_t"; _mr_w=$(cat "$_mr_d/mbr.why" 2>/dev/null)
        if [ "$(cat "$_mr_d/mbr.rc" 2>/dev/null)" = 0 ]; then target_set "$_mr_t" "done" "$LC_MBR_NOTE"; _mr_ok=1; continue; fi
        [ "$_mr_w" != stopped ] || echo 1 > "$_mr_r/stopped"
        _mr_he=$(_lc_mbr_why_he "$_mr_w")
        fail_written_target "$_mr_t" "$_mr_he"
    done
    [ "$_mr_ok" = 0 ] || { echo "$_mr_n" >> "$_mr_r/bytes.1"; echo "1|done" > "$_mr_r/cur"; return 0; }
    echo "1|failed" > "$_mr_r/cur"
}
