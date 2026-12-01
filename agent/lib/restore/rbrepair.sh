# rbrepair.sh -- #3064 (B30): a drawer that failed the read-back is verified, not wiped. The agent's side.
# POSIX sh (busybox ash).
#
# A drawer whose read-back failed WITH the chunks that differ named (rbchunks.sh, #3323) was failed on the spot, and
# fail_written_target wipes its GPT. The brain (server/brain/completing.py, K5 VERIFY_REPAIR) now answers the report that
# carried the list (interfaces.md section 4, "מגירה חשודה"):
#
#   verify: {"<serial>": {"verdict": "REPAIR", "partitions": {"<P>": [K, ...]}}}   -- only in enforce, and only with
#                                                                                     brain_verify_repair = on (off by default)
#
# rb_repair, called by _rb_apply instead of failing the drawer (readback.sh), does this once a disk:
#   1. waits for the answer to the report that carried the list (prodline.sh's _pl_heard: evidence, not a pause). No `verify`
#      for this serial, or no answer in RB_VERIFY_WAIT_S = the drawer fails as before -- shadow, the default, costs one report;
#   2. believes the word only when it names EXACTLY the chunks this agent named (targets/<d>/rb_chunks). A word that adds,
#      drops or garbles one is not a word: said, and the drawer fails as before;
#   3. fetches those chunks over HTTP, the repair fetch's own way (_chunk_fetch, chunkfetch.sh): a private state file that holds
#      the drawer's every chunk but them, so chunkcast apply writes them and checks each against the index and the BLAKE3 list.
#      The evidence is the drawer's line in that state after the fetch, whole -- not an exit code (principle 5);
#   4. reads each repaired partition back IN FULL and compares every chunk with the image's list (a sample could miss them);
#   5. judges the disk again, as the first time (_rb_read, the mode of the round): verified/sampled -> the drawer goes on, with
#      the same words as any other, plus a `note` that chunks were fetched again ("check the disk"). Anything else -> it fails,
#      by that read's own words, and says the repair was tried. One try: a second failure is final.
# Not a chunk-engine round, no partition plan, or no index here = nothing is tried and the drawer fails as it always did.

RB_VERIFY_WAIT_S="${RB_VERIFY_WAIT_S:-6}"   # reports: as FILL_WORD_S (fillword.sh)

_rv_word() {   # $1 = disk, $2 = the plan file ("P K" lines). 0 = the brain said REPAIR for exactly what this agent named
    _rv_s=$(target_bound_serial "$1"); _rv_n=0
    until _pl_heard "$1" verify.told '.readback_failed_chunks | type == "array" and length > 0'; do
        _rv_n=$((_rv_n + 1))
        [ "$_rv_n" -le "$RB_VERIFY_WAIT_S" ] || { log "readback $1: the brain did not answer the list of chunks in ${RB_VERIFY_WAIT_S}s -- no repair"; return 1; }
        sleep 1
    done
    printf '%s' "$PL_REPLY" | jq -r --arg s "$_rv_s" '.verify[$s] | objects | select(.verdict == "REPAIR") | .partitions | objects
        | to_entries[] | .key as $p | .value | arrays | .[] | select(type == "number" and . == floor and . >= 0) | "\($p) \(.)"' \
        2>> "$LOG_FILE" | sort -k1,1n -k2,2n -u > "$2.word"
    [ -s "$2.word" ] || { log "readback $1: the brain's answer has no verify word for this drawer (shadow, or off) -- no repair"; return 1; }
    sort -k1,1n -k2,2n -u "$RUN_DIR/targets/$1/rb_chunks" > "$2.own"
    cmp -s "$2.word" "$2.own" || { log "readback $1: the brain's verify word is not the list this agent named -- not believed, no repair"; return 1; }
    cp "$2.own" "$2"
}

_rv_cut() {   # $1 = the chunks of one partition (sorted K lines), $2 = chunks in the index, $3 = out dir
    # -> $3/fetch.list ("A-B" a line) and stdout "<durable> <ranges|->": the drawer's chunks but these. 1 = a chunk outside the index
    awk -v t="$2" -v out="$3/fetch.list" 'BEGIN { k = 0; d = 0 }
        function close_run() { print b "-" e > out; d += e - b + 1; if (b > k) h = h (c++ ? "," : "") k "-" b - 1; k = e + 1 }
        { if ($1 + 0 >= t + 0) { bad = 1; exit }
          if (n && $1 == e + 1) { e = $1; next }
          if (n) close_run()
          b = $1; e = $1; n = 1 }
        END { if (bad || !n) exit 1
              close_run(); if (k < t) h = h (c++ ? "," : "") k "-" t - 1
              print t - d, (c ? h : "-") }' "$1"
}

