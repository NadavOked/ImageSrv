#!/usr/bin/env bash
#
# ImageSrv (#2232) -- put the memtest86+ of the memory test into the server's boot dir, from the Debian package.
#
# The ISO carries `memtest86+` in its pool (tools/iso/packages.txt) and the installer installs it, so the target has
# /boot/memtest86+x64.efi and /boot/memtest86+x64.bin with no network. firstboot.sh calls this to copy them to the boot
# dir under the names the server serves (memtest.efi, memtest.bin) and to write memtest.sha256 (sha256sum format), which
# server/agent/memtest.py checks before it points a machine at them:
#
#   memtest-install.sh FROM_DIR TO_DIR
#
# exit 0  memtest.efi, memtest.bin and memtest.sha256 are in TO_DIR; the line printed says the sha256 of each
# exit 3  FROM_DIR has neither file (no package installed): nothing changed
# exit 1  one of them is missing or empty, or a copy does not read back: nothing changed
#
# Principle 5: the sums are computed from the COPIES in TO_DIR (as .new), not from the source, and the files move into
# place only when both are whole -- the binaries first and the sums last, so a reader in the middle sees old sums against
# new files (it refuses, by name) and never new sums against old files. A TO_DIR that already has working files keeps
# them on any failure.

set -euo pipefail

say() { printf 'memtest-install: %s\n' "$*" >&2; }
fail() { say "$*"; exit 1; }

FROM="${1:?usage: memtest-install.sh FROM_DIR TO_DIR}"; TO="${2:?usage: memtest-install.sh FROM_DIR TO_DIR}"
SRC_EFI="$FROM/memtest86+x64.efi"; SRC_BIN="$FROM/memtest86+x64.bin"
[[ -e "$SRC_EFI" || -e "$SRC_BIN" ]] || { say "$SRC_EFI and $SRC_BIN do not exist: no memtest86+ to install"; exit 3; }
for f in "$SRC_EFI" "$SRC_BIN"; do
    [[ -s "$f" ]] || fail "$f is missing or empty; nothing installed"
done

install -d "$TO" || fail "cannot create $TO"
[[ -w "$TO" ]] || fail "$TO is not writable; nothing installed"
cleanup() { rm -f "$TO"/memtest.efi.new "$TO"/memtest.bin.new "$TO"/memtest.sha256.new; }
trap cleanup EXIT
install -m 0644 "$SRC_EFI" "$TO/memtest.efi.new" || fail "could not copy $SRC_EFI to $TO; nothing installed"
install -m 0644 "$SRC_BIN" "$TO/memtest.bin.new" || fail "could not copy $SRC_BIN to $TO; nothing installed"
efi_sum=$(sha256sum "$TO/memtest.efi.new" | cut -d' ' -f1)
bin_sum=$(sha256sum "$TO/memtest.bin.new" | cut -d' ' -f1)
[[ "$efi_sum" =~ ^[0-9a-f]{64}$ && "$bin_sum" =~ ^[0-9a-f]{64}$ ]] || fail "could not compute the sha256 of the copies in $TO; nothing installed"
[[ "$efi_sum" == "$(sha256sum "$SRC_EFI" | cut -d' ' -f1)" && "$bin_sum" == "$(sha256sum "$SRC_BIN" | cut -d' ' -f1)" ]] \
    || fail "a copy in $TO does not match its source; nothing installed"
printf '%s  memtest.efi\n%s  memtest.bin\n' "$efi_sum" "$bin_sum" > "$TO/memtest.sha256.new"

mv -f "$TO/memtest.efi.new" "$TO/memtest.efi"
mv -f "$TO/memtest.bin.new" "$TO/memtest.bin"
mv -f "$TO/memtest.sha256.new" "$TO/memtest.sha256"
(cd "$TO" && sha256sum -c --quiet memtest.sha256 >/dev/null 2>&1) || fail "memtest.efi or memtest.bin in $TO does not match memtest.sha256 after the install"
printf 'memtest-install: memtest.efi %s bytes sha256 %s\n' "$(stat -c %s "$TO/memtest.efi")" "$efi_sum"
printf 'memtest-install: memtest.bin %s bytes sha256 %s\n' "$(stat -c %s "$TO/memtest.bin")" "$bin_sum"
