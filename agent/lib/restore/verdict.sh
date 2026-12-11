# verdict.sh -- turning the evidence a drawer left behind into its state.
# POSIX sh (busybox ash).
#
# The drawers' shared verdicts: which drawers are still alive, the machine's
# state from theirs, a drawer the kernel says is dead (drawer_watch, the local
# clone's stream; chunkwatch.sh, a chunk pass), a round the server closed, and
# a drawer cancelled on request. The chunk engine's own per-drawer verdict is
# chunkrecv.sh's (#3173: the fanout stream of the old receiver is gone).

_any_alive() {
    for _d in $1; do
        case "$(cat "$RUN_DIR/targets/$_d/state")" in failed|cancelled) ;; *) return 0 ;; esac
    done
    return 1
}

_fail_alive() {
    # $1 = disks, $2 = reason. מגירות שכבר failed לא נדרסות.
    for _d in $1; do
        case "$(cat "$RUN_DIR/targets/$_d/state" 2>/dev/null)" in failed|cancelled) continue ;; esac
        if _closed_whole "$_d"; then : > "$RUN_DIR/targets/$_d/keep_gpt"; fi   # #4646: failed by the round's word, not wiped (failmark.sh)
        fail_written_target "$_d" "$2"
    done
}

_closed_whole() {   # $1 = disk. 0 = the SERVER closed the round, and this drawer completed the partition in progress (#4646)
    # metal 02/12 (d25-return): the server failed a round of one target after its pulled drawer was back and had completed
    # partition 3, and the agent wiped that disk's GPT: the round's failure is not this drawer's. Its evidence is the count of
    # partitions it ended (counter.index, as drawerback.sh reads it) against the partition's place in the plan -- not the
    # server's word. Anything not read is "no": the drawer is failed, and wiped, as it was.
    if ! round_closed; then [ "$(json_get "${CHUNK_DIR:-/none}/answer.json" ".action" 2>/dev/null)" = closed ] || return 1; fi
    [ -n "${_cp_idx:-}" ] && [ -s "$RUN_DIR/restore.plan" ] || return 1
    _cw_pos=$(awk -F'|' -v i="$_cp_idx" '$1 == i { print NR; exit }' "$RUN_DIR/restore.plan" 2>/dev/null)
    _cw_done=$(cat "$RUN_DIR/targets/$1/counter.index" 2>/dev/null)
    case "$_cw_pos" in ''|*[!0-9]*) return 1 ;; esac
    case "$_cw_done" in ''|*[!0-9]*) return 1 ;; esac
    [ "$_cw_done" -ge "$_cw_pos" ]
}

_machine_state() {
    # $1 = disks. המצב של המחשב כולו לפי המגירות: הכול נכתב, חלק נכתב,
    # או כלום. עד #67 היו כאן שני מצבים בלבד — `_any_alive` אמת גם על
    # מגירה אחת ששרדה מתוך שלוש, ומחשב שאיבד מגירה דיווח "done" בדיוק
    # כמו מחשב שכל מגירותיו נכתבו. ברמת המגירה הכשל היה גלוי כל הזמן
    # (‏targets_json), וברמת המחשב הוא נבלע — וזה מה שהמפעיל רואה.
    # ‏#1386: בוטל אינו נכתב ואינו נכשל -- לא נספר באף צד. הכול בוטל =
    # המכונה סיימה את חלקה בלי לכתוב (partial), לא "נכשלה".
    _alive=0; _dead=0; _off=0
    for _d in $1; do
        # #3129 (B-FIL-02): a state that cannot be read is not a written drawer -- it counts as
        # failed (principle 5: "could not check" is not "checked, fine"), so the machine is not "done".
        # B-FIL-02 (#3129): and it is SAID. The line goes to the file, never to stdout: the caller captures this function's answer.
        _ms_why=; _ms_st=$(cat "$RUN_DIR/targets/$_d/state" 2>&1) || { _ms_why=${_ms_st##*: }; _ms_st=; }
        [ -n "$_ms_st" ] || echo "[$(date -u +%H:%M:%S 2>/dev/null)] drawer $_d: state ${_ms_why:-is empty} -- counted as failed, the machine is not done" >> "$LOG_FILE" 2>/dev/null || :
        case "$_ms_st" in
            failed|"") _dead=$((_dead + 1)) ;;
            cancelled) _off=$((_off + 1)) ;;
            *) _alive=$((_alive + 1)) ;;
        esac
    done
    if [ "$_alive" -eq 0 ] && [ "$_dead" -eq 0 ] && [ "$_off" -gt 0 ]; then echo "partial"
    elif [ "$_alive" -eq 0 ]; then echo "failed"
    elif [ "$_dead" -eq 0 ]; then echo "done"
    else echo "partial"; fi
}