_rv_fetch() {   # $1 = disk, $2 = partition, $3 = its K lines, $4 = scratch dir. 0 = the drawer holds the whole partition again
    _rv_m="${CHUNK_DIR:-$RUN_DIR/chunk}"; _rv_i="$_rv_m/p$2.idx"
    [ -s "$_rv_i" ] && [ -s "$_rv_m/p$2.args" ] || { RB_REPAIR_NOTE="מחיצה $2: האינדקס שלה לא נמצא אצל הסוכן"; return 1; }
    _rv_t=$(awk 'NR == 1 { print $9 }' "$_rv_i"); case "$_rv_t" in ''|*[!0-9]*) RB_REPAIR_NOTE="מחיצה $2: האינדקס לא נקרא"; return 1 ;; esac
    _rv_f=$(awk -F'|' -v p="$2" '$1 == p { print $7 }' "$RUN_DIR/restore.plan" 2>/dev/null); _rv_h=$(head -n 1 "$_rv_m/p$2.state" 2>/dev/null)
    [ -n "$_rv_f" ] || { RB_REPAIR_NOTE="מחיצה $2: אין קובץ בתוכנית"; return 1; }
    case "$_rv_h" in "chunkcast-state "*) ;; *) RB_REPAIR_NOTE="מחיצה $2: אין כותרת לקובץ המצב"; return 1 ;; esac
    _rv_n=$(partition_node "$1" "$2"); mkdir -p "$4/c$2" || return 1
    _rv_l=$(_rv_cut "$3" "$_rv_t" "$4/c$2") || { RB_REPAIR_NOTE="מחיצה $2: חתיכה מחוץ לאינדקס"; return 1; }
    printf '%s\n%s ok %s %s\n' "$_rv_h" "$_rv_n" "${_rv_l% *}" "${_rv_l#* }" > "$4/c$2/p$2.state" || return 1
    awk -F- 'BEGIN { printf "{\"ranges\":[" } { printf "%s[%d,%d]", (NR > 1 ? "," : ""), $1, $2 } END { print "]}" }' "$4/c$2/fetch.list" > "$4/c$2/answer.json"
    log "readback $1: partition $2: $(grep -c . "$3") chunk(s) in $(grep -c . "$4/c$2/fetch.list") range(s) are fetched again (B30)"
    _rv_o1=${CHUNK_DIR:-}; _rv_o2=${CHUNK_STATE:-}; _rv_o3=${CHUNK_IDX:-}; _rv_o4=${CHUNK_IMAGE_ARGS:-}; _rv_o5=${CHUNK_ANSWER:-}
    CHUNK_DIR="$4/c$2"; CHUNK_STATE="$4/c$2/p$2.state"; CHUNK_IDX="$_rv_i"; CHUNK_IMAGE_ARGS=$(cat "$_rv_m/p$2.args"); CHUNK_ANSWER="$4/c$2/answer.json"
    _chunk_fetch "$RB_SERVER" "$RB_IMAGE" "$_rv_f" "$2" "" "$1" "$_rv_n"
    CHUNK_DIR=$_rv_o1; CHUNK_STATE=$_rv_o2; CHUNK_IDX=$_rv_o3; CHUNK_IMAGE_ARGS=$_rv_o4; CHUNK_ANSWER=$_rv_o5
    awk -v n="$_rv_n" -v t="$_rv_t" '$1 == n { f = ($2 == "ok" && $3 == t) } END { exit !f }' "$4/c$2/p$2.state" \
        || { RB_REPAIR_NOTE="מחיצה $2: אחרי ההורדה לא כל החתיכות על הדיסק (לפי מצב chunkcast)"; return 1; }
}

