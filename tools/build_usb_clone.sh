#!/usr/bin/env bash
#
# ImageSrv -- the clone stick (#1914): a hybrid disk image (IMG) to write to a
# USB stick with Rufus in DD mode ("DD Image") -- or dd on Linux. balenaEtcher
# failed in the field (the college, 21/10, #1937): not recommended. The machine boots it
# straight to the cloner GUI's local clone screen -- disk to disk, no server.
#
#   sudo tools/build_usb_clone.sh --out DIR [--initrd FILE] [--publish DATA_DIR]
#                                 [--skip-apt] [--no-bios] [--survey]
#                                 [--server-iso FILE [--lab-iso]]
#
# What is in it (an MBR disk, two FAT partitions, nothing that needs a loop
# device -- every step writes into a file, never a disk):
#   1  IMGSRV_USB  (FAT32, active)  /EFI/BOOT/BOOTX64.EFI = shim, grubx64.efi,
#      mmx64.efi; /EFI/debian/grub.cfg (+ /EFI/BOOT, /boot/grub copies);
#      /imagesrv/a/{vmlinuz,initrd.img,slot.json} and an empty /imagesrv/b -- two software
#      slots (#2219, tools/usb/slots.sh); /imagesrv/slot.cfg and slot.sys, one sector each,
#      say which slot boots, and the server updates the stick by writing the other slot and
#      then that sector; /imagesrv-usb.json ("format": 2, where the pointers' sectors are)
#   2  IMGSRV_DATA (FAT)            settings.json and reports/ -- written by
#      the agent on the stick (usbclone.sh); empty at build time
#   3  IMAGESRV_INSTALL (iso9660, type 83) -- only with --server-iso (#2062): the
#      server's install ISO, byte for byte. The settings' "התקן שרת" mounts it
#      read-only and runs the live installer from the stick's own initramfs, which
#      is then built with --installer too. No internet at install time (Nadav 12/11).
#      The ISO must be this release's (tools/usb/install-part.sh); partitions 1 and 2
#      do not move, and the boot path does not read partition 3.
#
# Legacy BIOS (#2186): GRUB i386-pc -- boot.img in the MBR's code bytes (0..439,
# the partition table untouched) and core.img in sectors 1..2047, before
# partition 1, both patched here the way grub-bios-setup (--no-rs-codes) patches
# them. core.img finds IMGSRV_USB by its label and reads the UEFI grub.cfg itself
# (tools/usb/grub-bios.cfg): one kernel line for both. Built with USB_BIOS_LOADER=grub.
# The default is syslinux WITHOUT --stupid: measured in QEMU/SeaBIOS over usb-storage
# (#2186, 25/10) 8-10s to the kernel, against 19-29s for GRUB and >400s for --stupid
# (one sector per BIOS call, #2010). In the field (HP 8100, 25/10) it booted in IDE and
# AHCI. GRUB stays for a BIOS that hangs after the syslinux banner (HP 8000 + AHCI, #2010).
#
# The boot chain is the PXE one (deploy/setup-boot-server.sh): shim-signed and
# grub-efi-amd64-signed from Debian, the same packages -- grubx64.efi.signed
# (the disk build) where PXE takes grubnetx64.efi.signed (the network build).
# The kernel is the host's newest non-cloud Debian kernel (signed), and the
# initramfs is built against it (build_initramfs.sh --with-gui), as
# boot-payload-build.sh does. Secure Boot on or off: shim verifies GRUB, GRUB
# verifies the kernel through shim; the initramfs is not signed and need not be.
#
# The kernel line is tools/usb/{grub,syslinux}.cfg.in: imagesrv.mode=usbclone
# and nothing else of ours (principle 2). tests/test_usb_clone.py guards it.
#
# --survey (#1914/#1921, Nadav 20/10): the survey stick -- the same image plus
# the marker /imagesrv/survey on IMGSRV_USB (agent/lib/usb/usbsurvey.sh reads it;
# the kernel line does not change, principle 2), IMGSRV_DATA of 128 MiB with
# survey/, and the name imagesrv-usb-survey-<version>.img. It keeps every
# disk's SMART (no serial), so it is never --publish'ed as the console's download.
#
# Output: $OUT/imagesrv-usb-<version>.img, .img.sha256 ("<sha>  <name>"), and
# imagesrv-usb.json. --publish DATA_DIR also puts the three in
# DATA_DIR/usb/ under fixed names, where the console's download reads them
# (server/console/usb.py) -- each written to .new first, renamed together --
# and the stick's software by itself in DATA_DIR/usb/slot/ (vmlinuz, initrd.img,
# slot.json): what the server writes to a stick it updates (#2219, server/usbstick/update.py).

