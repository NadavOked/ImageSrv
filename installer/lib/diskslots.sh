# diskslots.sh -- #3051: which disk is which, for the disk step. POSIX sh (busybox ash).
# shellcheck disable=SC2154 # sourced by imagesrv-install: SYSROOT, DEVROOT and RUN_DIR are its own
#
# Three identical disks look the same by model and size, and the one chosen is erased. The
# inventory therefore carries, per disk, what a person can point at:
#   serial=<serial>      disk_serial (diskinfo.sh); nothing when the disk reports none
#   slot=<N>             the drawer the mapping of the clone stick gives this disk's connection
#   slotname=<name>      that connection's own name (slot_names), when it has one
# The mapping is the agent's own run-dir files, written from the stick's settings.json
# (usbmap.sh -> slotnames.sh drawer_slots_refresh / slot_names_refresh): $SLOTS_DIR/drawer_slots
# ("ok", then "<drawer>|<key>") and $SLOTS_DIR/slot_names ("ok", then "<port>|<name>").
# No file, a file that does not say "ok", or a disk whose connection is not in it: no slot --
# never a number guessed from the order of /dev/sdX (that is the mistake the mapping prevents).
# The installer only reads: nothing here writes to the stick.

SLOTS_DIR="${SLOTS_DIR:-${RUN_DIR:-/run/imagesrv}}"

disk_slot_fields() {
    # $1 = disk name. Prints "|slot=N" and "|slotname=NAME" (each only when known).
    _ds_f="$SLOTS_DIR/drawer_slots"
    [ -r "$_ds_f" ] && [ "$(head -n 1 "$_ds_f")" = ok ] || return 0
    _ds_port=$(disk_port "$1"); case "$_ds_port" in ''|*[!0-9]*) _ds_port=0 ;; esac
    _ds_key=$(disk_key "$1" "$_ds_port"); [ -n "$_ds_key" ] || return 0
    _ds_n=$(awk -F'|' -v k="$_ds_key" 'NR > 1 && $2 == k { print $1; exit }' "$_ds_f")
    case "$_ds_n" in ''|*[!0-9]*) return 0 ;; esac
    printf '|slot=%s' "$_ds_n"
    case "$_ds_key" in sata:*) [ -r "$SLOTS_DIR/slot_names" ] && [ "$(head -n 1 "$SLOTS_DIR/slot_names")" = ok ] || return 0
        # trim: awk's newline became a space in tr, and a name that is only that must be no name (#5335).
        _ds_name=$(trim "$(awk -F'|' -v p="${_ds_key#sata:}" 'NR > 1 && $1 == p { sub(/^[^|]*\|/, ""); print; exit }' "$SLOTS_DIR/slot_names" | tr '\r\n|' '   ')")
        [ -z "$_ds_name" ] || printf '|slotname=%s' "$_ds_name" ;; esac
}

disk_serial_field() {
    # $1 = disk name. "|serial=X" when the disk reports one; the | of a field is a space.
    _dsf_s=$(trim "$(disk_serial "$1" | tr '\r\n|' '   ')")
    # #5617: a SATA disk with no device/serial has only its wwid, and libata writes that as a fixed layout:
    # "t10." + vendor (8, "ATA" + 5 spaces) + model (40, padded) + serial (the rest). The whole of it is ~65
    # characters -- the GUI's serial field is 48, so the cut took the end, and the end is the only part that
    # differs between three disks of one model. Only that layout is read; a t10.ATA string of any other shape
    # stays as it is (an unread shape is not guessed at). No serial after the model = no serial field.
    case "$_dsf_s" in
        "t10.ATA     "*)
            if [ "${#_dsf_s}" -gt 52 ]; then _dsf_s=$(trim "$(printf '%s' "$_dsf_s" | cut -c53-)"); else _dsf_s=; fi ;;
    esac
    # #5623: the GUI's serial field holds 47 bytes (native-gui install_state.h `serial[48]`) and snprintf cuts what is
    # longer from the END -- the end is where one disk of a model differs from the next (a wwid that is not libata's
    # layout, a long device/serial). Whatever is still longer keeps its tail, after "...": a display value only,
    # disk_serial (what the agent and the server key on) is not touched. Bytes, as the C buffer counts them.
    if [ "$(( $(printf '%s' "$_dsf_s" | wc -c) ))" -gt 47 ]; then _dsf_s="...$(printf '%s' "$_dsf_s" | tail -c 44)"; fi
    [ -z "$_dsf_s" ] || printf '|serial=%s' "$_dsf_s"
}
