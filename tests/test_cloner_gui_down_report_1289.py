"""#1289 (owner 23/11): a cloner whose GUI is gone keeps writing headless AND tells the server.

Metal 22-23/11 (clonergui.sh:20): "native GUI unavailable -- the write runs headless" reached agent.log only; the server journal
had no `gui_failed`. Now `cloner_gui_down` (localboot.sh) logs the line once and sends one non-joining hello with
`gui_failed` screen=cloner, in the background -- the return is 0 and the write is never held. The server journals it.
Negative control: put clonergui.sh back to the base -- no hello is sent.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from test_agent import AGENT, BASH, REPO, posix

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")


def run(tmp_path: Path, body: str) -> tuple[str, Path]:
    rd = tmp_path / "run"; rd.mkdir()
    script = (
        f"export RUN_DIR={posix(rd)} LOG_FILE={posix(rd / 'agent.log')} SERVER=http://x MAC=aa:bb IMAGESRV_TEST=1 D_ROLE=cloner; "
        f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/gui/localboot.sh; . {posix(AGENT)}/lib/gui/clonergui.sh; "
        'build_hello() { printf %s "{\\"mac\\":\\"$MAC\\",\\"joining\\":$1}"; }; '
        'http_post_json() { cat "$2" >> "$RUN_DIR/hellos"; echo >> "$RUN_DIR/hellos"; return 0; }; '
        'gui_parent() { return 1; }; ' + body
    )
    proc = subprocess.run([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + script], capture_output=True, text=True,
                          encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL, timeout=60)
    return proc.stdout + proc.stderr + f"\nrc={proc.returncode}", rd


def hellos(rd: Path) -> list[dict]:
    f = rd / "hellos"
    for _ in range(50):   # the report is in the background
        if f.exists() and f.read_text(encoding="utf-8").strip():
            break
        time.sleep(0.1)
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x] if f.exists() else []


def test_a_cloner_without_a_gui_reports_once_and_the_write_is_not_held(tmp_path):
    out, rd = run(tmp_path, "gui_cloner_parent; echo r1=$?; gui_cloner_parent; echo r2=$?; wait")
    assert "r1=0" in out and "r2=0" in out, out
    (h,) = hellos(rd)                                        # once, not once per call
    assert h["joining"] is False
    assert h["gui_failed"]["screen"] == "cloner" and h["gui_failed"]["boot_next"] == "skipped", h
    assert (rd / "agent.log").read_text(encoding="utf-8").count("the write runs headless") == 1


def test_an_unreachable_server_does_not_hold_the_cloner(tmp_path):
    out, rd = run(tmp_path, 'http_post_json() { sleep 30; return 1; }; gui_cloner_parent; echo "r=$?"')
    assert "r=0" in out, out
