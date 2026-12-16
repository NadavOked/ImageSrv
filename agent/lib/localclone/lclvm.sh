# lclvm.sh -- #5192 (Nadav 11/12): a local clone of a Linux disk on LVM copies the blocks in use of every
# volume, not every byte of the PV partition. POSIX sh (busybox ash).
#
# Until now the PV partition was `LVM2_member` to partclone: unknown, so partclone.dd, the whole partition --
# exactly dd (lcraw.sh, #2017). The reading, the gate and the nodes are the capture's (agent/lib/lvm/), not
# copied here: the source is never written and no VG is activated -- the source and its copy sit in one
# machine under one VG name and uuid, so the nodes are ours (isv-s-<disk>-<idx> on the source, isv-t-<disk>-<idx>
# on a target, built by restore_lvm_row_gate before the first volume's stream). What this file adds is the
# manifest, in the shape restore already reads (lvm_agent_view's):
#   * the PV partition's stream is its head [0, pe_start) -- `head_bytes` -- written byte for byte, so the VG
#     name, the uuids and the metadata arrive as they were; it is not "copy":"raw" any more;
#   * every logical volume is a row of .lvm.volumes (index 129.., pv_index, fs, size_bytes, used_bytes, ...)
#     that the copy loop streams by its own filesystem (partclone.xfs / ext4 / btrfs), a swap that is recreated
#     (mkswap, the same uuid), and a filesystem partclone does not know that is copied raw, by name (lcraw.sh).
# The floor is dd (#2017, "never worse than dd"): a PV that cannot be read with certainty -- the gate refuses
# it (thin, raid, mirror, snapshot, cache, a VG on two disks), a listing does not answer, a node does not build,
# a volume's filesystem is unreadable -- stays what lc_manifest made it, copy:"raw", and now says why.
# LC_LVM=raw forces that floor: the baseline of a timing against the smart copy (the same disk, one variable).
#
#   lc_lvm_estimate SRC IDX BYTES  what the copy will move, for the screen before the start (lcsize.sh); BYTES when it cannot tell.
#   lc_lvm_probe SRC MANIFEST   after lc_manifest. 0 = the manifest says smart or raw, and either is a copy;
#                               1 + LC_ERROR = the manifest could not be rewritten (nothing is copied).
#   lc_lvm_end SRC              the source's nodes, released at the end of the run.

lc_lvm_reason() {
    # $1 = source, $2 = the PV's index. stdout: why this PV is not read smart; nothing = it is (its layout is kept).
    # lvm_capture_reason's own words, minus its "partition N:" head and "not captured" tail.
    lvm_capture_reason "$2" "$(lc_src_node "$1" "$2")" | sed -e 's/^מחיצה [0-9]*: //' -e 's/ — לא נקלט$//'
}

lc_lvm_raw() {
    # $1 = manifest, $2 = the PV's index, $3 = why. The PV stays raw and says why in the words of the orange line; what the copy
    # moves is all of it again (the estimate before the start, lc_lvm_estimate, counted only its head and its volumes).
    jq --argjson i "$2" --arg w "LVM: $3" '.partitions |= map(if .index == $i then .copy = "raw" | .raw_why = $w | .used_bytes = .size_bytes else . end)' \
        "$1" > "$1.lvm" 2>> "$LOG_FILE" && mv "$1.lvm" "$1"
}

