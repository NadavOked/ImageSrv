# capturesink.sh -- where capture_disk's results go: each partition to the
# server while it is still being read (capture_sink), the manifest last
# (upload_manifest), and a refusal or a failure to the target's error field
# (_capture_failed). POSIX sh (busybox ash).
# פוצל מ-capture.sh ב-#1217 לפני קיר 300 השורות, בלי שינוי התנהגות; שם נשאר
# capture_disk, שקורא את הדיסק. שני הקבצים נטענים יחד ב-imagesrv-agent.

_capture_failed() {
    # $1 = disk, $2 = reason, $3 = optional recovery code (docs/architecture/interfaces.md).
    # Persist the reason in the target's error field, like partition failures (#106).
    log "capture failed on $1: $2"
    capture_lvm_abort "$1"   # #3627: the read-only dm nodes of an LVM source (capturegate.sh)
    # ‏#87: המקור חוזר לגודלו קודם. החזרה שנכשלה מצטרפת לסיבה — היומן
    # לבדו נעלם, והמפעיל חייב לדעת אם דיסק הבנייה נשאר מכווץ.
    _cf_why="$2"
    shrink_restore_source "$1" || _cf_why="$2 | $(cat "$RUN_DIR/targets/$1/error")"
    target_set "$1" "failed" "$_cf_why"
    printf '%s\n' "${3:-source_disk}" > "$RUN_DIR/capture.reason"
    echo "failed" > "$RUN_DIR/state"
}

capture_sink() {
    # $1 = fifo, $2 = task id, $3 = file. Consumes one compressed partition.
    # ‏CAPTURE_SINK=discard (#715): הדיסק נקרא ומגובב בדיוק כמו בקליטה —
    # אותם שערים, אותו מניפסט — אבל אף בייט לא יוצא מהמכונה; מחשב הבנייה
    # משדר אותם בעצמו בקריאה השנייה (directsend.sh).
    # #3161: and the beginning of the stream is kept -- the head frame a chunk-engine wave needs (directchunk.sh).
    [ "${CAPTURE_SINK:-upload}" = discard ] && { if command -v direct_head_keep > /dev/null 2>&1; then direct_head_keep "$1" "$3"; else cat "$1" > /dev/null; fi; return; }
    # #5001: a partition the server already holds (a cut capture of this disk) is read and compressed as always, for its
    # sha256, but not sent: the stream goes nowhere, and capture_resume_adopt asks the server to take its own copy.
    awk -v f="$3" '$1 == f { found = 1 } END { exit !found }' "$RUN_DIR/resume.have" 2>/dev/null && { cat "$1" > /dev/null; return; }
    # ‏-T ולא --data-binary: ‏--data-binary קורא את כל ה-FIFO לזיכרון כדי
    # לחשב Content-Length — מחיצה גדולה מה-RAM נהרגת ב-OOM (‏#15). ‏-T
    # מזרים ב-chunked. ‏--max-time 0 = בלי תקרת משך (100GB לוקחים זמן),
    # אבל עם תקרת חוסר-התקדמות: חיבור שנפל באמצע יוצא, לא נתלה.
    # #3126 (B-NET-19): the upload's ms, bytes sent and speed in one `touch` line; the rc is the curl's own.
    _http_arm B-NET-19
    curl -sfS --max-time 0 --speed-limit 1 --speed-time "$HTTP_STALL_TIMEOUT" -w "$_hf" \
        -H "Content-Type: application/octet-stream" \
        -H "X-Imagesrv-Task-Token: ${TASK_TOKEN:-}" \
        -T "$1" "$SERVER/api/v1/capture/$2/files/$3" && _cs_rc=0 || _cs_rc=$?
    _http_say B-NET-19 "$_cs_rc"
    return "$_cs_rc"
}

capture_resume_load() {
    # $1 = task id. #5001: what the server kept from a cut capture of this disk -> $RUN_DIR/resume.have, "file sha256" per line.
    # The server decides by the task's MAC and disk serial. No answer (a cable, a server that did not reply) is "nothing kept": the
    # whole disk uploads, as it did before -- never a partition taken on trust.
    rm -f "$RUN_DIR/resume.have"
    [ "${CAPTURE_SINK:-upload}" = discard ] && return 0
    curl -sfS --max-time "$HTTP_TIMEOUT" -H "X-Imagesrv-Task-Token: ${TASK_TOKEN:-}"         "$SERVER/api/v1/capture/$1/resume" > "$RUN_DIR/resume.reply" 2>> "$LOG_FILE"         && json_get_join "$RUN_DIR/resume.reply" .have > "$RUN_DIR/resume.have" || {
        log "resume: the server did not say what it keeps -- uploading everything"; rm -f "$RUN_DIR/resume.have"; return 0; }
    [ -s "$RUN_DIR/resume.have" ] && log "resume: the server keeps $(wc -l < "$RUN_DIR/resume.have") partition file(s) of this disk"
    return 0
}