set -euo pipefail

say() { printf 'build_usb_clone: %s\n' "$*" >&2; }
die() { say "$*"; exit 1; }

REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=""; INITRD=""; PUBLISH=""; SKIP_APT=(); BIOS=1; SURVEY=0; SERVER_ISO=""; LAB_ISO=0; INSTALLER=()
MODULES_DIR="${IMAGESRV_MODULES_DIR:-/lib/modules}"
KERNEL_DIR="${IMAGESRV_KERNEL_DIR:-/boot}"
SHIM="${USB_SHIM:-/usr/lib/shim/shimx64.efi.signed}"
MOKMGR="${USB_MOKMGR:-/usr/lib/shim/mmx64.efi.signed}"
GRUB="${USB_GRUB:-/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed}"
GRUB_PC="${USB_GRUB_PC_DIR:-/usr/lib/grub/i386-pc}"
BIOS_LOADER="${USB_BIOS_LOADER:-syslinux}"   # #2186: syslinux (fastest, measured), or grub for a BIOS syslinux hangs on
SYSLINUX_MBR="${USB_SYSLINUX_MBR:-/usr/lib/syslinux/mbr/mbr.bin}"
# #2010 (the field, 22/10: an HP 8000 in AHCI hung after "SYSLINUX 6.04 EDD", the same stick
# booted in IDE): --stupid = one sector per BIOS read. It was the default until #2186 (25/10):
# never shown to cure the hang, and slow. USB_SYSLINUX_OPTS=--stupid still builds it, to measure.
SYSLINUX_OPTS="${USB_SYSLINUX_OPTS-}"
LABEL=IMGSRV_USB
DATA_LABEL=IMGSRV_DATA
DATA_MB=32
USB_FORMAT=2   # #2219: two software slots and one-sector pointers (tools/usb/slots.sh)

while [[ $# -gt 0 ]]; do
    case "$1" in
        --out)      OUT="${2:?}"; shift 2 ;;
        --initrd)   INITRD="${2:?}"; shift 2 ;;
        --publish)  PUBLISH="${2:?}"; shift 2 ;;
        --skip-apt) SKIP_APT=(--skip-apt); shift ;;
        --no-bios)  BIOS=0; shift ;;
        --survey)   SURVEY=1; shift ;;
        --server-iso) SERVER_ISO="${2:?}"; shift 2 ;;
        --lab-iso)  LAB_ISO=1; shift ;;
        *) die "unknown option: $1" ;;
    esac
done
[[ -n "$OUT" ]] || die "--out DIR is required"
[[ "$SURVEY" == 0 || -z "$PUBLISH" ]] || die "--survey is never published: the console's download is the regular stick"
[[ "$SURVEY" == 0 ]] || DATA_MB=128
[[ "$SURVEY" == 0 || -z "$SERVER_ISO" ]] || die "--survey takes no --server-iso: the survey stick only reads disks"
[[ "$LAB_ISO" == 0 || -n "$SERVER_ISO" ]] || die "--lab-iso needs --server-iso"
[[ "$LAB_ISO" == 0 || -z "$PUBLISH" ]] || die "--lab-iso is never published: the console's download is a release stick"

for tool in mformat mcopy mmd mdir mtype sfdisk dd od sha256sum python3 git cpio gzip zstd stat truncate; do
    command -v "$tool" >/dev/null || die "missing $tool (apt install mtools fdisk coreutils python3 git)"
done
for f in "$SHIM" "$GRUB"; do
    [[ -s "$f" ]] || die "missing $f -- apt install shim-signed grub-efi-amd64-signed (the PXE boot chain's packages)"
