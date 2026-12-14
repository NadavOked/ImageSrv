#!/bin/sh
# drop-microsoft.sh -- run before every `apt-get update` on a GitHub-hosted runner (#5410).
#
# The ubuntu-24.04 runner image ships an apt source for packages.microsoft.com. On 12/12/2026 that repository's
# InRelease started answering 403 ("The repository ... is no longer signed"), and `apt-get update` exits 100 --
# before a single test ran, on a whole 50-minute gate run. This project installs nothing from Microsoft, so the
# source is removed instead of waited for. By CONTENT, not by file name: the runner's file names changed between
# images (microsoft-prod.list / .sources, azure-cli.*), and a rm of a name that is not there is a silent no-op.
#
# Principle 5: the result is proven. After the removal nothing in the apt sources may still name the repository;
# one that does (a name this script cannot delete, an unreadable file) is a red step, not a green one.
# grep's 1 is an answer ("not found"), and 2 is a grep that could not look -- handled by name, not folded.
#
# POSIX sh. The two paths are overridable only for tests/test_ci_apt_no_microsoft_5410.py.
set -eu
dir="${APT_SOURCES_DIR:-/etc/apt/sources.list.d}"
main="${APT_SOURCES_LIST:-/etc/apt/sources.list}"
host="packages.microsoft.com"

for f in "$dir"/*; do
    [ -f "$f" ] || continue
    rc=0; grep -qF "$host" "$f" || rc=$?
    case "$rc" in
        0) rm -f "$f"; echo "apt: removed $f (it names $host)" ;;
        1) ;;
        *) echo "apt: could not read $f (grep rc=$rc) -- cannot say it is free of $host" >&2; exit 1 ;;
    esac
done

left=0
for f in "$main" "$dir"/*; do
    [ -f "$f" ] || continue
    rc=0; grep -qF "$host" "$f" || rc=$?
    case "$rc" in
        0) echo "apt: $f still names $host" >&2; left=1 ;;
        1) ;;
        *) echo "apt: could not read $f (grep rc=$rc)" >&2; left=1 ;;
    esac
done
[ "$left" = 0 ] || exit 1
echo "apt: no source names $host"