capture_resume_adopt() {
    # $1 = task id, $2 = file, $3 = the sha256 this machine just computed from the disk. 0 = the server keeps nothing for
    # this file, or took its own copy (it re-reads it and demands the same sha256); 1 = it did not, and why is in
    # CAPTURE_RESUME_ERROR. The server deletes a file that did not match, so the next capture uploads it whole.
    awk -v f="$2" '$1 == f { found = 1 } END { exit !found }' "$RUN_DIR/resume.have" 2>/dev/null || return 0
    CAPTURE_RESUME_ERROR="לא הצלחנו לשאול את השרת אם המחיצה שהוא שמר מהקליטה הקודמת זהה — אין ראיה שהיא נכונה, לא נקלט"
    curl -sfS --max-time "$HTTP_TIMEOUT" -X POST -H "X-Imagesrv-Task-Token: ${TASK_TOKEN:-}"         "$SERVER/api/v1/capture/$1/resume/$2?sha256=$3" > "$RUN_DIR/resume.adopt" 2>> "$LOG_FILE" || return 1
    [ "$(json_get "$RUN_DIR/resume.adopt" .adopted)" = true ] && { log "partition $2: the server's copy of the last capture is used, not uploaded again"; return 0; }
    CAPTURE_RESUME_ERROR="המחיצה ששמר השרת מהקליטה הקודמת אינה זהה למה שנקרא עכשיו מהדיסק — היא נמחקה; יש להפעיל את הקליטה שוב והמחיצה תועלה מחדש"
    return 1
}

capture_cut() {
    # $1 = partclone tool, $2 = where the chunk index goes. stdin: partclone's stream;
    # stdout: the partition file in image_format 2 (#2533) -- independent zstd frames,
    # the head and then one for every 4MiB of data (agent/chunkcut.c). One place for
    # both reads of a direct send, like capture_pcl_flags: pass 2 gives pass 1's bytes.
    _cc_raw=""; [ "$1" != partclone.dd ] || _cc_raw=--raw
    # shellcheck disable=SC2086 # the flag is one word or none
    chunkcut $_cc_raw -l "$CAPTURE_LEVEL" -T "$CAPTURE_THREADS" -i "$2"
}

capture_index_json() {
    # $1 = the index chunkcut wrote. The manifest's `index_xxh64` (#2533): the XXH64 of
    # the index file as it is ("<index>.xxh64", written with it at a clean end only).
    # The server derives the same index from the file it received, and the two must
    # meet. Nothing that is not 16 hex digits is printed -- no guessed value, and the
    # caller fails the partition on an empty answer. stdout is the JSON only.
    [ -s "$1" ] && _ci_x=$(head -n 1 "$1.xxh64" 2>/dev/null) || return 0
    case "$_ci_x" in *[!0-9a-f]*) return 0 ;; esac
    [ "${#_ci_x}" -eq 16 ] || return 0
    printf ',"index_xxh64":"%s"' "$_ci_x"
    # #3332: and `chunk_b3`, the BLAKE3 of "<index>.b3" (chunkcut's BLAKE3 list) -- what a direct send's receivers
    # check every chunk against. Not 64 hex digits = not said: the server then refuses a live manifest by name,
    # and derives its own list for an image in the library.
    _ci_b=$(chunkcast b3sum < "$1.b3" 2>> "${LOG_FILE:-/dev/stderr}")
    case "$_ci_b" in *[!0-9a-f]*|'') return 0 ;; esac
    [ "${#_ci_b}" -ne 64 ] || printf ',"chunk_b3":"%s"' "$_ci_b"
}

