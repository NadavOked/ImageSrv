"""#3126 (B-NET-21, B-NET-22) -- the agent log's upload says how many bytes went out and how long it took.

Until now both senders said only "sent" or "NOT delivered": no size, no time. A log that grows toward the
256KB ceiling (or a server that answers slowly, up to curl's own 10 s) looked the same as a tiny fast one.

* B-NET-21: ``agent_log_send`` (datareport.sh) -- a ``touch B-NET-21: rc=<n> ms=<n> reason=<r> bytes=<n>`` line in agent.log.
* B-NET-22: ``watchdog_log_send`` (watchdog.sh) -- the console line says ``bytes=<n>`` and the whole seconds. agent.log is
  RAM and the reboot that follows takes it, so the evidence goes where the watchdog already talks: stderr.

Real here: the real scripts and the real gzip/wc/tail; only ``curl`` is a stub. What the agent decides does not change:
``agent_log_send`` still returns 0 whatever curl answered, and "NOT delivered" is still said.

Negative control: datareport.sh and watchdog.sh back to the base -- see the PR.
"""

from __future__ import annotations

import re
from pathlib import Path

from agentlib import flat_lib
from native import requires_native
from test_agent import BASH, posix, sh
from test_touch_map_wave2_agent import Room, ok

LIB = flat_lib()
pytestmark = requires_native(("bash", BASH))

_LOG = "".join(f"[10:00:{i % 60:02d}] sda: step {i} of the wave\n" for i in range(300))
_KEEP_BODY = 'for a in "$@"; do case "$a" in @*) cp "${a#@}" %s/body.gz ;; esac; done\n'


def _send(tmp_path: Path, curl: str):
    """agent_log_send on the real datareport.sh, a log of 300 lines, a stub curl that keeps the body it was given."""
    room = Room(tmp_path)
    (room.run / "agent.log").write_text(_LOG, encoding="utf-8", newline="\n")
    room.stub("curl", (_KEEP_BODY % posix(tmp_path)) + curl)
    out = ok(room.sh('SERVER=http://10.0.0.1:7712 MAC=aa:bb:cc:dd:31:26; agent_log_send ses_3126; echo "rc=$?"', "datareport"))
    return room, out


def test_b_net_21_a_delivered_log_says_its_bytes_and_how_long(tmp_path):
    room, out = _send(tmp_path, "exit 0")
    assert out.strip().endswith("rc=0")
    sent = (tmp_path / "body.gz").stat().st_size
    assert re.search(r"rc=0 ms=\d+ reason=round_end bytes=%d$" % sent, room.one("B-NET-21")), room.log
    assert "agent log: sent to the server (round_end)" in room.log        # the old line is still there


def test_b_net_21_a_log_curl_refused_keeps_its_answer_and_says_it_failed(tmp_path):
    room, out = _send(tmp_path, "exit 22")
    assert out.strip().endswith("rc=0")                                    # still best effort: the round is unaffected
    assert re.search(r"rc=1 ms=\d+ reason=round_end bytes=\d+$", room.one("B-NET-21")), room.log
    assert "agent log: NOT delivered to the server (round_end)" in room.log


def _watchdog(tmp_path: Path, curl: str, uptime_after: str | None) -> str:
    run = tmp_path / "run"
    run.mkdir()
    (run / "agent.log").write_text(_LOG, encoding="utf-8", newline="\n")
    (run / "response.json").write_text('{"session": {"id": "ses_3126"}}', encoding="utf-8")
    (run / "uptime").write_text("100.0 0\n", encoding="utf-8", newline="\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    step = f'echo "{uptime_after} 0" > "{posix(run)}/uptime"\n' if uptime_after else ""
    stub = bin_dir / "curl"
    stub.write_text("#!/bin/sh\n" + (_KEEP_BODY % posix(tmp_path)) + step + curl, encoding="utf-8", newline="\n")
    stub.chmod(0o755)
    return sh(f'export PATH="$(cd {posix(bin_dir)!r} && pwd):$PATH"; RUN_DIR={posix(run)!r}; WATCHDOG_UPTIME="$RUN_DIR/uptime";'
              f' . {posix(LIB)}/watchdog.sh; WD_SERVER=http://20.0.0.1:7712; WD_MAC=64:31:50:42:b1:9c;'
              ' watchdog_log_send 2>&1; echo "rc=$?"')


def test_b_net_22_the_watchdog_line_says_bytes_and_whole_seconds(tmp_path):
    out = _watchdog(tmp_path, "exit 0\n", uptime_after="103.0")
    sent = (tmp_path / "body.gz").stat().st_size
    assert f"watchdog: the agent log was sent to the server (bytes={sent}, 3 s)" in out, out
    assert out.strip().endswith("rc=0")


def test_b_net_22_a_refused_upload_still_says_not_delivered_with_its_bytes(tmp_path):
    out = _watchdog(tmp_path, "exit 22\n", uptime_after="110.0")
    assert re.search(r"watchdog: the agent log was NOT delivered to the server \(bytes=\d+, 10 s\)", out), out
    assert out.strip().endswith("rc=0")


def test_b_net_22_a_clock_that_cannot_be_read_is_time_unknown_not_zero_seconds(tmp_path):
    out = _watchdog(tmp_path, f'rm -f "{posix(tmp_path / "run")}/uptime"\nexit 0\n', uptime_after=None)
    assert "time unknown" in out and " 0 s" not in out, out
