# chunkindex.sh -- what a partition's receiver needs from the server before the first pass: the index, the partition map
# (the head of a partclone partition) and the BLAKE3 list. POSIX sh (busybox ash).
#
# Split out of chunkrecv.sh (#5129, part of #5006) with no change in behaviour: chunkrecv.sh was at its 300 lines, and this
# is the place where a partition's index is acquired -- where the open path of #5006 (an index that grows in segments)
# will branch off, in this file and not in the one at the wall.
#
# Result: 0 = CHUNK_IMAGE_ARGS carries the index, the head (partclone) and the BLAKE3 list, and p<idx>.args is written for
# a drawer that comes back (drawerback.sh). 1 = the drawers were failed by name (_fail_alive). Globals as chunkrecv.sh
# sets them: CHUNK_DIR, CHUNK_IDX, CHUNK_IMAGE_ARGS (chunk_image_args, chunkrecv.sh), and `_cp_xxh`, which the caller reads.

chunk_index_get() {
    # $1=server $2=image_id $3=index $4=file $5=manifest $6..=disks
    _cp_server="$1"; _cp_image="$2"; _cp_idx="$3"; _cp_file="$4"; _cp_manifest="$5"; shift 5
    [ -z "${CHUNK_OPEN:-}" ] || { chunk_index_open "$@"; return; }   # #5006: the index grows in segments, and there is no whole one to ask for
    # The index is believed only when its XXH64 is the manifest's (chunkcast checks it again, itself).
    _cp_xxh=$(jq -r --argjson i "$_cp_idx" '(.partitions + (.lvm.volumes // []))[] | select(.index == $i) | .index_xxh64' "$_cp_manifest" 2>> "$LOG_FILE")
    if ! http_get "$_cp_server/api/v1/images/$_cp_image/index/$_cp_idx" > "$CHUNK_IDX" 2>> "$LOG_FILE" \
            || [ "$(fanout --xxh64 < "$CHUNK_IDX")" != "$_cp_xxh" ]; then
        _fail_alive "$*" "מחיצה $_cp_idx: האינדקס של המחיצה לא הורד מהשרת, או שאינו תואם למניפסט"
        return 1
    fi
    chunk_image_args "$CHUNK_IDX"
    _cp_headz=$(awk 'NR == 1 { print $6 }' "$CHUNK_IDX")
    if [ "$(awk 'NR == 1 { print $3 }' "$CHUNK_IDX")" = partclone ]; then
        case "$_cp_headz" in ''|*[!0-9]*|0) _cp_headz=1 ;; esac
        # B-NET-15 (#3124): what the download of the partition map was -- curl's exit code, the bytes that came, the seconds -- is in the log, said or not
        _cp_hrc=0; _cp_ht=$(date +%s); curl -sfS --max-time "$HTTP_TIMEOUT" -r "0-$((_cp_headz - 1))" \
            "$_cp_server/api/v1/images/$_cp_image/files/$_cp_file" > "$CHUNK_DIR/p$_cp_idx.head" 2>> "$LOG_FILE" || _cp_hrc=$?
        log "partition $_cp_idx: partition map curl rc=$_cp_hrc, $(wc -c 2>/dev/null < "$CHUNK_DIR/p$_cp_idx.head" || echo unread) of $_cp_headz bytes, $(($(date +%s) - _cp_ht)) s"
        [ "$_cp_hrc" = 0 ] || { _fail_alive "$*" "מחיצה $_cp_idx: מפת המחיצה לא הורדה מהשרת (curl rc=$_cp_hrc)"; return 1; }
        chunk_image_args "$CHUNK_IDX" "--head $CHUNK_DIR/p$_cp_idx.head"
    fi
    # #3332: the partition's BLAKE3 list is required (chunkb3.sh). Not there, or not whole = the drawers fail by name
    CHUNK_B3_WHY=""; chunk_b3_fetch "$_cp_server" "$_cp_image" "$_cp_idx" "$_cp_manifest" \
        || { _fail_alive "$*" "מחיצה $_cp_idx: ${CHUNK_B3_WHY:-רשימת ה-BLAKE3 של המחיצה לא נבדקה (chunk_b3_fetch לא רץ)}"; return 1; }
    echo "$CHUNK_IMAGE_ARGS" > "$CHUNK_DIR/p$_cp_idx.args"   # a drawer that comes back completes this partition with them (drawerback.sh)
    return 0   # as it was: the last word was an `echo` whose status was never looked at (chunkrecv.sh before #5129)
}

