"""#5196 (סעיף 2, תנאי 6 של `docs/design/direct-streaming-index-4280.md`): הקריאה החוזרת כראיה רביעית.

דיסק שאחת מהמחיצות שלו נכתבה על אינדקס שגדל בקטעים (`chunk_index_open` מסמן אותו: `targets/<disk>/open_stream`) מקבל את שמות
המחיצות בחזרה -- הסימן "כתיבה לא הושלמה" (#1798) יורד -- **רק** על קריאה חוזרת מלאה (`verified`). `sampled`, `unverified`, `repaired`,
או היעדר פסק: הסימן נשאר והמגירה נכשלת בשם (עיקרון 5: חסר = לא אומת). דיסק בלי מחיצה פתוחה (שיכפול מקומי, אימג' שהועלה בשלמותו) לא מושפע.

**בקרה שלילית:** בבסיס `finish_grow` מוריד את הסימן על `sampled` ו-`chunk_index_open` אינו מסמן דבר: הטסטים נופלים.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_agent import AGENT, BASH, posix

REPO = AGENT.parent
pytestmark = requires_native(("bash", BASH), "jq", why="the agent's shell and jq")

FINISH = r'''
export RUN_DIR="$1" LOG_FILE="$1/agent.log"; mkdir -p "$RUN_DIR/targets/sda"
. agent/lib/core/common.sh; . agent/lib/restore/grow.sh
log() { :; }; assert_target() { return 0; }; grow_expanded() { return 0; }; linux_identity_reset() { return 0; }
writemark_release() { echo "RELEASED $1" >> "$RUN_DIR/trace"; }
target_set() { echo "SET $1 $2" >> "$RUN_DIR/trace"; }
fail_written_target() { echo "FAIL $1 $2" >> "$RUN_DIR/trace"; echo failed > "$RUN_DIR/targets/$1/state"; }
[ -z "${OPEN:-}" ] || : > "$RUN_DIR/targets/sda/open_stream"
[ -z "${VERDICT:-}" ] || echo "$VERDICT" > "$RUN_DIR/targets/sda/readback"
finish_grow sda "" ""; echo "RC=$?" >> "$RUN_DIR/trace"
'''

OPEN = r'''
export RUN_DIR="$1" LOG_FILE="$1/agent.log" CHUNK_DIR="$1/chunk"; mkdir -p "$CHUNK_DIR" "$RUN_DIR/targets/sda" "$RUN_DIR/targets/sdb" "$RUN_DIR/targets/sdc"
. agent/lib/core/common.sh; . agent/lib/restore/chunkindex.sh
log() { :; }; round_closed() { return 1; }; bg_detach_fds() { :; }; chunk_segments_pull() { :; }
_fail_alive() { echo "FAILED $*" >> "$RUN_DIR/trace"; }
# sdb is no longer written (failed): only the live drawers are marked
_chunk_live() { for d in "$@"; do [ "$d" = sdb ] || printf '%s ' "$d"; done; }
http_get() { echo '{"header":{"kind":"raw","chunk_bytes":4194304,"head_bytes":0,"head_zbytes":0,"head_xxh64":"-","data_bytes":5,"chunks":3,"file_zbytes":0}}'; }
_cp_server=http://srv; _cp_image=live_1; _cp_idx=3; _cp_file=f
chunk_index_open sda sdb sdc; echo "RC=$?" >> "$RUN_DIR/trace"
for d in sda sdb sdc; do [ -e "$RUN_DIR/targets/$d/open_stream" ] && echo "MARKED $d" >> "$RUN_DIR/trace"; done
'''


def _run(tmp_path: Path, script: str, env: str = "") -> list[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "s.sh").write_text(script, encoding="utf-8", newline="\n")
    proc = subprocess.run([BASH, "-c", f"{env} . {posix(tmp_path / 's.sh')!r} {posix(tmp_path)!r}"], capture_output=True, text=True,
                          encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL, timeout=60)
    trace = tmp_path / "trace"
    assert trace.exists(), proc.stdout + proc.stderr
    return trace.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("verdict", ["sampled", "unverified", "repaired", ""])
def test_a_disk_written_on_an_open_index_keeps_the_mark_unless_the_read_back_was_full(tmp_path, verdict):
    trace = _run(tmp_path, FINISH, f"OPEN=1 VERDICT={verdict}")
    assert any(t.startswith("FAIL sda") and "נכתב על אינדקס שגדל בקטעים" in t for t in trace), trace
    assert not any(t.startswith("RELEASED") or t.startswith("SET sda done") for t in trace), trace
    assert trace[-1] == "RC=1"


def test_a_full_read_back_gives_the_names_back(tmp_path):
    trace = _run(tmp_path, FINISH, "OPEN=1 VERDICT=verified")
    assert "RELEASED sda" in trace and any(t.startswith("SET sda done") for t in trace) and trace[-1] == "RC=0", trace
    assert not any(t.startswith("FAIL") for t in trace)


def test_the_hold_for_the_post_deploy_writes_does_not_skip_the_gate(tmp_path):
    trace = _run(tmp_path, FINISH, "OPEN=1 VERDICT=sampled WRITEMARK_HOLD=1")
    assert any(t.startswith("FAIL sda") for t in trace) and trace[-1] == "RC=1", trace


@pytest.mark.parametrize("verdict", ["sampled", "verified", ""])
def test_a_disk_with_no_open_partition_is_as_it_was(tmp_path, verdict):
    trace = _run(tmp_path, FINISH, f"VERDICT={verdict}")
    assert "RELEASED sda" in trace and trace[-1] == "RC=0" and not any(t.startswith("FAIL") for t in trace), trace


def test_opening_the_stream_marks_the_drawers_that_are_still_written_and_only_them(tmp_path):
    trace = _run(tmp_path, OPEN)
    assert trace[-3:] == ["RC=0", "MARKED sda", "MARKED sdc"] or (trace[0] == "RC=0" and sorted(trace[1:]) == ["MARKED sda", "MARKED sdc"]), trace
