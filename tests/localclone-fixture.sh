#!/bin/sh
# localclone-fixture.sh -- #1322: the disks the local clone engine is tested
# on, as sparse image files on loop devices. Root (the Testrunner's sudo -n).
#
#   localclone-fixture.sh setup <dir>      source + targets; "<name> <dev>" in <dir>/devs
#   localclone-fixture.sh setup-tail <dir> <fill MiB>  #1202: a full C:, a 2M-smaller target
#   localclone-fixture.sh setup-raw <dir>  #2017: partitions a local clone copies raw
#   localclone-fixture.sh setup-esp <dir>  a disk with one FAT32 ESP (direct send, #1574)
#   localclone-fixture.sh setup-lvm <dir> [snap]  #5192: a Linux disk on LVM ("snap" adds a snapshot of root: the gate refuses it)
#   localclone-fixture.sh lvm-check <dev> <dir>  #5192: the VG of <dev> alone, activated and read: root files, swap uuid, data sha
#   localclone-fixture.sh files <dev> <dir> [idx:fs ...]  sha256 of every file on <dev>, by partition
#   localclone-fixture.sh teardown <dir>   loops detached, mounts released
#
# The source is a Windows-like disk with a Linux root at the end:
#   1 ESP FAT32 64M · 2 MSR 16M (no filesystem: raw bytes, copied whole)
#   3 Windows NTFS 3.5G (shrinkable) · 4 Recovery NTFS 300M (attrs 0+63)
#   5 Linux ext4, the rest -- the last system partition, the one that grows.
# Targets: same (the source's size), big (+1.5G: the last partition grows),
# small (needs the temporary shrink of partition 3), tiny (does not fit),
# full (its backing file sits on a 96M tmpfs: writes fail in partition 3).
set -u
cmd=${1:-}; dir=${2:-}
[ -n "$dir" ] || { echo "usage: $0 setup|files|teardown <dir>" >&2; exit 2; }

mkimg() {   # $1 name, $2 size, $3 directory of the backing file
    truncate -s "$2" "$3/$1.img" || return 1
    _d=$(losetup -fP --show "$3/$1.img") || return 1
    echo "$1 $_d" >> "$dir/devs"   # before anything that can fail: teardown detaches what devs lists
    # #3908: a loop device is a file, a solid one. The kernel of a CI runner reports some of them rotational=1, and the engine
    # refuses an HDD target by the HDD policy (writecheck.sh) -- the fixture says what the disk is, and reads it back.
    echo 0 > "/sys/block/${_d#/dev/}/queue/rotational" && [ "$(cat "/sys/block/${_d#/dev/}/queue/rotational")" = 0 ] || return 1
    echo "$_d"
}

put() {   # $1 node, $2 fs type, $3 tag: a few files, one of them 24M of random bytes
    mkdir -p "$dir/m"
    mount -t "$2" "$1" "$dir/m" || return 1
    mkdir -p "$dir/m/data"
    head -c 25165824 /dev/urandom > "$dir/m/data/big.bin"
    printf 'local clone %s\n' "$3" > "$dir/m/data/hello.txt"
    for _i in 1 2 3 4 5 6 7 8; do head -c 65536 /dev/urandom > "$dir/m/data/small$_i.bin"; done
    sync; umount "$dir/m"
}

case "$cmd" in
setup)
    mkdir -p "$dir" "$dir/full" && : > "$dir/devs" || exit 1
    src=$(mkimg src 4608M "$dir") || exit 1
    sgdisk -n 1:2048:+64M -t 1:ef00 -c 1:"EFI system partition" \
           -n 2:0:+16M -t 2:0c01 -c 2:"Microsoft reserved partition" \
           -n 3:0:+3584M -t 3:0700 -c 3:"Basic data partition" \
           -n 4:0:+300M -t 4:2700 -c 4:"Recovery" -A 4:set:0 -A 4:set:63 \
           -n 5:0:0 -t 5:8300 -c 5:"linux root" "$src" > /dev/null || exit 1
    blockdev --rereadpt "$src"; udevadm settle 2>/dev/null; sleep 1
    mkfs.vfat -F 32 -s 1 -n EFI "${src}p1" > /dev/null || exit 1
    head -c 16777216 /dev/urandom > "${src}p2" || exit 1
    mkntfs -Q -q -L Windows "${src}p3" || exit 1
    mkntfs -Q -q -L Recovery "${src}p4" || exit 1
    mkfs.ext4 -q -L root "${src}p5" || exit 1
    put "${src}p1" vfat esp && put "${src}p3" ntfs-3g windows && put "${src}p4" ntfs-3g recovery \
        && put "${src}p5" ext4 root || exit 1
    mkdir -p "$dir/m"; mount -t ext4 "${src}p5" "$dir/m" && mkdir -p "$dir/m/etc" \
        && printf 'PRETTY_NAME="Fixture Linux 13"\n' > "$dir/m/etc/os-release" && umount "$dir/m" || exit 1
    mkimg same 4608M "$dir" > /dev/null && mkimg big 6144M "$dir" > /dev/null \
        && mkimg small 3328M "$dir" > /dev/null && mkimg tiny 2048M "$dir" > /dev/null || exit 1
    mount -t tmpfs -o size=96m lcfull "$dir/full" && mkimg full 4608M "$dir/full" > /dev/null || exit 1
    ;;
setup-tail)
    # #1202: the drives of 20/09 in miniature -- ESP, MSR, C: (NTFS 256M with
    # $3 MiB of data), Recovery (NTFS) to the very last usable sector; and a
    # target 2M smaller ("near"). 100 leaves C: room for the 64MiB tail; 170
    # does not (packed).
    fill=${3:-100}
    mkdir -p "$dir" && : > "$dir/devs" || exit 1
    src=$(mkimg src 400M "$dir") || exit 1
    sgdisk -n 1:2048:+64M -t 1:ef00 -c 1:"EFI system partition" \
           -n 2:0:+16M -t 2:0c01 -c 2:"Microsoft reserved partition" \
           -n 3:0:+256M -t 3:0700 -c 3:"Basic data partition" \
           -n 4:0:0 -t 4:2700 -c 4:"Recovery" -A 4:set:0 -A 4:set:63 "$src" > /dev/null || exit 1
    blockdev --rereadpt "$src"; udevadm settle 2>/dev/null; sleep 1
    mkfs.vfat -F 32 -s 1 -n EFI "${src}p1" > /dev/null || exit 1
    head -c 16777216 /dev/urandom > "${src}p2" || exit 1
    mkntfs -Q -q -L Windows "${src}p3" || exit 1
    mkntfs -Q -q -L Recovery "${src}p4" || exit 1
    put "${src}p1" vfat esp && put "${src}p4" ntfs-3g recovery || exit 1
    mkdir -p "$dir/m"; mount -t ntfs-3g "${src}p3" "$dir/m" && mkdir -p "$dir/m/data" \
        && head -c $((fill * 1048576)) /dev/urandom > "$dir/m/data/fill.bin" \
        && printf 'tail shift\n' > "$dir/m/data/hello.txt" && sync && umount "$dir/m" || exit 1
    mkimg near 398M "$dir" > /dev/null || exit 1
    ;;