# ---- #5006 (part C): an index that grows in segments. Off unless CHUNK_OPEN is set (nothing sets it in this part).
#
# The receiver asks the server how many segments are ready (`segments_ready`, in the HTTPS answer only: condition 10) and takes each
# one ONCE, into $CHUNK_DIR/p<idx>.seg/seg.<n> (whole or not there: the file is renamed into place). That single copy is what
# `chunkcast recv --open` reads the rows from AND chains (condition 2); the chain is chunkcast's, never the server's (condition 1).

chunk_segments_pull() {
    # $1 = the segments URL of the partition, $2 = the directory. Ends when the stream is sealed and every segment is taken, when
    # the server says it failed (the reason is written to $2/failed), when $2/stop appears, or when the shell that started it is gone.
    _sp_next=0
    while [ ! -e "$2/stop" ] && kill -0 "$$" 2>/dev/null; do
        if http_get "$1" > "$2/state.new" 2>> "$LOG_FILE"; then
            _sp_fail=$(jq -r '.failed // empty' "$2/state.new" 2>> "$LOG_FILE")
            [ -z "$_sp_fail" ] || { printf '%s\n' "$_sp_fail" > "$2/failed"; return 1; }
            _sp_ready=$(jq -r '.segments_ready // empty' "$2/state.new" 2>> "$LOG_FILE")
            case "$_sp_ready" in ''|*[!0-9]*) _sp_ready=0 ;; esac
            while [ "$_sp_next" -lt "$_sp_ready" ]; do
                http_get "$1/$_sp_next" > "$2/seg.$_sp_next.part" 2>> "$LOG_FILE" || { rm -f "$2/seg.$_sp_next.part"; break; }
                mv "$2/seg.$_sp_next.part" "$2/seg.$_sp_next" || break
                _sp_next=$((_sp_next + 1))
            done
            if [ "$_sp_next" -ge "$_sp_ready" ] && [ "$(jq -r '.sealed // false' "$2/state.new" 2>> "$LOG_FILE")" = true ]; then return 0; fi
        fi
        sleep "${CHUNK_SEG_POLL_S:-1}"   # one question a second: the server caps a source address, and it is asked by segments_ready, not polled hot
    done
}

