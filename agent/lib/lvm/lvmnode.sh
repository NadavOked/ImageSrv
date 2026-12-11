# lvmnode.sh -- #3627: dm-linear nodes over the PV head and the LVs of one PV, under names of our own. POSIX sh.
#
# The VG is never activated under its real name: a cloner writes several drives with the same image, every one carries
# a VG with the same name and uuid, and LVM runs only one of them. A dm-linear node built from the layout
# (lvmprobe.sh) has a name that is ours -- isv-<s|t>-<disk>-<lv> -- and needs no udev (libdevmapper makes the node).
#
#   lvm_table LAYOUT LV DEV      the dm table of one LV;  lvm_head_table LAYOUT DEV  the table of [0, pe_start)
#   lvm_node_make NAME TABLE ro|rw   create; 0 only when the node is a block device and its table reads back as asked
#   lvm_node_drop NAME           remove; 0 only when the node is gone
#   lvm_register DISK IDX NAME / lvm_node DISK IDX / lvm_release DISK     the per-disk registry (targets/<disk>/lvm.nodes)

_lvm_dm() { DM_DISABLE_UDEV=1 dmsetup "$@"; }

lvm_table() {
    printf '%s\n' "$1" | awk -F'|' -v lv="$2" -v dev="$3" '$1 == "seg" && $2 == lv { printf "%s %s linear %s %s\n", $4, $5, dev, $6; n++ } END { exit !n }'
}

lvm_head_table() {
    printf '%s\n' "$1" | awk -F'|' -v dev="$2" '$1 == "vg" && $5 > 0 { printf "0 %s linear %s 0\n", $5, dev; n++ } END { exit !n }'
}

_lvm_cols() { awk '{ print $1, $2, $3, $5 }'; }   # start length type offset: what a table says whatever the device is called

lvm_node_make() {
    _lm_f="$RUN_DIR/lvm.table.$1"
    printf '%s\n' "$2" > "$_lm_f" || return 1
    if [ "$3" = ro ]; then _lvm_dm create "$1" --readonly "$_lm_f" >> "$LOG_FILE" 2>&1 || return 1
    else _lvm_dm create "$1" "$_lm_f" >> "$LOG_FILE" 2>&1 || return 1; fi
    node_is_block "$DEVROOT/mapper/$1" || { log "lvm: $1 was created but $DEVROOT/mapper/$1 is not a block device"; return 1; }
    _lm_got=$(_lvm_dm table "$1" 2>> "$LOG_FILE") || { log "lvm: the table of $1 could not be read back"; return 1; }
    [ "$(printf '%s\n' "$_lm_got" | _lvm_cols)" = "$(printf '%s\n' "$2" | _lvm_cols)" ] \
        || { log "lvm: the table of $1 reads back as something else"; return 1; }
}

lvm_node_drop() {
    _lvm_dm remove --retry "$1" >> "$LOG_FILE" 2>&1 || return 1
    [ ! -e "$DEVROOT/mapper/$1" ]
}

lvm_register() { echo "$2|$DEVROOT/mapper/$3|$3" >> "$RUN_DIR/targets/$1/lvm.nodes"; }

lvm_node() {
    [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] || return 1
    awk -F'|' -v i="$2" '$1 == i { print $2; f = 1; exit } END { exit !f }' "$RUN_DIR/targets/$1/lvm.nodes"
}

lvm_release() {
    # $1 = disk. Newest first (a node never holds another of ours). A node that stays is named in LVM_RELEASE_ERR.
    LVM_RELEASE_ERR=""
    [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] || return 0
    for _lr_n in $(awk -F'|' '{ a[NR] = $3 } END { for (i = NR; i >= 1; i--) print a[i] }' "$RUN_DIR/targets/$1/lvm.nodes"); do
        lvm_node_drop "$_lr_n" || LVM_RELEASE_ERR="$LVM_RELEASE_ERR${LVM_RELEASE_ERR:+, }$_lr_n"
    done
    [ -z "$LVM_RELEASE_ERR" ] || return 1
    rm -f "$RUN_DIR/targets/$1/lvm.nodes"
}

lvm_nodes_live() {
    # $1 = disk. 0 only when the registry exists and every node in it is a block device right now.
    [ -s "$RUN_DIR/targets/$1/lvm.nodes" ] || return 1
    for _ll_n in $(cut -d'|' -f2 "$RUN_DIR/targets/$1/lvm.nodes"); do node_is_block "$_ll_n" || return 1; done
}
