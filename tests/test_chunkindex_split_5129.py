"""#5129 (part of #5006): the index block of `chunk_partition_drawers` is `chunk_index_get` (`agent/lib/restore/chunkindex.sh`).

`chunkrecv.sh` was at the wall (300 of 300): the open path of #5006 has no room in it. The split is meant to change NOTHING a
drawer sees, so the room below runs the function itself, with the same stubs as `test_chunk_source_3933.py`, and pins the three
outcomes of the block: the index is the manifest's (the arguments are built and kept for a drawer that comes back), it is not
(the drawers fail by name, rc 1), and the BLAKE3 list is missing (the same, with the list's own reason).

Negative control: `agent/lib/restore/chunkrecv.sh`, `agent/lib/restore/chunkindex.sh` (a new file: removed) and
`agent/imagesrv-agent` back to the base -- `chunkrecv.sh` is 300 lines again and `chunk_index_get` is not there.
"""

import subprocess
from pathlib import Path

from native import requires_native
from sizelimit import WARN_LINES, count_lines

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r'''
RUN_DIR="$1"; LOG_FILE="$1/log"; CHUNK_DIR="$1/chunk"; mkdir -p "$CHUNK_DIR"; CHUNK_IDX="$CHUNK_DIR/p3.idx"; HTTP_TIMEOUT=5; WHAT="$2"
. agent/lib/restore/chunkrecv.sh
. agent/lib/restore/chunkindex.sh
log() { :; }
jq() { echo manifest-xxh; }
http_get() { printf 'IMAGESRV-IDX 2 raw 4194304 0 0 - 4194304 1 1\n0 1 0000000000000000\n'; }
fanout() { if [ "$WHAT" = wrong_index ]; then echo not-the-manifests; else echo manifest-xxh; fi; }
chunk_b3_fetch() { if [ "$WHAT" = no_b3 ]; then CHUNK_B3_WHY="no list"; return 1; fi; CHUNK_IMAGE_ARGS="$CHUNK_IMAGE_ARGS --b3-file F"; }
_fail_alive() { printf 'failed %s|%s\n' "$1" "$2"; }
chunk_index_get srv img_1 3 file manifest diskA diskB; rc=$?
echo "rc=$rc"; echo "args=$CHUNK_IMAGE_ARGS"; echo "xxh=$_cp_xxh"
cat "$CHUNK_DIR/p3.args" 2>/dev/null | sed 's/^/kept=/'
'''


def _run(tmp_path: Path, what: str) -> list[str]:
    result = subprocess.run(["sh", "-c", SCRIPT, "sh", tmp_path.as_posix(), what], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=20, cwd=ROOT)
    return result.stdout.splitlines() if result.stdout else [f"STDERR {result.stderr}"]


def test_chunkrecv_is_below_the_warning_line():
    """The room the split exists for. Before it: 300 -- at the wall, and any line of #5006 would have crossed it."""
    assert count_lines(ROOT / "agent/lib/restore/chunkrecv.sh") < WARN_LINES


@requires_native("sh")
def test_the_manifests_index_builds_the_arguments_and_keeps_them(tmp_path):
    out = _run(tmp_path, "ok")
    assert "rc=0" in out, out
    args = "--index {0}/chunk/p3.idx --index-xxh64 manifest-xxh --raw --b3-file F".format(tmp_path.as_posix())
    assert f"args={args}" in out, out
    assert "xxh=manifest-xxh" in out, out
    assert f"kept={args}" in out, out                      # a drawer that comes back completes the partition with them


@requires_native("sh")
def test_an_index_that_is_not_the_manifests_fails_the_drawers_by_name(tmp_path):
    out = _run(tmp_path, "wrong_index")
    assert "rc=1" in out, out
    assert any(line.startswith("failed diskA diskB|") and "מחיצה 3: האינדקס של המחיצה לא הורד מהשרת" in line
               for line in out), out
    assert not any(line.startswith("kept=") for line in out), out


@requires_native("sh")
def test_a_missing_b3_list_fails_the_drawers_with_its_own_reason(tmp_path):
    out = _run(tmp_path, "no_b3")
    assert "rc=1" in out, out
    assert "failed diskA diskB|מחיצה 3: no list" in out, out
    assert not any(line.startswith("kept=") for line in out), out
