# capturerescue.sh -- #2527: the capture of a source that does not read. POSIX sh (busybox ash).
#
# capture_partition (capturepart.sh) calls these when a partition's read failed. The question is the local clone's
# (lcraw.sh, kind badsect: "continue" or "stop", a minute, and then it goes on by itself -- Nadav 22/10), asked AFTER the
# failure, on the screen that already exists. "Continue" reads the partition again with rescuecat -- the whole of it, in
# order, a sector that does not read is zeros in the stream and a range in the map -- and uploads it again over the same
# file (the server keeps the last PUT of a name). The stream is raw, as partclone.dd's: the manifest row says so (fs
# "unknown", raw_why "rescue", rescued_fs the real one) and carries the map as unread_ranges, the columns of rescue.map.
# Not here: the retry after the stream (rescuecat retry writes into targets -- a capture has none), and a direct send.

CAPTURE_RESCUE_ASK_S="${CAPTURE_RESCUE_ASK_S:-60}"
CAPTURE_RESCUE_MAX_RANGES=20000   # what the server takes (server/library/images.py): more is refused here, by name, not cut

capture_rescue_offer() {
    # After a failed read: _rc _stage _uprc _disk _idx _node _file are capture_partition's. 0 = read it again with rescuecat;
    # 1 = fail as before -- the failure is not the source's (the upload, a stall), a direct send, no rescuecat on this machine,
    # a partition that is not a plain node of the disk (a RAM view, an LV: its map would not be the disk's), or "stop".
    [ "$_stage" = pcl ] && [ "$_uprc" -eq 0 ] || return 1
    [ "${CAPTURE_SINK:-upload}" != discard ] && command -v rescuecat > /dev/null 2>&1 || return 1
    [ "$_idx" -le 128 ] && [ "$_node" = "$(partition_node "$_disk" "$_idx")" ] || return 1
    log "partition $_idx: the read failed (rc=$_rc, partclone said: $(tail -n 1 "$RUN_DIR/targets/$_disk/partclone.log" 2>/dev/null | tr -d '\r')) -- the operator is asked (#2527)"
    _cr_p=$(disk_port "$_disk"); case "$_cr_p" in ''|*[!0-9]*) _cr_p=0 ;; esac
    printf '%s|%s|%s\n' "$_cr_p" "$_idx" "$(($(date +%s) + CAPTURE_RESCUE_ASK_S))" > "$RUN_DIR/badsect.rows" || return 1
    _cr_a=""   # no askgui.sh loaded, or no GUI: no answer
    if command -v gui_ask_choice > /dev/null 2>&1; then _cr_a=$(gui_ask_choice badsect "$_disk" "$RUN_DIR/badsect.rows" "$CAPTURE_RESCUE_ASK_S" 2>> "$LOG_FILE") || _cr_a=""; fi
    if [ "$_cr_a" = stop ]; then log "partition $_idx: the operator stopped the capture at a source that does not read"; return 1; fi
    [ "$_cr_a" = continue ] || log "partition $_idx: no answer in ${CAPTURE_RESCUE_ASK_S}s, or no GUI -- continued by itself (Nadav 22/10)"
    log "partition $_idx: read again with rescuecat -- the whole partition, raw (#2527)"
    # the file is read again and sent again: a partition the server kept from an earlier capture is not this stream (#5001)
    [ ! -f "$RUN_DIR/resume.have" ] || { awk -v f="$_file" '$1 != f' "$RUN_DIR/resume.have" > "$RUN_DIR/resume.have.new" && mv "$RUN_DIR/resume.have.new" "$RUN_DIR/resume.have"; }
    return 0
}

capture_rescue_read() {
    # $1 = the partition's node, $2 = its size in bytes, $3 = the map. stdout = the whole partition, in order; rc 0 = complete (the
    # map says what is zeros), 4 = the disk stopped answering -- a short stream, never zeros to the end (rescuecat.c).
    _cr_bs=512; [ $(($2 % 4096)) -ne 0 ] || _cr_bs=4096
    rescuecat read -s "$1" -b "$_cr_bs" -m "$3" -n 1 -L "${CAPTURE_RESCUE_MAXRUN:-67108864}"
}

capture_rescue_json() {
    # $1 = rescuecat's map, $2 = the partition's size in bytes. stdout = ,"unread_ranges":[[start,length,errno],...] (bytes from the
    # start of the partition, the map's three columns), or nothing when every sector read. rc 1 = no evidence, and stdout is why:
    # a map without its "# complete" line, a line that is not a range of sectors inside the partition, or more ranges than
    # the server takes (principle 4: never cut, never "mostly").
    grep -qx '# complete' "$1" 2>/dev/null || { printf '%s' "מפת הסקטורים שלא נקראו חסרה או לא הושלמה — אין ראיה למה שנקרא"; return 1; }
    _cr_j=$(awk -v size="$2" -v max="$CAPTURE_RESCUE_MAX_RANGES" '
        /^#/ || NF == 0 { next }
        NF != 3 || $1 !~ /^[0-9]+$/ || $2 !~ /^[1-9][0-9]*$/ || $3 !~ /^[0-9]+$/ || $1 % 512 || $2 % 512 || $1 + $2 > size || (n && $1 <= prev) { bad = 1; exit }
        { r = r (n ? "," : "") "[" $1 "," $2 "," $3 "]"; n++; prev = $1 + $2 }
        END { if (bad) exit 2; if (n > max) exit 3; if (n) printf ",\"unread_ranges\":[%s]", r }' "$1" 2>/dev/null)
    case $? in
        0) printf '%s' "$_cr_j" ;;
        3) printf '%s' "יותר מ-$CAPTURE_RESCUE_MAX_RANGES טווחים שלא נקראו — הדיסק אינו ראוי לקליטה, לא נקלט"; return 1 ;;
        *) printf '%s' "מפת הסקטורים שלא נקראו אינה תקינה — אין ראיה למה שנקרא, לא נקלט"; return 1 ;;
    esac
}

capture_rescue_note() {
    # $1 = disk, $2 = idx, $3 = the map. The orange line of the capture, in the target's error field (a done capture shows it), once.
    _cr_n=$(awk '!/^#/ && NF >= 3 { n += $2 } END { printf "%.0f", n / 512 }' "$3") || return 1
    case "$_cr_n" in ''|*[!0-9]*) return 1 ;; esac
    if [ "$_cr_n" -gt 0 ]; then _cr_t="מחיצה $2: נקלטה במצב הצלה — $_cr_n סקטורים לא נקראו ונכתבו כאפסים; האימג' חלקי ואינו זהה לדיסק המקור"
    else _cr_t="מחיצה $2: נקלטה במצב הצלה, קריאה גולמית — כל הסקטורים נקראו בניסיון השני"; fi
    _cr_old=""; [ ! -f "$RUN_DIR/targets/$1/error" ] || _cr_old=$(cat "$RUN_DIR/targets/$1/error") || return 1
    case "$_cr_old" in *"מחיצה $2: נקלטה במצב הצלה"*) return 0 ;; esac
    printf '%s\n' "${_cr_old:+$_cr_old · }$_cr_t" > "$RUN_DIR/targets/$1/error" || return 1
    log "WARNING: $1: $_cr_t"
}
