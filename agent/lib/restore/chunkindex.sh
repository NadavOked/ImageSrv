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