_rv_whole() {   # $1 = disk, $2 = partition, $3 = scratch dir. 0 = EVERY chunk of it read back and equal to the image's list
    _rv_ln=$(grep "^$2|" "$RB_LIST") || { RB_REPAIR_NOTE="מחיצה $2: אינה ברשימת האימות"; return 1; }
    IFS='|' read -r _rv_x _rv_fs _rv_k _rv_a _rv_b _rv_c <<EOF
$_rv_ln
EOF
    case "$_rv_k" in
        full) _pl_t0=$(date +%s); _rb_fetch "$2" "$3/list.$2" "$_rv_a" "$_rv_b" || { RB_REPAIR_NOTE="מחיצה $2: רשימת האימג' לא ירדה"; return 1; }; _rv_a="$3/list.$2" ;;
        sample) ;;   # _rv_a is the list the read-back fetched (checked against the manifest there)
        *) RB_REPAIR_NOTE="מחיצה $2: אין רשימה להשוות מולה"; return 1 ;;
    esac
    mkdir -p "$3/rd.$2" && rb_digest "$(partition_node "$1" "$2")" "$_rv_fs" "$_rv_c" "$3/rd.$2" -x \
        && [ "$(rb_total "$3/rd.$2/rb.out")" = "$_rv_b $_rv_c" ] \
        && awk 'NR == FNR { l[NR - 1] = $0; n = NR; next } $1 == "c" { r++; if ((l[$2] "") != ($3 "")) d++ } END { exit !(r == n && !d) }' "$_rv_a" "$3/rd.$2/rb.out" \
        || { RB_REPAIR_NOTE="מחיצה $2: אחרי ההורדה החתיכות עדיין לא תואמות לרשימת האימג'"; return 1; }
}

_rv_run() {   # $1 = disk. 0 = the drawer's result was said (_rb_apply); 1 = nothing was changed for it, or the repair did not hold
    [ -n "${RB_SERVER:-}" ] && [ -n "${RB_IMAGE:-}" ] && [ -s "$RUN_DIR/restore.plan" ] && [ -s "$RUN_DIR/targets/$1/rb_chunks" ] || return 1
    command -v _chunk_fetch > /dev/null 2>&1 && command -v _pl_heard > /dev/null 2>&1 || return 1
    _rv_w="$RUN_DIR/readback/$1.rv"; rm -rf "$_rv_w"; mkdir -p "$_rv_w" || return 1
    _rv_word "$1" "$_rv_w/plan" || return 1
    for _rv_p in $(cut -d' ' -f1 "$_rv_w/plan" | sort -n -u); do
        awk -v p="$_rv_p" '$1 == p { print $2 }' "$_rv_w/plan" > "$_rv_w/k.$_rv_p"
        _rv_fetch "$1" "$_rv_p" "$_rv_w/k.$_rv_p" "$_rv_w" && _rv_whole "$1" "$_rv_p" "$_rv_w" || return 1
    done
    _rv_cnt=$(grep -c . "$_rv_w/plan"); rm -rf "$RUN_DIR/readback/$1"; mkdir -p "$RUN_DIR/readback/$1"   # the judgement again, as the first time (_rb_start)
    RB_REPAIR_NOTE="הורדו מחדש $_rv_cnt חתיכות ועדיין נכשל"
    _rv_r=$(_rb_read "$1" "$RUN_DIR/readback/$1" partition_node 2>> "$LOG_FILE" | head -n 1); [ -n "$_rv_r" ] || _rv_r="unchecked|הקריאה לא החזירה תוצאה"
    _rb_apply "$1" "$_rv_r"
    case "$_rv_r" in verified\|*|sampled\|*) printf '%s\n' "$_rv_cnt חתיכות נכתבו מחדש ותוקנו אחרי אימות שנכשל — מומלץ לבדוק את הדיסק" > "$RUN_DIR/targets/$1/note" ;; esac
    log "readback $1: B30: $_rv_cnt chunk(s) were fetched again; the disk read back: ${_rv_r%%|*}"
    RB_REPAIR_NOTE=""; return 0
}

rb_repair() {   # $1 = disk, $2 = the failed result's words. Fails the drawer unless the repair held
    if [ ! -e "$RUN_DIR/targets/$1/rb_repair.tried" ]; then
        RB_REPAIR_NOTE=""; : > "$RUN_DIR/targets/$1/rb_repair.tried"   # one try a disk: the judgement after it is final (it comes back here, and fails)
        _rv_run "$1" && return 0
    fi
    fail_written_target "$1" "$2${RB_REPAIR_NOTE:+ — $RB_REPAIR_NOTE}"
}
