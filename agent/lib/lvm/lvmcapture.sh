# lvmcapture.sh -- #3627: capturing a disk whose Linux lives in LVM. POSIX sh (busybox ash).
#
# The PV partition stays one ordinary GPT row; its stream is the PV head [0, pe_start) only (raw, partclone.dd,
# read through a dm-linear node). Every LV is one more stream with a "virtual" index above 128, read through
# its own dm-linear node, by its own filesystem (partclone.xfs / ext4 / btrfs, swap recorded and not read). The
# capture loop of capture.sh runs over those rows exactly like over partitions, and they stay in "partitions"
# (so every consumer of a stream sees them); the geometry readers skip index > 128, and the "lvm" section of the
# manifest says where each LV lies (docs/architecture/interfaces.md, LVM).
# Nothing is activated and nothing is written to the source: no vgchange, no pvscan --cache, read-only nodes.
#
# Flow in capture_disk: capture_fs_reason -> lvm_capture_reason (one PV: gate + layout, kept per index)
#   -> lvm_capture_prepare (nodes, rows, the JSON pieces) -> lvm_capture_rows (rows into the parts file after the
#   shrink) -> the stream loop -> lvm_capture_json (the "lvm" section; also lets go of the nodes).

LVM_FIRST_INDEX=129      # virtual indexes: 129.. (a GPT has 128). interfaces.md fixes the range.
LVM_LINUX_GUID=0FC63DAF-8483-4772-8E79-3D69D8477DE4

lvm_capture_reason() {
    # $1 = partition index, $2 = its node. stdout: the refusal, or nothing (the layout is then kept for the prepare).
    rm -f "$RUN_DIR/lvm.layout.$1"
    lvm_listings "$2" \
        || { echo "מחיצה $1: LVM — pvs/vgs/lvs לא ענו על $2 (הפרטים ביומן) — לא נקלט"; return 0; }
    _lr_gate=$(lvm_gate "$(printf '%s\n' "$LVM_SEGS" | cut -d'|' -f1-4)" "$(printf '%s\n' "$LVM_PVS" | cut -d'|' -f1-3)"); _lr_rc=$?
    case "$_lr_rc" in
        0) ;;
        1) echo "מחיצה $1: LVM שאינו בהיקף ($(printf '%s\n' "$_lr_gate" | awk -F'|' '!s[$0]++ { printf "%s%s %s", (n++ ? ", " : ""), $2, $3 }')) — לא נקלט"; return 0 ;;
        *) echo "מחיצה $1: LVM — לא הצלחנו להחליט ($_lr_gate) — לא נקלט"; return 0 ;;
    esac
    _lr_lay=$(lvm_layout "$LVM_PVS" "$LVM_VGS" "$LVM_SEGS") \
        || { echo "מחיצה $1: LVM — ה-metadata לא נקראה בוודאות (${_lr_lay#unknown|}) — לא נקלט"; return 0; }
    { printf '%s\n' "$_lr_lay" > "$RUN_DIR/lvm.layout.$1" && echo "$1" >> "$RUN_DIR/capture.lvmpv"; } \
        || echo "מחיצה $1: LVM — לא הצלחנו לשמור את הפריסה — לא נקלט"
}

