# lvmrestore.sh -- #3627: restoring a disk whose Linux lives in LVM. POSIX sh (busybox ash).
#
# The PV partition is restored like any partition (the manifest row of fs LVM2_member: its stream is the PV head,
# written byte for byte, so the VG name, the VG and PV uuids and the metadata come back exactly as they were).
# Each LV is then a stream like any other: its dm-linear node is built from the segments the capture recorded
# (lvm.volumes[].segments, sectors relative to the PV partition, so it does not matter where the partition lies
# on this disk), under a name of our own (isv-t-<disk>-<index>), and partition_node answers with that node.
# No vgcfgrestore, no lvcreate, no VG activation: a cloner writes several drives with one image, all with the same VG.
#
#   lvm_restore_prepare DISK MANIFEST   after the partition table and the PV head are in place; rc 1 + LVM_ERROR
#   (the rows of the volumes come from restore_lvm_rows in grow.sh; release is lvm_release in lvmnode.sh)

lvm_restore_prepare() {
    LVM_ERROR=""
    lvm_release "$1" || { LVM_ERROR="צמתי LVM קודמים של $1 לא שוחררו ($LVM_RELEASE_ERR) — לא נכתב"; return 1; }
    _lq_rows="$RUN_DIR/lvm.restore.$1"
    jq -r '.lvm.volumes[] | [.index, .pv_index] | join("|")' "$2" > "$_lq_rows" 2>> "$LOG_FILE" \
        || { LVM_ERROR="לא הצלחנו לקרוא את כרכי ה-LVM מהמניפסט"; return 1; }
    mkdir -p "$RUN_DIR/targets/$1" || return 1
    while IFS='|' read -r _lq_i _lq_pv <&3; do
        _lq_dev=$(partition_node "$1" "$_lq_pv")
        node_is_block "$_lq_dev" || { LVM_ERROR="כרך LVM $_lq_i: מחיצת ה-PV $_lq_pv לא קיימת בדיסק $1"; return 1; }
        _lq_sz=$(blockdev --getsz "$_lq_dev" 2>> "$LOG_FILE")
        case "$_lq_sz" in ''|*[!0-9]*) LVM_ERROR="גודל מחיצת ה-PV $_lq_pv לא נקרא"; return 1 ;; esac
        _lq_t=$(jq -r --argjson i "$_lq_i" --arg dev "$_lq_dev" \
            '.lvm.volumes[] | select(.index == $i) | .segments[] | "\(.[0]) \(.[1]) linear \($dev) \(.[2])"' "$2" 2>> "$LOG_FILE") \
            && [ -n "$_lq_t" ] || { LVM_ERROR="כרך LVM $_lq_i: אין בו מקטעים במניפסט"; return 1; }
        printf '%s\n' "$_lq_t" | awk -v sz="$_lq_sz" '$5 + $2 > sz { bad = 1 } END { exit bad }' \
            || { LVM_ERROR="כרך LVM $_lq_i לא נכנס במחיצת ה-PV שבדיסק $1 (${_lq_sz} סקטורים)"; return 1; }
        lvm_node_make "isv-t-$1-$_lq_i" "$_lq_t" rw || { LVM_ERROR="כרך LVM $_lq_i: צומת ה-dm לא נוצר (הפרטים ביומן)"; return 1; }
        lvm_register "$1" "$_lq_i" "isv-t-$1-$_lq_i"
    done 3< "$_lq_rows"
    rm -f "$_lq_rows"
}

lvm_agent_view() {
    # $1 = the manifest the server served, rewritten in place. The server keeps every LV stream as a row of "partitions"
    # (index 129.., so each stream consumer finds it); the agent's GPT code (geometry, expand, fit) must see only the real
    # partitions. So the LV rows leave "partitions" and join their volume in "lvm.volumes" (the volume keeps its own
    # fields and gains the row's). A volume with no row, or a row with no volume, is a manifest we do not trust: rc 1.
    jq -e '.lvm' "$1" > /dev/null 2>&1 || return 0
    jq -c '
        [ .partitions[] | select(.index > 128) ] as $rows
        | if (.lvm.volumes | map(.index) | sort) != ($rows | map(.index) | sort) then error("the LV rows and the volumes differ") else . end
        | .lvm.volumes |= map(. as $v | $v + ($rows[] | select(.index == $v.index)))
        | .partitions |= map(select(.index <= 128))' "$1" > "$1.lvm" 2>> "$LOG_FILE" \
        && mv "$1.lvm" "$1"
}
