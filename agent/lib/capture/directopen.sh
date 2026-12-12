# directopen.sh -- the SOURCE of an index that grows in segments (#5006, part D; design: docs/design/direct-streaming-index-4280.md).
# POSIX sh (busybox ash). No bashisms.
#
# `chunkcut --open DIR` (the cut) writes DIR/header when the head is cut, then DIR/seg.<n> as the rows of each 256 chunks are
# whole. `chunkcast send --open DIR` (the sender) reads each segment only once DIR/ack.<n> exists. This file is what stands
# between them: it opens the stream on the server and puts every segment there, and an ack file is the server's word.
#
#   direct_open_header_json FILE        the header as the JSON `PUT .../segments/<part>` takes. Not valid = 1, nothing printed.
#   direct_open_stream TASK PART DIR    waits for DIR/header, opens the stream. 0 = opened.
#   direct_open_upload TASK PART DIR ENDED   PUTs seg.0, seg.1, ... in order; DIR/ack.<n> is made only when the server answered
#                                       2xx with ok:true, and is the server's own answer. 0 = every segment is acked and the cut
#                                       ended whole (DIR/index is there); 1 = DOPEN_WHY says why. ENDED is a file that exists
#                                       once the cut has ended.
#
# Nothing here decides when a chunk may go out (the sender does, by the ack files); nothing here waits for a receiver.
# A segment that is put twice (curl's retry) is the same bytes, which the server takes as the same segment (condition 8).

# shellcheck disable=SC2034 # DOPEN_WHY is read by the caller: the pass that runs the cut and the sender (#5134 wires it)
DIRECT_OPEN_WAIT_S="${DIRECT_OPEN_WAIT_S:-300}"   # how long the cut may take to cut the head and name the header

direct_open_header_json() {   # $1 = DIR/header: kind,chunk_bytes,head_bytes,head_zbytes,head_xxh64,data_bytes,chunks,0
    awk -F, 'NF == 8 && ($1 == "partclone" || $1 == "raw") && $2 ~ /^[0-9]+$/ && $3 ~ /^[0-9]+$/ && $4 ~ /^[0-9]+$/ \
                && ($5 ~ /^[0-9a-f]+$/ || $5 == "-") && $6 ~ /^[0-9]+$/ && $7 ~ /^[0-9]+$/ && $8 == "0" {
            printf "{\"kind\":\"%s\",\"chunk_bytes\":%s,\"head_bytes\":%s,\"head_zbytes\":%s,\"head_xxh64\":\"%s\",\"data_bytes\":%s,\"chunks\":%s,\"file_zbytes\":%s}\n", $1, $2, $3, $4, $5, $6, $7, $8
            ok = 1 }
        END { exit ok ? 0 : 1 }' "$1"
}

_direct_open_put() {   # $1 = url, $2 = file, $3 = content type, $4 = where the server's answer goes. 0 = 2xx and ok:true
    curl -sfS --max-time "$HTTP_TIMEOUT" --retry "$HTTP_RETRIES" -X PUT -H "Content-Type: $3" \
        -H "X-Imagesrv-Task-Token: ${TASK_TOKEN:-}" --data-binary "@$2" "$1" > "$4" 2>> "$LOG_FILE" \
        && grep -Eq '"ok" *: *true' "$4"
}

direct_open_stream() {   # $1 = task, $2 = partition, $3 = DIR
    DOPEN_WHY=""; _os_n=0
    until [ -s "$3/header" ]; do   # written by the cut when the head is cut: before the first chunk, so before the first row
        _os_n=$((_os_n + 1))
        if [ "$_os_n" -gt "$DIRECT_OPEN_WAIT_S" ] || [ -e "$3/ended" ]; then
            DOPEN_WHY="chunkcut לא כתב כותרת אינדקס — אי אפשר לפתוח זרם"; return 1
        fi
        sleep "${DIRECT_OPEN_POLL_S:-1}"
    done
    direct_open_header_json "$3/header" > "$3/header.json" 2>> "$LOG_FILE" \
        || { DOPEN_WHY="כותרת האינדקס שנחתכה אינה תקינה (או ש-file_zbytes שלה אינו 0)"; return 1; }
    _direct_open_put "$SERVER/api/v1/direct/$1/segments/$2" "$3/header.json" application/json "$3/open.answer" \
        || { DOPEN_WHY="השרת לא פתח זרם אינדקס למחיצה $2"; return 1; }
    log "partition $2: the server opened the index stream"
}

direct_open_upload() {   # $1 = task, $2 = partition, $3 = DIR, $4 = the file that exists once the cut has ended
    DOPEN_WHY=""; _ou_n=0
    while :; do
        _ou_over=0; [ ! -e "$4" ] || _ou_over=1   # looked at BEFORE the segment: whatever the cut wrote, it wrote before it ended
        if [ -e "$3/seg.$_ou_n" ]; then
            if _direct_open_put "$SERVER/api/v1/direct/$1/segments/$2/$_ou_n" "$3/seg.$_ou_n" text/plain "$3/ack.$_ou_n.part" \
                && mv "$3/ack.$_ou_n.part" "$3/ack.$_ou_n"; then
                _ou_n=$((_ou_n + 1)); continue
            fi
            rm -f "$3/ack.$_ou_n.part"
            DOPEN_WHY="השרת לא קיבל את קטע האינדקס $_ou_n של מחיצה $2"; return 1
        fi
        if [ "$_ou_over" = 1 ]; then
            [ -e "$3/index" ] && return 0   # the whole index is the cut's evidence that it ended whole
            DOPEN_WHY="chunkcut הסתיים בלי אינדקס שלם — הזרם לא נחתך עד סופו"; return 1
        fi
        sleep "${DIRECT_OPEN_POLL_S:-1}"
    done
}