lc_lvm_volume() {
    # $1 = source, $2 = one line of $RUN_DIR/lvm.vols (lvmcapture.sh). stdout: the volume as a row of .lvm.volumes;
    # rc 1 + the reason on stdout when its filesystem could not be read at all (never "unknown": blkid failed).
    _lv_i=$(printf '%s' "$2" | jq -r '.index'); _lv_n=$(lvm_node "$1" "$_lv_i") || { echo "אין צומת לכרך $_lv_i"; return 1; }
    _lv_fs=$(_fs_of "$_lv_n"); _lv_z=$(printf '%s' "$2" | jq -r '.size_sectors * 512')
    _lv_role=linux; _lv_why=""; _lv_u=null
    case "$_lv_fs" in
        unreadable) echo "מערכת הקבצים של כרך $_lv_i ($_lv_n) לא נקראה"; return 1 ;;
        swap) _lv_role=swap; _lv_u=0 ;;
        *) _lv_why=$(lc_raw_why "$_lv_fs" linux "$LVM_LINUX_GUID")   # nothing = partclone knows it
           if [ -n "$_lv_why" ]; then _lv_u=$_lv_z; _lv_role=data   # no filesystem we know: nothing to mount, so not a "linux" row (the identity reset mounts those)
           else
               mkdir -p "$LC/measure"
               _lv_u=$(_lc_pcl_measure "$_lv_n" "$_lv_fs" "$LC/measure/$1.v$_lv_i") || _lv_u=$(_used_bytes "$_lv_n" "$_lv_fs" 2> /dev/null)
               case "$_lv_u" in ''|*[!0-9]*) _lv_u=null ;; esac   # not measured: null, never 0 (min-free says "unchecked")
           fi ;;
    esac
    printf '%s' "$2" | jq -c --arg fs "$_lv_fs" --arg role "$_lv_role" --arg guid "$LVM_LINUX_GUID" --arg uuid "$(_uuid_of "$_lv_n")" \
        --arg why "$_lv_why" --argjson used "$_lv_u" '
        . + { type_guid: $guid, role: $role, fs: $fs, start_sector: .segments[0][2], size_bytes: (.size_sectors * 512), used_bytes: $used,
              file: (if $fs == "swap" then null else "local:p\(.index)" end), sha256: null, expandable: false, unique_guid: "",
              uuid: (if $uuid == "" then null else $uuid end), attrs: "" }
        + (if $why != "" then { copy: "raw", raw_why: $why } else {} end)'
}

lc_lvm_merge() {
    # $1 = manifest, $2 = the volumes (one JSON per line). The "lvm" section joins the manifest and each PV row becomes
    # its head: no longer raw, head_bytes = what its stream carries, used_bytes the same (the volumes carry theirs).
    jq --slurpfile p "$RUN_DIR/lvm.pvs" --slurpfile v "$2" '
        ($p | map({ key: (.pv_index | tostring), value: .pe_start_sectors }) | from_entries) as $h
        | .lvm = { version: 1, pvs: $p, volumes: $v }
        | .partitions |= map(if $h[(.index | tostring)] then del(.copy, .raw_why) | .head_bytes = ($h[(.index | tostring)] * 512) | .used_bytes = .head_bytes else . end)' \
        "$1" > "$1.lvm" 2>> "$LOG_FILE" && mv "$1.lvm" "$1"
}

lc_lvm_fallback() {
    # $1 = source, $2 = manifest, $3 = why. Every PV that was a candidate stays raw, and the nodes made for it are let go.
    for _lf_f in "$RUN_DIR"/lvm.layout.*; do
        [ -f "$_lf_f" ] && lc_lvm_raw "$2" "${_lf_f##*.}" "$3"
    done
    lvm_capture_release "$1" || log "WARNING: local clone: LVM nodes of $1 still held: $LVM_RELEASE_ERR"
    rm -f "$RUN_DIR/capture.lvmpv"
}

lc_lvm_estimate() {
    # $1 = source, $2 = the PV's index, $3 = the PV's size in bytes. stdout: what the smart copy will move -- the head plus every
    # volume's used blocks -- the number the screen says before the start (lc_copy_size). Anything that cannot be told: the whole PV;
    # the screen never says less than the copy moves. A RUN_DIR of its own, and nodes it lets go of: a run in progress is not touched
    # (a node name that run holds makes the prepare fail, which is the whole PV too).
    command -v lvm_capture_prepare > /dev/null 2>&1 && [ "${LC_LVM:-}" != raw ] || { echo "$3"; return 0; }
    (   RUN_DIR="$LC/measure/lvm.$1"; mkdir -p "$RUN_DIR" || exit 1; _le_b=$3
        if [ -z "$(lc_lvm_reason "$1" "$2")" ] && lvm_capture_prepare "$1"; then
            _le_u=$(jq -r --argjson i "$2" 'select(.pv_index == $i) | .pe_start_sectors * 512' "$RUN_DIR/lvm.pvs" 2> /dev/null | head -n 1)
            case "$_le_u" in ''|*[!0-9]*) _le_u=x ;; esac
            while IFS= read -r _le_l <&3; do
                _le_v=$(lc_lvm_volume "$1" "$_le_l" | jq -r '.used_bytes // "x"') || _le_v=x
                case "$_le_u$_le_v" in *x*|''|*[!0-9]*) _le_u=x; break ;; esac
                _le_u=$((_le_u + _le_v))
            done 3< "$RUN_DIR/lvm.vols"
            case "$_le_u" in ''|*[!0-9]*) ;; *) _le_b=$_le_u ;; esac
        fi
        if lvm_capture_release "$1"; then rm -rf "$RUN_DIR"; else log "WARNING: local clone: the nodes of the estimate of $1 were not released: $LVM_RELEASE_ERR"; fi
        echo "$_le_b" ) || echo "$3"
}