done
if [[ "$BIOS" == 1 && "$BIOS_LOADER" == grub ]]; then
    command -v grub-mkimage >/dev/null || die "missing grub-mkimage (apt install grub-common grub-pc-bin), or --no-bios for UEFI only"
    for f in boot.img diskboot.img moddep.lst; do
        [[ -s "$GRUB_PC/$f" ]] || die "missing $GRUB_PC/$f (apt install grub-pc-bin), or --no-bios for UEFI only"
    done
elif [[ "$BIOS" == 1 && "$BIOS_LOADER" == syslinux ]]; then
    command -v syslinux >/dev/null || die "missing syslinux (apt install syslinux syslinux-common), or --no-bios for UEFI only"
    [[ -s "$SYSLINUX_MBR" ]] || die "missing $SYSLINUX_MBR (apt install syslinux-common), or --no-bios for UEFI only"
elif [[ "$BIOS" == 1 ]]; then
    die "USB_BIOS_LOADER is grub or syslinux, not '$BIOS_LOADER'"
fi

# --- version, kernel ---------------------------------------------------------------
VERSION=$(git -C "$REPO" describe --tags --always --dirty) || die "git describe failed in $REPO"
[[ "$VERSION" =~ ^[A-Za-z0-9._+-]+$ ]] || die "version is not a plain tag: '$VERSION'"
EPOCH=$(git -C "$REPO" log -1 --format=%ct) || die "git log failed in $REPO"
KVER=$(find "$MODULES_DIR" -mindepth 1 -maxdepth 1 -printf '%f\n' | awk '$0 !~ /cloud/' | sort -V | tail -n1)
[[ -n "$KVER" ]] || die "no non-cloud kernel in $MODULES_DIR (apt install linux-image-amd64)"
VMLINUZ="$KERNEL_DIR/vmlinuz-$KVER"
[[ -s "$VMLINUZ" ]] || die "missing $VMLINUZ"
say "version $VERSION, kernel $KVER"

install -d "$OUT"; OUT=$(cd "$OUT" && pwd)
WORK="$OUT/work"; rm -rf "$WORK"; install -d "$WORK"
ISO_SECT=0; INSTALL_JSON=null
# shellcheck source=tools/usb/slots.sh
source "$REPO/tools/usb/slots.sh"   # #2219: the two software slots and their pointers
if [[ -n "$SERVER_ISO" ]]; then   # #2062: partition 3, and the live installer in the initramfs
    # shellcheck source=tools/usb/install-part.sh
    source "$REPO/tools/usb/install-part.sh"
    usb_iso_check "$SERVER_ISO" "$VERSION" "$LAB_ISO"; INSTALLER=(--installer)
    INSTALL_JSON=$(printf '{"iso": "%s", "iso_sha256": "%s", "tag": "%s", "label": "%s", "bytes": %s, "release": %s}' \
        "$(basename "$SERVER_ISO")" "$ISO_SHA" "$ISO_TAG" "$INSTALL_LABEL" "$ISO_BYTES" "$([[ "$ISO_TAG" == "$VERSION" ]] && echo true || echo false)")
fi

# --- the initramfs --------------------------------------------------------------------
if [[ -z "$INITRD" ]]; then
    [[ "$(id -u)" -eq 0 ]] || die "building the initramfs needs root (or pass --initrd FILE)"
    INITRD="$WORK/initrd.img"
    say "building the GUI initramfs (build_initramfs.sh --with-gui ${INSTALLER[*]}) -- log: $WORK/initramfs.log"
    # #1937: + the old ATI/AMD (R600..Evergreen) microcode -- an HP 6005 had no screen without it
    bash "$REPO/tools/build_initramfs.sh" "${SKIP_APT[@]}" "${INSTALLER[@]}" --with-gui --radeon-legacy-firmware --tools-all --kernel-version "$KVER" \
        --source-date-epoch "$EPOCH" --version "$VERSION" --output "$INITRD" > "$WORK/initramfs.log" 2>&1 \
        || { tail -n 30 "$WORK/initramfs.log" >&2; die "build_initramfs.sh failed"; }
fi
[[ -s "$INITRD" ]] || die "the initramfs is missing or empty: $INITRD"
bash "$REPO/tools/iso/initrd-lab-gate.sh" "$INITRD" >/dev/null \
    || die "initrd contains lab access (overlay/site hook/SSH) or could not be inspected; a USB image must be built from a clean environment (IMAGESRV_EXTRA_OVERLAY unset)"