capture_space_preflight() {
    # $1 task, $2 disk, $3 partitions, $4 sector size. Read-only, before shrink.
    # Direct send stores no image on the server and needs no server capacity.
    CAPTURE_SPACE_ERROR="לא נבדק: מקום פנוי בשרת — בדיקת הקליטה לא התקבלה"
    CAPTURE_SPACE_CODE=network_server   # #2052: no answer = the cable/server step; an answer = its own reason (unknown: IT)
    CAPTURE_SPACE_WARNING=""
    [ "${CAPTURE_SINK:-upload}" = discard ] && return 0
    _cs_parts=""
    while IFS='|' read -r _cs_i _cs_guid _cs_u _cs_start _cs_size; do
        _cs_node=$(partition_node "$2" "$_cs_i"); _cs_fs=$(capture_fs_of "$_cs_i" "$_cs_node")   # #3627: capture_fs_of, for a PV head
        if [ "$_cs_fs" = swap ] || [ "$(_partition_role "$_cs_guid")" = swap ]; then
            _cs_used=0
        elif [ "$(partclone_for_fs "$_cs_fs")" = partclone.dd ]; then
            # Raw capture streams every byte, including MSR/unknown filesystems.
            _cs_used=$((_cs_size * $4))
            [ "$_cs_fs" != LVM2_member ] || _cs_used=$(lvm_capture_used "$2" "$_cs_i")   # #3627: the PV streams its head and its LVs, not the partition
        else
            _cs_used=$(_used_bytes "$_cs_node" "$_cs_fs")
        fi
        cd_used "$_cs_i" "$_cs_used" 2>/dev/null || :   # #1505
        case "$_cs_used" in ''|*[!0-9]*) _cs_used=null ;; esac
        _cs_parts="$_cs_parts${_cs_parts:+,}{\"index\":$_cs_i,\"used_bytes\":$_cs_used}"
    done < "$3"
    printf '{"partitions":[%s]}\n' "$_cs_parts" > "$RUN_DIR/capture-space.json"
    rm -f "$RUN_DIR/capture-space.head"
    http_post_json "$SERVER/api/v1/capture/$1/preflight" "$RUN_DIR/capture-space.json" \
        "X-Imagesrv-Task-Token: ${TASK_TOKEN:-}" "$RUN_DIR/capture-space.head" > "$RUN_DIR/capture-space.reply" || {
        # ‏#1916: ‏404 הוא "no such open task" של task_for — המשימה נסגרה בשרת (בוטלה,
        # או נסגרה בדיווח), והמקום מעולם לא היה השאלה. רק שורת הסטטוס היא ראיה;
        # כל כשל אחר — כולל כותרות שלא נכתבו — נשאר "לא נבדק" (עיקרון 5).
        case "$(grep '^HTTP/' "$RUN_DIR/capture-space.head" 2>/dev/null | tail -n 1)" in
            "HTTP/"*" 404"*) CAPTURE_SPACE_ERROR="המשימה נסגרה בשרת לפני בדיקת המקום — הקליטה לא התחילה"; CAPTURE_SPACE_CODE=unknown ;;
        esac
        return 1; }
    CAPTURE_SPACE_CODE=unknown   # the server answered: a refusal is not the cable
    _cs_status=$(json_get "$RUN_DIR/capture-space.reply" .status)
    _cs_reason=$(json_get "$RUN_DIR/capture-space.reply" .reason)
    case "$_cs_reason" in ''|null) return 1 ;; esac
    case "$_cs_status" in
        ok) return 0 ;;
        warning)
            CAPTURE_SPACE_WARNING="$_cs_reason"
            log "$_cs_reason"
            target_set "$2" waiting "$_cs_reason"
            return 0 ;;
        refused|unchecked) CAPTURE_SPACE_ERROR="$_cs_reason"; return 1 ;;
        *) return 1 ;;
    esac
}

capture_stage() {
    # #980 section 4: the stage the console shows (ntfs_check, shrink, stream,
    # restore_size, verify); build_progress carries it in the task report.
    printf '%s\n' "$1" > "$RUN_DIR/stage"
}

upload_manifest() {
    # $1 = task id, $2 = manifest path. #1470: the server answers 202 after its
    # cheap checks (every file arrived, the sha256 it computed while receiving
    # matches) and re-reads every file in the background; the image enters the
    # library only when that passes. This machine is released here.
    capture_stage verify
    # #2213: the manifest may close the task immediately. Deliver its warning
    # while the task is still open, before that PUT can win the reporter race.
    if [ -s "$RUN_DIR/src_unhib" ] || [ -s "$RUN_DIR/capture.bitlocker" ] || [ -s "$RUN_DIR/shrink.dirty" ]; then   # #1840, #2972: their notes too
        report_final "${_ppid:-}" "" "$MAC" "$SERVER" "$1" || {
            printf '%s\n' network_server > "$RUN_DIR/capture.reason"; return 1; }
    fi
    _http_arm B-NET-20   # #3126: the PUT's ms, the answer code (the 202, or what refused it) and the bytes
    curl -sfS -X PUT -H "Content-Type: application/json" -w "$_hf" \
        -H "X-Imagesrv-Task-Token: ${TASK_TOKEN:-}" \
        --data-binary "@$2" \
        "$SERVER/api/v1/capture/$1/manifest" >> "$LOG_FILE" 2>&1 && _um_rc=0 || _um_rc=$?
    _http_say B-NET-20 "$_um_rc"
    [ "$_um_rc" = 0 ] || {
        printf '%s\n' network_server > "$RUN_DIR/capture.reason"; return 1; }
}
