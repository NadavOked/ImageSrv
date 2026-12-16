# capturepart.sh -- one partition of a capture: its read, its upload and its row in the manifest. POSIX sh (busybox ash).
#
# The body of capture_disk's loop (capture.sh), moved here in #2527 before the 300-line wall: capture.sh calls
# capture_partition once for each row of $RUN_DIR/parts.txt, with the row in _idx _guid _uguid _first _sizesec, and
# the variables of capture_disk (_task _disk _sector_size _json_parts _total _esp_node) are shared -- a function of
# this shell, not a subshell. 0 = the partition is in $_json_parts; 1 = the capture failed, said by _capture_failed.
#
# #2527: a source that does not read (partclone fails: stage "pcl") is asked about once (capturerescue.sh), as the
# local clone asks about bad sectors; "continue", or no answer in a minute, reads the partition again with rescuecat
# and uploads it again over the same file: a raw stream, whose unread ranges go in the manifest (the image enters
# the library marked partial). "stop", or no rescuecat, fails as it always did.

capture_partition() {
    _node=$(lc_src_node "$_disk" "$_idx")   # #1466: a shrunk partition is read from its RAM view
    _attrs=$(awk -F'|' -v i="$_idx" '$1 == i { print $2 }' "$RUN_DIR/partition.attrs")
    _fs=$(capture_fs_of "$_idx" "$_node")   # #1840
    _role=$(_partition_role "$_guid")
    [ "$_role" = windows ] && { _role=$(_system_role "$_idx" "$_node" "$_fs") || { _capture_failed "$_disk" "$_role"; return 1; }; }   # #1369
    [ "$_role" = linux ] && { _why=$(_linux_system "$_idx" "$_node" "$_fs") || { _capture_failed "$_disk" "$_why"; return 1; }; }   # #1899: the root, not /boot
    # A generic linux-data GUID holding swap is still swap; a swap GUID
    # is swap regardless of what blkid says.
    [ "$_fs" = "swap" ] && _role="swap"
    [ "$_role" = "esp" ] && _esp_node="$_node"
    if [ "$_role" = "swap" ]; then
        # Nothing in swap is worth keeping (spec section 14): it is described
        # in the manifest and recreated on restore, never read. ה-UUID כן
        # נשמר — בלעדיו שורת ה-swap ב-fstab לא תמצא את החתימה (#48).
        _uuid=$(_uuid_of "$_node")
        if [ -n "$_uuid" ]; then _ujson="\"$_uuid\""; else _ujson="null"; fi
        log "partition $_idx (swap): recorded, not read"; cd_part "$_idx" swap swap "done" 2>/dev/null || :
        _json_parts="$_json_parts{\"index\":$_idx,\"type_guid\":\"$_guid\",\"unique_guid\":\"$_uguid\",\"attrs\":\"$_attrs\",\"uuid\":$_ujson,\"role\":\"swap\",\"fs\":\"swap\",\"start_sector\":$_first,\"size_bytes\":$((_sizesec * _sector_size)),\"used_bytes\":0,\"file\":null,\"sha256\":null,\"expandable\":false$(shrink_json_extra "$_idx" "$_first" "$_sizesec" "$_sector_size")},"
        return 0
    fi
    _file="p$_idx.$_role.pcl.zst"
    _used=$(capture_used_bytes "$_node" "$_fs") || { _capture_failed "$_disk" "מחיצה $_idx ($_fs): מדידת used_bytes בעותק נכשלה"; return 1; }
    cd_used "$_idx" "$_used" 2>/dev/null || :
    log "partition $_idx ($_role, $_fs): reading"; cd_part "$_idx" "$_role" "$_fs" reading 2>/dev/null || :

    _psz=$((_sizesec * _sector_size)); _rescued=0
    capture_stream pcl
    if [ "$_rc" -ne 0 ] && capture_rescue_offer; then _rescued=1; capture_stream rescue; fi
    if [ "$_rc" -ne 0 ] || [ "$_uprc" -ne 0 ]; then
        # הסיבה מהכלי עצמו — זה מה שהקונסולה תציג ליד failed.
        _why=$(tail -n 1 "$RUN_DIR/targets/$_disk/partclone.log" 2>&1) || _why="(partclone.log not readable: ${_why##*: })"; _why=$(printf %s "$_why" | tr -d '\r')   # B-FIL-01: unreadable is not "said nothing"
        log "partition $_idx capture tool said: ${_why:-nothing}"   # the tool's own line: log, not the headline
        _cf_code=unknown; [ "$_uprc" -eq 0 ] || _cf_code=network_server; [ "$_stage" != pcl ] || _cf_code=source_disk
        _capture_failed "$_disk" \
            "מחיצה $_idx: $([ "$_rescued" = 0 ] && echo הקליטה || echo קריאת ההצלה) נכשלה (שלב=$_stage rc=$_rc העלאה=$_uprc)" "$_cf_code"
        return 1
    fi

    _rx=""
    if [ "$_rescued" = 1 ]; then   # #2527: the stream is the whole partition, raw -- the row says so, with the map of what was not read
        _rx=$(capture_rescue_json "$RUN_DIR/rescue.map.$_idx" "$_psz") || { _capture_failed "$_disk" "$_rx"; return 1; }   # on failure its stdout is the reason
        _rx=",\"raw_why\":\"rescue\",\"rescued_fs\":\"$_fs\"$_rx"; _fs=unknown; _used=$_psz
        capture_rescue_note "$_disk" "$_idx" "$RUN_DIR/rescue.map.$_idx" || { _capture_failed "$_disk" "לא הצלחנו לרשום את הערת מצב ההצלה — לא נקלט"; return 1; }
    fi
    _sha=$(awk '{print $1}' "$RUN_DIR/sha.$_idx" 2>/dev/null)
    # ‏-S נכתב רק ב-EOF נקי (#1438): בלי ערך — אין ראיה, ואין "sha256":"" במניפסט.
    is_sha256 "$_sha" || { _capture_failed "$_disk" "partition $_idx: ה-sha256 לא חושב -- אין ראיה שהזרם הגיע שלם"; return 1; }; capture_resume_adopt "$_task" "$_file" "$_sha" || { _capture_failed "$_disk" "מחיצה $_idx: $CAPTURE_RESUME_ERROR" unknown; return 1; }   # #5001
    _ixj=$(capture_index_json "$RUN_DIR/idx.$_idx"); [ -n "$_ixj" ] || { _capture_failed "$_disk" "מחיצה $_idx: אינדקס החתיכות לא נבנה -- אין ראיה שהזרם נחתך שלם"; return 1; }   # #2533
    # הבייטים של המחיצה הזו בלבד — מונה ה-pv שלה. target_bytes מחזיר
    # מצטבר-סבב, וחיבורו בכל סיבוב ניפח את total_compressed_bytes
    # פי כמה (האימג' הראשון במעבדה: 1.8GB במקום 490MB, ‏#12).
    _bytes=$(tr -d '\r' 2>/dev/null < "$RUN_DIR/targets/$_disk/bytes.raw" | tail -n 1); [ -n "$_bytes" ] || _bytes=0
    _total=$((_total + _bytes))
    target_partition_done "$_disk"; cd_part "$_idx" "$_role" "$_fs" "done" 2>/dev/null || :

    # Every partition is written not expandable; _mark_expandable picks
    # the one candidate once the whole list is known.
    _json_parts="$_json_parts{\"index\":$_idx,\"type_guid\":\"$_guid\",\"unique_guid\":\"$_uguid\",\"attrs\":\"$_attrs\",\"role\":\"$_role\",\"fs\":\"$_fs\",\"start_sector\":$_first,\"size_bytes\":$((_sizesec * _sector_size)),\"used_bytes\":$_used,\"file\":\"$_file\",\"sha256\":\"$_sha\"$_ixj,\"expandable\":false$(_system_json "$_role" "$_idx")$(shrink_json_extra "$_idx" "$_first" "$_sizesec" "$_sector_size")$(rb_capture_json "$RUN_DIR/idx.$_idx")$_rx},"   # #1805: a direct send's digest
    return 0   # a row whose last substitution (rb_capture_json) said nothing is not a failed partition
}