# its modules must be this kernel's -- another kernel's modules do not load, and
# that looks like "no disks" on the machine (build-iso.sh, the same check)
ikver=$( (zstd -dc "$INITRD" 2>/dev/null || gzip -dc "$INITRD" 2>/dev/null || cat "$INITRD") \
    | cpio -t 2>/dev/null | grep -m1 -o '^lib/modules/[^/]*' | cut -d/ -f3 || true)
[[ "$ikver" == "$KVER" ]] || die "the initramfs modules are for '${ikver:-none found}', the kernel is $KVER"
[[ -z "$SERVER_ISO" ]] || usb_iso_initrd_check "$INITRD"
# #3077: the packages the stick ships (name, version, license ids), written by build_initramfs.sh
# into the initrd beside the licences. An initrd without it is one that never passed the non-free
# gate -- the stick is not built from it.
source "$REPO/tools/initramfs-format.sh"
PKGLIST="$WORK/packages.tsv"
initramfs_decompress "$INITRD" | cpio -i --to-stdout '*usr/share/doc/licenses/packages.tsv' > "$PKGLIST" 2>/dev/null || true
[[ -s "$PKGLIST" ]] && grep -q $'^firmware-' "$PKGLIST" || die "the initramfs has no package list (usr/share/doc/licenses/packages.tsv) with its firmware: rebuild it with a build_initramfs.sh that has the #3077 gate"

# --- the boot partition (a FAT32 image in a file) ------------------------------------------
STAGE="$WORK/esp"; install -d "$STAGE"
sed "s/@VERSION@/$VERSION/g" "$REPO/tools/usb/grub.cfg.in" > "$STAGE/grub.cfg"
sed "s/@VERSION@/$VERSION/g" "$REPO/tools/usb/syslinux.cfg.in" > "$STAGE/syslinux.cfg"
# shellcheck disable=SC2016  # $slot is GRUB's variable: it must reach grub.cfg as written
grep -q '^ *linux /imagesrv/\$slot/vmlinuz imagesrv.mode=usbclone ' "$STAGE/grub.cfg" || die "grub.cfg has no usbclone kernel line"
grep -q '^source /imagesrv/slot.cfg$' "$STAGE/grub.cfg" || die "grub.cfg does not read the slot pointer"
if grep -hv '^ *#' "$STAGE/grub.cfg" "$STAGE/syslinux.cfg" | grep -q 'imagesrv\.server'; then die "imagesrv.server on the stick's kernel line"; fi
python3 - "$STAGE/imagesrv-usb.json" "$VERSION" "$KVER" "$EPOCH" "$(sha256sum "$INITRD" | cut -d' ' -f1)" "$SURVEY" "$INSTALL_JSON" "$USB_FORMAT" <<'PY'
import json, sys
out, ver, kver, epoch, isha, survey, install, fmt = sys.argv[1:9]
json.dump({"product": "ImageSrv USB", "version": ver, "kernel": kver, "source_date_epoch": int(epoch),
           "initrd_sha256": isha, "label": "IMGSRV_USB", "data_label": "IMGSRV_DATA", "survey": survey == "1",
           "install": json.loads(install),   # #2062: the server ISO on partition 3, or null
           # #2219: "version" is what the stick was built with; what it boots now is slot.json of the
           # slot the pointers name. "pointers" (each one's sector in this partition) is added below,
           # once they are in the partition.
           "format": int(fmt)},
          open(out, "w", encoding="utf-8"), indent=1)
PY
for loader in grub syslinux; do usb_pointer "$loader" a "$STAGE/slot.$loader"; done
usb_slot_json "$STAGE/slot.json" a "$VERSION" "$VMLINUZ" "$INITRD"

