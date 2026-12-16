"""#5454 (child of #5173) -- monitor.sh: the supervised RFB monitor, behind its own kernel-line gate.

The real functions run in bash. Everything around them is a stub in a temp directory: the PATH is a small farm of symlinks to the real `setsid`, `od`, `dd`, `tr`, `mv`...
plus stubs for `date`, `sleep` and `nice` that record what they were asked and read their answers from files; the monitor "binary" is a shell script that records its
arguments, and the framebuffer device is `/dev/null` (a character device) or a file. Nothing touches the network or a screen. `_monitor_spawn` is stubbed in the
gate tests (it prints the command line it would start) and real in the few tests that need a supervisor, which every test kills at the end (`pkill -f <temp dir>`).

What is pinned: the order of the gates (flag, running supervisor, waiter marker, role, IP, binary, secret, server address), the exact command line, the one-time log lines,
the 60 second mirror wait, the waiter's count and its marker, the secret (32 lowercase hex, mode 600, drawn once), and the supervisor loop (new session, SIGHUP ignored,
output appended to the log, restart after 5 s with the helper's run time).
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH

pytestmark = requires_native(("bash", BASH), "setsid", "pkill", "sh", "dd", "od", "tr", "mv", "cat", "mkdir", "rm", "readlink", "touch", "sleep")

AGENT = Path(__file__).resolve().parent.parent / "agent"
REAL_SLEEP = shutil.which("sleep") or "sleep"
PKILL = shutil.which("pkill") or "pkill"
FARM_TOOLS = ("setsid", "sh", "dd", "od", "tr", "mv", "cat", "mkdir", "rm", "readlink", "touch")

PRELUDE = """\
# box @NT@ (the whole script is in the command line: `pkill -f` finds the shells that outlive a test)
REAL=@REAL@
RUN_DIR="$NT/run"; LOG_FILE="$NT/agent.log"
IMAGESRV_MONITOR=1; D_ROLE=build; IP=10.9.8.7; IMAGESRV_SERVER=http://10.1.2.3:7712
MONITOR_BIN="$NT/imagesrv-monitor"; FB_DEV="$NT/no-such-fb"
@LOG@
touch_begin() { echo begin >> "$NT/touch"; }
touch_end() { echo "end $*" >> "$NT/touch"; }
bg_detach_fds() { echo detach >> "$NT/detach"; }
waitfor() { _w=0; while ! eval "$1"; do _w=$((_w + 1)); [ "$_w" -lt 200 ] || return 1; "$REAL" 0.05; done; }
@PRE@
. @AGENT@/lib/core/ports.sh
. @AGENT@/lib/core/monitor.sh
@SPAWN@
@BODY@
"""
LOG_STDOUT = 'log() { echo "LOG:$*"; }'
LOG_FILE_MODE = 'log() { echo "LOG:$*" >> "$NT/log"; }'
SPAWN_STUB = '_monitor_spawn() { echo "SPAWN:$*"; _monitor_pid=$$; }'

FAKE_DATE = '#!/bin/sh\n[ ! -e "$NT/date.fail" ] || exit 1\necho "$(cat "$NT/date.now")"\n'
FAKE_SLEEP = '#!/bin/sh\necho "$*" >> "$NT/sleep.args"\n"@REAL@" 0.03\n[ ! -e "$NT/sleep.fail" ]\n'
FAKE_NICE = '#!/bin/sh\necho "$*" >> "$NT/nice.args"\nshift 2\nexec "$@"\n'
FAKE_MONITOR = """#!/bin/sh
{ echo START; for a in "$@"; do echo "$a"; done; echo END; } >> "$NT/mon.args"
echo hello-out
echo hello-err >&2
echo "stdin=$(readlink /proc/self/fd/0)" >> "$NT/mon.stdin"
[ ! -e "$NT/mon.step" ] || echo $(( $(cat "$NT/date.now") + $(cat "$NT/mon.step") )) > "$NT/date.now"
if [ -e "$NT/mon.exit" ]; then exit "$(cat "$NT/mon.exit")"; fi
exec "@REAL@" 60
"""
SECRET = "0a0b0c0d0e0f10111213141516171819"
OD_GOOD = "od() { printf ' 0a 0b 0c 0d 0e 0f 10 11 12 13 14 15 16 17 18 19\\n'; }"


class Result:
    def __init__(self, rc: int, out: str, err: str):
        self.rc, self.out, self.err = rc, out, err

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()

    def kv(self) -> dict[str, str]:
        return dict(ln.split("=", 1) for ln in self.lines if "=" in ln and not ln.startswith(("LOG:", "SPAWN:")))


def _script(path: Path, text: str) -> None:
    path.write_text(text.replace("@REAL@", REAL_SLEEP), encoding="utf-8", newline="\n")
    path.chmod(0o755)


class Box:
    def __init__(self, tmp_path: Path, *, nice: bool = True):
        self.nt = tmp_path / "nt"
        (self.nt / "run").mkdir(parents=True)
        self.run_dir = self.nt / "run"
        bin_dir = self.nt / "bin"
        bin_dir.mkdir()
        for tool in FARM_TOOLS:
            (bin_dir / tool).symlink_to(shutil.which(tool))
        _script(bin_dir / "date", FAKE_DATE)
        _script(bin_dir / "sleep", FAKE_SLEEP)
        if nice:
            _script(bin_dir / "nice", FAKE_NICE)
        _script(self.nt / "imagesrv-monitor", FAKE_MONITOR)
        self.write("date.now", "100")
        self.env = {"PATH": str(bin_dir), "NT": str(self.nt)}

    def write(self, name: str, text: str) -> Path:
        p = self.nt / name
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def secret(self, text: str = SECRET + "\n") -> Path:
        p = self.run_dir / "monitor.secret"
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def run(self, body: str, *, pre: str = "", logfile: bool = False, spawn_stub: bool = False, stdin_pipe: bool = False, timeout: int = 60) -> Result:
        script = (PRELUDE.replace("@REAL@", REAL_SLEEP).replace("@LOG@", LOG_FILE_MODE if logfile else LOG_STDOUT).replace("@NT@", str(self.nt)).replace("@PRE@", pre)
                  .replace("@AGENT@", str(AGENT).replace("\\", "/")).replace("@SPAWN@", SPAWN_STUB if spawn_stub else "").replace("@BODY@", body))
        out, err = self.nt / "o.txt", self.nt / "e.txt"
        with out.open("wb") as fo, err.open("wb") as fe:
            stdin = subprocess.PIPE if stdin_pipe else subprocess.DEVNULL   # a pipe on stdin: what a caller's descriptor looks like if the job did not let go of it
            proc = subprocess.run([BASH, "--norc", "--noprofile", "-c", script], stdout=fo, stderr=fe, env=self.env, timeout=timeout, check=False, stdin=stdin)
        return Result(proc.returncode, out.read_text(encoding="utf-8", errors="replace"), err.read_text(encoding="utf-8", errors="replace"))

    def reap(self) -> None:
        subprocess.run([PKILL, "-9", "-f", "--", re.escape(str(self.nt))], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    def text(self, name: str) -> str:
        p = self.nt / name
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def lines(self, name: str) -> list[str]:
        return self.text(name).splitlines()

    def runs(self, name: str = "mon.args") -> list[list[str]]:
        out: list[list[str]] = []
        for ln in self.text(name).splitlines():
            if ln == "START":
                out.append([])
            elif ln != "END":
                out[-1].append(ln)
        return out


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    yield b
    b.reap()


@pytest.fixture
def box_no_nice(tmp_path):
    b = Box(tmp_path, nice=False)
    yield b
    b.reap()


def spawned(res: Result) -> list[str]:
    return [ln.removeprefix("SPAWN:") for ln in res.lines if ln.startswith("SPAWN:")]


def logged(res: Result) -> list[str]:
    return [ln.removeprefix("LOG:") for ln in res.lines if ln.startswith("LOG:")]


def cmdline(b: Box, *, fb: str = "", input_flag: str = "--input", nice: bool = True) -> str:
    head = "nice -n 10 " if nice else ""
    tail = f" {input_flag}" if input_flag else ""
    tail += f" --fb {fb}" if fb else ""
    return (f"{head}{b.nt}/imagesrv-monitor --bind 10.9.8.7 --port 7710 --fps 10 --secret-file {b.run_dir}/monitor.secret --allow-from 10.1.2.3{tail}")


# --- the defaults and the secret file's place ----------------------------------------------------------------------------------------------------------------------------


def test_the_defaults_are_the_installed_binary_the_first_framebuffer_and_the_one_port(box):
    r = box.run('echo "bin=$MONITOR_BIN fb=$FB_DEV port=$MONITOR_PORT"', pre="unset MONITOR_BIN FB_DEV MONITOR_PORT")
    assert r.rc == 0 and r.out == "bin=/usr/bin/imagesrv-monitor fb=/dev/fb0 port=7710\n"
    r = box.run('echo "bin=$MONITOR_BIN fb=$FB_DEV port=$MONITOR_PORT"', pre="MONITOR_BIN=/x/mon; FB_DEV=/dev/fb7; MONITOR_PORT=9999")
    assert r.out == "bin=/x/mon fb=/dev/fb7 port=9999\n"


def test_the_secret_lives_in_the_override_else_the_run_dir_else_run_imagesrv(box):
    r = box.run('MONITOR_SECRET_FILE=/o/override; echo "1=$(_monitor_secret_file)"; unset MONITOR_SECRET_FILE; echo "2=$(_monitor_secret_file)"; '
                'unset RUN_DIR; echo "3=$(_monitor_secret_file)"; MONITOR_SECRET_FILE=; RUN_DIR=/r; echo "4=$(_monitor_secret_file)"')
    assert r.kv() == {"1": "/o/override", "2": f"{box.run_dir}/monitor.secret", "3": "/run/imagesrv/monitor.secret", "4": "/r/monitor.secret"}


# --- the address the monitor accepts connections from --------------------------------------------------------------------------------------------------------------------


SERVER_CASES = [
    ("http://10.1.2.3:7712", "10.1.2.3"), ("https://10.1.2.3:4443", "10.1.2.3"), ("10.1.2.3:7712", "10.1.2.3"), ("10.1.2.3", "10.1.2.3"),
    ("http://10.1.2.3/images", "10.1.2.3"), ("https://10.1.2.3:4443/x/y:z", "10.1.2.3"), ("http://192.168.100.200:1", "192.168.100.200"),
    ("", None), ("server", None), ("server:7712", None), ("http://server:7712", None), ("1.2.3", None), ("http://1.2.3:80", None), ("http://[::1]:7712", None),
    ("ftp://10.1.2.3", None), ("/10.1.2.3", None), ("http://10.1.2.3/a/b", "10.1.2.3"), ("https://10.1.2.3/a/b:c", "10.1.2.3"),
    ("http://10.1.2.3:80:90", "10.1.2.3"),
]


def test_the_server_address_is_the_ipv4_of_imagesrv_server_or_nothing(box):
    body = "set -u\n" + "".join(f"IMAGESRV_SERVER='{v}'; o=$(_monitor_server_ip 2>>\"$NT/err\"); echo \"{i}=$?:$o\"\n" for i, (v, _) in enumerate(SERVER_CASES))
    body += "unset IMAGESRV_SERVER; o=$(_monitor_server_ip 2>>\"$NT/err\"); echo \"unset=$?:$o\"\n"
    body += "IMAGESRV_SERVER=http://10.1.2.3:7712; _monitor_server_ip > \"$NT/ip.out\"; echo \"direct=$?\"\n"
    got = box.run(body).kv()
    want = {str(i): (f"0:{ip}" if ip else "1:") for i, (_, ip) in enumerate(SERVER_CASES)}
    want["unset"] = "1:"
    want["direct"] = "0"
    assert got == want
    assert box.text("err") == "", "an unset IMAGESRV_SERVER is a quiet refusal even under `set -u`"
    assert box.text("ip.out") == "10.1.2.3", "the address and nothing else: no newline"


# --- the boot secret ------------------------------------------------------------------------------------------------------------------------------------------------------


def test_the_secret_is_drawn_once_written_with_mode_600_and_read_back_the_next_time(box):
    r = box.run(OD_GOOD + '\nu0=$(umask); monitor_secret > "$NT/s1.out"; echo "rc=$?"; echo "umask=$u0/$(umask)"\n'
                "od() { printf ' ff ff ff ff ff ff ff ff ff ff ff ff ff ff ff ff\\n'; }\n"
                'monitor_secret > "$NT/s2.out"; echo "again=$?"')
    assert r.kv() == {"rc": "0", "umask": r.kv()["umask"], "again": "0"}
    u0, _, u1 = r.kv()["umask"].partition("/")
    assert u0 == u1, "the umask 077 is for the one write, not for the caller"
    assert box.text("s1.out") == SECRET and box.text("s2.out") == SECRET, "the secret and nothing else on stdout: no newline"
    f = box.run_dir / "monitor.secret"
    assert f.read_text() == SECRET + "\n"
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert sorted(p.name for p in box.run_dir.iterdir()) == ["monitor.secret"], "no .tmp left behind"


def test_the_real_draw_is_32_lowercase_hex_and_is_the_same_the_second_time(box):
    r = box.run('s1=$(monitor_secret); s2=$(monitor_secret); echo "s1=$s1"; echo "s2=$s2"; rm -f "$RUN_DIR/monitor.secret"; s3=$(monitor_secret); echo "s3=$s3"')
    kv = r.kv()
    assert re.fullmatch(r"[0-9a-f]{32}", kv["s1"]) and kv["s2"] == kv["s1"]
    assert re.fullmatch(r"[0-9a-f]{32}", kv["s3"]) and kv["s3"] != kv["s1"], "a new draw comes from /dev/urandom, not from a constant"
    assert kv["s1"] != "0" * 32 and kv["s3"] != "0" * 32
    assert (box.run_dir / "monitor.secret").read_text() == kv["s3"] + "\n"


@pytest.mark.parametrize("od_out", ["15 bytes", "17 bytes", "not hex", "upper case", "nothing"])
def test_a_draw_that_is_not_32_lowercase_hex_is_no_secret_at_all(box, od_out):
    outs = {"15 bytes": " 0a" * 15, "17 bytes": " 0a" * 17, "not hex": " zz" * 16, "upper case": " 0A" * 16, "nothing": ""}
    r = box.run(f"od() {{ printf '%s\\n' '{outs[od_out]}'; }}\n" 's=$(monitor_secret 2>"$NT/err"); echo "rc=$?"; echo "s=<$s>"')
    assert r.kv() == {"rc": "1", "s": "<>"}
    assert box.text("err") == "LOG:monitor: could not draw a boot secret\n", "the line goes to stderr: stdout is the caller's capture"
    assert list(box.run_dir.iterdir()) == [], "nothing is written"


def test_an_existing_secret_is_validated_not_redrawn(box):
    cases = [("valid, no newline", SECRET, 0), ("valid", SECRET + "\n", 0), ("31 chars", SECRET[:-1] + "\n", 1), ("33 chars", SECRET + "0\n", 1),
             ("upper case", SECRET.upper() + "\n", 1), ("a g", "g" + SECRET[1:] + "\n", 1), ("only a newline", "\n", 1), ("a space", SECRET[:10] + " " + SECRET[11:] + "\n", 1)]
    body = OD_GOOD.replace("0a 0b", "11 11") + "\n"
    for i, (_, text, _) in enumerate(cases):
        body += f"printf '%s' '{text}' > \"$RUN_DIR/monitor.secret\"; s=$(monitor_secret); echo \"{i}=$?:$s:$(cat \"$RUN_DIR/monitor.secret\")\"\n"
    got = box.run(body).kv()
    for i, (name, text, rc) in enumerate(cases):
        assert got[str(i)] == f"{rc}:{text.strip() if rc == 0 else ''}:{text.rstrip(chr(10))}", name


def test_an_empty_secret_file_is_drawn_again(box):
    box.secret("")
    r = box.run(OD_GOOD + '\ns=$(monitor_secret); echo "rc=$? s=$s"')
    assert r.kv() == {"rc": "0 s=" + SECRET}
    assert (box.run_dir / "monitor.secret").read_text() == SECRET + "\n"


def test_a_secret_that_cannot_be_written_is_no_secret(box):
    r = box.run(OD_GOOD + '\nRUN_DIR="$NT/no-such-dir"; s=$(monitor_secret 2>/dev/null); echo "dir=$?:$s"\nRUN_DIR="$NT/run"\nmv() { return 1; }\n'
                's=$(monitor_secret); echo "mv=$?:$s"\n')
    assert r.kv() == {"dir": "1:", "mv": "1:"}
    assert not (box.run_dir / "monitor.secret").exists()
    assert r.err == "", "a failed rename is the end of it: the file that is not there is not read, so nothing complains"


def test_the_secret_is_the_sixteen_bytes_read_in_order_as_two_hex_digits_each(box):
    r = box.run("dd() { printf '\\000\\001\\002\\003\\004\\005\\006\\007\\010\\011\\012\\013\\014\\015\\016\\017'; }\n"
                'monitor_secret > "$NT/s.out"; echo "rc=$?"')
    assert r.kv() == {"rc": "0"} and box.text("s.out") == "000102030405060708090a0b0c0d0e0f"


def test_a_secret_file_split_over_lines_is_read_as_one_secret(box):
    box.secret("0123456789abcdef\n0123456789abcdef\n")
    r = box.run('monitor_secret > "$NT/s.out"; echo "rc=$?"')
    assert r.kv() == {"rc": "0"} and box.text("s.out") == "0123456789abcdef0123456789abcdef"


# --- is a supervisor up ---------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_supervisor_is_up_when_the_variable_or_the_pid_file_names_a_live_process(box):
    pidf = '"$RUN_DIR/monitor.pid"'
    r = box.run(
        '"$REAL" 30 & LIVE=$!; "$REAL" 0 & DEAD=$!; wait $DEAD\n'
        'chk() { _monitor_alive 2>>"$NT/err"; echo "$1=$?"; }\n'
        'chk none\n'
        '_monitor_pid=$LIVE; chk var_live; _monitor_pid=$DEAD; chk var_dead; _monitor_pid=\n'
        f'echo $LIVE > {pidf}; chk file_live; echo $DEAD > {pidf}; chk file_dead; : > {pidf}; chk file_empty; echo > {pidf}; chk file_newline; rm -f {pidf}; chk file_gone\n'
        f'_monitor_pid=$DEAD; echo $LIVE > {pidf}; chk dead_var_live_file\n'
        f'_monitor_pid=$LIVE; echo $DEAD > {pidf}; chk live_var_dead_file\n'
        'kill $LIVE')
    assert r.kv() == {"none": "1", "var_live": "0", "var_dead": "1", "file_live": "0", "file_dead": "1", "file_empty": "1", "file_newline": "1", "file_gone": "1",
                      "dead_var_live_file": "0", "live_var_dead_file": "0"}
    assert box.text("err") == "", "a missing pid file is a quiet no"


# --- the supervisor (real) ------------------------------------------------------------------------------------------------------------------------------------------------


def _spawn_real(box: Box, *, args: str = '"$MONITOR_BIN" --x "two words" y', wait: str = "[ -s \"$NT/mon.args\" ]", pre: str = "", stdin_pipe: bool = False) -> Result:
    return box.run(f'_monitor_spawn {args}\necho "pid=$_monitor_pid"; echo "file=$(cat "$RUN_DIR/monitor.pid")"\nwaitfor \'{wait}\'; echo "wait=$?"\n', pre=pre, stdin_pipe=stdin_pipe)


def test_the_spawn_starts_the_helper_with_the_arguments_whole_and_says_its_pid(box):
    (box.run_dir / "monitor.pid").write_text("99999\n")   # the pid of an earlier supervisor: the file is replaced, not appended to
    r = _spawn_real(box, stdin_pipe=True)
    kv = r.kv()
    assert kv["wait"] == "0" and kv["pid"] == kv["file"] and int(kv["pid"]) > 1
    assert (box.run_dir / "monitor.pid").read_text() == kv["pid"] + "\n"
    assert box.runs() == [["--x", "two words", "y"]]
    assert box.text("mon.stdin") == "stdin=/dev/null\n"
    os.kill(int(kv["pid"]), 0)   # still up: the helper blocks and the supervisor waits for it
    assert os.readlink(f"/proc/{kv['pid']}/fd/0") == "/dev/null", "the supervisor does not hold the caller's stdin"


def test_the_supervisor_is_its_own_session_leader_and_survives_a_hangup(box):
    pid = int(_spawn_real(box).kv()["pid"])
    assert (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[3] == str(pid), "setsid: its session id is its own pid"
    os.kill(pid, 1)   # SIGHUP
    time.sleep(0.3)
    os.kill(pid, 0)
    assert len(box.runs()) == 1, "the helper was not restarted by the hangup"


def test_helper_output_goes_to_the_log_appended_and_a_dead_helper_is_restarted_after_five_seconds(box):
    box.write("mon.exit", "7")
    box.write("mon.step", "7")
    box.write("agent.log", "OLD\n")
    r = _spawn_real(box, wait='[ "$(cat "$NT/sleep.args" 2>/dev/null)" ]')
    assert r.kv()["wait"] == "0"
    deadline = time.time() + 10
    while len(box.runs()) < 2 and time.time() < deadline:
        time.sleep(0.05)
    assert len(box.runs()) >= 2, "restarted"
    lines = box.text("agent.log").splitlines()
    assert lines[:5] == ["OLD", "hello-out", "hello-err", "monitor: helper exited (rc=7); restarting in 5s", "touch B-NET-27: helper ran 7s rc=7"]
    assert "monitor: restart sleep interrupted" not in lines, "a sleep that ends well is not an interrupted one"
    assert set(box.text("sleep.args").split("\n")) <= {"5", ""} and "5" in box.text("sleep.args")


def test_a_sleep_that_fails_is_said_and_the_loop_goes_on(box):
    box.write("mon.exit", "3")
    box.write("sleep.fail", "")
    _spawn_real(box)
    deadline = time.time() + 10
    while len(box.runs()) < 3 and time.time() < deadline:
        time.sleep(0.05)
    assert len(box.runs()) >= 3
    log = box.text("agent.log").splitlines()
    assert log.count("monitor: restart sleep interrupted") >= 2
    assert "monitor: helper exited (rc=3); restarting in 5s" in log


# --- _monitor_launch ------------------------------------------------------------------------------------------------------------------------------------------------------


LAUNCH = '_msf="$RUN_DIR/monitor.secret"; _allow=10.1.2.3; _monitor_input=--input\n'


def test_a_frame_file_is_served_with_the_exact_command_line_at_nice_10(box):
    (box.run_dir / "fb.mem").write_text("x")
    r = box.run(LAUNCH + '_monitor_launch; echo "rc=$?"', spawn_stub=True)
    assert r.lines == ["SPAWN:" + cmdline(box, fb=f"{box.run_dir}/fb.mem"), "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)", "rc=0"]


def test_without_input_the_monitor_is_view_only_and_says_so(box):
    (box.run_dir / "fb.mem").write_text("x")
    r = box.run(LAUNCH.replace("--input", "") + '_monitor_launch; echo "rc=$?"', spawn_stub=True)
    assert spawned(r) == [cmdline(box, fb=f"{box.run_dir}/fb.mem", input_flag="")]
    assert logged(r) == ["monitor: supervisor started on 10.9.8.7:7710 (view only)"]


def test_no_nice_is_said_and_the_monitor_runs_at_normal_priority(box_no_nice):
    b = box_no_nice
    (b.run_dir / "fb.mem").write_text("x")
    r = b.run(LAUNCH + '_monitor_launch; echo "rc=$?"', spawn_stub=True)
    assert r.lines == ["LOG:monitor: no nice; running at normal priority", "SPAWN:" + cmdline(b, fb=f"{b.run_dir}/fb.mem", nice=False),
                       "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)", "rc=0"]


def test_the_port_the_monitor_listens_on_is_monitor_port(box):
    (box.run_dir / "fb.mem").write_text("x")
    r = box.run(LAUNCH + '_monitor_launch', pre="MONITOR_PORT=4242", spawn_stub=True)
    assert "--port 4242 " in spawned(r)[0] and "10.9.8.7:4242" in logged(r)[0]


def test_an_empty_frame_file_is_no_frame(box):
    (box.run_dir / "fb.mem").write_text("")
    r = box.run(LAUNCH + '_monitor_launch; echo "rc=$?"', spawn_stub=True)
    assert r.kv() == {"rc": "1"} and spawned(r) == []
    assert logged(r) == [f"monitor: no {box.nt}/no-such-fb; waiting for the GUI's fb.mem"]


def test_with_no_framebuffer_device_it_waits_for_the_gui_and_says_so_once(box):
    r = box.run(LAUNCH + '_monitor_launch; echo "1=$?"; _monitor_launch; echo "2=$?"', spawn_stub=True)
    assert r.lines == [f"LOG:monitor: no {box.nt}/no-such-fb; waiting for the GUI's fb.mem", "1=1", "2=1"], "said by the first call, not by the second"
    (box.nt / "plain").write_text("a file is not a device")
    r = box.run(LAUNCH + '_monitor_launch; echo "1=$?"', spawn_stub=True, pre=f'FB_DEV="{box.nt}/plain"')
    assert r.lines == [f"LOG:monitor: no {box.nt}/plain; waiting for the GUI's fb.mem", "1=1"]


def test_the_frame_file_wins_over_a_framebuffer_device(box):
    (box.run_dir / "fb.mem").write_text("x")
    r = box.run(LAUNCH + '_monitor_launch; echo "rc=$?"', spawn_stub=True, pre="FB_DEV=/dev/null")
    assert r.kv() == {"rc": "0"}
    assert spawned(r) == [cmdline(box, fb=f"{box.run_dir}/fb.mem")]
    assert logged(r) == ["monitor: supervisor started on 10.9.8.7:7710 (input enabled)"]


def _at(t: int, tag: str) -> str:
    return f'echo {t} > "$NT/date.now"; _monitor_launch; echo "{tag}=$?"\n'


def test_a_device_without_a_mirror_is_given_60_seconds_from_the_first_look_then_served_directly(box):
    r = box.run(LAUNCH + _at(1000, "t0") + _at(1059, "t59") + _at(1060, "t60"), spawn_stub=True, pre="FB_DEV=/dev/null")
    assert r.lines == [f"LOG:monitor: waiting for the GUI's frame mirror {box.run_dir}/fb.mem", "t0=1", "t59=1",
                       "LOG:monitor: no frame mirror from the GUI; serving /dev/null directly (a full video-memory read every tick)",
                       "SPAWN:" + cmdline(box, fb="/dev/null"),   # #5463: the device the log names is passed to the monitor
                       "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)", "t60=0"]


def test_the_mirror_wait_is_monitor_mirror_wait_s(box):
    r = box.run(LAUNCH + _at(1000, "t0") + _at(1004, "t4") + _at(1005, "t5"), spawn_stub=True, pre="FB_DEV=/dev/null; MONITOR_MIRROR_WAIT_S=5")
    assert [ln for ln in r.lines if "=" in ln and not ln.startswith(("LOG:", "SPAWN:"))] == ["t0=1", "t4=1", "t5=0"]
    r = box.run(LAUNCH + _at(1000, "t0") + _at(1000, "t0again"), spawn_stub=True, pre="FB_DEV=/dev/null; MONITOR_MIRROR_WAIT_S=0")
    assert r.kv() == {"t0": "0", "t0again": "0"}, "no wait asked for: served at once"
    r = box.run(LAUNCH + _at(1000, "t0") + _at(1059, "t59") + _at(1060, "t60"), spawn_stub=True, pre="FB_DEV=/dev/null; MONITOR_MIRROR_WAIT_S=")
    assert [ln for ln in r.lines if "=" in ln and not ln.startswith(("LOG:", "SPAWN:"))] == ["t0=1", "t59=1", "t60=0"], "an empty setting is the default 60"


def test_the_clock_going_bad_after_the_first_look_ends_the_wait(box):
    r = box.run(LAUNCH + _at(1000, "t0") + 'echo garbage > "$NT/date.now"; _monitor_launch; echo "bad=$?"\n', spawn_stub=True, pre="FB_DEV=/dev/null")
    assert r.lines == [f"LOG:monitor: waiting for the GUI's frame mirror {box.run_dir}/fb.mem", "t0=1",
                       "LOG:monitor: no frame mirror from the GUI; serving /dev/null directly (a full video-memory read every tick)",
                       "SPAWN:" + cmdline(box, fb="/dev/null"), "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)", "bad=0"]


@pytest.mark.parametrize("how", ["garbage", "failing", "empty"])
def test_a_clock_that_cannot_be_read_does_not_hold_the_monitor_back(box, how):
    prep = {"garbage": 'echo abc > "$NT/date.now"', "failing": ': > "$NT/date.fail"', "empty": ': > "$NT/date.now"'}[how]
    r = box.run(LAUNCH + prep + '\n_monitor_launch; echo "rc=$?"', spawn_stub=True, pre="FB_DEV=/dev/null")
    assert r.lines == ["LOG:monitor: no frame mirror from the GUI; serving /dev/null directly (a full video-memory read every tick)",
                       "SPAWN:" + cmdline(box, fb="/dev/null"), "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)", "rc=0"]


# --- monitor_start: the gates ---------------------------------------------------------------------------------------------------------------------------------------------


def _case(name: str, setup: str = "") -> str:
    return f'( {setup}\n monitor_start; echo "{name}=$?" )\n'


def _ready(b: Box) -> None:
    b.secret()
    (b.run_dir / "fb.mem").write_text("x")


def _by_case(res: Result) -> dict[str, tuple[str, list[str]]]:
    """-> {case: (rc, the lines printed before it)}"""
    out: dict[str, tuple[str, list[str]]] = {}
    pending: list[str] = []
    for ln in res.lines:
        m = re.fullmatch(r"(\w+)=(\d+)", ln)
        if m:
            out[m.group(1)] = (m.group(2), pending)
            pending = []
        else:
            pending.append(ln)
    return out


def test_monitor_start_does_nothing_unless_the_flag_is_exactly_1(box):
    _ready(box)
    body = "".join(_case(f"f{i}", f"IMAGESRV_MONITOR='{v}';") for i, v in enumerate(["0", "2", "", "yes", "11"]))
    body += _case("unset", "unset IMAGESRV_MONITOR;")
    got = _by_case(box.run(body, spawn_stub=True))
    assert got == {k: ("0", []) for k in ("f0", "f1", "f2", "f3", "f4", "unset")}


def test_a_supervisor_that_is_up_is_left_alone(box):
    _ready(box)
    r = box.run('"$REAL" 30 & LIVE=$!\n' + _case("var", "_monitor_pid=$LIVE;") + _case("file", 'echo $LIVE > "$RUN_DIR/monitor.pid";') + 'kill $LIVE\n', spawn_stub=True)
    assert _by_case(r) == {"var": ("0", []), "file": ("0", [])}


def test_a_waiter_that_is_up_makes_monitor_start_say_not_yet_and_do_nothing_else(box):
    _ready(box)
    mw = '"$RUN_DIR/monitor.waiter"'
    r = box.run('"$REAL" 30 & LIVE=$!; "$REAL" 0 & DEAD=$!; wait $DEAD\n'
                + _case("live", f"echo $LIVE > {mw};") + _case("dead", f"echo $DEAD > {mw};") + _case("empty", f": > {mw};") + _case("newline", f"echo > {mw};")
                + 'kill $LIVE\n', spawn_stub=True)
    got = _by_case(r)
    assert got["live"] == ("1", [])
    for name in ("dead", "empty", "newline"):
        assert got[name] == ("0", [f"SPAWN:{cmdline(box, fb=f'{box.run_dir}/fb.mem')}", "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)"]), name


def test_only_a_build_machine_or_a_cloner_gets_a_monitor_and_both_get_input(box):
    _ready(box)
    body = "".join(_case(f"r_{n}", f"D_ROLE='{role}';") for n, role in (("build", "build"), ("cloner", "cloner"), ("classroom", "classroom"), ("student", "student"), ("empty", ""),
                                                                       ("Build", "Build"), ("cloner2", "cloner2")))
    body += _case("unset", "unset D_ROLE;")
    got = _by_case(box.run(body, spawn_stub=True))
    started = (f"SPAWN:{cmdline(box, fb=f'{box.run_dir}/fb.mem')}", "LOG:monitor: supervisor started on 10.9.8.7:7710 (input enabled)")
    assert got["r_build"] == ("0", list(started)) and got["r_cloner"] == ("0", list(started))
    for name in ("r_classroom", "r_student", "r_empty", "r_Build", "r_cloner2", "unset"):
        assert got[name] == ("0", []), name


def test_the_role_gate_comes_before_every_other_check(box):
    got = _by_case(box.run(_case("classroom", "D_ROLE=classroom; IP=;") + _case("student", "D_ROLE=student; IP=; MONITOR_BIN=/nonexistent;"), spawn_stub=True))
    assert got == {"classroom": ("0", []), "student": ("0", [])}


def test_each_missing_ingredient_is_a_one_line_reason_and_a_refusal(box):
    (box.run_dir / "fb.mem").write_text("x")
    box.secret()
    plain = box.write("not-executable", "#!/bin/sh\n")
    plain.chmod(0o644)
    body = (_case("ip_unset", "unset IP;") + _case("ip_empty", "IP=;") + _case("bin_gone", "MONITOR_BIN=/nonexistent/mon;") + _case("bin_plain", f"MONITOR_BIN={plain};")
            + _case("server_unset", "unset IMAGESRV_SERVER;") + _case("server_name", "IMAGESRV_SERVER=http://srv:7712;") + _case("server_empty", "IMAGESRV_SERVER=;")
            + _case("secret_override", "MONITOR_SECRET_FILE=/nonexistent/s;")
            + _case("secret_gone", f"rm -f {box.run_dir}/monitor.secret;") + _case("secret_empty", f": > {box.run_dir}/monitor.secret;"))
    got = _by_case(box.run(body, spawn_stub=True))
    sec = f"{box.run_dir}/monitor.secret"
    assert got == {
        "ip_unset": ("1", ["LOG:monitor: management IP unavailable; not starting"]),
        "ip_empty": ("1", ["LOG:monitor: management IP unavailable; not starting"]),
        "bin_gone": ("1", ["LOG:monitor: binary absent from image"]),
        "bin_plain": ("1", ["LOG:monitor: binary absent from image"]),
        "secret_gone": ("1", [f"LOG:monitor: no boot secret at {sec}; not starting"]),
        "secret_empty": ("1", [f"LOG:monitor: no boot secret at {sec}; not starting"]),
        "secret_override": ("1", ["LOG:monitor: no boot secret at /nonexistent/s; not starting"]),
        "server_unset": ("1", ["LOG:monitor: cannot parse server IP from IMAGESRV_SERVER=; not starting"]),
        "server_name": ("1", ["LOG:monitor: cannot parse server IP from IMAGESRV_SERVER=http://srv:7712; not starting"]),
        "server_empty": ("1", ["LOG:monitor: cannot parse server IP from IMAGESRV_SERVER=; not starting"]),
    }


def test_the_checks_run_in_order_ip_then_binary_then_secret_then_server(box):
    got = _by_case(box.run(_case("all_bad", "IP=; MONITOR_BIN=/nonexistent; IMAGESRV_SERVER=x;") + _case("bin_and_secret", "MONITOR_BIN=/nonexistent;")
                           + _case("secret_and_server", "IMAGESRV_SERVER=x;"), spawn_stub=True))
    assert got == {"all_bad": ("1", ["LOG:monitor: management IP unavailable; not starting"]),
                   "bin_and_secret": ("1", ["LOG:monitor: binary absent from image"]),
                   "secret_and_server": ("1", [f"LOG:monitor: no boot secret at {box.run_dir}/monitor.secret; not starting"])}


def test_the_allowed_peer_is_the_ip_in_the_server_address(box):
    _ready(box)
    r = box.run('IMAGESRV_SERVER=https://10.7.7.7:9/x\nmonitor_start; echo "rc=$?"', spawn_stub=True)
    assert r.kv() == {"rc": "0"}
    assert spawned(r)[0].endswith(" --allow-from 10.7.7.7 --input --fb " + f"{box.run_dir}/fb.mem")


def test_when_there_is_no_frame_yet_the_waiter_is_started_and_the_answer_is_not_yet(box):
    box.secret()
    r = box.run('_monitor_waiter() { echo WAITER; }\nmonitor_start; echo "rc=$?"', spawn_stub=True)
    assert r.kv() == {"rc": "1"} and spawned(r) == []
    assert r.lines == [f"LOG:monitor: no {box.nt}/no-such-fb; waiting for the GUI's fb.mem", "WAITER", "rc=1"]
    (box.run_dir / "fb.mem").write_text("x")
    r = box.run('_monitor_waiter() { echo WAITER; }\nmonitor_start; echo "rc=$?"', spawn_stub=True)
    assert r.kv() == {"rc": "0"} and "WAITER" not in r.out, "a started monitor needs no waiter"


# --- the background waiter ------------------------------------------------------------------------------------------------------------------------------------------------


WAIT_PRE = '_monitor_launch() { _n=$((${_n:-0} + 1)); echo "L$_n" >> "$NT/launch"; [ "$_n" -ge "${SUCCEED_AT:-999}" ]; }'


def _waiter(b: Box, cap: str, *, succeed_at: int | None = None, kill: bool = True) -> Result:
    pre = f"MONITOR_FB_WAIT_S={cap}; SUCCEED_AT={succeed_at or 999}"
    done = 'waitfor \'[ ! -e "$RUN_DIR/monitor.waiter" ]\'; echo "done=$?"' if not kill else 'echo "pidfile=$(cat "$RUN_DIR/monitor.waiter")"; kill "$(cat "$RUN_DIR/monitor.waiter")"'
    r = b.run(f'{WAIT_PRE}\n_monitor_waiter; echo "rc=$?"\n{done}', pre=pre, logfile=True)
    assert r.rc == 0, "the script itself ends well: the pid in the marker is the waiter's, not the shell's"
    return r


def test_the_marker_holds_the_waiters_pid_and_nothing_else(box):
    (box.run_dir / "monitor.waiter").write_text("99999\n")   # a marker of a waiter that died without removing it
    r = _waiter(box, "50")
    assert int(r.kv()["pidfile"]) != 99999
    assert (box.run_dir / "monitor.waiter").read_text() == r.kv()["pidfile"] + "\n"


def test_the_waiter_lets_go_of_the_callers_descriptors(box):
    box.run('_monitor_launch() { _p=$BASHPID; for i in 0 1 2; do echo "fd$i=$(readlink /proc/$_p/fd/$i)" >> "$NT/fds"; done; return 1; }\n'
            'MONITOR_FB_WAIT_S=1; _monitor_waiter; waitfor \'[ ! -e "$RUN_DIR/monitor.waiter" ]\'', logfile=True, stdin_pipe=True)
    assert box.lines("fds") == ["fd0=/dev/null", "fd1=/dev/null", "fd2=/dev/null"]


def test_no_waiter_when_the_cap_is_zero(box):
    r = _waiter(box, "0", kill=False)
    assert r.kv()["rc"] == "0" and not (box.run_dir / "monitor.waiter").exists()
    assert box.text("log") == "" and box.text("launch") == "" and box.text("touch") == ""


@pytest.mark.parametrize("cap,said", [("", 300), ("abc", 300), ("-1", 300), ("1.5", 300), ("5s", 300), ("7", 7), ("9", 9), ("300", 300), ("1", 1)])
def test_the_waiter_says_how_long_it_will_wait_and_a_bad_cap_is_300(box, cap, said):
    r = _waiter(box, f"'{cap}'")
    kv = r.kv()
    assert kv["rc"] == "0" and int(kv["pidfile"]) > 1
    assert box.text("log") == f"LOG:monitor: waiting in the background for the GUI's frame (up to {said}s)\n"


def test_the_waiter_retries_each_second_and_when_the_frame_comes_it_says_so_and_removes_its_marker(box):
    r = _waiter(box, "20", succeed_at=3, kill=False)
    assert r.kv() == {"rc": "0", "done": "0"}
    assert box.text("launch").split() == ["L1", "L2", "L3"]
    assert box.text("touch").splitlines() == ["begin", "end B-NET-27.frame 0 waited 3s for the GUI frame"]
    assert box.text("detach") == "detach\n", "the waiter lets go of the caller's descriptors first"
    assert box.text("sleep.args").split("\n") == ["1", "1", "1", ""]
    assert box.text("log") == "LOG:monitor: waiting in the background for the GUI's frame (up to 20s)\n"


def test_a_waiter_that_never_gets_a_frame_gives_up_at_the_cap_and_says_when_the_next_try_is(box):
    r = _waiter(box, "3", kill=False)
    assert r.kv() == {"rc": "0", "done": "0"}
    assert box.text("launch").split() == ["L1", "L2", "L3"]
    assert box.text("touch").splitlines() == ["begin", "end B-NET-27.frame 1 no frame after 3s of 3s"]
    assert box.text("log").splitlines() == ["LOG:monitor: waiting in the background for the GUI's frame (up to 3s)",
                                            "LOG:monitor: no frame to serve 3s after the first try; the next hello round tries again"]


def test_a_failing_sleep_ends_the_wait_early(box):
    box.write("sleep.fail", "")
    r = _waiter(box, "5", kill=False)
    assert r.kv() == {"rc": "0", "done": "0"}
    assert box.text("launch") == ""
    assert box.text("touch").splitlines() == ["begin", "end B-NET-27.frame 1 no frame after 0s of 5s"]
    assert box.text("log").splitlines()[-1] == "LOG:monitor: no frame to serve 5s after the first try; the next hello round tries again"


# --- the whole thing, with a real supervisor ------------------------------------------------------------------------------------------------------------------------------


def test_a_frame_that_comes_late_starts_the_supervisor_from_the_waiter_and_monitor_start_then_sees_it(box):
    box.secret()
    r = box.run('MONITOR_FB_WAIT_S=100\nmonitor_start; echo "first=$?"\n_monitor_alive; echo "alive_before=$?"\n'
                'echo frame > "$RUN_DIR/fb.mem"\nwaitfor \'[ ! -e "$RUN_DIR/monitor.waiter" ]\'; echo "waiter_gone=$?"\n'
                '_monitor_alive; echo "alive_after=$?"\nmonitor_start; echo "second=$?"\nwaitfor \'[ -s "$NT/mon.args" ]\'; echo "ran=$?"\n', logfile=True)
    assert r.kv() == {"first": "1", "alive_before": "1", "waiter_gone": "0", "alive_after": "0", "second": "0", "ran": "0"}
    assert box.runs() == [["--bind", "10.9.8.7", "--port", "7710", "--fps", "10", "--secret-file", f"{box.run_dir}/monitor.secret", "--allow-from", "10.1.2.3", "--input",
                           "--fb", f"{box.run_dir}/fb.mem"]]
    assert "end B-NET-27.frame 0 waited" in box.text("touch")
    assert box.text("nice.args").splitlines() == [f"-n 10 {box.nt}/imagesrv-monitor --bind 10.9.8.7 --port 7710 --fps 10 --secret-file {box.run_dir}/monitor.secret --allow-from 10.1.2.3 --input --fb {box.run_dir}/fb.mem"]
