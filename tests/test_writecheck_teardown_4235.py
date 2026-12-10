"""#4235: the write-check fixture's teardown frees again what it could not free the first time.

``tests/test_writecheck_1366.py`` makes loop devices and device-mapper targets and removes them in ``TEARDOWN``. On the
CI runner the first ``dmsetup remove`` can answer "busy" (udev is still probing the new node), and the loop under it then
cannot be detached either. The old script only *re-read* the leftovers ten times and never tried to free them again, so a
device that was a second late ended the test with ``teardown left behind: dm:wcerr... loop:/dev/loop4`` (28/11, stage of
v0.102.0), in a test whose own assertions had passed.

Here the script runs against stub ``dmsetup``/``losetup``/``umount`` binaries that behave like that runner: the first
``remove`` of every dm name fails as busy, and a loop cannot be detached while a dm target is still on the list. No root,
no devices -- the stubs keep their state in files, so this runs wherever there is a POSIX ``sh``.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from native import requires_native
from test_writecheck_1366 import TEARDOWN

pytestmark = requires_native("sh", "awk", "grep", paths=("/proc/mounts",), posix=True)

IDENT = "1x1"

DMSETUP = r'''#!/bin/sh
S=$STUB_STATE
case "$1" in
ls) [ -s "$S/dm" ] && sed 's/$/\t(253, 0)/' "$S/dm" || echo "No devices found" ;;
remove)
    n=$2
    grep -qxF "$n" "$S/dm" || { echo "device $n not found" >&2; exit 1; }
    [ -e "$S/never" ] && { echo "device $n is busy" >&2; exit 1; }
    if [ -s "$S/rounds" ]; then   # #5124: busy for this many removes of the name, then free
        c=$(cat "$S/count-$n" 2>/dev/null || echo 0); c=$((c + 1)); echo "$c" > "$S/count-$n"
        [ "$c" -gt "$(cat "$S/rounds")" ] || { echo "device $n is busy" >&2; exit 1; }
    else
        [ -e "$S/tried-$n" ] || { : > "$S/tried-$n"; echo "device $n is busy" >&2; exit 1; }
    fi
    grep -vxF "$n" "$S/dm" > "$S/dm.new"; mv "$S/dm.new" "$S/dm" ;;
esac
exit 0
'''

LOSETUP = r'''#!/bin/sh
S=$STUB_STATE
case "$1" in
-a) cat "$S/loops" ;;
-d)
    [ -s "$S/dm" ] && { echo "$2: device is busy" >&2; exit 1; }
    grep -vF "$2:" "$S/loops" > "$S/loops.new"; mv "$S/loops.new" "$S/loops" ;;
esac
exit 0
'''


def _teardown(tmp_path: Path, never: bool = False, busy_rounds: int = 0) -> subprocess.CompletedProcess:
    stubs, state, d = tmp_path / "bin", tmp_path / "state", tmp_path / "wc"
    for p in (stubs, state, d):
        p.mkdir()
    for name, body in (("dmsetup", DMSETUP), ("losetup", LOSETUP), ("umount", "#!/bin/sh\nexit 0\n")):
        (stubs / name).write_text(body, newline="\n")
        (stubs / name).chmod(0o755)
    (state / "dm").write_text("".join(f"{p}{IDENT}\n" for p in ("wcerr", "wczero", "wcwrap")), newline="\n")
    (state / "loops").write_text(f"/dev/loop4: [0000]:1 ({d}/good.img)\n/dev/loop5: [0000]:2 ({d}/wrapback.img)\n", newline="\n")
    (d / "devs").write_text(f"good /dev/loop4\nwrapback /dev/loop5\nerr /dev/mapper/wcerr{IDENT}\n", newline="\n")
    if never:
        (state / "never").write_text("", newline="\n")
    if busy_rounds:
        (state / "rounds").write_text(str(busy_rounds), newline="\n")
    # #5124: no real half-second between rounds -- the stubs answer at once, and the wait is the deadline, not a count of rounds
    (stubs / "sleep").write_text("#!/bin/sh\nexit 0\n", newline="\n")
    (stubs / "sleep").chmod(0o755)
    (tmp_path / "teardown.sh").write_text(TEARDOWN, newline="\n")
    env = {**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}", "STUB_STATE": str(state),
           "TEARDOWN_WAIT_S": "3" if never else "60"}   # a device that never goes: the whole wait, so a short one here
    return subprocess.run(["sh", str(tmp_path / "teardown.sh"), str(d), IDENT], capture_output=True, text=True,
                          env=env, timeout=120, stdin=subprocess.DEVNULL)


def test_a_dm_target_that_is_busy_the_first_time_is_freed_on_a_later_round(tmp_path):
    run = _teardown(tmp_path)
    assert run.returncode == 0, run.stdout + run.stderr
    assert (tmp_path / "state" / "dm").read_text() == "", "a dm name is still listed"
    assert (tmp_path / "state" / "loops").read_text() == "", "a loop is still attached"


def test_a_device_that_never_goes_is_still_a_named_failure(tmp_path):
    """The proof stays: retrying must not turn a leftover into a pass."""
    run = _teardown(tmp_path, never=True)
    assert run.returncode == 1, run.stdout + run.stderr
    assert "teardown left behind:" in run.stderr
    for name in ("wcerr", "wczero", "wcwrap"):
        assert f"dm:{name}{IDENT}" in run.stderr, run.stderr
    assert "loop:/dev/loop4" in run.stderr, run.stderr


def test_a_dm_target_that_stays_busy_for_more_than_ten_rounds_is_still_freed(tmp_path):
    """#5124: ten rounds (5 s) were the whole wait; udev on the loaded Testrunner held the node longer (10/12)."""
    run = _teardown(tmp_path, busy_rounds=40)
    assert run.returncode == 0, run.stdout + run.stderr
    assert (tmp_path / "state" / "dm").read_text() == "", "a dm name is still listed"
    assert (tmp_path / "state" / "loops").read_text() == "", "a loop is still attached"