# #2219: room for two slots, each 15% larger than today's software, + the loaders + 16 MiB (the FATs, the configs)
slot=$(( $(stat -c %s "$VMLINUZ") + $(stat -c %s "$INITRD") ))
ESP_MB=$(( (2 * slot * 115 / 100 + $(stat -c %s "$SHIM") + $(stat -c %s "$GRUB")) / 1048576 + 16 ))
(( ESP_MB >= 64 )) || ESP_MB=64
ESP_SECT=$(( ESP_MB * 2048 )); ESP_START=2048
DATA_START=$(( ESP_START + ESP_SECT )); DATA_SECT=$(( DATA_MB * 2048 ))
INST_START=$(( DATA_START + DATA_SECT ))   # #2062: after the two that every boot reads; 0 sectors without --server-iso
TOTAL_SECT=$(( INST_START + ISO_SECT + 2048 ))
say "partition 1 $LABEL ${ESP_MB}MiB, partition 2 $DATA_LABEL ${DATA_MB}MiB${SERVER_ISO:+, partition 3 $INSTALL_LABEL $(( ISO_SECT / 2048 ))MiB (server $ISO_TAG)}"
# #3050 (Nadav 12/11): a Release takes 2 GiB (2147483648) a file, and the release chain attaches this image. Past 1.9 GB
# the build says so by name and stops, instead of the release finding out at the attach step after the whole gate passed.
# A lab stick is never attached, so for it this is a warning. IMAGESRV_USB_MAX_BYTES is for the test (USB_* is stripped there).
SIZE_LIMIT="${IMAGESRV_USB_MAX_BYTES:-1900000000}"
IMG_BYTES=$(( TOTAL_SECT * 512 ))
say "usb-size: $IMG_BYTES bytes (limit $SIZE_LIMIT)"
if (( IMG_BYTES > SIZE_LIMIT )); then
    if [[ "$LAB_ISO" == 1 ]]; then say "WARNING: usb-size: over the $SIZE_LIMIT limit by $(( IMG_BYTES - SIZE_LIMIT )) bytes; a lab stick is never attached to a Release"
    else die "usb-size: OVER the limit: $IMG_BYTES bytes, limit $SIZE_LIMIT (#3050). A Release file is capped at 2147483648: compress the image (publish the raw image's sha256 too) or take from the ISO what the stick never reads"; fi
fi

ESP="$WORK/esp.img"; DATA="$WORK/data.img"
truncate -s $(( ESP_SECT * 512 )) "$ESP"
# -H: hidden sectors = the partition's start; syslinux's boot sector reads it
mformat -i "$ESP" -F -c 1 -v "$LABEL" -N 19140001 -H "$ESP_START" -T "$ESP_SECT" -h 64 -s 32 :: \
    || die "mformat of the boot partition failed"
mmd -i "$ESP" ::/EFI ::/EFI/BOOT ::/EFI/debian ::/boot ::/boot/grub ::/imagesrv ::/imagesrv/a ::/imagesrv/b
# the pointers first, and where each one's sector is: what the server reads before it rewrites it
mcopy -i "$ESP" "$STAGE/slot.grub" ::/imagesrv/slot.cfg
POINTERS="\"grub\": {\"path\": \"imagesrv/slot.cfg\", \"sector\": $(usb_pointer_sector "$ESP" "$STAGE/slot.grub")}"
if [[ "$BIOS" == 1 && "$BIOS_LOADER" == syslinux ]]; then
    mcopy -i "$ESP" "$STAGE/slot.syslinux" ::/imagesrv/slot.sys
    POINTERS+=", \"syslinux\": {\"path\": \"imagesrv/slot.sys\", \"sector\": $(usb_pointer_sector "$ESP" "$STAGE/slot.syslinux")}"
fi
python3 - "$STAGE/imagesrv-usb.json" "{$POINTERS}" <<'PY'
import json, sys
out, pointers = sys.argv[1:3]
doc = json.load(open(out, encoding="utf-8"))
doc["pointers"] = json.loads(pointers)
json.dump(doc, open(out, "w", encoding="utf-8"), indent=1)
PY
mcopy -i "$ESP" "$SHIM" ::/EFI/BOOT/BOOTX64.EFI
mcopy -i "$ESP" "$GRUB" ::/EFI/BOOT/grubx64.efi
if [[ -s "$MOKMGR" ]]; then mcopy -i "$ESP" "$MOKMGR" ::/EFI/BOOT/mmx64.efi
else say "WARNING: no $MOKMGR -- MokManager not on the stick (only needed to enrol a key by hand)"; fi
for d in EFI/debian EFI/BOOT boot/grub; do mcopy -i "$ESP" "$STAGE/grub.cfg" "::/$d/grub.cfg"; done
mcopy -i "$ESP" "$VMLINUZ" ::/imagesrv/a/vmlinuz
mcopy -i "$ESP" "$INITRD" ::/imagesrv/a/initrd.img
mcopy -i "$ESP" "$STAGE/slot.json" ::/imagesrv/a/slot.json
mcopy -i "$ESP" "$STAGE/imagesrv-usb.json" ::/imagesrv-usb.json
if [[ "$SURVEY" == 1 ]]; then   # the marker usbsurvey.sh looks for
    printf 'ImageSrv USB survey stick (#1921): each disk SMART is kept on IMGSRV_DATA/survey, no serial.\r\n' > "$STAGE/survey"
    mcopy -i "$ESP" "$STAGE/survey" ::/imagesrv/survey
