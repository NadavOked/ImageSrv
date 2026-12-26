# lvmgrow.sh -- #5127: the second half of the expansion of an LVM disk. POSIX sh (busybox ash).
#
# expand_last widened the PV partition before the stream (lvm_expand_pick, below: on an LVM disk it is the candidate). The PV head
# came back byte for byte, so it still says the PV is as small as in the source. After the stream, in this order:
#   1. our dm nodes of the disk are dropped (lvm_release) -- they are not LVM's, and the next step rewrites the metadata;
#   2. pvresize (the PV takes the whole partition), lvextend -l +100%FREE of ONE volume: the root;
#   3. the layout is read back from the disk (the same lvm_listings/lvm_layout the capture trusts) and every volume's node is
#      built again from it, so the root node is as long as the root LV now is;
#   4. the filesystem of the root follows its node (grow_filesystem: xfs_growfs / resize2fs / btrfs).
# Every LVM command sees only this disk's PV (lvm_cfg's filter): a cloner writes several drives with the same VG name and
# uuid, and LVM must never be asked about two of them at once. No VG is activated, ever. Success is the layout read back
# (the root LV is longer), not the exit code of lvextend. A failure returns 1 with GROW_ERROR, like grow_filesystem: the
# partition is wider, the filesystem is not, and finish_grow says so on the target (a warning, never a lost clone).
#
#   lvm_grow DISK PV_INDEX MANIFEST      MANIFEST is the agent's view (lvm_agent_view): volumes carry fs and size_sectors
#   lvm_grow_pick MANIFEST               index|lv|vg|fs of the volume that takes the space -- nothing when it cannot be told
#   lvm_expand_pick MANIFEST             the plan row expand_last stretches on an LVM image: the PV partition; nothing for any other image

lvm_grow_pick() {
    # The volume NAMED root; failing that, the one volume that is not a swap. Two or more and none called root = no guess.
    jq -r '[(.lvm.volumes // [])[] | select(.fs != "swap")] as $n
        | (([$n[] | select(.lv == "root")] | .[0]) // (if ($n | length) == 1 then $n[0] else null end))
        | if . == null then empty else "\(.index)|\(.lv)|\(.vg)|\(.fs)" end' "$1" 2>> "$LOG_FILE"
}

lvm_expand_pick() {
    # The partition that is stretched on an LVM disk is the PV (the last one on the disk), never /boot and never an LV row.
    jq -e '(.lvm.volumes // []) | length > 0' "$1" > /dev/null 2>&1 || return 0
    manifest_plan "$1" | awk -F'|' '$4 == "LVM2_member" { if (best == "" || $5 + 0 > k) { k = $5 + 0; best = $0 } } END { if (best != "") print best }'
}

_lvm_grow_cfg() { printf '%s backup{backup=0 archive=0} global{locking_dir="%s"}' "$(lvm_cfg "$1")" "$RUN_DIR/lvmlock"; }

lvm_grow() {
    GROW_ERROR=""; GROW_GREW=""
    [ -s "${3:-}" ] || { GROW_ERROR="אין מניפסט — לא ידוע איזה כרך LVM להגדיל"; return 1; }
    _lg=$(lvm_grow_pick "$3") || { GROW_ERROR="לא הצלחנו לקרוא את כרכי ה-LVM מהמניפסט"; return 1; }
    [ -n "$_lg" ] || { GROW_ERROR="אין כרך אחד שאפשר להגדיל: לא נמצא כרך בשם root, ויש יותר מכרך אחד שאינו swap"; return 1; }
    _lg_i=$(echo "$_lg" | cut -d'|' -f1); _lg_lv=$(echo "$_lg" | cut -d'|' -f2)
    _lg_vg=$(echo "$_lg" | cut -d'|' -f3); _lg_fs=$(echo "$_lg" | cut -d'|' -f4)
    _lg_old=$(jq -r --argjson i "$_lg_i" '.lvm.volumes[] | select(.index == $i) | .size_sectors' "$3" 2>> "$LOG_FILE")
    case "$_lg_old" in ''|*[!0-9]*) GROW_ERROR="גודל כרך ה-LVM $_lg_lv לא נקרא מהמניפסט"; return 1 ;; esac
    _lg_pv=$(partition_node "$1" "$2") && node_is_block "$_lg_pv" || { GROW_ERROR="מחיצת ה-PV $2 לא קיימת בדיסק $1"; return 1; }
    lvm_release "$1" || { GROW_ERROR="צמתי ה-LVM של $1 לא שוחררו ($LVM_RELEASE_ERR) — ה-PV לא הורחב"; return 1; }
    mkdir -p "$RUN_DIR/lvmlock" || { GROW_ERROR="תיקיית הנעילה של LVM לא נוצרה"; return 1; }
    _lg_cfg=$(_lvm_grow_cfg "$_lg_pv")
    lvm pvresize --config "$_lg_cfg" -y "$(_lvm_real "$_lg_pv")" >> "$LOG_FILE" 2>&1 \
        || { GROW_ERROR="pvresize של $_lg_pv נכשל"; return 1; }
    lvm lvextend --config "$_lg_cfg" -l +100%FREE "$_lg_vg/$_lg_lv" >> "$LOG_FILE" 2>&1 \
        || log "$1: lvextend of $_lg_vg/$_lg_lv exited non-zero -- the layout read back decides"
    lvm_listings "$_lg_pv" || { GROW_ERROR="pvs/vgs/lvs לא ענו אחרי ההרחבה — לא ידוע אם כרך $_lg_lv גדל"; return 1; }
    _lg_lay=$(lvm_layout "$LVM_PVS" "$LVM_VGS" "$LVM_SEGS") \
        || { GROW_ERROR="ה-metadata אחרי ההרחבה לא נקראה בוודאות (${_lg_lay#unknown|})"; return 1; }
    _lg_new=$(printf '%s\n' "$_lg_lay" | awk -F'|' -v lv="$_lg_lv" '$1 == "lv" && $2 == lv { print $4 }')
    case "$_lg_new" in ''|*[!0-9]*) GROW_ERROR="כרך $_lg_lv לא נמצא ב-metadata אחרי ההרחבה"; return 1 ;; esac
    [ "$_lg_new" -gt "$_lg_old" ] || { GROW_ERROR="כרך $_lg_lv לא גדל ($_lg_old סקטורים לפני ואחרי) — אין מקום פנוי ב-VG"; return 1; }
    for _lg_v in $(jq -r --argjson pv "$2" '.lvm.volumes[] | select(.pv_index == $pv) | "\(.index)|\(.lv)"' "$3" 2>> "$LOG_FILE"); do
        _lg_vi=${_lg_v%%|*}; _lg_vn=${_lg_v#*|}
        _lg_t=$(lvm_table "$_lg_lay" "$_lg_vn" "$_lg_pv") || { GROW_ERROR="אין טבלה לכרך $_lg_vn אחרי ההרחבה"; return 1; }
        lvm_node_make "isv-t-$1-$_lg_vi" "$_lg_t" rw || { GROW_ERROR="צומת ה-dm של כרך $_lg_vn לא נבנה מחדש"; return 1; }
        lvm_register "$1" "$_lg_vi" "isv-t-$1-$_lg_vi"
    done
    log "$1: $_lg_vg/$_lg_lv grew from $_lg_old to $_lg_new sectors"
    grow_filesystem "$_lg_fs" "$(lvm_node "$1" "$_lg_i")"
}
