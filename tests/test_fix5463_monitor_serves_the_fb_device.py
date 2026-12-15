"""#5463 -- `_monitor_launch` (agent/lib/core/monitor.sh): with no frame mirror the monitor serves the device the script tested and the log names, not the binary's default.

The gate is `[ ! -c "$FB_DEV" ]` and the log says "serving $FB_DEV directly", but the command line had no `--fb`, so `imagesrv-monitor` served its own default `/dev/fb0` whatever `FB_DEV`
was. On a machine where it is `/dev/fb0` (production) nothing changes: the binary treats `--fb /dev/fb0` as its default. The real function runs in bash with a stand-in for the spawn.

Negative control: on the code before the fix the direct-serving rows have no `--fb` in the command line (the mirror row is the same on both).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _start(tmp_path: Path, fb_dev: str, *, mirror: bool = False, wait: str = "0") -> tuple[list[str] | None, list[str]]:
    run = tmp_path / "run"
    run.mkdir()
    (run / "monitor.secret").write_text("00112233445566778899aabbccddeeff\n", encoding="utf-8", newline="\n")
    if mirror:
        (run / "fb.mem").write_bytes(b"x")
    out = tmp_path / "spawn"
    script = (
        f"export IMAGESRV_MONITOR=1 IMAGESRV_SERVER=http://10.0.0.1:7712 RUN_DIR={posix(run)!r} D_ROLE=cloner IP=10.0.0.9 MONITOR_BIN=/bin/sh FB_DEV={fb_dev!r} MONITOR_MIRROR_WAIT_S={wait} MONITOR_FB_WAIT_S=0; "
        f"log() {{ printf '%s\\n' \"$*\" >> {posix(tmp_path)}/log; }}; . {posix(AGENT)}/lib/core/monitor.sh; "
        f"_monitor_spawn() {{ printf '%s\\n' \"$@\" > {posix(out)}; _monitor_pid=4242; }}; monitor_start"
    )
    subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    log = (tmp_path / "log").read_text(encoding="utf-8").splitlines() if (tmp_path / "log").exists() else []
    return (out.read_text(encoding="utf-8").splitlines() if out.exists() else None), log


def _fb_args(args: list[str]) -> list[str]:
    return [args[i + 1] for i, a in enumerate(args) if a == "--fb"]


@pytest.mark.parametrize("device", ["/dev/null", "/dev/zero"])
def test_without_a_mirror_the_monitor_is_pointed_at_the_device_the_script_tested(tmp_path, device):
    args, log = _start(tmp_path, device)
    assert args is not None
    assert _fb_args(args) == [device], "one --fb, and it is FB_DEV"
    assert args[args.index("--fb") - 1] != "--fb"
    assert f"monitor: no frame mirror from the GUI; serving {device} directly (a full video-memory read every tick)" in log


def test_with_a_mirror_the_monitor_serves_the_mirror_and_not_the_device(tmp_path):
    args, log = _start(tmp_path, "/dev/null", mirror=True)
    assert args is not None
    assert _fb_args(args) == [f"{posix(tmp_path)}/run/fb.mem"]
    assert not any("serving" in ln for ln in log)


def test_the_device_is_the_last_word_of_the_command_after_the_input_flag(tmp_path):
    args, _ = _start(tmp_path, "/dev/null")
    assert args is not None and args[-2:] == ["--fb", "/dev/null"] and "--input" in args


def test_a_device_that_is_not_there_still_waits_for_the_mirror_and_spawns_nothing(tmp_path):
    args, log = _start(tmp_path, f"{posix(tmp_path)}/no-such-fb")
    assert args is None
    assert any("waiting for the GUI's fb.mem" in ln for ln in log)


def test_inside_the_wait_for_the_mirror_nothing_is_spawned(tmp_path):
    args, _ = _start(tmp_path, "/dev/null", wait="60")
    assert args is None