fi
if [[ "$BIOS" == 1 && "$BIOS_LOADER" == syslinux ]]; then
    mmd -i "$ESP" ::/syslinux
    mcopy -i "$ESP" "$STAGE/syslinux.cfg" ::/syslinux/syslinux.cfg
    # shellcheck disable=SC2086  # SYSLINUX_OPTS: zero or more flags, word-split on purpose
    syslinux --install $SYSLINUX_OPTS --directory /syslinux "$ESP" || die "syslinux --install failed"
fi

truncate -s $(( DATA_SECT * 512 )) "$DATA"
mformat -i "$DATA" -v "$DATA_LABEL" -N 19140002 -H "$DATA_START" -T "$DATA_SECT" -h 64 -s 32 :: \
    || die "mformat of the data partition failed"
mmd -i "$DATA" ::/reports
[[ "$SURVEY" == 0 ]] || mmd -i "$DATA" ::/survey
printf 'ImageSrv USB %s -- settings.json and reports/ are written here by the machine.\r\n%s\r\n' "$VERSION" \
    'To write a new version: Rufus, "DD Image" mode (balenaEtcher failed in the field, #1937). It erases the whole stick.' > "$STAGE/README.txt"
mcopy -i "$DATA" "$STAGE/README.txt" ::/README.txt

# --- the disk ------------------------------------------------------------------------------------
NAME="imagesrv-usb-$VERSION.img"; [[ "$SURVEY" == 0 ]] || NAME="imagesrv-usb-survey-$VERSION.img"; IMG="$OUT/$NAME"
rm -f "$IMG"; truncate -s $(( TOTAL_SECT * 512 )) "$IMG"
P3=""; [[ -z "$SERVER_ISO" ]] || P3=$'\n'"start=$INST_START, size=$ISO_SECT, type=83"   # no line at all without it: the script sfdisk reads is today's
sfdisk --no-reread --no-tell-kernel "$IMG" > "$WORK/sfdisk.log" 2>&1 <<EOF || { cat "$WORK/sfdisk.log" >&2; die "sfdisk failed"; }
label: dos
label-id: 0x19141914
unit: sectors

start=$ESP_START, size=$ESP_SECT, type=c, bootable
start=$DATA_START, size=$DATA_SECT, type=c$P3
EOF
dd if="$ESP" of="$IMG" bs=512 seek="$ESP_START" conv=notrunc,sparse status=none
dd if="$DATA" of="$IMG" bs=512 seek="$DATA_START" conv=notrunc,sparse status=none
[[ -z "$SERVER_ISO" ]] || dd if="$SERVER_ISO" of="$IMG" bs=1M seek=$(( INST_START / 2048 )) conv=notrunc,sparse status=none
if [[ "$BIOS" == 1 && "$BIOS_LOADER" == syslinux ]]; then
    dd if="$SYSLINUX_MBR" of="$IMG" bs=440 count=1 conv=notrunc status=none
