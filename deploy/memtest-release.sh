#!/usr/bin/env bash
# deploy/memtest-release.sh -- #2232: the memtest86+ of the memory test, from the SIGNED release (a server that is
# installed from a release or upgraded to one gets the files the release carries, without needing the Debian package).
#
#   deploy/memtest-release.sh <tag> <repo-dir> <http-root>
#
# Called by tools/server-upgrade.sh after the checkout (the tree is the tag). The trust anchor is the `memtest`
# section of deploy/boot-payload.json in the signed tag (deploy/boot-payload.py): the sha256 of memtest.efi,
# memtest.bin and memtest.sha256, which are Release assets of the tag. Nothing downloaded is trusted until
# `boot-payload.py memtest` has matched every file to the manifest, and the COPY in <http-root> is read back the
# same way (principle 5) before it replaces anything: the files already there stay as they were on any failure.
#
# exit 0  installed, or <http-root> already holds exactly what the tag declares (the last line says which)
# exit 3  this release declares no memtest86+: nothing downloaded, nothing changed
# exit 1  refused or failed -- the last line says why; nothing changed
#
# Environment (tests; in production the defaults): IMAGESRV_MEMTEST_URL (the directory the files are in; default:
# the Release of the tag, by `origin`), IMAGESRV_MEMTEST_DL_TIMEOUT (seconds per file, 300), IMAGESRV_DATA_DIR,
# IMAGESRV_CURL, IMAGESRV_PYTHON.
set -uo pipefail

TAG=${1:?usage: memtest-release.sh <tag> <repo-dir> <http-root>}
REPO=${2:?usage: memtest-release.sh <tag> <repo-dir> <http-root>}
ROOT=${3:?usage: memtest-release.sh <tag> <repo-dir> <http-root>}
DATA_DIR="${IMAGESRV_DATA_DIR:-/var/lib/imagesrv}"
CURL="${IMAGESRV_CURL:-curl}"
PYTHON="${IMAGESRV_PYTHON:-python3}"
DL_TIMEOUT="${IMAGESRV_MEMTEST_DL_TIMEOUT:-300}"
MANIFEST="$REPO/deploy/boot-payload.json"
FILES=(memtest.efi memtest.bin memtest.sha256)

fail() { echo "memtest86+ מה-Release: $*"; exit 1; }

[[ -f "$MANIFEST" ]] || { echo "memtest86+ מה-Release: אין $MANIFEST בגרסה $TAG: אין memtest86+ להתקין"; exit 3; }

# `memtest` exits 3 for "declares none" (an answer), 0 for "matches", 2 for "does not match / could not read":
# the last is a reason to download. Anything else is a check that did not run.
cur_rc=0
cur_out="$("$PYTHON" -I "$REPO/deploy/boot-payload.py" memtest --manifest "$MANIFEST" --dir "$ROOT" 2>&1)" || cur_rc=$?
case "$cur_rc" in
    0) echo "memtest86+ מה-Release: ב-$ROOT כבר ה-memtest86+ שהגרסה $TAG מצהירה עליו"; exit 0 ;;
    3) echo "memtest86+ מה-Release: הגרסה $TAG אינה נושאת memtest86+"; exit 3 ;;
    2) ;;
    *) fail "בדיקת ה-memtest86+ מול ה-manifest לא רצה (קוד $cur_rc): $(tail -n 1 <<<"$cur_out")" ;;
esac
case "$cur_out" in "memtest"$'\t'"refused:"*) fail "ה-manifest של $TAG מצהיר על memtest86+ לא שלם: ${cur_out#*refused: }" ;; esac

if [[ -n "${IMAGESRV_MEMTEST_URL:-}" ]]; then
    base="${IMAGESRV_MEMTEST_URL%/}"
else
    origin="$(git -C "$REPO" remote get-url origin 2>&1)" \
        || fail "לא נקראה כתובת המקור של הגרסאות (git remote): $origin"
    origin="${origin%/}"; origin="${origin%.git}"
    [[ "$origin" =~ ^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] \
        || fail "המקור $origin אינו ריפו ב-github: לא ידוע מאיפה להוריד את memtest86+"
    base="$origin/releases/download/$TAG"
fi

WORK="$DATA_DIR/memtest-release"
STAGE="$ROOT/.memtest-release.new"
cleanup() { rm -rf "$WORK" "$STAGE"; }
trap cleanup EXIT
rm -rf "$WORK" "$STAGE" && mkdir -p "$WORK" || fail "לא נוצרה תיקיית העבודה $WORK"
for name in "${FILES[@]}"; do
    if ! dl_out="$("$CURL" -fsSL --proto '=https,file' --proto-redir '=https' --connect-timeout 20 \
            --speed-limit 10240 --speed-time 60 --max-time "$DL_TIMEOUT" --max-filesize 67108864 \
            -o "$WORK/$name" "$base/$name" 2>&1)"; then
        fail "הורדת $name מ-$base נכשלה: ${dl_out:-curl לא מסר סיבה}"
    fi
done

ver_rc=0
ver_out="$("$PYTHON" -I "$REPO/deploy/boot-payload.py" memtest --manifest "$MANIFEST" --dir "$WORK" 2>&1)" || ver_rc=$?
[[ "$ver_rc" == 0 ]] || fail "הקבצים שהורדו אינם תואמים ל-manifest החתום של $TAG ($(tail -n 1 <<<"$ver_out")): נדחו, לא הותקן דבר"

# Copy beside the final place (the same filesystem), read the COPY back against the manifest, and only then move
# the files in: the binaries first and the sums last, so a reader in the middle sees old sums against new files
# (it refuses, by name) and never new sums against old files.
mkdir -p "$STAGE" || fail "לא נוצרה תיקיית הביניים $STAGE"
for name in "${FILES[@]}"; do
    install -m 0644 "$WORK/$name" "$STAGE/$name" || fail "העתקת $name ל-$STAGE נכשלה"
done
copy_rc=0
copy_out="$("$PYTHON" -I "$REPO/deploy/boot-payload.py" memtest --manifest "$MANIFEST" --dir "$STAGE" 2>&1)" || copy_rc=$?
[[ "$copy_rc" == 0 ]] || fail "העותק ב-$STAGE אינו תואם ל-manifest ($(tail -n 1 <<<"$copy_out")): לא הותקן דבר"
for name in "${FILES[@]}"; do
    mv -f "$STAGE/$name" "$ROOT/$name" || fail "ההעברה של $name ל-$ROOT נכשלה (ייתכן שהותקנו חלק מהקבצים; הרצה חוזרת תשלים)"
done
fin_rc=0
fin_out="$("$PYTHON" -I "$REPO/deploy/boot-payload.py" memtest --manifest "$MANIFEST" --dir "$ROOT" 2>&1)" || fin_rc=$?
[[ "$fin_rc" == 0 ]] || fail "אחרי ההתקנה הקבצים ב-$ROOT אינם תואמים ל-manifest ($(tail -n 1 <<<"$fin_out"))"
echo "memtest86+ מה-Release הותקן (גרסה $TAG): ${FILES[*]}"