capture_stream() {
    # $1 = pcl | rescue. The partition's read, compress, hash and upload, in one pipeline. Sets _rc (0, or the rc of the
    # stage that failed), _stage (none, or which: fanout | zstd | pcl | pipeline) and _uprc (the upload's); the caller decides.
    _out="$RUN_DIR/upload.$_idx"
    rm -f "$_out"
    mkfifo "$_out"
    # The upload runs while partclone is still reading: nothing is
    # staged on this machine. (capture_sink: the consumer of the fifo.)
    ( capture_sink "$_out" "$_task" "$_file" > "$RUN_DIR/up.$_idx.out" 2>> "$LOG_FILE"
      echo "$?" > "$RUN_DIR/up.$_idx.rc" ) &
    _uppid=$!

    rm -f "$RUN_DIR/sha.$_idx" "$RUN_DIR/idx.$_idx" "$RUN_DIR/idx.$_idx.xxh64" "$RUN_DIR/pcl.$_idx.rc" "$RUN_DIR/up.$_idx.rc" \
        "$RUN_DIR/zstd.$_idx.rc" "$RUN_DIR/fanout.$_idx.rc" "$_out.bytes" \
        "$RUN_DIR/targets/$_disk/partclone.err"   # ‏#1254: האחוז של המחיצה הזו בלבד (progress.sh)
    _pcl=$(partclone_for_fs "$_fs")
    _ignore=$(capture_pcl_flags "$_pcl" "$_fs")
    [ "$1" != rescue ] || { _pcl=partclone.dd; rm -f "$RUN_DIR/targets/$_disk/partclone.log" "$RUN_DIR/rescue.map.$_idx"; }   # #2527: a raw stream (capture_cut says --raw for partclone.dd), and no stale percent from the pass that failed
    # ה-rc של כל שלב נלכד במפורש: ב-busybox ash אין pipefail, ו-$? של
    # הצינור הוא של השלב האחרון בלבד — ‏sha256sum שמצליח גם על קלט ריק
    # הפך כשל אמצע לקובץ "מוצלח" (מעבדה #12, קליטה קטועה #776).
    # ‏#1438: מונה, גיבוב והעתקה ל-fifo — בתוך fanout ולא pv|tee|sha256sum
    # (‏tee של busybox מעתיק 1KiB לקריאה). ‏-S נכתב רק בסוף זרם שנקרא
    # כולו; ‏-P בפורמט pv -n. ‏open() של ה-fifo תחום ב-fanout (5ש'), ו-curl
    # שנפל אחריו הוא EPIPE = ‏rc 1. ברקע, עם עין על המונה: כונן איטי
    # מתקדם לאט — ולכן המדד הוא חוסר התקדמות, לא משך.
    (
        # shellcheck disable=SC2046 # דגלי partclone_mode הם רשימת מילים
        { if [ "$1" = rescue ]; then capture_rescue_read "$_node" "$_psz" "$RUN_DIR/rescue.map.$_idx" 2>> "$RUN_DIR/targets/$_disk/partclone.err"   # capturerescue.sh
          else "$_pcl" $(partclone_mode "$_pcl" -c) $_ignore -s "$_node" \
              -L "$RUN_DIR/targets/$_disk/partclone.log" 2>> "$RUN_DIR/targets/$_disk/partclone.err"; fi
          echo "$?" > "$RUN_DIR/pcl.$_idx.rc"; } \
            | { capture_cut "$_pcl" "$RUN_DIR/idx.$_idx" 2>> "$LOG_FILE"   # #2533: zstd frames that stand alone, and their index
                echo "$?" > "$RUN_DIR/zstd.$_idx.rc"; } \
            | { fanout -S "$RUN_DIR/sha.$_idx" -P "$RUN_DIR/targets/$_disk/bytes.raw" \
                    16777216 "$_out" > "$RUN_DIR/fanout.$_idx.out" 2>> "$LOG_FILE"
                echo "$?" > "$RUN_DIR/fanout.$_idx.rc"; }
    ) &
    _readpid=$!
    _stage=pipeline
    if wait_progress "$_readpid" "$RUN_DIR/targets/$_disk/bytes.raw" \
            "$WAIT_STREAM_START_S" "$WAIT_STREAM_STALL_S" \
            "קריאת מחיצה $_idx מ-$_disk" "$_out"; then
        for _stage in fanout zstd pcl; do
            _rc=$(cat "$RUN_DIR/$_stage.$_idx.rc" 2>/dev/null || echo 1)
            [ "$_rc" -eq 0 ] || break
        done
        [ "$_rc" -eq 0 ] && _stage=none
    else
        _rc="$WAIT_TIMED_OUT"
    fi
    # ה-stderr של partclone ממשיך ליומן — אחרי המחיצה במקום תוך כדי.
    [ ! -f "$RUN_DIR/targets/$_disk/partclone.err" ] || cat "$RUN_DIR/targets/$_disk/partclone.err" >> "$LOG_FILE"
    # ממתינים להעלאה בלבד, בשם: wait ריק תופס גם את דמון ההתקדמות (מעבדה #12).
    # התקרה היא שקט ה-curl עצמו (‏--speed-time; השרת עושה fsync לפני התשובה)
    # ועוד WAIT_HELPER_S: ‏30ש' לבדן חתכו קליטה תקינה (#2742). הראיה היא rc של curl.
    wait_pid "$_uppid" "$((HTTP_STALL_TIMEOUT + WAIT_HELPER_S))" "העלאת מחיצה $_idx" \
        || echo "$WAIT_TIMED_OUT" > "$RUN_DIR/up.$_idx.rc"
    rm -f "$_out" "$_out.bytes"

    _uprc=$(cat "$RUN_DIR/up.$_idx.rc" 2>/dev/null || echo 1)
}
