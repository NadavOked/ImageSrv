"""#5022: the agent hands the drawer-eviction ceiling to `chunkcast recv` and `chunkcast apply` as `--evict-ms` (#5004's flag).

The value is the one `timing.sh` already holds for chunkcast (`CHUNKCAST_WRITE_STALL_MS`, the server's `drawer_disk_wait_seconds` or the
agent's own 120 s), so behaviour does not change: what changes is that the flag beats the environment of the process. A machine whose
variable is not set sends no flag at all (never `--evict-ms ""`, which chunkcast refuses).

The real `chunk_partition_drawers` (chunkrecv.sh) and `_chunk_fetch` (chunkfetch.sh) run in a real shell with a fake `chunkcast` that
writes its argv to a file; the receiver, the server and the disks are faked.

**Negative control:** with `agent/lib/restore/chunkrecv.sh` and `agent/lib/restore/chunkfetch.sh` back at the base commit, the argv carries no
`--evict-ms` and the assertions on its VALUE fail (`[]` instead of `['90000']`).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_agent import BASH, posix

REPO = Path(__file__).resolve().parent.parent
pytestmark = [requires_native(("bash", BASH)), pytest.mark.filterwarnings("ignore")]

RECV = r'''
export RUN_DIR="$1" LOG_FILE="$1/log"
. agent/lib/restore/chunkgate.sh; . agent/lib/restore/chunkindex.sh; . agent/lib/restore/chunkrecv.sh
_chunk_nodes() { echo test-disk; }
target_counter() { :; }
jq() { echo abc; }
http_get() { echo 'IMAGESRV-IDX 2 raw'; }
fanout() { echo abc; }
chunk_b3_fetch() { :; }
next_stream_ceiling() { :; }
cancel_pending() { :; }
chunk_loss_mark() { :; }
chunk_loss_end() { :; }
chunkcast() { printf '%s\n' "$@" > "$RUN_DIR/argv"; printf 'listening\npass ended\n'; }
_chunk_run() { wait "$2"; }
log() { :; }
_chunk_verdicts() { :; }
_chunk_counters() { :; }
_any_alive() { :; }
json_get() { :; }
_chunk_tell() { [ "$1" != ended ] || exit 0; }
chunk_partition_drawers server img_1 3 raw file manifest disk
'''

APPLY = r'''
export RUN_DIR="$1" LOG_FILE="$1/agent.log"; MAC=aa:bb:cc:00:50:22; CHUNK_SESSION=none
. agent/lib/core/common.sh; . agent/lib/core/jsonq.sh
. agent/lib/restore/chunkindex.sh; . agent/lib/restore/chunkrecv.sh; . agent/lib/restore/chunkfetch.sh
CHUNK_DIR="$RUN_DIR/chunk"; CHUNK_STATE="$CHUNK_DIR/p3.state"; CHUNK_IDX="$CHUNK_DIR/p3.idx"; CHUNK_IMAGE_ARGS=""
WAIT_STREAM_STALL_S=60; HTTP_TIMEOUT=10
curl() { return 0; }
chunkcast() { printf '%s\n' "$@" > "$RUN_DIR/argv"; cat > /dev/null; }
_chunk_run() { wait "$2"; }
_chunk_fetch http://srv img file 3 2 sda /dev/null
'''


def _run(tmp_path: Path, script: str, stall_ms: str | None, shell: str) -> list[str]:
    env = {"PATH": os.environ["PATH"]}
    if stall_ms is not None:
        env["CHUNKCAST_WRITE_STALL_MS"] = stall_ms
    (tmp_path / "t.sh").write_text(script, encoding="utf-8", newline="\n")
    done = subprocess.run([shell, posix(tmp_path / "t.sh"), posix(tmp_path)], cwd=str(REPO), capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60, env=env)
    assert done.returncode == 0, done.stdout + done.stderr
    return (tmp_path / "argv").read_text(encoding="utf-8").split("\n")[:-1]


def _flag(argv: list[str]) -> list[str]:
    """The value(s) that follow `--evict-ms` in the argv ([] = the flag is not there)."""
    return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--evict-ms"]


def _apply_dir(tmp_path: Path) -> None:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    (chunk / "p3.idx").write_text("IMAGESRV-IDX 2 raw 4194304 0 0 - 12582912 3 150\n"
                                  + "".join(f"{k * 50} 50 {k:016x}\n" for k in range(3)), encoding="ascii", newline="\n")
    (chunk / "answer.json").write_text(json.dumps({"ranges": [[1, 1]]}))


def test_the_receiver_gets_the_ceiling_as_a_flag(tmp_path):
    """(neg) `chunkcast recv` is started with `--evict-ms 90000` when the agent holds 90000, and with it before the node list."""
    argv = _run(tmp_path, RECV, "90000", BASH)
    assert argv[0] == "recv" and _flag(argv) == ["90000"], argv


def test_a_machine_without_the_variable_sends_no_flag_at_all(tmp_path):
    """(neg) not set -> no `--evict-ms` (chunkcast reads its own default); never an empty value, which it refuses."""
    argv = _run(tmp_path, RECV, None, BASH)
    assert argv[0] == "recv" and "--evict-ms" not in argv, argv


def test_the_completion_gets_the_ceiling_as_a_flag(tmp_path):
    """(neg) `chunkcast apply` (the HTTP completion of a drawer) is told the same ceiling."""
    _apply_dir(tmp_path)
    argv = _run(tmp_path, APPLY, "45000", BASH)
    assert argv[0] == "apply" and _flag(argv) == ["45000"], argv
    assert argv.index("--evict-ms") < len(argv) - 1 and argv[-1] == "/dev/null", argv   # an option, before the nodes


def test_the_completion_without_the_variable_sends_no_flag(tmp_path):
    _apply_dir(tmp_path)
    argv = _run(tmp_path, APPLY, None, BASH)
    assert argv[0] == "apply" and "--evict-ms" not in argv and "" not in argv, argv