elif [[ "$BIOS" == 1 ]]; then
    # #2186: what grub-bios-setup --no-rs-codes writes (grub util/setup.c), but into the file --
    # that tool opens the host's own disk to guess a root device, and needs root for it
    CORE="$WORK/core.img"
    grub-mkimage -O i386-pc -d "$GRUB_PC" -o "$CORE" -p /boot/grub -c "$REPO/tools/usb/grub-bios.cfg" \
        biosdisk part_msdos fat normal linux search configfile echo || die "grub-mkimage (i386-pc) failed"
    nsec=$(( ($(stat -c %s "$CORE") + 511) / 512 ))
    (( nsec >= 2 && nsec < ESP_START )) || die "core.img is $nsec sectors: it must fit in sectors 1..$(( ESP_START - 1 ))"
    truncate -s $(( nsec * 512 )) "$CORE"
    # shellcheck disable=SC2059  # $2 is the bytes, as printf escapes
    put() { printf "$2" | dd of="$3" bs=1 seek="$1" conv=notrunc status=none; }
    # diskboot's blocklist, the end of core's first sector: the rest is nsec-1 sectors from LBA 2
    put 508 "$(printf '\\%03o\\%03o' $(( (nsec - 1) & 255 )) $(( (nsec - 1) >> 8 )))" "$CORE"
    dd if="$CORE" of="$IMG" bs=512 seek=1 conv=notrunc status=none
    # boot.img's jump (0..2) and code (90..439); 3..89 (a BPB) and 440.. (the disk id and the
    # partition table sfdisk wrote) stay as they are
    dd if="$GRUB_PC/boot.img" of="$IMG" bs=1 count=3 conv=notrunc status=none
    dd if="$GRUB_PC/boot.img" of="$IMG" bs=1 skip=90 seek=90 count=350 conv=notrunc status=none
    put 92 '\001\0\0\0\0\0\0\0' "$IMG"   # the kernel sector: core.img at LBA 1
    put 100 '\377' "$IMG"                # boot drive 0xff: the one the BIOS booted from (DL)
    put 102 '\220\220' "$IMG"            # nop the jump over the drive check (no --allow-floppy)
fi

# --- read back from the image itself (principle 5: evidence, not exit codes) ------------
if [[ "$BIOS" == 1 && "$BIOS_LOADER" == grub ]]; then
    patched="$(od -A n -t x1 -j 92 -N 9 "$IMG" | tr -d ' \n')|$(od -A n -t x1 -j 102 -N 2 "$IMG" | tr -d ' \n')"
    [[ "$patched" == "0100000000000000ff|9090" ]] || die "the GRUB MBR does not read back: $patched"
    cmp -s <(dd if="$IMG" bs=1 skip=104 count=336 status=none) <(dd if="$GRUB_PC/boot.img" bs=1 skip=104 count=336 status=none) \
        || die "boot.img's code is not in the MBR"
    cmp -s <(dd if="$IMG" bs=512 skip=1 count="$nsec" status=none) "$CORE" || die "core.img is not in sectors 1..$nsec"
fi
layout=$(sfdisk -d "$IMG")
grep -q "^label-id: 0x19141914$" <<<"$layout" || die "the disk id is not as written: $layout"
grep -q "start= *$ESP_START, size= *$ESP_SECT, type=c, bootable" <<<"$layout" || die "partition 1 not as written: $layout"
grep -q "start= *$DATA_START, size= *$DATA_SECT, type=c" <<<"$layout" || die "partition 2 not as written: $layout"
if [[ -n "$SERVER_ISO" ]]; then
    grep -q "start= *$INST_START, size= *$ISO_SECT, type=83" <<<"$layout" || die "partition 3 not as written: $layout"
    usb_iso_readback "$IMG" "$INST_START" "$SERVER_ISO"
elif [[ "$(grep -c "start=" <<<"$layout")" != 2 ]]; then die "a third partition on a stick built without --server-iso: $layout"; fi
listing=$(mdir -i "$IMG@@$(( ESP_START * 512 ))" -b ::/EFI/BOOT) || die "the boot partition does not read back"
for f in BOOTX64.EFI grubx64.efi grub.cfg; do grep -qi "/$f\$" <<<"$listing" || die "$f missing from /EFI/BOOT"; done
cmp -s <(mtype -i "$IMG@@$(( ESP_START * 512 ))" ::/EFI/BOOT/BOOTX64.EFI) "$SHIM" || die "shim in the image differs from $SHIM"
# #2219: each pointer is, in the disk image, at the sector the manifest says -- and slot a is whole
manifest=$(mtype -i "$IMG@@$(( ESP_START * 512 ))" ::/imagesrv-usb.json) || die "imagesrv-usb.json does not read back"
for loader in grub syslinux; do
    sector=$(python3 -c 'import json, sys; print(json.loads(sys.argv[1])["pointers"].get(sys.argv[2], {}).get("sector", ""))' "$manifest" "$loader") \
        || die "the manifest in the image has no pointers"
    [[ -z "$sector" ]] || usb_pointer_readback "$IMG" "$ESP_START" "$sector" "$STAGE/slot.$loader"
