# earlyread.sh -- #5521 (child of #5196, condition 4 of #4280): the receiver reads the EARLY manifest when the final one is not there.
# POSIX sh (busybox ash). No bashisms.
#
# A live image whose index grows in segments has no final manifest until the stream closes (it is 404: condition 7), and a drawer
# writes its GPT -- destructive -- long before. The layout (partitions, file systems, types) is what the source sent first
# (`PUT .../manifest-early`), and the server hands it out at `GET .../images/<id>/manifest-early`, through the gate of the segments.
#
#   restore_manifest_get IMAGE FILE        0 = FILE is the manifest of IMAGE: the final one, or -- when there is none -- the early
#                                          one (CHUNK_OPEN=1 then: every partition's index is taken as segments, chunkindex.sh).
#                                          1 = neither: the machine goes back to its disk, as before.
#   early_streams_gate SERVER IMAGE FILE DISK...   before the GPT: every partition the layout streams has an open stream.
#   early_manifest_close SERVER IMAGE FILE DISK... after the last partition: the final manifest replaces the early one in FILE (the
#                                          read-back needs what only the data decides), and it must be the layout that was written.
#
# Nothing here falls back: a layout the source did not stand behind (a stream that never opened), or a final manifest that is not the
# layout the disk was written by, fails the drawers BY NAME (principle 5). The server has refused the same (earlymanifest.layout_mismatch);
# this is the receiver looking for itself, over the fields it wrote to the disk.

CHUNK_FINAL_WAIT_S="${CHUNK_FINAL_WAIT_S:-300}"
# what the receiver wrote with: never late (the server's LATE_TOP/LATE_PART hold what the data decides, and this is not a copy of them)
EARLY_WRITTEN='{disk_guid, sector_size, partitions: [.partitions[] | {index, type_guid, unique_guid, attrs, start_sector, size_bytes, fs, role, file}]}'

restore_manifest_get() {   # $1 = image id, $2 = the file
    CHUNK_OPEN=""
    http_get "$SERVER/api/v1/images/$1/manifest" > "$2" && return 0
    http_get "$SERVER/api/v1/images/$1/manifest-early" > "$2.early" 2>> "$LOG_FILE" || { rm -f "$2.early"; return 1; }
    # a layout is a layout: the image's own, schema 1, with nothing the data decides (the server refused those; this is asked again)
    if jq -e --arg id "$1" '.schema == 1 and .id == $id and (.partitions | type == "array" and length > 0)
            and (has("total_compressed_bytes") | not)
            and all(.partitions[]; has("sha256") or has("chunk_b3") or has("index_chain") or has("index_xxh64") | not)' "$2.early" > /dev/null 2>> "$LOG_FILE"; then
        mv "$2.early" "$2" || return 1
        CHUNK_OPEN=1; log "image $1: no final manifest yet -- the early manifest (the layout) is read; the index of each partition grows in segments"
        return 0
    fi
    log "image $1: the early manifest is not a layout (another image, or a field only the data decides) -- not used"; rm -f "$2.early"; return 1
}

early_streams_gate() {   # $1 = server, $2 = image, $3 = the early manifest, $4.. = disks
    _eg_server="$1"; _eg_image="$2"; _eg_man="$3"; shift 3
    _eg_list=$(jq -r '.partitions[] | select(.file != null) | .index' "$_eg_man" 2>> "$LOG_FILE") || _eg_list=""
    [ -n "$_eg_list" ] || { _fail_alive "$*" "המניפסט המוקדם לא נושא מחיצה בזרם — טבלת המחיצות לא נכתבה"; return 1; }
    _eg_n=0
    for _eg_i in $_eg_list; do
        until http_get "$_eg_server/api/v1/images/$_eg_image/segments/$_eg_i" > /dev/null 2>> "$LOG_FILE"; do
            _eg_n=$((_eg_n + 1))
            if [ "$_eg_n" -gt "${CHUNK_OPEN_WAIT_S:-300}" ] || round_closed; then
                _fail_alive "$*" "המקור לא פתח זרם אינדקס למחיצה $_eg_i שהמניפסט המוקדם מצהיר עליה — טבלת המחיצות לא נכתבה"; return 1
            fi
            sleep 1
        done
    done
}

early_manifest_close() {   # $1 = server, $2 = image, $3 = the manifest file (the early one), $4.. = disks
    _ec_server="$1"; _ec_image="$2"; _ec_man="$3"; shift 3
    _ec_n=0
    until http_get "$_ec_server/api/v1/images/$_ec_image/manifest" > "$_ec_man.final" 2>> "$LOG_FILE"; do
        _ec_n=$((_ec_n + 1))
        if [ "$_ec_n" -gt "$CHUNK_FINAL_WAIT_S" ] || round_closed; then
            _early_close_fail "המניפסט הסופי לא הגיע — אין ראיה שהפריסה שנכתבה היא הפריסה של התמונה" "$@"; return 1
        fi
        sleep 1
    done
    _ec_was=$(jq -S -c "$EARLY_WRITTEN" "$_ec_man" 2>> "$LOG_FILE"); _ec_now=$(jq -S -c "$EARLY_WRITTEN" "$_ec_man.final" 2>> "$LOG_FILE")
    { [ -n "$_ec_was" ] && [ "$_ec_was" = "$_ec_now" ]; } \
        || { _early_close_fail "המניפסט הסופי אינו הפריסה שנכתבה לדיסק לפי המניפסט המוקדם" "$@"; return 1; }
    mv "$_ec_man.final" "$_ec_man" || { _early_close_fail "המניפסט הסופי לא נשמר" "$@"; return 1; }
    log "image $_ec_image: the final manifest is the layout that was written -- it replaces the early one"
}

_early_close_fail() {   # $1 = reason, $2.. = disks: every live drawer, by name
    _ef_why="$1"; shift
    log "early manifest: $_ef_why"
    for _ef_d in $(_chunk_live "$@"); do fail_written_target "$_ef_d" "$_ef_why" stream; done
}
