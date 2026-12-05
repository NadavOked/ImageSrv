#!/usr/bin/env bash
#
# ImageSrv (#404) -- put the finished iPXE (ipxe.efi, ipxe.lkrn) into the server's boot dir.
#
# The server builds nothing: tools/ipxe-build.sh ran in the release chain and the ISO carries the files
# (imagesrv/boot-payload on the ISO, /var/lib/imagesrv/iso-boot-payload on the installed server).
# firstboot.sh and server-upgrade.sh call this to copy them. It checks, it does not trust:
#
#   ipxe-install.sh FROM_DIR TO_DIR
#
# exit 0  both files installed (ipxe.efi, ipxe.lkrn, ipxe.sha256, ipxe.build-info, and the source archive
#         when FROM_DIR has it); the line printed says the sha256 of each
# exit 3  FROM_DIR has no ipxe.efi at all (an ISO or release built before the ISO boot): nothing changed
# exit 1  FROM_DIR has files but they are not whole or do not match ipxe.sha256: nothing changed
#
# Principle 5: the checksum of each file is read back from the COPY, after it is in TO_DIR (as .new),
# and both are moved into place only when both match. A TO_DIR that already has working files keeps
# them on any failure.

set -euo pipefail

say() { printf 'ipxe-install: %s\n' "$*" >&2; }
fail() { say "$*"; exit 1; }

FROM="${1:?usage: ipxe-install.sh FROM_DIR TO_DIR}"; TO="${2:?usage: ipxe-install.sh FROM_DIR TO_DIR}"
[[ -d "$FROM" ]] || { say "$FROM does not exist: no iPXE to install"; exit 3; }
[[ -e "$FROM/ipxe.efi" || -e "$FROM/ipxe.lkrn" || -e "$FROM/ipxe.sha256" ]] || { say "$FROM has no iPXE: no iPXE to install"; exit 3; }

for f in ipxe.efi ipxe.lkrn ipxe.sha256; do
    [[ -s "$FROM/$f" ]] || fail "$FROM/$f is missing or empty; nothing installed"
done
# The sums file must name exactly our two files; a file that is not listed has no evidence.
names=$(awk '{print $2}' "$FROM/ipxe.sha256" | sort | tr '\n' ' ')
[[ "$names" == "ipxe.efi ipxe.lkrn " ]] || fail "$FROM/ipxe.sha256 does not list exactly ipxe.efi and ipxe.lkrn; nothing installed"
(cd "$FROM" && sha256sum -c --quiet ipxe.sha256 >/dev/null 2>&1) || fail "$FROM/ipxe.efi or ipxe.lkrn does not match $FROM/ipxe.sha256; nothing installed"

install -d "$TO" || fail "cannot create $TO"
[[ -w "$TO" ]] || fail "$TO is not writable; nothing installed"
cleanup() { rm -f "$TO"/ipxe.efi.new "$TO"/ipxe.lkrn.new "$TO"/ipxe.sha256.new "$TO"/ipxe.build-info.new "$TO"/ipxe-source.tar.xz.new; }
trap cleanup EXIT
install -m 0644 "$FROM/ipxe.efi" "$TO/ipxe.efi.new"
install -m 0644 "$FROM/ipxe.lkrn" "$TO/ipxe.lkrn.new"
install -m 0644 "$FROM/ipxe.sha256" "$TO/ipxe.sha256.new"
# Read back the COPY against the sums (names are the final ones, so check from a view of the .new files).
for f in ipxe.efi ipxe.lkrn; do
    want=$(awk -v n="$f" '$2 == n {print $1}' "$FROM/ipxe.sha256")
    got=$(sha256sum "$TO/$f.new" | cut -d' ' -f1)
    [[ -n "$want" && "$want" == "$got" ]] || fail "the copy of $f in $TO does not match its sha256; nothing installed"
done
for extra in ipxe.build-info ipxe-source.tar.xz; do
    [[ ! -s "$FROM/$extra" ]] || install -m 0644 "$FROM/$extra" "$TO/$extra.new"
done
mv -f "$TO/ipxe.efi.new" "$TO/ipxe.efi"
mv -f "$TO/ipxe.lkrn.new" "$TO/ipxe.lkrn"
mv -f "$TO/ipxe.sha256.new" "$TO/ipxe.sha256"
for extra in ipxe.build-info ipxe-source.tar.xz; do
    if [[ -e "$TO/$extra.new" ]]; then mv -f "$TO/$extra.new" "$TO/$extra"; fi
done
for f in ipxe.efi ipxe.lkrn; do
    printf 'ipxe-install: %s %s bytes sha256 %s\n' "$f" "$(stat -c %s "$TO/$f")" "$(sha256sum "$TO/$f" | cut -d' ' -f1)"
done