done
[[ "$manifest" == *'"grub"'* ]] || die "the manifest in the image does not name the GRUB pointer"
cmp -s <(mtype -i "$IMG@@$(( ESP_START * 512 ))" ::/imagesrv/a/initrd.img) "$INITRD" || die "the initramfs in slot a differs from $INITRD"
cmp -s <(mtype -i "$IMG@@$(( ESP_START * 512 ))" ::/imagesrv/a/slot.json) "$STAGE/slot.json" || die "slot.json in the image differs"
mdir -i "$IMG@@$(( DATA_START * 512 ))" ::/ > /dev/null || die "the data partition does not read back"
# the survey marker: on the survey stick, and only there (the regular stick keeps nothing about disks)
if mtype -i "$IMG@@$(( ESP_START * 512 ))" ::/imagesrv/survey > /dev/null 2>&1; then got_mark=1; else got_mark=0; fi
[[ "$got_mark" == "$SURVEY" ]] || die "survey marker on the stick: $got_mark, wanted $SURVEY"

SHA=$(sha256sum "$IMG" | cut -d' ' -f1)
printf '%s  %s\n' "$SHA" "$NAME" > "$IMG.sha256"
python3 - "$OUT/imagesrv-usb.json" "$STAGE/imagesrv-usb.json" "$NAME" "$SHA" "$(stat -c %s "$IMG")" "$BIOS" <<'PY'
import json, sys, time
out, inner, name, sha, size, bios = sys.argv[1:7]
d = json.load(open(inner, encoding="utf-8"))
d.update({"file": name, "sha256": sha, "size": int(size), "bios": bios == "1",
          "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
json.dump(d, open(out, "w", encoding="utf-8"), indent=1)
PY
cp "$PKGLIST" "${IMG%.img}-packages.tsv"   # #3077: shipped beside the image (attach it to the Release)
say "ready: $IMG ($(( $(stat -c %s "$IMG") / 1048576 )) MiB)"
cat "$IMG.sha256"

if [[ -n "$PUBLISH" ]]; then
    dst="$PUBLISH/usb"; install -d "$dst"
    cp "$IMG" "$dst/imagesrv-usb.img.new"
    cp "$IMG.sha256" "$dst/imagesrv-usb.img.sha256.new"
    cp "$OUT/imagesrv-usb.json" "$dst/imagesrv-usb.json.new"
    got=$(sha256sum "$dst/imagesrv-usb.img.new" | cut -d' ' -f1)
    [[ "$got" == "$SHA" ]] || die "the copy in $dst does not match ($got != $SHA)"
    mv -f "$dst/imagesrv-usb.img.new" "$dst/imagesrv-usb.img"
    mv -f "$dst/imagesrv-usb.img.sha256.new" "$dst/imagesrv-usb.img.sha256"
    mv -f "$dst/imagesrv-usb.json.new" "$dst/imagesrv-usb.json"
    # #2219: slot.json leaves first and comes back last -- without it the server offers no update
    install -d "$dst/slot"; rm -f "$dst/slot/slot.json"
    cp "$VMLINUZ" "$dst/slot/vmlinuz.new"; cp "$INITRD" "$dst/slot/initrd.img.new"
    mv -f "$dst/slot/vmlinuz.new" "$dst/slot/vmlinuz"; mv -f "$dst/slot/initrd.img.new" "$dst/slot/initrd.img"
    { cmp -s "$dst/slot/vmlinuz" "$VMLINUZ" && cmp -s "$dst/slot/initrd.img" "$INITRD"; } || die "the software copy in $dst/slot does not match"
    cp "$STAGE/slot.json" "$dst/slot/slot.json.new"; mv -f "$dst/slot/slot.json.new" "$dst/slot/slot.json"
    say "published to $dst (the console's download)"
fi
rm -rf "$WORK"
