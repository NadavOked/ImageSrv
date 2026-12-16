# chunkverdicts.sh -- what a pass says about a failed drawer, in the operator's words (#5578, split from chunkrecv.sh as #5129 and #5523 were).
# POSIX sh (busybox ash). Sourced before chunkrecv.sh; its functions are called at run time by chunkrecv.sh, chunkwatch.sh and chunksingle.sh.
#   _chunk_why      chunkcast's reason for a failed target -> the sentence the drawer fails with
#   _chunk_verdicts a target chunkcast failed fails here, by name

_chunk_why() {   # $1 = chunkcast's reason for a failed target -> the operator's sentence
    case "$1" in
        *"write error"*) echo "שגיאת כתיבה לדיסק (write_error)" ;;   # #1841: the word the server classifies by (ata_cause.py), as the flush's
        *"too long"*)    echo "הדיסק הפסיק לקבל כתיבה ולא חזר -- הוצא מהמעבר" ;;   # hung, not a failed flush: its reason names both
        *"flush"*)       echo "ה-fsync לדיסק נכשל (write_error)" ;;
        *"too small"*)   echo "המחיצה לא נפתחה לכתיבה, או קטנה מהאימג'" ;;
        *)               echo "המקלט הפסיק לכתוב לדיסק" ;;
    esac
}

_chunk_verdicts() {   # $1 = index, $2.. = disks: a target chunkcast failed fails here, by name
    _cv_idx="$1"; shift
    for _cv_d in $(_chunk_live "$@"); do
        _cv_line=$(_chunk_line "$(partition_node "$_cv_d" "$_cv_idx")") || continue
        case "$_cv_line" in
            *" failed "*) log "partition $_cv_idx on $_cv_d: chunkcast: ${_cv_line#* failed }"; event_beep failure
                          "${CHUNK_FAIL:-fail_written_target}" "$_cv_d" "מחיצה $_cv_idx: $(_chunk_why "$_cv_line")" ;;   # CHUNK_FAIL: the watch does not wait for it (chunkwatch.sh)
        esac
    done
}
