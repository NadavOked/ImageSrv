#!/usr/bin/env bash
#
# ImageSrv (#404) -- iPXE for the one-time ISO boot: ipxe.efi (UEFI) and ipxe.lkrn (BIOS, the
# cloners), both with the script from boot.iso_serve.embed_script() embedded.
#
# ONE generic binary for every server. The embedded script holds no address: it takes the server from
# what the product's own DHCP gives (next-server, or option 66) and the product's /boot port. So this
# runs ONCE, in the release chain (tools/iso/build-iso.sh, on the build host), and the ISO carries the
# result. A server builds nothing: firstboot.sh and server-upgrade.sh only copy the finished files
# (tools/ipxe-install.sh).
#
# Free and open: iPXE, GPL-2.0, https://github.com/ipxe/ipxe. The version is pinned to ONE commit
# (IPXE_COMMIT, the tag IPXE_TAG): the clone is checked against it, and a different commit fails
# the build. `master` is never built. The source of that exact commit is written beside the binaries
# (ipxe-source.tar.xz): GPL-2.0 wants the source to travel with the binary.
#
# Principle 5: no step is skipped. A missing tool, a failed fetch, a build that returns 0 without
# the file, an empty file, or a binary that does not carry our script -- each is a failure by name,
# and the previous files in --out-dir stay exactly as they were. Both images are built before either
# is replaced.
#
#   ipxe-build.sh --out-dir DIR [--boot-port N] [--work-dir DIR] [--source-dir DIR]
#
#   --out-dir     where ipxe.efi, ipxe.lkrn, ipxe.sha256, ipxe.build-info and ipxe-source.tar.xz go
#   --boot-port   the server's /boot port (default: boot/iso_serve.py BOOT_PORT = 7711, the product's).
#                 A server started with another --boot-port needs a binary built with that port.
#   --work-dir    scratch (default: a temp dir under $TMPDIR, removed at the end)
#   --source-dir  an existing iPXE checkout instead of a fetch (an offline build host); it must be
#                 at IPXE_COMMIT exactly
#
# Needs: git make gcc perl xz python3 and the lzma and libc headers (apt: build-essential perl
# liblzma-dev git python3; the BIOS image is 32-bit code that gcc builds itself).

set -euo pipefail

IPXE_TAG="v2.0.0"
IPXE_COMMIT="12798ec29aa8a64d8675c4378b99f5fe28447afb"
IPXE_URL="https://github.com/ipxe/ipxe.git"

say() { printf 'ipxe-build: %s\n' "$*" >&2; }
die() { say "$*"; exit 1; }

APP_DIR=$(cd "$(dirname "$0")/.." && pwd)
BOOT_PORT=""; OUT_DIR=""; WORK_DIR=""; SOURCE_DIR=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --boot-port)  BOOT_PORT="${2:?}"; shift 2 ;;
        --out-dir)    OUT_DIR="${2:?}"; shift 2 ;;
        --work-dir)   WORK_DIR="${2:?}"; shift 2 ;;
        --source-dir) SOURCE_DIR="${2:?}"; shift 2 ;;
        *) die "unknown option: $1" ;;
    esac
done
[[ -n "$OUT_DIR" ]] || die "--out-dir is required"
if [[ -n "$BOOT_PORT" ]]; then
    [[ "$BOOT_PORT" =~ ^[0-9]{1,5}$ ]] && (( BOOT_PORT > 0 && BOOT_PORT < 65536 )) \
        || die "--boot-port must be a port number (1-65535), got: $BOOT_PORT"
fi

for tool in git make gcc perl xz python3 sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || die "missing build tool: $tool (apt install build-essential perl liblzma-dev git python3)"
done

OWN_WORK=0
if [[ -z "$WORK_DIR" ]]; then
    WORK_DIR=$(mktemp -d "${TMPDIR:-/var/tmp}/imagesrv-ipxe.XXXXXX"); OWN_WORK=1
fi
cleanup() { if [[ "$OWN_WORK" == 1 ]]; then rm -rf "$WORK_DIR"; fi; }
trap cleanup EXIT
install -d "$WORK_DIR" "$OUT_DIR"
[[ -w "$OUT_DIR" ]] || die "--out-dir $OUT_DIR is not writable; nothing was changed"