setup-raw)
    # #2017: what a local clone copies raw -- 1 ESP FAT32 · 2 Linux ext4 (files) ·
    # 3 Recovery NTFS with its $MFTMirr zeroed (blkid still says ntfs; partclone and
    # ntfs-3g refuse it) · 4 a Linux partition of random bytes, last on the disk (no
    # filesystem; without #2017 the candidate that grows). Targets: same, big (+512M).
    mkdir -p "$dir" && : > "$dir/devs" || exit 1
    src=$(mkimg src 640M "$dir") || exit 1
    sgdisk -n 1:2048:+64M -t 1:ef00 -c 1:"EFI system partition" \
           -n 2:0:+256M -t 2:8300 -c 2:"linux data" \
           -n 3:0:+128M -t 3:2700 -c 3:"Recovery" \
           -n 4:0:+160M -t 4:8300 -c 4:"sealed" "$src" > /dev/null || exit 1
    blockdev --rereadpt "$src"; udevadm settle 2>/dev/null; sleep 1
    mkfs.vfat -F 32 -s 1 -n EFI "${src}p1" > /dev/null || exit 1
    mkfs.ext4 -q -L data "${src}p2" || exit 1
    # -p: the partition's own start in 'hidden sectors', as Windows writes it; a loop
    # device does not give mkntfs its geometry (0), and #2015 would rewrite it
    _s3=$(cat "/sys/class/block/${src##*/}p3/start") || exit 1
    mkntfs -Q -q -p "$_s3" -L Recovery "${src}p3" || exit 1
    put "${src}p1" vfat esp && put "${src}p2" ext4 data && put "${src}p3" ntfs-3g recovery || exit 1
    _m=$(od -An -t u8 -j 56 -N 8 "${src}p3" | tr -d ' '); _c=$(od -An -t u1 -j 13 -N 1 "${src}p3" | tr -d ' ')
    case "$_m:$_c" in *[!0-9:]*|:*|*:) echo "setup-raw: the NTFS boot sector did not read ($_m:$_c)" >&2; exit 1 ;; esac
    dd if=/dev/zero of="${src}p3" bs=$((_c * 512)) seek="$_m" count=1 conv=notrunc,fsync 2>/dev/null || exit 1
    head -c 167772160 /dev/urandom > "${src}p4" || exit 1
    sync
    mkimg same 640M "$dir" > /dev/null && mkimg big 1152M "$dir" > /dev/null || exit 1
    ;;
