#!/usr/bin/env bash
# #3222: rebuild grub/i386-pc/core.0 (the Legacy BIOS core of #3208) on a server that is
# upgraded -- only when the module list or the grub-pc-bin version changed.
#
# setup-boot-server.sh builds the core with grub-mkimage on a fresh install. An existing
# server never rebuilt it, so the #1734/#2977 fix (sleep.mod pulled from TFTP) and the
# pictures of #3208 stage 2 would reach new installs only.
#
#   rebuild-bios-core.sh TFTP_ROOT [SETUP_SCRIPT]
#
# The module list is read from SETUP_SCRIPT's GRUB_BIOS_MODULES=( ... ) -- one list, not a
# copy that can drift. A stamp (sha256 of the grub-pc-bin version and the list) next to the
# core says what it was built from; equal stamp and a non-empty core = nothing to do.
# The new core is built to core.0.new, read back (size, sha256), and only then moved over the
# old one. Any failure leaves the old core in place, names the reason and exits 1.
# Env: GRUB_PC_DIR (default /usr/lib/grub/i386-pc), GRUB_MKIMAGE (default grub-mkimage).
set -uo pipefail

fail() { printf 'rebuild-bios-core: %s\n' "$*" >&2; rm -f "${core:-/nonexistent}.new" "${stamp:-/nonexistent}.new"; exit 1; }

tftp=${1:-}; setup=${2:-"$(dirname "$0")/setup-boot-server.sh"}
[[ -n "$tftp" ]] || fail "usage: rebuild-bios-core.sh TFTP_ROOT [SETUP_SCRIPT]"
grub_dir=${GRUB_PC_DIR:-/usr/lib/grub/i386-pc}
mkimage=${GRUB_MKIMAGE:-grub-mkimage}
core="$tftp/grub/i386-pc/core.0"; stamp="$core.stamp"

[[ -f "$setup" ]] || fail "$setup is not there -- the module list cannot be read"
decl=$(sed -n '/^GRUB_BIOS_MODULES=(/,/^)/p' "$setup"); rc=$?
[[ "$rc" -eq 0 && -n "$decl" ]] || fail "no GRUB_BIOS_MODULES=( ... ) in $setup"
eval "$decl" || fail "the module list in $setup does not parse"
[[ "${#GRUB_BIOS_MODULES[@]}" -gt 0 ]] || fail "the module list in $setup is empty"

version=$(dpkg-query -W -f='${Version}' grub-pc-bin 2>/dev/null); rc=$?
[[ "$rc" -eq 0 && -n "$version" ]] || fail "grub-pc-bin is not installed -- its version cannot be read"
want=$(printf '%s\n' "$version" "${GRUB_BIOS_MODULES[@]}" | sha256sum | cut -d' ' -f1)
[[ -n "$want" ]] || fail "could not compute the build stamp"

have=$(cat "$stamp" 2>/dev/null || true)
if [[ -s "$core" && "$have" == "$want" ]]; then
    echo "rebuild-bios-core: current ($(stat -c %s "$core") bytes, grub-pc-bin $version) -- not rebuilt"
    exit 0
fi

install -d -m 0755 "$tftp/grub/i386-pc" || fail "cannot create $tftp/grub/i386-pc"
"$mkimage" -O i386-pc-pxe -d "$grub_dir" -p /grub -o "$core.new" "${GRUB_BIOS_MODULES[@]}" \
    || fail "$mkimage failed -- the old core stays (grub-pc-bin $version)"
size=$(stat -c %s "$core.new") || fail "cannot read the size of $core.new"
[[ "$size" -gt 0 ]] || fail "the new core is empty"
sha=$(sha256sum "$core.new" | cut -d' ' -f1)
mv -f "$core.new" "$core" || fail "cannot move the new core over $core"
back_size=$(stat -c %s "$core") || fail "cannot read back $core"
back_sha=$(sha256sum "$core" | cut -d' ' -f1)
[[ "$back_size" == "$size" && "$back_sha" == "$sha" ]] || fail "$core read back as $back_size bytes / $back_sha, expected $size / $sha"
printf '%s\n' "$want" > "$stamp.new" && mv -f "$stamp.new" "$stamp" || fail "the core is built but its stamp could not be written"
echo "rebuild-bios-core: rebuilt $size bytes sha256=$sha (grub-pc-bin $version, ${#GRUB_BIOS_MODULES[@]} modules)"