# The script that goes into the binary is the server's own: one definition, boot/iso_serve.py.
# Written byte for byte (no shell round trip, which would eat the final newline). The port is read
# from the same place, so the value below (NEEDLE, build-info) is the one that was embedded.
EMBED_FILE="$WORK_DIR/embed.ipxe"
PORT_FILE="$WORK_DIR/embed.port"
(cd "$APP_DIR" && python3 -c '
import sys
from boot.iso_serve import BOOT_PORT, embed_script
port = int(sys.argv[1]) if sys.argv[1] else BOOT_PORT
open(sys.argv[2], "w").write(str(port))
sys.stdout.write(embed_script(port))' "$BOOT_PORT" "$PORT_FILE") > "$EMBED_FILE" \
    || die "could not render the embedded script from boot/iso_serve.py"
[[ "$(head -n 1 "$EMBED_FILE")" == "#!ipxe" ]] || die "embed_script() did not return an iPXE script"
PORT=$(cat "$PORT_FILE")
[[ "$PORT" =~ ^[0-9]{1,5}$ ]] || die "could not read the boot port embed_script() was given"
# Generic means generic: an IPv4 address inside the script is a server baked in. Not built.
if grep -Eq '[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}' "$EMBED_FILE"; then
    die "the embedded script holds an IP address; the binary must be generic (no server baked in)"
fi

# --- the source: the pinned commit, and nothing else -----------------------------
if [[ -n "$SOURCE_DIR" ]]; then
    SRC="$SOURCE_DIR"
else
    SRC="$WORK_DIR/ipxe"
    rm -rf "$SRC"
    git init -q "$SRC" || die "git init failed in $SRC"
    say "fetching iPXE $IPXE_TAG ($IPXE_COMMIT)"
    git -C "$SRC" fetch -q --depth 1 "$IPXE_URL" "$IPXE_COMMIT" || die "could not fetch iPXE $IPXE_COMMIT from $IPXE_URL"
    git -C "$SRC" checkout -q FETCH_HEAD || die "git checkout of iPXE $IPXE_COMMIT failed"
fi
HEAD_NOW=$(git -C "$SRC" rev-parse HEAD) || die "cannot read the commit of the iPXE source in $SRC"
[[ "$HEAD_NOW" == "$IPXE_COMMIT" ]] || die "iPXE source is at $HEAD_NOW, not the pinned $IPXE_COMMIT ($IPXE_TAG); refusing to build it"

# --- the build ---------------------------------------------------------------------
# One target per image; make's exit code is not the verdict -- the file is (below).
jobs=$(nproc 2>/dev/null || echo 2)
build_one() {   # build_one <make target> <log>
    say "building $1"
    if ! make -C "$SRC/src" -j"$jobs" "$1" EMBED="$EMBED_FILE" >"$2" 2>&1; then
        tail -n 15 "$2" >&2
        die "iPXE build failed: $1 (full log: $2; pass --work-dir to keep it)"
    fi
}
build_one bin-x86_64-efi/ipxe.efi "$WORK_DIR/efi.log"
build_one bin/ipxe.lkrn "$WORK_DIR/bios.log"

EFI="$SRC/src/bin-x86_64-efi/ipxe.efi"
LKRN="$SRC/src/bin/ipxe.lkrn"
for f in "$EFI" "$LKRN"; do
    [[ -s "$f" ]] || die "the build returned 0 but $f is missing or empty"
done
# Positive evidence that the binary is OURS and generic: the script's lookup of the server and the
# /boot URL with the port are inside it. ipxe.efi stores the embedded script as plain bytes.
# ipxe.lkrn is compressed, so the text is looked for in the image it was compressed from
# (bin/ipxe.lkrn.tmp, same build, same EMBED).
for f in "$EFI" "$LKRN.tmp"; do
    [[ -s "$f" ]] || die "the build returned 0 but $f is missing or empty"
    for needle in ':'"$PORT"'/boot/ipxe?mac=' '${next-server}' '${66:string}'; do
        grep -aqF -- "$needle" "$f" || die "$f does not carry the embedded script ($needle is missing); not installed"
    done
done

# --- the source that goes with the binary (GPL-2.0) ---------------------------------
SRC_TAR="$OUT_DIR/ipxe-source.tar.xz.new"
git -C "$SRC" archive --format=tar --prefix="ipxe-$IPXE_TAG/" "$IPXE_COMMIT" | xz -9 > "$SRC_TAR" \
    || die "could not archive the iPXE source of $IPXE_COMMIT"
[[ -s "$SRC_TAR" ]] || die "the source archive of iPXE $IPXE_COMMIT is empty"

# --- both or neither ----------------------------------------------------------------
install -m 0644 "$EFI" "$OUT_DIR/ipxe.efi.new"
install -m 0644 "$LKRN" "$OUT_DIR/ipxe.lkrn.new"
SUMS="$OUT_DIR/ipxe.sha256.new"
(cd "$OUT_DIR" && sha256sum ipxe.efi.new ipxe.lkrn.new | sed 's/\.new$//') > "$SUMS" || die "sha256sum failed"
[[ $(wc -l < "$SUMS") -eq 2 ]] || die "the checksum file is incomplete"
{
    printf 'ipxe_tag=%s\nipxe_commit=%s\nboot_port=%s\nsource=ipxe-source.tar.xz\nsource_sha256=%s\n' \
        "$IPXE_TAG" "$IPXE_COMMIT" "$PORT" "$(sha256sum "$SRC_TAR" | cut -d' ' -f1)"
} > "$OUT_DIR/ipxe.build-info.new"
mv -f "$OUT_DIR/ipxe.efi.new" "$OUT_DIR/ipxe.efi"
mv -f "$OUT_DIR/ipxe.lkrn.new" "$OUT_DIR/ipxe.lkrn"
mv -f "$SUMS" "$OUT_DIR/ipxe.sha256"
mv -f "$SRC_TAR" "$OUT_DIR/ipxe-source.tar.xz"
mv -f "$OUT_DIR/ipxe.build-info.new" "$OUT_DIR/ipxe.build-info"

for f in ipxe.efi ipxe.lkrn; do
    say "$f: $(stat -c %s "$OUT_DIR/$f") bytes, sha256 $(sha256sum "$OUT_DIR/$f" | cut -d' ' -f1)"
done
say "iPXE $IPXE_TAG ready in $OUT_DIR (generic, /boot port $PORT)"
