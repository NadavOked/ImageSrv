"""#5424 -- `splash_draw` (agent/lib/gui/splash.sh): when `head -c 4` cannot build the frame, no `splash.frame` is left behind.

Every other failure path of `splash_draw` removes `$RUN_DIR/splash.frame` and says why; this one (the first `head`, which makes the file with its `>`) said
"splash: cannot build the frame", returned 1 and left an EMPTY file in the tmpfs `$RUN_DIR`. Here the framebuffer is a temp file, the sysfs a tree built in a
temp dir, and `head` a shell function that fails the way a real one does when it cannot read the block.

Negative control: on the code before the fix the first test finds the empty file; the failure itself (the log line and rc 1) is the same on both.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"
FB_BYTES = b"FB-UNTOUCHED"


def _draw(tmp_path: Path, pre: str) -> tuple[int, list[str], Path, bytes]:
    run, splash, root = tmp_path / "run", tmp_path / "splash", tmp_path / "root"
    fb = tmp_path / "fb0"
    for d in (run, splash):
        d.mkdir(parents=True)
    fb.write_bytes(FB_BYTES)
    gfx = root / "sys" / "class" / "graphics" / "fb0"
    gfx.mkdir(parents=True)
    for name, text in (("virtual_size", "8,4"), ("stride", "32"), ("bits_per_pixel", "32")):
        (gfx / name).write_text(text + "\n", encoding="utf-8", newline="\n")
    (splash / "splash-4x2.raw").write_bytes(b"".join(bytes([x + 1, y + 1, 7, 255]) for y in range(2) for x in range(4)))
    script = (f"RUN_DIR={posix(run)!r}; SYSROOT={posix(root)!r}; FB_DEV={posix(fb)!r}; "
              "log() { printf '%s\\n' \"$*\" >> \"$RUN_DIR/log\"; }; "
              f". {posix(AGENT)}/lib/gui/splash.sh; SPLASH_DIR={posix(splash)!r}; {pre} splash_draw; echo rc=$?")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120, check=False)
    log = run / "log"
    return int(proc.stdout.splitlines()[-1].removeprefix("rc=")), (log.read_text(encoding="utf-8").splitlines() if log.exists() else []), run, fb.read_bytes()


def test_a_head_that_cannot_build_the_frame_leaves_no_frame_file_behind(tmp_path):
    rc, log, run, fb = _draw(tmp_path, "head() { return 1; };")
    assert rc == 1
    assert log == ["splash: cannot build the frame"]
    assert not (run / "splash.frame").exists()
    assert not (run / "splash.frame.part").exists()
    assert fb == FB_BYTES


def test_the_same_run_with_a_working_head_still_paints_and_leaves_no_frame_file(tmp_path):
    rc, log, run, fb = _draw(tmp_path, "")
    assert (rc, log) == (0, ["splash: the static screen is up (8x4)"])
    assert not (run / "splash.frame").exists()
    assert fb != FB_BYTES and len(fb) == 32 * 4