# --- #1598: a drawer that died mid-stream is out within seconds ---------------
# fanout drops a drawer at once only on EPIPE; a drawer that stops taking bytes
# holds the whole machine's stream first: 45s (#1796) or 150s (#660, #674).
# A pulled drawer is not even stopped at first: partclone writes into the page
# cache and "succeeds", so the bar climbs. On metal (17/10, cloner 2) sdb was
# deleted at 10:57:52, evicted ~150s later, by then the sender had lost the
# machine, and the healthy sda failed with "the stream did not arrive". So the
# kernel is asked every tick -- and only positive evidence counts: the disk left
# sysfs, sysfs says offline, or the kernel failed a WRITE. Silence is not death.

DRAWER_GONE_WHY="הכונן נעלם מהמערכת (נשלף או נותק)"   # #2045: also `pulled` -- the local clone's card says so

drawer_lpm_hint() {
    # $1 = disk, $2 = this tick's dmesg. #1827: a gone drawer whose OWN host reads a power-saving
    # SATA policy (satalpm.sh) -- the slumber is a suspect, said as one. #3107 (metal 13/11): only
    # that host (not the machine's list), only a policy that saves power (keep_firmware_settings,
    # unreadable: unknown, not a suspect), and never beside a pull sign (drawer_port_gone: DevExch,
    # link down) -- the pull wins. No ata port / host / record = nothing said, not "fine".
    drawer_port_gone "$1" "$2" && return 0
    _lh_a=$(cut -d'|' -f3 "$RUN_DIR/targets/$1/seen" 2>/dev/null)
    case "$_lh_a" in ''|*[!0-9]*) return 0 ;; esac
    _lh_r=$(readlink -f "$SYSROOT/sys/class/ata_port/ata$_lh_a" 2>/dev/null) || return 0
    for _lh_p in "$_lh_r"/../../host[0-9]*; do
        _lh_h=${_lh_p##*/}
        for _lh_e in $(cat "$RUN_DIR/sata_lpm" 2>/dev/null); do
            case "$_lh_e" in "$_lh_h"=med*|"$_lh_h"=min*) printf ' (חיסכון בחשמל פעיל בחריץ הזה — ייתכן שהכונן נרדם)'; return 0 ;; esac
        done
    done
}

drawer_dead_reason() {
    # $1 = disk, $2 = 1 if /sys/block/$1 existed when the stream began,
    # $3 = this tick's dmesg. Prints the reason; 1 = no evidence of death.
    _dr_sys="$SYSROOT/sys/block/$1"
    if [ "$2" = 1 ] && [ ! -e "$_dr_sys" ]; then echo "$DRAWER_GONE_WHY"; return 0; fi
    if [ "$(cat "$_dr_sys/device/state" 2>/dev/null)" = offline ]; then echo "הקרנל סימן את הכונן offline"; return 0; fi
    # #4647 (Nadav 02/12; metal D25: DevExch at uptime 493.34, "SATA link down" at 494.07, the node left sysfs and the WRITE errors came at
    # 504.95 -- the tune was heard 16 s after the pull): the port's own word is the pull, now, not after the WRITE errors (#2045: ~12 s of
    # link retries). drawer_port_gone keeps its guards: a link that came back, a media error, another port's line, a line from before this run.
    if drawer_port_gone "$1" "$3"; then echo "$DRAWER_GONE_WHY"; return 0; fi
    _dr_l=$(awk -v dev="$1" -v since="$(cat "$RUN_DIR/targets/$1/since" 2>/dev/null)" '
        match($0, /^\[ *[0-9]+\.[0-9]+\]/) && substr($0, RSTART + 1, RLENGTH - 2) + 0 < since + 0 { next }
        index($0, " error, dev " dev ",") && /\(WRITE\)/ { print; exit }' "$3" 2>/dev/null)
    [ -n "$_dr_l" ] || return 1
    echo "הקרנל דחה כתיבה לכונן: ${_dr_l#*] }"
}

drawer_port_gone() {
    # $1 = disk, $2 = this tick's dmesg. 0 = its ata port (kept at target_init: `seen`,
    # the node may be gone) said, since the drawer's `since`, that the disk left: DevExch
    # (server/ata_cause.py's "removed"), or "SATA link down" with no "link up" after it --
    # and the disk itself reported no media error. Line noise (10B8B, "ATA bus error") does
    # not count against it: a yanked SATA cable prints it too (R07-R08). The server still
    # classifies the round's ata_log by its own order -- this is the operator's sentence.
    _pg_a=$(cut -d'|' -f3 "$RUN_DIR/targets/$1/seen" 2>/dev/null)
    case "$_pg_a" in ''|*[!0-9]*) return 1 ;; esac
    awk -v ata="$_pg_a" -v since="$(cat "$RUN_DIR/targets/$1/since" 2>/dev/null)" '
        match($0, /^\[ *[0-9]+\.[0-9]+\]/) && substr($0, RSTART + 1, RLENGTH - 2) + 0 < since + 0 { next }
        $0 !~ (" ata" ata "(\\.[0-9]+)?: ") { next }
        /[{ ]UNC[ }]|media error/ { media = 1 }
        /DevExch/ { gone = 1 }
        /SATA link down/ { down = 1 }
        /SATA link up/ { down = 0 }
        END { exit !((gone || down) && !media) }' "$2" 2>/dev/null
}

