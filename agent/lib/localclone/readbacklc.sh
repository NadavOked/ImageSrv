# readbacklc.sh -- #1805: the read-back where the server has no list to give:
# a local clone (against its own source) and a direct send's pass 1 (which
# makes the digest the cloners compare with). POSIX sh (busybox ash).
# The rest -- the flush, fanout --readback, the outcomes -- is readback.sh's,
# loaded before this file (its functions and READBACK_* are used here).

_rb_raw() {
    # $1 = disk, $2 = work dir, $3 = node function, $4 = `source` (never flushed:
    # this run did not write it, and it is never opened for writing, #1466). A local
    # clone: fanout's own lines for every partition, one after another, to $2/got.
    : > "$2/got"; RB_BASE=0   # #2046: the bar (rbprog.sh) starts each partition where the last one ended
    [ "${4:-}" = source ] || rb_flush "$1" "$3" || { echo "unchecked|$RB_WHY"; return; }
    _rw_x="-x"; [ "$RB_MODE" = full ] || _rw_x="-x -s $RB_SEED $RB_PERMILLE"
    while IFS='|' read -r _rw_i _rw_fs _rw_b <&3; do
        # shellcheck disable=SC2086 # fanout's flags are a word list
        rb_digest "$("$3" "$1" "$_rw_i")" "$_rw_fs" "$_rw_b" "$2" $_rw_x \
            || { echo "$RB_KIND|מחיצה $_rw_i: $RB_WHY"; return; }
        sed "s/^/$_rw_i /" "$2/rb.out" >> "$2/got"
        _rw_t=$(rb_total "$2/rb.out") && RB_BASE=$((RB_BASE + ${_rw_t#* }))   # what it really passed, not the estimate
    done 3< "$RB_ALL"
    echo ok
}

readback_local() {
    # $1 = the source's manifest, $2 = source, $3.. = targets. A local clone has
    # no server list: the source is read the same way (same mode, same seed) at the
    # same time, and every target's lines must be the source's. A dd partition is
    # read whole (size_bytes). The mode is the last hello's (`readback_mode`).
    _rl_m=$1; _rl_src=$2; shift 2; mkdir -p "$RUN_DIR/readback"
    RB_ALL="$RUN_DIR/readback/all"; RB_MODE=$(rb_mode "$RUN_DIR/response.json"); RB_SEED=$(rb_seed)
    # Freeze the selected mode for the copy: a later hello must not discard its evidence.
    [ ! -f "${LC:-$RUN_DIR/lc}/run/inline/mode" ] || RB_MODE=$(cat "${LC:-$RUN_DIR/lc}/run/inline/mode")
    # #2017: a partition copied raw is read raw (its fs may be one partclone refused); one copied
    # through bad sectors (rescued) is not read at all -- the source would not read back.
    # The list is these targets' own (targets/<t>/rescued): a lane's rescue is not the next lane's.
    _rl_x="$RB_ALL.x"; : > "$_rl_x"
    for _rl_t in "$@"; do
        [ ! -f "$RUN_DIR/targets/$_rl_t/rescued" ] || cat "$RUN_DIR/targets/$_rl_t/rescued" >> "$_rl_x" \
            || { _fail_alive "$*" "$READBACK_NOT_RUN — רשימת מחיצות ההצלה לא נקראה"; return 1; }
    done
    # #5192: the volumes of an LVM disk are rows too (read through their nodes), and a PV is read as far as its stream went: its head
    jq -r '(.partitions + (.lvm.volumes // []))[] | select(.fs != "swap") | [.index, (if .copy == "raw" then "raw" else (.fs // "") end), (.head_bytes // .size_bytes)] | join("|")' \
        "$_rl_m" > "$RB_ALL.in" 2>> "$LOG_FILE" && awk -F'|' -v x="$(cut -d'|' -f1 "$_rl_x" | tr '\n' ' ')" \
            'BEGIN { n = split(x, a, " "); for (i = 1; i <= n; i++) r[a[i]] } !($1 in r)' "$RB_ALL.in" > "$RB_ALL" \
        || { _fail_alive "$*" "$READBACK_NOT_RUN — תוכנית המחיצות לא נקראה"; return 1; }
    _rl_inl=0
    if [ "$RB_MODE" = inline ]; then
        rb_inline_collect "$@" || { _fail_alive "$*" "$READBACK_NOT_RUN — תוצאות הקריאה במקביל לא נקראו"; return 1; }
        RB_MODE=full; _rl_inl=1
    fi
    _rl_live=$(_rb_live "$@"); [ -n "$_rl_live" ] || return 1
    RB_TOTAL=$(rb_lc_bytes "$_rl_m" "$RB_ALL")   # #2046: the bar's whole -- an estimate (rbprog.sh)
    log "readback: local clone, mode $RB_MODE, sample seed $RB_SEED, $RB_PERMILLE/1000"
    _rl_t0=$(date +%s); _rb_start "$_rl_src" lc_src_node _rb_raw source; _rl_sp=$RB_PID; _rl_jobs=""
    for _rl_t in $_rl_live; do
        target_set "$_rl_t" verifying; _rb_start "$_rl_t" partition_node _rb_raw; _rl_jobs="$_rl_jobs $_rl_t:$RB_PID"
    done
    _rb_wait "$_rl_src" "$_rl_sp"; _rl_sr=$RB_RESULT
    [ "$_rl_sr" = ok ] || log "local clone: the source was not read back: $_rl_sr"
    for _rl_j in $_rl_jobs; do
        _rl_t=${_rl_j%%:*}; _rb_wait "$_rl_t" "${_rl_j#*:}"
        if [ "$_rl_sr" != ok ]; then RB_RESULT="unchecked|המקור לא נקרא לאימות: ${_rl_sr#*|}"
        elif [ "$RB_RESULT" = ok ]; then
            _rl_bad=$(awk 'NR == FNR { s[FNR] = $0; n = FNR; next } { if ($0 != s[FNR]) { print $1 " " $3; bad = 1; exit } m = FNR }
                           END { if (!bad && m != n) print "count" }' "$RUN_DIR/readback/$_rl_src/got" "$RUN_DIR/readback/$_rl_t/got")
            # a partition with fewer chunks than min(3, its chunks) read: the sample vouches for nothing
            _rl_few=$(awk '$2 == "c" { c[$1]++ } $2 == "n" { n[$1] = $3 }
                           END { for (i in n) { m = n[i] < 3 ? n[i] : 3; if (c[i] + 0 < m) { print i; exit } } }' \
                           "$RUN_DIR/readback/$_rl_t/got")
            if [ -n "$_rl_few" ]; then RB_RESULT="failed|מחיצה $_rl_few: המדגם לא נקרא מהדיסק"
            elif [ "$_rl_bad" = count ]; then RB_RESULT="failed|$READBACK_FAIL (מספר החתיכות שונה מהמקור)"
            elif [ -n "$_rl_bad" ]; then RB_RESULT="failed|מחיצה ${_rl_bad%% *}: $READBACK_FAIL"
            elif [ "$RB_MODE" = full ]; then RB_RESULT="verified|כל החתיכות תאמו למקור"
            else RB_RESULT="sampled|נבדק במדגם — $(grep -c '^[0-9]* c ' "$RUN_DIR/readback/$_rl_t/got") חתיכות של ⁦4MiB⁩ תאמו למקור"
            fi
        fi
        # #2023: chunks rewritten during the copy and then read back right -- orange, never "verified"
        if [ "$_rl_inl" = 1 ] && [ "${RB_RESULT%%|*}" = verified ] && _rl_fix=$(rb_inline_repaired "$_rl_t"); then RB_RESULT="repaired|$_rl_fix"; fi
        case "$RB_RESULT" in verified\|*|sampled\|*|repaired\|*) [ ! -s "$_rl_x" ] \
            || RB_RESULT="unverified|מחיצות שהועתקו במצב הצלה ($(cut -d'|' -f1 "$_rl_x" | tr '\n' ' '| sed 's/ $//')) לא נבדקו מול המקור, שאינו נקרא — השאר: ${RB_RESULT#*|}" ;; esac
        _rb_apply "$_rl_t" "$RB_RESULT"
        [ "${RB_RESULT%%|*}" != repaired ] || echo "${RB_RESULT#*|}" > "$RUN_DIR/targets/$_rl_t/error"   # done, and the orange line
    done
    log "readback: the source and $(echo "$_rl_jobs" | wc -w | tr -d " ") target(s) in $(( $(date +%s) - _rl_t0 ))s ($RB_MODE)"
    _any_alive "$*"
}

rb_capture_json() {
    # $1 = the partition's chunk index (chunkcut's, #2533). A direct send (#715) never
    # puts an image on the server, so nothing there could make the list the cloners
    # verify against -- but the index chunkcut wrote while it cut IS that list: its third
    # column is the XXH64 of every 4MiB of the data stream, a `--readback -x` line
    # (chunkcut.c), and its header has the chunks and the data bytes. So the manifest
    # carries the list's XXH64 without reading the partition again (#4756; #1805, #2218
    # for what it is for). The server makes the same list from the index of an image in
    # its library. An index that is not what it must be = no fields, said in the log.
    # Elsewhere nothing (the server makes it). stdout is the JSON only.
    [ "${CAPTURE_SINK:-upload}" = discard ] || return 0
    RB_WHY=""; _rc_l="$1.rblist"; rm -f "$_rc_l"
    # IMAGESRV-IDX 2 <kind> <chunk> <head> <head_z> <head_xxh> <data_bytes> <chunks> <out_bytes>
    # shellcheck disable=SC2034 # the header's fields are read by position
    if ! { IFS=' ' read -r _rc_m _rc_v _rc_k _rc_c _rc_h _rc_z _rc_x _rc_b _rc_n _rc_o < "$1"; } 2>/dev/null; then RB_WHY="the index is not readable"
    elif [ "$_rc_m $_rc_v $_rc_c" != "IMAGESRV-IDX 2 $RB_CHUNK_BYTES" ]; then RB_WHY="the index is not a $RB_CHUNK_BYTES-byte chunk index"
    # one line a chunk, each 16 hex digits, and as many chunks as the data's bytes make
    elif ! awk -v n="$_rc_n" -v b="$_rc_b" -v c="$RB_CHUNK_BYTES" -v l="$_rc_l"             'BEGIN { if (n !~ /^[0-9]+$/ || b !~ /^[0-9]+$/ || n * c < b || (n > 0 && (n - 1) * c >= b)) bad = 1 }
             NR > 1 { if (length($3) != 16 || $3 ~ /[^0-9a-f]/) bad = 1; print $3 > l; k++ }
             END { if (bad || k + 0 != n) exit 1; if (k == 0) printf "" > l }' "$1" 2>/dev/null; then RB_WHY="the index's chunk list does not match its header"
    elif ! _rc_x=$(fanout --xxh64 2>/dev/null < "$_rc_l") || [ "${#_rc_x}" -ne 16 ]; then RB_WHY="the list's XXH64 was not computed"
    else
        rm -f "$_rc_l"
        printf ',"readback_xxh64":"%s","readback_chunks":%s,"readback_bytes":%s,"readback_chunk_bytes":%s'             "$_rc_x" "$_rc_n" "$_rc_b" "$RB_CHUNK_BYTES"
        return 0
    fi
    rm -f "$_rc_l"
    log "WARNING: $1: no read-back list for the direct send (${RB_WHY:-no list}) -- its targets will say NOT VERIFIED" > /dev/null
}