lvm_capture_prepare() {
    # $1 = disk. For every PV that passed lvm_capture_reason: the head node, one node per LV (read-only, ours),
    # registered, and the rows/JSON pieces kept. rc 1 + LVM_ERROR.
    LVM_ERROR=""; _lp_next=$LVM_FIRST_INDEX
    rm -f "$RUN_DIR/lvm.rows" "$RUN_DIR/lvm.vols" "$RUN_DIR/lvm.pvs"
    mkdir -p "$RUN_DIR/targets/$1" || { LVM_ERROR="תיקיית היעד $1 לא נוצרה"; return 1; }
    for _lp_f in "$RUN_DIR"/lvm.layout.*; do
        [ -f "$_lp_f" ] || return 0
        _lp_i=${_lp_f##*.}; _lp_lay=$(cat "$_lp_f"); _lp_pv=$(partition_node "$1" "$_lp_i")
        _lp_t=$(lvm_head_table "$_lp_lay" "$_lp_pv") || { LVM_ERROR="מחיצה $_lp_i: LVM — אין ראש PV בפריסה"; return 1; }
        lvm_node_make "isv-s-$1-$_lp_i" "$_lp_t" ro || { LVM_ERROR="מחיצה $_lp_i: LVM — צומת ראש ה-PV לא נוצר"; return 1; }
        lvm_register "$1" "$_lp_i" "isv-s-$1-$_lp_i"
        printf '%s\n' "$_lp_lay" | awk -F'|' -v pv="$_lp_i" '$1 == "vg" { printf "{\"pv_index\":%s,\"vg\":\"%s\",\"vg_uuid\":\"%s\",\"pv_uuid\":\"%s\",\"pe_start_sectors\":%s,\"extent_sectors\":%s}\n", pv, $2, $3, $4, $5, $6 }' >> "$RUN_DIR/lvm.pvs"
        for _lp_lv in $(printf '%s\n' "$_lp_lay" | awk -F'|' '$1 == "lv" { print $2 }'); do
            _lp_t=$(lvm_table "$_lp_lay" "$_lp_lv" "$_lp_pv") || { LVM_ERROR="מחיצה $_lp_i: LVM — אין טבלה ל-$_lp_lv"; return 1; }
            lvm_node_make "isv-s-$1-$_lp_next" "$_lp_t" ro || { LVM_ERROR="מחיצה $_lp_i: LVM — צומת של $_lp_lv לא נוצר"; return 1; }
            lvm_register "$1" "$_lp_next" "isv-s-$1-$_lp_next"
            _lp_v=$(printf '%s\n' "$_lp_lay" | awk -F'|' -v lv="$_lp_lv" '
                $1 == "seg" && $2 == lv && !f { off = $6; f = 1 }
                $1 == "lv" && $2 == lv { sz = $4; id = $3 }
                $1 == "vg" { vg = $2 }
                END { print off "|" sz "|" id "|" vg }')
            _lp_off=${_lp_v%%|*}; _lp_v=${_lp_v#*|}; _lp_sz=${_lp_v%%|*}; _lp_v=${_lp_v#*|}; _lp_id=${_lp_v%%|*}; _lp_vg=${_lp_v#*|}
            printf '%s|%s||%s|%s\n' "$_lp_next" "$LVM_LINUX_GUID" "$_lp_off" "$_lp_sz" >> "$RUN_DIR/lvm.rows"
            _lp_sg=$(printf '%s\n' "$_lp_lay" | awk -F'|' -v lv="$_lp_lv" '$1 == "seg" && $2 == lv { printf "%s[%s,%s,%s]", (n++ ? "," : ""), $4, $5, $6 }')
            printf '{"index":%s,"pv_index":%s,"vg":"%s","lv":"%s","lv_uuid":"%s","size_sectors":%s,"segments":[%s]}\n' "$_lp_next" "$_lp_i" "$_lp_vg" "$_lp_lv" "$_lp_id" "$_lp_sz" "$_lp_sg" >> "$RUN_DIR/lvm.vols"
            _lp_next=$((_lp_next + 1))
        done
    done
}

lvm_capture_rows() { [ ! -s "$RUN_DIR/lvm.rows" ] || cat "$RUN_DIR/lvm.rows" >> "$1"; }   # $1 = the parts file

lvm_capture_json() {
    # $1 = the loop's partition objects, comma-joined. Sets LVM_SECTION_JSON = ,"lvm":{...} (empty without LVM).
    # Every LV that was prepared must have come out of the loop as a row of its own (same index, a file or a swap):
    # a section that promises a volume the stream rows lack is a failed capture, not an image without it.
    LVM_PARTS_JSON=$1; LVM_SECTION_JSON=""
    [ -s "$RUN_DIR/lvm.vols" ] || return 0
    _lj=$(printf '[%s]' "$1" | jq -c --slurpfile v "$RUN_DIR/lvm.vols" --slurpfile p "$RUN_DIR/lvm.pvs" '
        [ .[] | select(.index > 128) | .index ] as $rows
        | if ($v | map(.index)) == $rows then { version: 1, pvs: $p, volumes: $v } else error("the LV rows differ from the volumes") end' 2>> "$LOG_FILE")         && LVM_SECTION_JSON=",\"lvm\":$_lj"
}

lvm_capture_release() { lvm_release "$1" && rm -f "$RUN_DIR"/lvm.layout.* "$RUN_DIR/lvm.rows" "$RUN_DIR/lvm.vols" "$RUN_DIR/lvm.pvs"; }

lvm_capture_used() {
    # $1 = disk, $2 = the PV's index. The bytes its stream and its LVs' streams carry: the head node, plus what each LV
    # holds (a swap LV is recorded, not read). `null` when any LV could not be measured (not 0: not measured).
    _lu=$(blockdev --getsize64 "$(lvm_node "$1" "$2")") || { echo null; return 0; }
    for _lu_i in $(jq -r --argjson pv "$2" 'select(.pv_index == $pv) | .index' "$RUN_DIR/lvm.vols"); do
        _lu_n=$(lvm_node "$1" "$_lu_i"); _lu_f=$(_fs_of "$_lu_n")
        [ "$_lu_f" != swap ] || continue
        _lu_b=$(_used_bytes "$_lu_n" "$_lu_f")
        case "$_lu_b" in ''|*[!0-9]*) echo null; return 0 ;; esac
        _lu=$((_lu + _lu_b))
    done
    echo "$_lu"
}