drawer_dead_mark() {
    # $1 = disk, $2 = 1 if /sys/block/$1 existed when the stream began, $3 = this
    # tick's dmesg. 0 = the kernel says it is dead (drawer_dead_reason): it gets
    # `dead` (and `pulled`), it is heard, and DRAWER_WHY is the operator's sentence.
    # One answer for a fanout stream (drawer_watch) and a chunk pass (chunkwatch.sh).
    DRAWER_WHY=$(drawer_dead_reason "$1" "$2" "$3") || return 1
    echo "$DRAWER_WHY" > "$RUN_DIR/targets/$1/dead"; [ "$DRAWER_WHY" != "$DRAWER_GONE_WHY" ] || : > "$RUN_DIR/targets/$1/pulled"
    if [ "$DRAWER_WHY" = "$DRAWER_GONE_WHY" ]; then event_beep pulled; else event_beep failure; fi
    [ "$DRAWER_WHY" != "$DRAWER_GONE_WHY" ] || DRAWER_WHY="$DRAWER_WHY$(drawer_lpm_hint "$1" "$3")"   # #1827, #3107
    log "$1: $DRAWER_WHY -- out of the stream now, the other drawers carry on"
}

drawer_watch() {
    # $1 = the stream's pid, $2 = partition index, $3 = the disks. In the
    # background while the stream runs. A dead drawer gets `dead`, the reader of
    # its fifo (reader.pid: its partclone, or its zstd) is
    # killed -- fanout's next write is EPIPE and the drawer is out -- and it is
    # failed by name, with its kernel evidence.
    # #2032: a lane (lclane.sh) has its own dmesg file -- two watchers must not truncate one
    _dw_seen=" "; _dw_k="$RUN_DIR/dmesg.watch${LC_LANE:+.${LC_LANE##*/}}"; _dw_blind=0
    for _dw_d in $3; do [ -e "$SYSROOT/sys/block/$_dw_d" ] && _dw_seen="$_dw_seen$_dw_d "; done
    while kill -0 "$1" 2>/dev/null; do
        _nap "$1"   # #1705: the stream's end is seen at once, not up to a second later
        if ! dmesg > "$_dw_k" 2>/dev/null; then
            : > "$_dw_k"   # not "no errors": said once, and sysfs is still watched
            [ "$_dw_blind" = 1 ] || log "WARNING: dmesg unreadable -- kernel write errors on drawers are not watched"
            _dw_blind=1
        fi
        for _dw_d in $3; do
            _dw_t="$RUN_DIR/targets/$_dw_d"
            case "$(cat "$_dw_t/state" 2>/dev/null)" in failed|cancelled) continue ;; esac
            [ -f "$_dw_t/cancel" ] && { cancel_drawer "$_dw_d" live || :; continue; }   # #1386
            case "$_dw_seen" in *" $_dw_d "*) _dw_s=1 ;; *) _dw_s=0 ;; esac
            drawer_dead_mark "$_dw_d" "$_dw_s" "$_dw_k" || continue
            kill -9 "$(cat "$_dw_t/reader.pid" 2>/dev/null)" 2>/dev/null \
                || log "WARNING: $_dw_d: its fifo's reader was not stopped -- fanout drops it on its own stall ceiling"
            fail_written_target "$_dw_d" "מחיצה $2: $DRAWER_WHY"
        done
        if command -v drawer_stall_tick > /dev/null; then drawer_stall_tick "$3"; fi   # #2988: standing is said in seconds (stall.sh; display only)
    done
    if command -v drawer_stall_clear > /dev/null; then drawer_stall_clear "$3"; fi
    rm -f "$_dw_k"
}

