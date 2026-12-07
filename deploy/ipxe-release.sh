#!/usr/bin/env bash
# deploy/ipxe-release.sh -- #404: the iPXE of the one-time ISO boot, from the SIGNED release (a server that is
# upgraded gets the iPXE of the release it upgrades to, not only the one its ISO left behind).
#
#   deploy/ipxe-release.sh <tag> <repo-dir> <http-root>
#
# Called by tools/server-upgrade.sh after the checkout (the tree is the tag). The trust anchor is the
# `ipxe` section of deploy/boot-payload.json in the signed tag (deploy/boot-payload.py): the sha256 of
# ipxe.efi, ipxe.lkrn, ipxe.sha256 and ipxe.build-info. The four files are Release assets of the tag, like
# the boot payload. Nothing downloaded is trusted until deploy/boot-payload.py `ipxe` has matched every file
# to the manifest, and tools/ipxe-install.sh then checks again and reads the COPY back (principle 5); the
# files already in <http-root> are replaced only when both succeed, and stay as they were on any failure.
#
# exit 0  installed, or <http-root> already holds exactly what the tag declares (the last line says which)
# exit 3  this release declares no iPXE: nothing downloaded, nothing changed
# exit 1  refused or failed -- the last line says why; nothing changed
#
# Environment (tests; in production the defaults): IMAGESRV_IPXE_URL (the directory the four files are in;
# default: the Release of the tag, by `origin`), IMAGESRV_IPXE_DL_TIMEOUT (seconds per file, 300),
# IMAGESRV_DATA_DIR, IMAGESRV_CURL, IMAGESRV_PYTHON.
set -uo pipefail

TAG=${1:?usage: ipxe-release.sh <tag> <repo-dir> <http-root>}
REPO=${2:?usage: ipxe-release.sh <tag> <repo-dir> <http-root>}
ROOT=${3:?usage: ipxe-release.sh <tag> <repo-dir> <http-root>}
DATA_DIR="${IMAGESRV_DATA_DIR:-/var/lib/imagesrv}"
CURL="${IMAGESRV_CURL:-curl}"
PYTHON="${IMAGESRV_PYTHON:-python3}"
DL_TIMEOUT="${IMAGESRV_IPXE_DL_TIMEOUT:-300}"
MANIFEST="$REPO/deploy/boot-payload.json"
FILES=(ipxe.efi ipxe.lkrn ipxe.sha256 ipxe.build-info)

fail() { echo "iPXE מה-Release: $*"; exit 1; }

[[ -f "$MANIFEST" ]] || { echo "iPXE מה-Release: אין $MANIFEST בגרסה $TAG: אין iPXE להתקין"; exit 3; }

# What the tag declares, and whether <http-root> already is that. `ipxe` exits 3 for "declares none" (an
# answer), 0 for "matches", 2 for "does not match / could not read": the last is a reason to download.
cur_rc=0
cur_out="$("$PYTHON" -I "$REPO/deploy/boot-payload.py" ipxe --manifest "$MANIFEST" --dir "$ROOT" --binaries-only 2>&1)" || cur_rc=$?
case "$cur_rc" in
    0) echo "iPXE מה-Release: ב-$ROOT כבר ה-iPXE שהגרסה $TAG מצהירה עליו"; exit 0 ;;
    3) echo "iPXE מה-Release: הגרסה $TAG אינה נושאת iPXE"; exit 3 ;;
    2) ;;
    *) fail "בדיקת ה-iPXE מול ה-manifest לא רצה (קוד $cur_rc): $(tail -n 1 <<<"$cur_out")" ;;
esac
# A manifest whose ipxe section is not whole is also exit 2, but there is nothing valid to download against.
case "$cur_out" in "ipxe"$'\t'"refused:"*) fail "ה-manifest של $TAG מצהיר על iPXE לא שלם: ${cur_out#*refused: }" ;; esac

if [[ -n "${IMAGESRV_IPXE_URL:-}" ]]; then
    base="${IMAGESRV_IPXE_URL%/}"
else
    origin="$(git -C "$REPO" remote get-url origin 2>&1)" \
        || fail "לא נקראה כתובת המקור של הגרסאות (git remote): $origin"
    origin="${origin%/}"; origin="${origin%.git}"
    [[ "$origin" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] \
        || fail "המקור $origin אינו ריפו ב-github: לא ידוע מאיפה להוריד את ה-iPXE"
    base="$origin/releases/download/$TAG"
fi

WORK="$DATA_DIR/ipxe-release"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT
rm -rf "$WORK" && mkdir -p "$WORK" || fail "לא נוצרה תיקיית העבודה $WORK"
for name in "${FILES[@]}"; do
    if ! dl_out="$("$CURL" -fsSL --proto '=https,file' --proto-redir '=https' --connect-timeout 20 \
            --speed-limit 10240 --speed-time 60 --max-time "$DL_TIMEOUT" --max-filesize 67108864 \
            -o "$WORK/$name" "$base/$name" 2>&1)"; then
        fail "הורדת $name מ-$base נכשלה: ${dl_out:-curl לא מסר סיבה}"
    fi
done

ver_rc=0
ver_out="$("$PYTHON" -I "$REPO/deploy/boot-payload.py" ipxe --manifest "$MANIFEST" --dir "$WORK" 2>&1)" || ver_rc=$?
[[ "$ver_rc" == 0 ]] || fail "הקבצים שהורדו אינם תואמים ל-manifest החתום של $TAG ($(tail -n 1 <<<"$ver_out")): נדחו, לא הותקן דבר"

inst_rc=0
inst_out="$(bash "$REPO/tools/ipxe-install.sh" "$WORK" "$ROOT" 2>&1)" || inst_rc=$?
[[ "$inst_rc" == 0 ]] || fail "ההתקנה ל-$ROOT נכשלה (קוד $inst_rc): $(tail -n 1 <<<"$inst_out")"

# The source archive that was beside the previous binaries describes a build that is no longer served: the
# one of this release is the Release asset ipxe-source.tar.xz, and build-info says its sha256.
# A tarball that does not match it is removed, not left to be taken for the source of these binaries.
want_src="$(sed -n 's/^source_sha256=//p' "$ROOT/ipxe.build-info" | head -n 1)"
if [[ -e "$ROOT/ipxe-source.tar.xz" ]] && [[ "$(sha256sum "$ROOT/ipxe-source.tar.xz" | cut -d' ' -f1)" != "$want_src" ]]; then
    rm -f "$ROOT/ipxe-source.tar.xz" || fail "הותקן, אבל ארכיון המקור הישן ב-$ROOT לא הוסר"
fi
echo "iPXE מה-Release הותקן (גרסה $TAG): $(tr '\n' ' ' <<<"$inst_out")"