chunk_index_open() {
    # $@ = the drawers. Globals as chunk_index_get: _cp_server _cp_image _cp_idx _cp_file. 0 = CHUNK_IMAGE_ARGS carries the open
    # arguments and the pull runs; 1 = the drawers were failed by name.
    _co_dir="$CHUNK_DIR/p$_cp_idx.seg"; _co_url="$_cp_server/api/v1/images/$_cp_image/segments/$_cp_idx"
    rm -rf "$_co_dir"; mkdir -p "$_co_dir"; _co_n=0
    until http_get "$_co_url" > "$_co_dir/open.json" 2>> "$LOG_FILE"; do   # the stream is opened by the sender: until it is, this is not an error
        _co_n=$((_co_n + 1))
        if [ "$_co_n" -gt "${CHUNK_OPEN_WAIT_S:-300}" ] || round_closed; then
            _fail_alive "$*" "מחיצה $_cp_idx: המקור לא פתח זרם אינדקס למחיצה"; return 1
        fi
        sleep 1
    done
    _co_h=$(jq -r '.header | [.kind, .chunk_bytes, .head_bytes, .head_zbytes, .head_xxh64, .data_bytes, .chunks, .file_zbytes] | map(tostring) | join(",")' "$_co_dir/open.json" 2>> "$LOG_FILE")
    case "$_co_h" in
        partclone,4194304,*,*,[0-9a-f]*,*,*,0|raw,4194304,0,0,-,*,*,0) ;;
        *) _fail_alive "$*" "מחיצה $_cp_idx: כותרת האינדקס הפתוח אינה תקינה (או ש-file_zbytes שלה אינו 0)"; return 1 ;;
    esac
    CHUNK_OPEN_CHUNKS=$(printf '%s' "$_co_h" | cut -d, -f7)
    for _co_d in $(_chunk_live "$@"); do : > "$RUN_DIR/targets/$_co_d/open_stream"; done   # #5196: this drawer is written on an open index -- finish_grow lifts the mark only on a full read-back
    CHUNK_IMAGE_ARGS="--open $_co_dir --open-image $_cp_image --open-header $_co_h --raw"; _cp_xxh=open
    _cp_headz=$(printf '%s' "$_co_h" | cut -d, -f4)
    if [ "${_co_h%%,*}" = partclone ]; then
        _cp_hrc=0; curl -sfS --max-time "$HTTP_TIMEOUT" -r "0-$((_cp_headz - 1))" "$_cp_server/api/v1/images/$_cp_image/files/$_cp_file" \
            > "$CHUNK_DIR/p$_cp_idx.head" 2>> "$LOG_FILE" || _cp_hrc=$?
        [ "$_cp_hrc" = 0 ] || { _fail_alive "$*" "מחיצה $_cp_idx: מפת המחיצה לא הורדה מהשרת (curl rc=$_cp_hrc)"; return 1; }
        CHUNK_IMAGE_ARGS="--open $_co_dir --open-image $_cp_image --open-header $_co_h --head $CHUNK_DIR/p$_cp_idx.head"
    fi
    ( bg_detach_fds; chunk_segments_pull "$_co_url" "$_co_dir" ) > /dev/null 2>&1 &   # #3548: chunk_index_open can sit inside a $( ); $! is still the one subshell the function runs in
    echo "$!" > "$_co_dir/pull.pid"
    log "partition $_cp_idx: the index grows in segments ($CHUNK_OPEN_CHUNKS chunks) -- pulled once each, chained by chunkcast"
    echo "$CHUNK_IMAGE_ARGS" > "$CHUNK_DIR/p$_cp_idx.args"
    return 0
}

# chunkclose.sh -- #5133 (part E of #5006, condition 6): a partition whose index grew in segments is closed on POSITIVE EVIDENCE.
# POSIX sh (busybox ash). No bashisms.
#
# The index of such a partition was never one file the manifest named by its XXH64 before the first byte was written: what the
# drawers wrote, they wrote on rows that arrived while the stream ran (chunkindex.sh: chunk_index_open). So "no mismatch was found"
# proves nothing -- a drawer is closed only when each of these is in hand, and any one that is not fails the drawers BY NAME:
#
#   1. the FINAL manifest carries index_chain for this partition (asked for until CHUNK_FINAL_WAIT_S; a manifest that does not
#      come is a failure, not a pass), and it equals the chain the receiver computed itself from the bytes of the segments it read
#      (chunkcast's `open ... chain=` line of the last pass: chunkopen.c) -- never a chain the server told us;
#   2. the manifest's chunk_b3 equals the BLAKE3 of the list of the rows the receiver took (`chunk_b3=` on the same line);
#   3. the rows it took are the chunks of the header (`rows=` = `chunks=`): none missing, none refused (`-` is "not computed");
#
# (the read-back after the write is readback.sh's and is unchanged.) The caller counts chunks per drawer as ever (the state file's
# count against the header's `chunks`, CHUNK_OPEN_CHUNKS here), so a drawer that holds fewer is still failed there.
#
#   chunk_open_close SERVER IMAGE IDX DRAWER...   0 = all three; 1 = every live drawer was failed, CHUNK_OPEN_WHY says why.
#   chunk_total IDXFILE                           the partition's chunk count: the header's (open) or line 1 of the index file.

CHUNK_FINAL_WAIT_S="${CHUNK_FINAL_WAIT_S:-300}"   # how long the final manifest may take to carry index_chain

chunk_total() {   # $1 = the index file (not there when the index grew in segments: the header the stream opened with says)
    if [ "${_cp_xxh:-}" = open ]; then printf '%s\n' "${CHUNK_OPEN_CHUNKS:-}"; else awk 'NR == 1 { print $9 }' "$1"; fi
}

_chunk_open_word() {   # $1 = key, $2 = the `open` line: the word key=VALUE's VALUE ('' = not there)
    printf '%s\n' "$2" | tr ' ' '\n' | sed -n "s/^$1=//p" | head -n 1
}

