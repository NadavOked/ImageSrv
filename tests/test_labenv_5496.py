"""#5496 (a remainder of #4641) -- labenv.sh: how a lab overlay gives the agent's wait for a completion in the background a short clock.

DRAWER_FILL_STALL_S is 420 s in the product; a real agent could not be given 60 (no environment from init, two words on the kernel line,
a start hook in a subshell). `lab_env_load` reads `$LAB_ENV_FILE` ONLY when the image carries an overlay (`$LAB_OVERLAY_MARK`); the names it
may set are listed in it, the value is a whole number in range, and everything else is named in the log and not applied (principle 5).
The real function runs in bash; the last test runs the real clock of drawerhold.sh on the value the file gave.

**Negative control:** without labenv.sh (and its line in imagesrv-agent) nothing sets the variable: the stuck completion is waited for the
default 420 s -- the timeout of the last test -- and the others find no function.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import hygiene
from native import requires_native
from test_agent import AGENT, BASH, posix

pytestmark = requires_native(("bash", BASH), why="the agent's shell functions run for real")

LIMIT_S = 45


def _load(tmp_path: Path, file_text: str | None, *, mark: bool = True, pre: str = "") -> tuple[str, str]:
    """(the variable after the load -- `unset` when it is not set, the log)."""
    (tmp_path / "overlay.txt").write_text("overlay: /x\n") if mark else None
    if file_text is not None:
        (tmp_path / "lab-env").write_text(file_text, encoding="utf-8", newline="\n")
    script = (f"LAB_ENV_FILE={posix(tmp_path)}/lab-env; LAB_OVERLAY_MARK={posix(tmp_path)}/overlay.txt; {pre}\n"
              f"log() {{ printf '%s\\n' \"$*\" >> {posix(tmp_path)}/log; }}\n"
              f". {posix(AGENT)}/lib/core/labenv.sh; lab_env_load; echo \"rc=$?\"; echo \"v=${{DRAWER_FILL_STALL_S-unset}}\"")
    out = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False).stdout
    assert "rc=0" in out, out
    f = tmp_path / "log"
    return out.split("v=")[1].strip(), f.read_text(encoding="utf-8") if f.exists() else ""


def test_an_overlay_image_applies_the_value_and_says_so(tmp_path):
    v, log = _load(tmp_path, "# a lab's\nDRAWER_FILL_STALL_S=60\n")
    assert v == "60", (v, log)
    assert log.splitlines() == ["lab-env: DRAWER_FILL_STALL_S=60"], log


def test_a_product_image_has_no_overlay_mark_and_does_not_read_the_file(tmp_path):
    v, log = _load(tmp_path, "DRAWER_FILL_STALL_S=60\n", mark=False)
    assert (v, log) == ("unset", ""), (v, log)


def test_no_file_is_nothing(tmp_path):
    assert _load(tmp_path, None) == ("unset", "")


def test_a_name_that_is_not_on_the_list_is_named_and_not_applied(tmp_path):
    v, log = _load(tmp_path, "WAIT_DRAWER_S=5\nPATH=/evil\nDRAWER_FILL_STALL_S=70\n")
    assert v == "70", (v, log)
    assert "'WAIT_DRAWER_S' is not a name a lab overlay may set" in log and "'PATH' is not a name" in log, log


def test_a_value_that_is_not_a_whole_number_in_range_is_named_and_not_applied(tmp_path):
    for bad in ("", "0", "060", "4", "abc", "60s", "99999", "-60", "3601", "60 61", "$(id)"):
        t = tmp_path / ("c" + str(abs(hash(bad))))
        t.mkdir()
        v, log = _load(t, f"DRAWER_FILL_STALL_S={bad}\n")
        assert v == "unset" and "has a value that is not a whole number from 5 to 3600 -- not applied" in log, (bad, v, log)


def test_the_environment_wins_and_the_file_is_not_applied(tmp_path):
    v, log = _load(tmp_path, "DRAWER_FILL_STALL_S=60\n", pre="DRAWER_FILL_STALL_S=900;")
    assert v == "900" and "set in the environment" in log, (v, log)


def test_the_agent_reads_it_before_the_waits_and_the_timing_are_loaded():
    agent = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    i = agent.index('. "$LIB_DIR/labenv.sh"; lab_env_load')
    assert agent.index('. "$LIB_DIR/common.sh"') < i < agent.index('. "$LIB_DIR/timing.sh"') < agent.index('. "$LIB_DIR/waits.sh"')


def test_the_value_the_file_gave_is_the_clock_of_a_stuck_completion(tmp_path):
    """The whole chain: overlay mark + lab-env file -> lab_env_load -> `drawer_back all` stops a completion that does not move after 6 s, by name,
    not after the default 420 s."""
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True)
    (run / "chunk" / "back.sda").mkdir(parents=True)
    (run / "root" / "sys" / "block" / "sda").mkdir(parents=True)
    (run / "root" / "sys" / "block" / "sda" / "stat").write_text("0 0 0 0 0 0 100\n")
    (run / "targets" / "sda" / "state").write_text("writing\n")
    (run / "targets" / "sda" / "counter.index").write_text("0\n")
    (run / "restore.plan").write_text("1|x|x|ntfs|x|x|f|x|x|x|u\n")
    (tmp_path / "overlay.txt").write_text("overlay: /x\n")
    (tmp_path / "lab-env").write_text("DRAWER_FILL_STALL_S=6\n", newline="\n")
    script = tmp_path / "t.sh"
    script.write_text(rf'''
RUN_DIR="$1"; CHUNK_DIR="$1/chunk"; LOG_FILE="$1/agent.log"; STREAM_MODE=chunk; AGENT="$2"; SYSROOT="$1/root"
WAIT_DRAWER_S=300; WAIT_STREAM_STALL_S=120; WAIT_HELPER_S=5; WAIT_TIMED_OUT=99; WAIT_POLL_S=1
LAB_ENV_FILE="$3/lab-env"; LAB_OVERLAY_MARK="$3/overlay.txt"
log() {{ echo "$*" >> "$LOG_FILE"; }}
_chunk_beat() {{ :; }}
round_closed() {{ [ -e "$RUN_DIR/session-closed" ]; }}
fail_written_target() {{ echo "FAIL $1 $2" >> "$RUN_DIR/trace"; echo failed > "$RUN_DIR/targets/$1/state"; }}
drawer_plug_stop() {{ :; }}
. "$AGENT/lib/core/labenv.sh"; lab_env_load
. "$AGENT/lib/core/waits.sh"; . "$AGENT/lib/restore/drawerback.sh"; . "$AGENT/lib/restore/drawerhold.sh"
_db_strangers() {{ :; }}; _db_found() {{ return 1; }}
drawer_catchup_stop() {{ read -r _p _ < "$RUN_DIR/targets/$1/catchup"; kill -9 "$_p" 2> /dev/null; rm -f "$RUN_DIR/targets/$1/catchup"; echo "STOP $1" >> "$RUN_DIR/trace"; }}
sleep 120 & echo "$! sda 0" > "$RUN_DIR/targets/sda/catchup"
drawer_back all "" srv img sda; echo "rc=$?"
''', encoding="utf-8", newline="\n")
    t0 = time.monotonic()
    with open(tmp_path / "out.txt", "w") as out:
        try:
            rc = hygiene.run_group([BASH, posix(script), posix(run), posix(AGENT), posix(tmp_path)], stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.STDOUT, timeout=LIMIT_S).returncode
        except subprocess.TimeoutExpired:
            rc = -1
    took = time.monotonic() - t0
    trace = (run / "trace").read_text(encoding="utf-8") if (run / "trace").exists() else ""
    log = (run / "agent.log").read_text(encoding="utf-8") if (run / "agent.log").exists() else ""
    assert rc == 0 and took < 30, (rc, took, log)
    assert "lab-env: DRAWER_FILL_STALL_S=6" in log, log
    lines = trace.splitlines()
    assert lines[0] == "STOP sda" and lines[1].startswith("FAIL sda המגירה חזרה, וההשלמה של המגירה לא התקדמה 6 שניות"), lines