setup-esp)
    # direct send (#1574): one GPT disk, one FAT32 ESP with files and a boot
    # loader at a BOOTCA_PATHS path -- so boot_ca really mounts it and says so.
    mkdir -p "$dir" && : > "$dir/devs" || exit 1
    src=$(mkimg src 96M "$dir") || exit 1
    sgdisk -n 1:2048:+64M -t 1:ef00 -c 1:"EFI system partition" "$src" > /dev/null || exit 1
    blockdev --rereadpt "$src"; udevadm settle 2>/dev/null; sleep 1
    mkfs.vfat -F 32 -s 1 -n EFI "${src}p1" > /dev/null || exit 1
    put "${src}p1" vfat esp || exit 1
    mkdir -p "$dir/m"; mount -t vfat "${src}p1" "$dir/m" && mkdir -p "$dir/m/EFI/BOOT" \
        && head -c 65536 /dev/urandom > "$dir/m/EFI/BOOT/bootx64.efi" && sync && umount "$dir/m" || exit 1
    ;;
setup-lvm)
    # #5192: a Linux disk on LVM -- 1 ESP FAT32 32M · 2 /boot ext4 64M · 3 the PV (the rest of the disk), a VG with
    # root (ext4, 24M of random bytes and small files: the volume that grows), swap (mkswap, a fixed uuid) and data
    # (32M of random bytes, no filesystem: copied raw, by name). "snap" ($3) adds a snapshot of root, which the gate
    # refuses. Targets: same (the source's size) and big (+1.5G, past the 1GiB expand_last wants: the PV and root grow).
    vg=${LVM_VG:-lcvg5192}
    mkdir -p "$dir" && : > "$dir/devs" || exit 1
    src=$(mkimg src 640M "$dir") || exit 1
    sgdisk -n 1:2048:+32M -t 1:ef00 -c 1:"EFI system partition" -n 2:0:+64M -t 2:8300 -c 2:boot \
           -n 3:0:0 -t 3:8e00 -c 3:lvm "$src" > /dev/null || exit 1
    blockdev --rereadpt "$src"; udevadm settle 2>/dev/null; sleep 1
    mkfs.vfat -F 32 -s 1 -n EFI "${src}p1" > /dev/null || exit 1
    mkfs.ext4 -q -L boot "${src}p2" || exit 1
    pvcreate -ff -y "${src}p3" > /dev/null 2>&1 && vgcreate "$vg" "${src}p3" > /dev/null 2>&1 || exit 1
    lvcreate -y -n root -L 300M "$vg" > /dev/null 2>&1 && lvcreate -y -n swap -L 32M "$vg" > /dev/null 2>&1 \
        && lvcreate -y -n data -L 32M "$vg" > /dev/null 2>&1 || exit 1
    mkfs.ext4 -q -L root "/dev/$vg/root" || exit 1
    mkswap -U 11111111-2222-3333-4444-555555555555 "/dev/$vg/swap" > /dev/null || exit 1
    head -c 33554432 /dev/urandom > "/dev/$vg/data" || exit 1
    put "/dev/$vg/root" ext4 root || exit 1
    mount -t ext4 "/dev/$vg/root" "$dir/m" && mkdir -p "$dir/m/etc" \
        && printf 'PRETTY_NAME="Fixture Linux LVM"\n' > "$dir/m/etc/os-release" && umount "$dir/m" || exit 1
    [ "${3:-}" != snap ] || lvcreate -y -s -n rootsnap -L 16M "$vg/root" > /dev/null 2>&1 || exit 1
    vgchange -an "$vg" > /dev/null 2>&1 || exit 1
    sync
    mkimg same 640M "$dir" > /dev/null && mkimg big 2176M "$dir" > /dev/null || exit 1
    ;;