# ברזל 17/10: progress_loop (progress.sh) משאיר את הסמן כשהשרת עונה not_open --
# הסבב נסגר והשולח כבר איננו. עד אז המסלול הראשי המשיך לטבלה ולזרם מול
# שולח שיצא, והמכונה נשארה "כותבת" עם דיסק חצי-מוכן.
ROUND_CLOSED_WHY="השרת סגר את הסבב -- הכתיבה הופסקה"
round_closed() { [ -e "$RUN_DIR/session-closed" ]; }
round_closed_why() {   # #1928 (S4): the server's reason when it gave one -- "the image file is missing", not just "closed"
    _rw=$(head -n 1 "$RUN_DIR/session-closed.why" 2>/dev/null)
    if [ -n "$_rw" ]; then echo "השרת סגר את הסבב: $_rw -- הכתיבה הופסקה"; else echo "$ROUND_CLOSED_WHY"; fi
}
round_closed_fail() {   # $1 = disks. 0 = closed, and every live drawer failed by name
    round_closed || return 1
    _fail_alive "$1" "$(round_closed_why)"; return 0
}

# --- #1386: "בטל דיסק זה" -- a drawer leaves the stream on request ----------
# The request is targets/<dev>/cancel (cancel.sh writes it, with who asked).
# Here because every drawer path loads this file.

cancel_drawer() {
    # $1 = dev, $2 = `live` while its stream runs (the watcher). Its fifo's
    # reader (reader.pid) is killed only then -- between partitions its pid file names a process that
    # is gone, and a reused pid is someone else's. `dead` makes the stream's own
    # waits skip it (#1603); the GPT goes only after the writer has stopped.
    _cd_t="$RUN_DIR/targets/$1"
    [ -f "$_cd_t/cancel" ] || return 1
    case "$(cat "$_cd_t/state" 2>/dev/null)" in failed|cancelled) return 1 ;; esac
    echo "בוטל באמצע הכתיבה" > "$_cd_t/dead"
    log "$1: cancelled $(cat "$_cd_t/cancel") -- out of the stream, the other drawers carry on"
    [ ! -f "$_cd_t/catchup" ] || drawer_catchup_stop "$1"   # #3112: a drawer completing in the background is stopped first (drawerback.sh)
    if [ "${2:-}" = live ]; then
        _cd_z=$(cat "$_cd_t/reader.pid" 2>/dev/null)
        { [ -n "$_cd_z" ] && touch_run B-DSK-58.kill kill -9 "$_cd_z" 2>/dev/null; }             || log "WARNING: $1: its fifo's reader was not stopped -- fanout drops it on its own stall ceiling"
        _cd_p=$(cat "$_cd_t/pipeline.pid" 2>/dev/null)
        [ -z "$_cd_p" ] || wait_pid "$_cd_p" "$WAIT_HELPER_S" "המגירה $1 (ביטול)" || :
    fi
    # Principle 5: a GPT that was not wiped is said so, never "wiped".
    if wipe_written_gpt "$1" "cancel"; then rm -f "$_cd_t/error"
    else echo "טבלת המחיצות לא נמחקה — הדיסק לא זוהה בוודאות או שהמחיקה נכשלה" > "$_cd_t/error"; fi
    date +%s > "$_cd_t/cancelled_at" 2>/dev/null
    target_set "$1" cancelled
}

cancel_pending() {
    # $@ = disks. A request that came while no stream ran (before the first
    # partition, between two, after the last), or that the watcher did not
    # finish before its ceiling: carried out now, without killing anything.
    for _cp_d in "$@"; do cancel_drawer "$_cp_d" || :; done
}
