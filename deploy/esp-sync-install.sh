#!/bin/sh
# esp-sync-install.sh -- an apt upgrade of GRUB or shim reaches every ESP, on a server that was installed
# BEFORE the installer wrote the hook (#3935). The installer writes it for new servers (installer/lib/espsync.sh);
# the upgrade (tools/server-upgrade.sh, step 3ה) and setup-boot-server.sh run this for the others.
#
#   sh deploy/esp-sync-install.sh [REPO_DIR]
#
# One copy of the script and the hook: this file SOURCES installer/lib/espsync.sh of the same tree and calls the
# installer's own write_esp_sync, so a server upgraded later has exactly what a freshly installed one has.
#
# The ESPs of this server -- found, not assumed:
#   1. the one mounted at /boot/efi (findmnt). Not a mount point = a BIOS-boot server, no ESP to keep in sync: said, exit 0.
#   2. on a RAID server (/etc/imagesrv/raid names the array) the ESP of every member disk: members from
#      /sys/block/<array>/slaves, the disk of each, the partition of that disk whose type is "EFI System".
#      A member disk without exactly one ESP, or a mounted ESP that is not one of them, is exit 2 and nothing is written:
#      a list this script does not understand is worse than none.
# It does not run grub-install: the hook does, at the next apt transaction that brings a new GRUB or shim.
#
# Exit: 0 written (or no ESP at all) | 2 not checked / not written, and the reason on stderr.
# Environment (tests): ESP_ROOT prefixes every path written; ESP_FINDMNT, ESP_LSBLK, ESP_BLKID name other executables;
# ESP_SYSFS replaces /sys.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
repo=${1:-$here/..}
root=${ESP_ROOT:-}
findmnt_bin=${ESP_FINDMNT:-findmnt}
lsblk_bin=${ESP_LSBLK:-lsblk}
blkid_bin=${ESP_BLKID:-blkid}
sysfs=${ESP_SYSFS:-/sys}
ESP_TYPE=c12a7328-f81f-11d2-ba4b-00a0c93ec93b

say() { echo "esp-sync-install: $*" >&2; }
die() { say "$1"; exit 2; }

[ -r "$repo/installer/lib/espsync.sh" ] || die "cannot read $repo/installer/lib/espsync.sh: nothing was written"

# 1. the mounted ESP: `findmnt` exits 1 for "not a mount point" (an answer) and anything else is the check itself failing
set +e
first=$("$findmnt_bin" -no SOURCE /boot/efi 2>/dev/null); rc=$?
set -e
case $rc in
    0) ;;
    1) say "/boot/efi is not a mount point: a BIOS-boot server, no ESP to keep in sync"; exit 0 ;;
    *) die "findmnt failed (rc=$rc): not checked, nothing was written" ;;
esac
[ -n "$first" ] || die "findmnt gave no device for /boot/efi: nothing was written"

# 2. a RAID server: the ESP of every member disk
nodes=$first
if [ -r "$root/etc/imagesrv/raid" ]; then
    array=$(sed -n 's/^array=//p' "$root/etc/imagesrv/raid" | head -n 1)
    array=${array##*/}
    [ -n "$array" ] || die "$root/etc/imagesrv/raid names no array: nothing was written"
    slaves=$sysfs/block/$array/slaves
    [ -d "$slaves" ] || die "cannot read $slaves: the members of $array are not known, nothing was written"
    nodes=
    members=0
    for member in "$slaves"/*; do
        member=${member##*/}
        [ "$member" != '*' ] || die "$array has no members in $slaves: nothing was written"
        members=$((members + 1))
        case $member in
            nvme*|mmcblk*) disk=$(printf '%s' "$member" | sed 's/p[0-9][0-9]*$//') ;;
            *) disk=$(printf '%s' "$member" | sed 's/[0-9][0-9]*$//') ;;
        esac
        set +e
        listed=$("$lsblk_bin" -rno NAME,PARTTYPE "/dev/$disk" 2>/dev/null); lrc=$?
        set -e
        [ "$lrc" -eq 0 ] || die "lsblk /dev/$disk failed (rc=$lrc): the ESP of a member of $array is not known, nothing was written"
        esps=$(printf '%s\n' "$listed" | awk -v t="$ESP_TYPE" 'tolower($2) == t { print "/dev/" $1 }')
        [ -n "$esps" ] && [ "$(printf '%s\n' "$esps" | wc -l)" -eq 1 ] \
            || die "/dev/$disk (a member of $array) has no single EFI System partition: nothing was written"
        nodes="${nodes:+$nodes }$esps"
    done
    case " $nodes " in
        *" $first "*) ;;
        *) die "the ESP mounted at /boot/efi ($first) is not an ESP of a member of $array ($nodes): nothing was written" ;;
    esac
    # the mounted ESP first: it is /boot/efi in the list, the others are /boot/efi2, /boot/efi3 ... (the installer's order)
    rest=
    for n in $nodes; do [ "$n" = "$first" ] || rest="$rest $n"; done
    nodes="$first$rest"
fi

# 3. the installer's own function writes the list, the script and the hook
# shellcheck disable=SC2034 # read by the sourced installer/lib/espsync.sh
DRY_RUN=0
# shellcheck disable=SC2034 # same
ESP_NODES=$nodes
# shellcheck disable=SC2034 # same
ESP_NODE=$first
fail() { echo "esp-sync-install: $1: $2" >&2; exit 2; }
print_command() { :; }
write_target() {   # mode path content: beside it first, then rename, so a cut leaves the old file or the new one
    mkdir -p "$root${2%/*}" && printf '%s' "$3" > "$root$2.new" && chmod "$1" "$root$2.new" && mv "$root$2.new" "$root$2"
}
filesystem_uuid() {
    _u=$("$blkid_bin" -s UUID -o value "$1" 2>/dev/null) && [ -n "$_u" ] || fail filesystem-uuid "cannot read the UUID of $1"
    printf '%s' "$_u"
}
# shellcheck disable=SC1091 # the installer module of the same tree
. "$repo/installer/lib/espsync.sh"
write_esp_sync

# 4. what was written is read back (principle 5): one UUID per ESP, and an executable script
want=$(printf '%s\n' $nodes | wc -l)
got=$(grep -c . "$root$ESP_SYNC_LIST" 2>/dev/null || true)
[ "$got" = "$want" ] || die "$ESP_SYNC_LIST lists $got ESPs and $want were found"
[ -x "$root$ESP_SYNC_BIN" ] || die "$ESP_SYNC_BIN is not executable"
say "the apt hook is in place for $want ESP(s): $nodes"