lvm-check)
    # $2 = disk (a /dev node), $3 = dir. What the copy's own VG holds, read the way stock LVM reads it: activated through
    # a filter that sees that disk's PV and nothing else (the source's VG has the same name and uuid), root mounted
    # read-only. "<what> <value>" per line; the VG is deactivated before the end.
    node=$2; dir=$3; vg=${LVM_VG:-lcvg5192}; mkdir -p "$dir/m"
    cfg="devices{filter=[\"a|^${node}p3\$|\",\"r|.*|\"]}"
    vgchange -ay --config "$cfg" "$vg" > /dev/null 2>&1 || { echo "activate-failed"; exit 1; }
    echo "vguuid $(vgs --noheadings -o vg_uuid --config "$cfg" "$vg" 2>/dev/null | tr -d ' ')"
    echo "lvs $(lvs --noheadings -o lv_name --config "$cfg" "$vg" 2>/dev/null | tr -d ' ' | sort | tr '\n' ',')"
    echo "rootsectors $(blockdev --getsz "/dev/$vg/root")"
    echo "datasha $(sha256sum < "/dev/$vg/data" | cut -c1-64)"
    echo "swapuuid $(blkid -o value -s UUID "/dev/$vg/swap")"
    if mount -t ext4 -o ro,noload "/dev/$vg/root" "$dir/m"; then
        echo "rootblocks $(stat -f -c %b "$dir/m")"
        (cd "$dir/m" && find data etc -type f 2>/dev/null | sort | while read -r _f; do echo "root $(sha256sum "$_f" | cut -c1-64) $_f"; done)
        umount "$dir/m"
    else echo "root-mount-failed"; fi
    vgchange -an --config "$cfg" "$vg" > /dev/null 2>&1 || echo "deactivate-failed"
    ;;
files)
    # $2 = disk, $3 = dir, $4 = the file partitions (idx:fs ..., the default
    # is the setup layout). "<idx> <sha256> <path>" for each of them.
    node=$2; dir=$3; mkdir -p "$dir/m"
    # #5548: the copy has just closed these disks, and udev may still be probing them (the teardown below says the same).
    # ntfs-3g opens its device exclusively: "Device or resource busy" for a moment is the probe, not a broken disk. Wait
    # for udev, then try again -- only on "busy", and a bounded 25 times (5s); every other failure, and a disk that stays
    # busy, is still said by name (`<idx> mount-failed`, and the mount's own words on stderr).
    udevadm settle -t 30 2>/dev/null
    # shellcheck disable=SC2086 # the list is split on purpose
    for _p in ${4:-1:vfat 3:ntfs-3g 4:ntfs-3g 5:ext4}; do
        _i=${_p%%:*}; _t=${_p#*:}; _o=ro; [ "$_t" = ext4 ] && _o=ro,noload
        _n=0
        until _e=$(mount -t "$_t" -o "$_o" "${node}p$_i" "$dir/m" 2>&1); do
            _n=$((_n + 1))
            case $_e in *[Bb]usy*) [ "$_n" -lt 25 ] && { sleep 0.2; continue; } ;; esac
            echo "$_i mount-failed"; echo "files: mount ${node}p$_i failed after $_n tries: $_e" >&2; continue 2
        done
        (cd "$dir/m" && find data etc -type f 2>/dev/null | sort | while read -r _f; do
            echo "$_i $(sha256sum "$_f" | cut -c1-64) $_f"; done)
        umount "$dir/m"
    done
    ;;
teardown)
    umount "$dir/m" 2>/dev/null
    # #1934: udev may still be probing the disks the copy just closed (the engine
    # test holds a lock that turns its re-read into change events) -- let it finish
    # first. Settle failing is not judged here: the umount below is the evidence.
    udevadm settle -t 30 2>/dev/null
    # #5192: this fixture's own device-mapper nodes -- its VG's (LVM_VG) and the engine's on its loops (isv-<s|t>-<loop>-N),
    # left by a cut run -- hold the loops. Nobody else's: the queue runs other suites on the same machine.
    _re="^(${LVM_VG:-lcvg5192}-"; [ -f "$dir/devs" ] && for _d in $(awk '{ print $2 }' "$dir/devs"); do _re="$_re|isv-[st]-${_d#/dev/}-"; done
    for _n in $(dmsetup ls 2>/dev/null | awk -v re="$_re)" '$1 ~ re { print $1 }'); do dmsetup remove --retry "$_n" 2>/dev/null; done
    [ -f "$dir/devs" ] && while read -r _n _d; do losetup -d "$_d" 2>/dev/null; done < "$dir/devs"
    # #1934: `losetup -d` is lazy -- a device someone still holds keeps its backing
    # file in the tmpfs open, and the umount fails EBUSY. That was `2>/dev/null`:
    # a 96M tmpfs left mounted per run, unseen (33 on the testrunner, 21/10).
    if mountpoint -q "$dir/full"; then
        _i=0
        until umount "$dir/full" 2>/dev/null; do
            _i=$((_i + 1))
            [ "$_i" -lt 50 ] || { echo "teardown: $dir/full still busy after 10s -- left mounted" >&2; exit 1; }
            sleep 0.2
        done
    fi
    rm -rf "$dir"
    ;;
*) echo "unknown command: $cmd" >&2; exit 2 ;;
esac
