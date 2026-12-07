# shellcheck shell=bash
# ImageSrv -- the stick's two software slots and their one-sector pointers (#2219).
# Sourced by tools/build_usb_clone.sh (say/die are its own).
#
# "Update the stick from the server" must never leave a stick that does not boot, and FAT has
# no atomic replace: a rename over the kernel is several sector writes (the directory entry,
# the FAT), and a stick pulled between them has neither the old kernel nor the new one. So the
# software sits in two slots, /imagesrv/a and /imagesrv/b (vmlinuz, initrd.img, slot.json),
# and the boot loaders read which one from a pointer file of EXACTLY ONE SECTOR:
#
#   /imagesrv/slot.cfg   "set slot=a"                  -- grub.cfg does `source` on it
#   /imagesrv/slot.sys   "KERNEL /imagesrv/a/vmlinuz"  -- syslinux.cfg does INCLUDE on it,
#                        "INITRD /imagesrv/a/initrd.img"   inside its one LABEL
#
# The server writes the slot that is NOT booted, reads it back, and only then rewrites the
# pointer's sector in place (server/usbstick/update.py) -- a sector is written whole or not at
# all, and no FAT or directory sector changes. The build records where each pointer's sector is
# (relative to the partition) in imagesrv-usb.json; the server reads that sector and refuses
# unless it is, byte for byte, a pointer.
#
# The bytes of a pointer are defined twice on purpose -- here and in server/usbstick/slots.py
# (the build host need not be able to import the server) -- and
# tests/test_usb_slots_build_2219.py fails when the two differ.

usb_pointer() {   # $1 = grub|syslinux, $2 = a|b, $3 = the file to write: one sector
    python3 - "$1" "$2" "$3" <<'PY' || die "the $1 slot pointer could not be written"
import sys
loader, slot, out = sys.argv[1:4]
assert loader in ("grub", "syslinux") and slot in ("a", "b"), (loader, slot)
head = {"grub": f"set slot={slot}\n",
        "syslinux": f"KERNEL /imagesrv/{slot}/vmlinuz\nINITRD /imagesrv/{slot}/initrd.img\n"}[loader]
head += f"# imagesrv-slot-pointer {loader} -- one sector, rewritten in place (#2219)\n"
data = (head + "\n" * (512 - len(head))).encode("ascii")
assert len(data) == 512, len(data)
open(out, "wb").write(data)
PY
}

usb_pointer_sector() {   # $1 = the partition's image, $2 = the pointer file -> its sector in the partition
    python3 - "$1" "$2" <<'PY' || die "the slot pointer $(basename "$2") is not at exactly one sector of the boot partition"
import sys
image, pointer = sys.argv[1:3]
needle = open(pointer, "rb").read()
data = open(image, "rb").read()
at = data.find(needle)
if len(needle) != 512 or at < 0 or at % 512 or data.find(needle, at + 1) >= 0:
    sys.exit(f"pointer found at byte {at}, {len(needle)} bytes: wanted once, on a sector boundary")
print(at // 512)
PY
}

usb_slot_json() {   # $1 = out, $2 = a|b, $3 = version, $4 = vmlinuz, $5 = initrd
    python3 - "$@" <<'PY' || die "slot.json could not be written"
import hashlib, json, os, sys
out, slot, version, vmlinuz, initrd = sys.argv[1:6]
def one(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return {"sha256": h.hexdigest(), "bytes": os.path.getsize(path)}
# the very bytes server/usbstick/slots.py Slot.document() writes and reads back
doc = {"slot": slot, "version": version, "seq": 1,
       "files": {"vmlinuz": one(vmlinuz), "initrd.img": one(initrd)}}
open(out, "wb").write(json.dumps(doc, indent=1, sort_keys=True).encode("utf-8") + b"\n")
PY
}

usb_pointer_readback() {   # $1 = the disk image, $2 = the partition's first sector, $3 = the pointer's sector, $4 = the pointer file
    cmp -s <(dd if="$1" bs=512 skip=$(( $2 + $3 )) count=1 status=none) "$4" \
        || die "sector $3 of the boot partition is not the slot pointer $(basename "$4")"
}
