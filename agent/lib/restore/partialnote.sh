# partialnote.sh -- #2527: what the restore of a partial image says. POSIX sh (busybox ash).

restore_partial_note() {
    # $1 = target, $2 = manifest. A partition with unread_ranges was captured from a source that did not read (capturerescue.sh):
    # what its map names is zeros in the stream, and the disk written from it is not the disk that was captured. Said in orange on
    # the "done", once, beside the other notes (restore_bitlocker_note). An image with no map says nothing: absent = nothing unread.
    _rp=$(jq -r '[.partitions[] | select(.unread_ranges != null)
            | "מחיצה \(.index): \((([.unread_ranges[][1]] | add // 0) / 512) | floor) סקטורים לא נקראו בקליטה ונכתבו כאפסים"] | join("; ")' "$2" 2>> "$LOG_FILE") \
        || { log "WARNING: $1: the manifest was not read for unread_ranges -- the restore does not say whether the image is partial"; return 0; }
    [ -n "$_rp" ] || return 0
    _rp="האימג' חלקי — $_rp; הדיסק הכתוב אינו זהה לדיסק שנקלט"
    _rp_f="$RUN_DIR/targets/$1/error"; _rp_old=""; [ ! -s "$_rp_f" ] || _rp_old=$(cat "$_rp_f")
    case "$_rp_old" in *"האימג' חלקי"*) return 0 ;; esac
    printf '%s\n' "${_rp_old:+$_rp_old · }$_rp" > "$_rp_f" || { log "WARNING: $1: the partial-image note was not written"; return 0; }
    log "WARNING: $1: $_rp"
}
