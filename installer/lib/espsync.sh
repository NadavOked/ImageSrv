# espsync.sh -- an apt upgrade of GRUB or shim reaches every ESP (#3935). POSIX sh.
# shellcheck disable=SC2034,SC2154 # sourced module consumes installer state
#
# Measured 20/11 (VM r2625, RAID1): after `apt-get install` of a newer
# grub-efi-amd64-signed or shim-signed neither ESP changed -- grubx64.efi and
# shimx64.efi stayed the install-day files while /usr/lib held the new ones.
# grub-efi-amd64-signed's postinst never calls grub-install, and shim-signed's
# does only when /etc/default/grub names a GRUB_DISTRIBUTOR (the installer
# writes only /etc/default/grub.d/imagesrv.cfg). So a security fix (SBAT, dbx)
# never reached the boot path until someone ran grub-install by hand.
#
# imagesrv-esp-sync is the missing step, run by an apt DPkg::Post-Invoke hook:
# for every ESP listed in /etc/imagesrv/esps (UUIDs, the first is /boot/efi)
# it compares EFI/debian/grubx64.efi and shimx64.efi with the packages' signed
# files, and where either differs it runs the installer's own grub-install
# (the extra ESPs without an NVRAM entry, as raid_extra_esps does) and compares
# again. The verdict is that comparison (principle 5), not grub-install's code.
# A RAID server must not end up with ESPs that disagree (#2625), so a mismatch
# on any one of them is a failure, named, with the others still done.
#
# The verdict is also written to /var/lib/imagesrv/esp-sync.state (result=ok|
# failed|unchecked, at=, esps=, failed=<the ESPs that still differ, 1-based>):
# the hook exits 0 on purpose, so without it a failure is only a line on
# stderr, and the server's own screen (server/dcui, #3935) reads this file.

ESP_SYNC_BIN=/usr/local/sbin/imagesrv-esp-sync
ESP_SYNC_LIST=/etc/imagesrv/esps
ESP_SYNC_HOOK=/etc/apt/apt.conf.d/99imagesrv-esp-sync

# --hook (what apt runs): the failure is named on stderr and in the journal
# and the hook exits 0. A degraded array (a dead member, so no ESP to mount)
# must not make every later apt-get return an error; without --hook the exit
# code is the verdict (0 all in sync, 1 an ESP still differs, 2 not checked).
ESP_SYNC_SCRIPT='#!/bin/sh
# ImageSrv (#3935): GRUB and shim from apt reach every ESP. Written by the
# installer (installer/lib/espsync.sh).
LC_ALL=C; export LC_ALL
hook=0; [ "${1:-}" != --hook ] || hook=1
list=${ESP_LIST:-/etc/imagesrv/esps}
grub_pkg=${ESP_GRUB_PKG:-/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed}
shim_pkg=${ESP_SHIM_PKG:-/usr/lib/shim/shimx64.efi.signed}
mnt_base=${ESP_MNT_BASE:-/boot/efi}
rc=0; i=0; bad=
state=${ESP_STATE:-/var/lib/imagesrv/esp-sync.state}
say() { echo "imagesrv-esp-sync: $*" >&2; command -v logger >/dev/null 2>&1 && logger -p user.err -t imagesrv-esp-sync "$*"; return 0; }
finish() {
    case "$1" in 0) r=ok ;; 1) r=failed ;; *) r=unchecked ;; esac
    { mkdir -p "${state%/*}" && printf "result=%s\nat=%s\nesps=%s\nfailed=%s\n" "$r" "$(date +%s)" "$i" "$bad" > "$state.tmp" \
        && mv "$state.tmp" "$state"; } || say "cannot write $state: the server screen will not show this result (#3935)"
    [ "$hook" -eq 0 ] || exit 0; exit "$1"
}
[ -r "$list" ] || { say "cannot read $list: no ESP was checked (#3935)"; finish 2; }
[ -r "$grub_pkg" ] && [ -r "$shim_pkg" ] || { say "cannot read $grub_pkg or $shim_pkg: no ESP was checked (#3935)"; finish 2; }
in_sync() {
    cmp -s "$grub_pkg" "$1/EFI/debian/grubx64.efi" && cmp -s "$shim_pkg" "$1/EFI/debian/shimx64.efi"
}
while read -r uuid; do
    [ -n "$uuid" ] || continue
    i=$((i + 1)); mnt=$mnt_base; [ "$i" -eq 1 ] || mnt=$mnt_base$i
    mounted=0
    if ! mountpoint -q "$mnt"; then
        if mkdir -p "$mnt" && mount "/dev/disk/by-uuid/$uuid" "$mnt"; then mounted=1
        else say "cannot mount ESP $uuid on $mnt: not checked (#3935)"; [ "$rc" -ne 0 ] || rc=2; continue; fi
    fi
    if ! in_sync "$mnt"; then
        nvram=--no-nvram; [ "$i" -ne 1 ] || nvram=
        # shellcheck disable=SC2086
        grub-install --target=x86_64-efi --efi-directory="$mnt" --bootloader-id=debian --force-extra-removable $nvram \
            || say "grub-install failed for ESP $uuid (#3935)"
        in_sync "$mnt" || { say "ESP $uuid ($mnt) still differs from the grub and shim packages (#3935)"; rc=1; bad="$bad${bad:+,}$i"; }
    fi
    [ "$mounted" -eq 0 ] || umount "$mnt" || { say "cannot unmount $mnt"; rc=1; bad="$bad${bad:+,}$i"; }
done < "$list"
[ "$i" -gt 0 ] || { say "$list lists no ESP: nothing was checked (#3935)"; rc=2; }
finish "$rc"
'

ESP_SYNC_HOOK_TEXT='// ImageSrv (#3935): GRUB and shim upgrades reach every ESP.
DPkg::Post-Invoke { "/usr/local/sbin/imagesrv-esp-sync --hook"; };
'

# The ESPs by UUID: device names move when a disk is gone, UUIDs do not.
write_esp_sync() {
    _es_list=
    if [ "$DRY_RUN" -eq 1 ]; then
        print_command blkid -s UUID -o value "${ESP_NODES:-$ESP_NODE}"
        _es_list='<esp-uuids>
'
    else
        for _es_node in ${ESP_NODES:-$ESP_NODE}; do
            _es_uuid=$(filesystem_uuid "$_es_node") || fail esp-uuid "cannot read the UUID of $_es_node"
            _es_list="$_es_list$_es_uuid
"
        done
    fi
    write_target 0644 "$ESP_SYNC_LIST" "$_es_list"
    write_target 0755 "$ESP_SYNC_BIN" "$ESP_SYNC_SCRIPT"
    write_target 0644 "$ESP_SYNC_HOOK" "$ESP_SYNC_HOOK_TEXT"
}