_chunk_open_fail() {   # $1 = the reason, $2 = partition index, $3.. = drawers: said, and every live drawer failed by it
    CHUNK_OPEN_WHY="$1"; _cf_idx="$2"; shift 2
    log "partition $_cf_idx: not closed -- $CHUNK_OPEN_WHY"
    for _cf_d in $(_chunk_live "$@"); do
        rm -f "$RUN_DIR/targets/$_cf_d/ledger/durable.$_cf_idx"   # what that stream wrote is not durable by a chain that failed: its ledger lines are voided
        fail_written_target "$_cf_d" "מחיצה $_cf_idx: $CHUNK_OPEN_WHY" stream
    done
    return 1
}

chunk_open_close() {   # $1 = server, $2 = image, $3 = partition index, $4.. = drawers
    _oc_server="$1"; _oc_image="$2"; _oc_idx="$3"; shift 3
    CHUNK_OPEN_WHY=""; _oc_man="$CHUNK_DIR/p$_oc_idx.final.json"; _oc_n=0; _oc_chain=""
    while :; do   # the final manifest: until it carries index_chain for this partition
        if http_get "$_oc_server/api/v1/images/$_oc_image/manifest" > "$_oc_man" 2>> "$LOG_FILE"; then
            _oc_chain=$(jq -r --argjson i "$_oc_idx" '[.partitions[] | select(.index == $i) | .index_chain // empty][0] // empty' "$_oc_man" 2>> "$LOG_FILE")
            [ -z "$_oc_chain" ] || break
        fi
        _oc_n=$((_oc_n + 1))
        if [ "$_oc_n" -gt "$CHUNK_FINAL_WAIT_S" ] || round_closed; then
            _chunk_open_fail "המניפסט הסופי לא הגיע עם index_chain של המחיצה — המחיצה לא נסגרת על 'לא נמצאה אי-התאמה'" "$_oc_idx" "$@"; return 1
        fi
        sleep 1
    done
    _oc_line=$(awk '$1 == "open" { l = $0 } END { print l }' "$CHUNK_DIR/recv.out" 2>/dev/null)
    _oc_rows=$(_chunk_open_word rows "$_oc_line"); _oc_chunks=$(_chunk_open_word chunks "$_oc_line")
    _oc_mine=$(_chunk_open_word chain "$_oc_line"); _oc_b3=$(_chunk_open_word chunk_b3 "$_oc_line")
    if [ -z "$_oc_line" ] || [ -z "$_oc_mine" ] || [ "$_oc_mine" = - ]; then
        _chunk_open_fail "המקלט לא חישב שרשרת אינדקס שלמה (לא כל השורות הגיעו או שנפסלו) — אין ראיה למה שנכתב" "$_oc_idx" "$@"; return 1
    fi
    [ "$_oc_chain" = "$_oc_mine" ] \
        || { _chunk_open_fail "השרשרת שהמקלט חישב מהקטעים שקרא אינה index_chain שבמניפסט הסופי" "$_oc_idx" "$@"; return 1; }
    _oc_want=$(jq -r --argjson i "$_oc_idx" '[.partitions[] | select(.index == $i) | .chunk_b3 // empty][0] // empty' "$_oc_man" 2>> "$LOG_FILE")
    { [ -n "$_oc_want" ] && [ "$_oc_want" = "$_oc_b3" ]; } \
        || { _chunk_open_fail "ה-BLAKE3 של רשימת השורות שהמקלט לקח אינו chunk_b3 שבמניפסט" "$_oc_idx" "$@"; return 1; }
    { [ -n "$_oc_rows" ] && [ "$_oc_rows" = "$_oc_chunks" ] && [ "$_oc_chunks" = "${CHUNK_OPEN_CHUNKS:-}" ]; } \
        || { _chunk_open_fail "מספר השורות שהצטברו ($_oc_rows) אינו מספר החתיכות שבכותרת (${CHUNK_OPEN_CHUNKS:-?})" "$_oc_idx" "$@"; return 1; }
    log "partition $_oc_idx: closed on evidence -- index_chain, chunk_b3 and $_oc_rows of $_oc_chunks rows match what this machine computed"
}