lc_lvm_probe() {
    LC_ERROR=""; _lp_m=$2
    command -v lvm_capture_prepare > /dev/null 2>&1 || return 0   # no LVM library in this agent: the floor
    _lp_pvs=$(jq -r '.partitions[] | select(.fs == "LVM2_member") | .index' "$_lp_m" 2>> "$LOG_FILE") \
        || { LC_ERROR="לא הצלחנו לקרוא את מחיצות ה-PV מהמניפסט"; return 1; }
    [ -n "$_lp_pvs" ] || return 0
    rm -f "$RUN_DIR"/lvm.layout.* "$RUN_DIR/capture.lvmpv"
    for _lp_i in $_lp_pvs; do
        if [ "${LC_LVM:-}" = raw ]; then _lp_w="LC_LVM=raw -- בקשה ידנית"; else _lp_w=$(lc_lvm_reason "$1" "$_lp_i"); fi
        [ -z "$_lp_w" ] || { log "local clone: partition $_lp_i is an LVM PV copied raw: $_lp_w (#5192)"; rm -f "$RUN_DIR/lvm.layout.$_lp_i"
                              lc_lvm_raw "$_lp_m" "$_lp_i" "$_lp_w" || { LC_ERROR="סימון ה-PV כגולמי לא נכתב"; return 1; }; }
    done
    ls "$RUN_DIR"/lvm.layout.* > /dev/null 2>&1 || return 0   # every PV stayed raw: the manifest says so
    if ! lvm_capture_prepare "$1"; then lc_lvm_fallback "$1" "$_lp_m" "$LVM_ERROR"; return $?; fi
    _lp_vf="$LC/run/lvm.volumes"; : > "$_lp_vf"
    while IFS= read -r _lp_l <&3; do
        _lp_j=$(lc_lvm_volume "$1" "$_lp_l") || { lc_lvm_fallback "$1" "$_lp_m" "$_lp_j"; return $?; }
        printf '%s\n' "$_lp_j" >> "$_lp_vf"
    done 3< "$RUN_DIR/lvm.vols"
    lc_lvm_merge "$_lp_m" "$_lp_vf" || { lc_lvm_fallback "$1" "$_lp_m" "המניפסט עם כרכי ה-LVM לא נכתב"; return $?; }
    log "local clone: $1 -- LVM read smart: $(jq -r '[.lvm.volumes[] | "\(.lv):\(.fs)\(if .copy == "raw" then "(raw)" else "" end)"] | join(" ")' "$_lp_m" 2>> "$LOG_FILE") (#5192)"
    rm -f "$RUN_DIR/capture.lvmpv"
}

lc_lvm_end() {
    [ -n "${1:-}" ] || return 0
    # $1 = source. The nodes of its PV head and volumes, released and read back; one that stays is said where the RAM
    # views' failure is said (source_restore): the source was not written, but the next copy must not start over it.
    if [ -f "$RUN_DIR/targets/$1/lvm.nodes" ] && ! lvm_release "$1"; then
        log "WARNING: local clone: the LVM nodes of $1 were not released: $LVM_RELEASE_ERR"
        printf 'המקור לא נכתב, אבל צמתי ה-LVM שלו לא שוחררו (%s) — אתחלו את המחשב לפני שיכפול נוסף\n' "$LVM_RELEASE_ERR" >> "$LC/run/source_restore"
        return 0
    fi
    rm -f "$RUN_DIR"/lvm.layout.* "$RUN_DIR/lvm.rows" "$RUN_DIR/lvm.vols" "$RUN_DIR/lvm.pvs" "$RUN_DIR/capture.lvmpv"
    rmdir "$RUN_DIR/targets/$1" 2> /dev/null || :   # ours alone (a source is no target); it stays when something else lives there
}
