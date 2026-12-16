"""#5454 (child of #5173) -- attended.sh: "hello" while the agent waits for a person (#906).

The real functions run in bash; the neighbours are stubs in a temp directory: `build_hello` (the body, or a failure), `http_post_json` (records the address and the body,
answers from a file, and its exit code comes from a plan file, one code per call), `json_escape`, `log`, `lc_copy_busy`, `lc_power_during_copy`, `lc_report_resend`,
`interrupt_keep`, `ask_keep`, `power_check`, `watchdog_beat`, `bg_detach_fds`. `jq` is the real one. The beat is the real background subshell, with a `sleep` function that
takes 20 ms and writes an event, so the rhythm (hello, then BEAT sleeps) is read from an event file and nothing waits for a real second. Every test stops its beat, and
kills what is left (`pkill -f <temp dir>`).

What is pinned: the hello's body (the prompt and local-copy fields, appended to the last brace), every refusal of `attended_hello`, what `attended_keep` keeps of an
answer (a power request, the round's state), `attended_power_check`, the beat's number (`attended_secs`), the beat itself (rhythm, one at a time, stops on request and when
the agent is gone, says "not answered" once), and `attended` (exit code and stdout pass through, nested questions resume the outer one, a last hello without a prompt).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH

pytestmark = requires_native(("bash", BASH), "jq", "pkill", "sleep", "tr", "cat")

AGENT = Path(__file__).resolve().parent.parent / "agent"
REAL_SLEEP = shutil.which("sleep") or "sleep"
PKILL = shutil.which("pkill") or "pkill"
BODY = '{"mac":"aa:bb","x":{"y":1}}'
URL = "http://srv.test:7712/api/v1/agent/hello"

PRELUDE = """\
# box @NT@ (the whole script is in the command line: `pkill -f` finds the shells that outlive a test)
REAL=@REAL@
RUN_DIR="$NT/run"; SERVER=http://srv.test:7712
@LOG@
json_escape() { printf 'ESC(%s)' "$1"; }
build_hello() { echo "$*" >> "$NT/bh.args"; [ ! -e "$NT/bh.fail" ] || return 1; cat "$NT/body"; }
http_post_json() {
    _n=0; [ ! -e "$NT/post.n" ] || read -r _n < "$NT/post.n"
    _n=$((_n + 1)); echo "$_n" > "$NT/post.n"
    echo H >> "$NT/events"
    echo "$1" >> "$NT/post.url"
    IFS= read -r _pb < "$2"; printf '%s\n' "$_pb" >> "$NT/post.body"   # one write, no child: a beat killed mid-post cannot leave half a line (the orphaned `cat` did)
    _rc=0; _i=0
    if [ -e "$NT/post.plan" ]; then while read -r _l; do _i=$((_i + 1)); _rc=$_l; [ "$_i" -lt "$_n" ] || break; done < "$NT/post.plan"; fi
    [ ! -e "$NT/post.resp" ] || cat "$NT/post.resp"
    echo ERR-OUT >&2
    return "$_rc"
}
bg_detach_fds() { echo detach >> "$NT/detach"; }
sleep() { echo S >> "$NT/events"; echo "$1" >> "$NT/sleep.args"; "$REAL" 0.02; }
waitfor() { _w=0; while ! eval "$1"; do _w=$((_w + 1)); [ "$_w" -lt 200 ] || return 1; "$REAL" 0.05; done; }
cnt() { _c=0; while IFS= read -r _l; do case $_l in *"\\"prompt\\":\\"ESC($1)\\""*) _c=$((_c + 1)) ;; esac; done < "$NT/post.body"; echo "$_c"; }
waitcnt() { _w=0; while [ "$(cnt "$1")" -lt "$2" ]; do _w=$((_w + 1)); [ "$_w" -lt 200 ] || return 1; "$REAL" 0.05; done; }
touch "$NT/post.body"
@HOOKS@
@PRE@
. @AGENT@/lib/core/attended.sh
@BODY@
"""
HOOKS = """\
lc_copy_busy() { echo CB >> "$NT/lc.calls"; [ -e "$NT/lc.busy" ]; }
lc_power_during_copy() { echo PD >> "$NT/lc.calls"; }
lc_report_resend() { echo RR >> "$NT/lc.calls"; }
interrupt_keep() { echo "IK $1" >> "$NT/keep.calls"; }
ask_keep() { echo "AK $1" >> "$NT/keep.calls"; }
power_check() { echo "PC RESP=$RESP" >> "$NT/pc.calls"; return "$(cat "$NT/pc.rc" 2>/dev/null || echo 0)"; }
watchdog_beat() { echo W >> "$NT/events"; }
"""
LOG_STDOUT = 'log() { echo "LOG:$*"; }'
LOG_FILE = 'log() { echo "LOG:$*" >> "$NT/log"; }'


class Result:
    def __init__(self, rc: int, out: str, err: str):
        self.rc, self.out, self.err = rc, out, err

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()

    def kv(self) -> dict[str, str]:
        return dict(ln.split("=", 1) for ln in self.lines if "=" in ln)


class Box:
    def __init__(self, tmp_path: Path):
        self.nt = tmp_path / "nt"
        self.run_dir = self.nt / "run"
        self.run_dir.mkdir(parents=True)
        self.env = {"PATH": "/usr/bin:/bin", "NT": str(self.nt)}
        self.write("body", BODY)

    def write(self, name: str, text: str) -> Path:
        p = self.nt / name
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def text(self, name: str) -> str:
        p = self.nt / name
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def lines(self, name: str) -> list[str]:
        return self.text(name).splitlines()

    def posts(self) -> list[dict]:
        return [json.loads(ln) for ln in self.lines("post.body")]

    def events(self) -> str:
        return self.text("events").replace("\n", "")

    def run(self, body: str, *, pre: str = "", logfile: bool = False, hooks: bool | str = True, stdin_pipe: bool = False, timeout: int = 60) -> Result:
        hook_text = hooks if isinstance(hooks, str) else (HOOKS if hooks else "")
        script = (PRELUDE.replace("@REAL@", REAL_SLEEP).replace("@LOG@", LOG_FILE if logfile else LOG_STDOUT).replace("@HOOKS@", hook_text)
                  .replace("@NT@", str(self.nt)).replace("@PRE@", pre).replace("@AGENT@", str(AGENT).replace("\\", "/")).replace("@BODY@", body))
        out, err = self.nt / "o.txt", self.nt / "e.txt"
        with out.open("wb") as fo, err.open("wb") as fe:
            stdin = subprocess.PIPE if stdin_pipe else subprocess.DEVNULL   # a pipe on stdin: what a caller's descriptor looks like if the job did not let go of it
            proc = subprocess.run([BASH, "--norc", "--noprofile", "-c", script], stdout=fo, stderr=fe, env=self.env, timeout=timeout, check=False, cwd=self.nt, stdin=stdin)
        return Result(proc.returncode, out.read_text(encoding="utf-8", errors="replace"), err.read_text(encoding="utf-8", errors="replace"))

    def reap(self) -> None:
        subprocess.run([PKILL, "-9", "-f", "--", re.escape(str(self.nt))], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    yield b
    b.reap()


def _gone(pid: int) -> bool:
    try:
        return (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return True


# --- attended_hello -------------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_plain_hello_posts_the_body_as_it_is_and_keeps_the_answer(box):
    box.write("post.resp", '{"session":{"state":"waiting"}}')
    r = box.run('attended_hello; echo "rc=$?"')
    assert r.kv() == {"rc": "0"} and r.lines == ["rc=0"]
    assert box.text("bh.args") == "false\n", "non-joining: a waiting machine does not ask into a wave"
    assert (box.run_dir / "attended.json").read_text() == BODY
    assert box.lines("post.url") == [URL]
    assert box.lines("post.body") == [BODY]
    assert (box.run_dir / "attended.resp").read_text() == '{"session":{"state":"waiting"}}'
    assert (box.run_dir / "attended.round").read_text() == "waiting\n", "attended_keep ran on the answer"
    assert box.text("lc.calls") == "RR\n", "the server answered again: lc_report_resend"


def test_a_question_is_appended_as_waiting_for_operator_and_prompt(box):
    r = box.run('attended_hello "Pick one"; echo "rc=$?"')
    assert r.kv() == {"rc": "0"}
    assert box.lines("post.body") == ['{"mac":"aa:bb","x":{"y":1},"waiting_for":"operator","prompt":"ESC(Pick one)"}']
    assert (box.run_dir / "attended.json").read_text() == box.lines("post.body")[0]
    json.loads(box.lines("post.body")[0])


def test_a_local_copy_in_progress_is_said_after_the_question(box):
    (box.nt / "lc").mkdir()
    (box.nt / "lc" / "screen").write_text("x")
    box.write("lc.busy", "")
    box.run('LC="$NT/lc"; attended_hello "Q"; attended_hello')
    assert box.lines("post.body") == ['{"mac":"aa:bb","x":{"y":1},"waiting_for":"operator","prompt":"ESC(Q)","local_clone":"copying"}',
                                      '{"mac":"aa:bb","x":{"y":1},"local_clone":"copying"}']


def test_no_local_copy_when_the_screen_is_not_there_or_nothing_is_copying(box):
    (box.nt / "lc").mkdir()
    (box.nt / "nolc").mkdir()
    (box.nt / "lc" / "screen").write_text("x")
    # busy, but there is no screen file / LC is unset: lc_copy_busy is not even asked
    box.write("lc.busy", "")
    box.run('LC="$NT/nolc"; attended_hello; unset LC; attended_hello')
    assert box.lines("post.body") == [BODY, BODY] and box.text("lc.calls") == "RR\nRR\n"
    (box.nt / "post.body").unlink()
    (box.nt / "lc.calls").unlink()
    (box.nt / "lc.busy").unlink()
    # the screen is there, nothing is copying
    box.run('LC="$NT/lc"; attended_hello')
    assert box.lines("post.body") == [BODY] and box.text("lc.calls") == "CB\nRR\n"


def test_the_local_copy_is_asked_about_only_when_the_screen_is_a_file(box):
    (box.nt / "lc" / "screen").mkdir(parents=True)   # a directory of that name is not the screen's marker
    box.write("lc.busy", "")
    box.run('LC="$NT/lc"; attended_hello')
    assert box.lines("post.body") == [BODY] and box.text("lc.calls") == "RR\n"


def test_a_hello_that_cannot_be_built_is_not_sent(box):
    box.write("bh.fail", "")
    r = box.run('attended_hello "Q"; echo "rc=$?"')
    assert r.kv() == {"rc": "1"} and not (box.run_dir / "attended.json").exists() and box.text("post.n") == ""


def test_a_body_that_cannot_be_written_is_not_sent(box):
    r = box.run('RUN_DIR="$NT/no-such-dir"; attended_hello "Q" 2>/dev/null; echo "rc=$?"')
    assert r.kv() == {"rc": "1"} and box.text("post.n") == ""


def test_a_body_file_that_cannot_be_written_is_not_sent_even_when_the_directory_is_there(box):
    (box.run_dir / "attended.json").mkdir()
    r = box.run('attended_hello "Q" 2>/dev/null; echo "rc=$?"')
    assert r.kv() == {"rc": "1"} and box.text("post.n") == ""


def test_a_hello_the_server_did_not_answer_is_a_failure_and_keeps_nothing(box):
    box.write("post.plan", "22" + chr(10))
    box.write("post.resp", '{"power_action":"reboot","session":{"state":"x"}}')
    r = box.run('attended_hello "Q"; echo "rc=$?"')
    assert r.kv() == {"rc": "1"}
    assert box.text("lc.calls") == "" and box.text("keep.calls") == ""
    assert not (box.run_dir / "power.resp").exists() and not (box.run_dir / "attended.round").exists()


def test_attended_hello_works_without_the_optional_neighbours(box):
    box.write("post.resp", "{}")
    r = box.run('attended_hello "Q"; echo "rc=$?"', hooks=False)
    assert r.kv() == {"rc": "0"} and "not found" not in r.err
    assert (box.run_dir / "attended.round").read_text() == "none\n"


def test_the_gap_trace_says_what_the_hello_saw_on_stderr_and_only_when_asked(box):
    r = box.run('attended_hello "Q"; echo "rc=$?"')
    assert r.lines == ["rc=0"] and "LOG" not in r.err
    (box.run_dir / "probe.json.running").write_text("")
    (box.run_dir / "netprobe.json").write_text("{}")
    r = box.run('GAP_TRACE=1; attended_hello "Q"; echo "rc=$?"')
    assert r.lines == ["rc=0"], "the trace is on stderr: stdout may be the caller's capture"
    assert [ln for ln in r.err.splitlines() if ln.startswith("LOG:")] == [
        "LOG:gap: attended_hello build begin", "LOG:gap: attended_hello build end bg: probe=running netprobe=cached", "LOG:gap: attended_hello post end rc=0"]
    (box.run_dir / "probe.json.running").unlink()
    (box.run_dir / "netprobe.json").write_text("")
    box.write("post.plan", "22" + chr(10))
    r = box.run('GAP_TRACE=1; attended_hello "Q"; echo "rc=$?"')
    assert r.lines == ["rc=1"]
    assert [ln for ln in r.err.splitlines() if ln.startswith("LOG:")] == [
        "LOG:gap: attended_hello build begin", "LOG:gap: attended_hello build end bg: probe=- netprobe=none", "LOG:gap: attended_hello post end rc=22"]
    box.write("bh.fail", "")
    r = box.run('GAP_TRACE=1; attended_hello "Q"; echo "rc=$?"')
    assert [ln for ln in r.err.splitlines() if ln.startswith("LOG:")] == ["LOG:gap: attended_hello build begin"]


# --- attended_keep --------------------------------------------------------------------------------------------------------------------------------------------------------


def test_only_a_poweroff_or_reboot_is_kept_for_whoever_waits_to_act_on_it(box):
    cases = ['{"power_action":"poweroff"}', '{"power_action":"reboot","x":1}', '{"power_action":"halt"}', '{"power_action":"none"}', '{"power_action":null}',
             '{"power_action":""}', '{"other":1}', "not json", ""]
    body = ""
    for i, c in enumerate(cases):
        body += f"printf '%s' '{c}' > \"$NT/in\"; rm -f \"$RUN_DIR/power.resp\"; attended_keep \"$NT/in\"; echo \"{i}=$?:$(cat \"$RUN_DIR/power.resp\" 2>/dev/null)\"\n"
    r = box.run(body)
    got = r.kv()
    for i, c in enumerate(cases):
        want = c if json_action(c) in ("poweroff", "reboot") else ""
        assert got[str(i)] == f"0:{want}", c
    assert not (box.run_dir / "power.resp.next").exists()
    assert r.err == "", "the kept answer is written aside and renamed: no complaint from `mv`"


def json_action(text: str) -> str | None:
    try:
        return json.loads(text).get("power_action")
    except (ValueError, AttributeError):
        return None


def test_a_confirmed_power_request_is_carried_out_only_while_a_copy_is_blocking_the_screen(box):
    def case(action: str, confirmed: str, busy: bool) -> str:
        box.write("lc.calls", "")
        (box.nt / "lc.busy").unlink(missing_ok=True)
        if busy:
            box.write("lc.busy", "")
        box.write("in", json.dumps({"power_action": action, **({"power_confirmed": confirmed} if confirmed != "-" else {})}).replace('"true"', "true").replace('"false"', "false"))
        box.run('attended_keep "$NT/in"')
        return box.text("lc.calls")
    assert case("poweroff", "true", True) == "CB\nPD\n"
    assert case("reboot", "true", True) == "CB\nPD\n"
    assert case("poweroff", "true", False) == "CB\n", "not copying: the screen's own loop acts on it"
    assert case("poweroff", "false", True) == ""
    assert case("poweroff", "-", True) == ""
    assert case("none", "true", True) == "", "no request, nothing to carry out"


def test_the_interrupt_and_ask_hooks_see_the_answer_when_they_exist(box):
    box.write("in", '{"session":{"state":"s"}}')
    box.run('attended_keep "$NT/in"')
    assert box.lines("keep.calls") == [f"IK {box.nt}/in", f"AK {box.nt}/in"]
    r = box.run('attended_keep "$NT/in"; echo "rc=$?"', hooks=False)
    assert r.lines == ["rc=0"] and "not found" not in r.err


def test_each_hook_is_called_on_its_own_when_it_is_the_only_one_there(box):
    box.write("in", '{"session":{"state":"s"}}')
    r = box.run('attended_keep "$NT/in"; echo "rc=$?"', hooks='interrupt_keep() { echo "IK $1" >> "$NT/keep.calls"; }')
    assert r.lines == ["rc=0"] and box.lines("keep.calls") == [f"IK {box.nt}/in"] and "not found" not in r.err
    (box.nt / "keep.calls").unlink()
    r = box.run('attended_keep "$NT/in"; echo "rc=$?"', hooks='ask_keep() { echo "AK $1" >> "$NT/keep.calls"; }')
    assert r.lines == ["rc=0"] and box.lines("keep.calls") == [f"AK {box.nt}/in"] and "not found" not in r.err


def test_a_round_state_that_cannot_be_written_is_not_moved_into_place(box):
    os.symlink(str(box.nt / "no-such-dir" / "x"), box.run_dir / "attended.round.next")   # a write through it fails
    box.write("in", '{"session":{"state":"s"}}')
    box.run('attended_keep "$NT/in" 2>/dev/null')
    assert not os.path.lexists(box.run_dir / "attended.round"), "nothing was written, so nothing is renamed to the round file"


def test_a_power_request_that_cannot_be_kept_is_not_moved_into_place(box):
    os.symlink(str(box.nt / "no-such-dir" / "x"), box.run_dir / "power.resp.next")
    box.write("in", '{"power_action":"reboot"}')
    box.run('attended_keep "$NT/in" 2>/dev/null')
    assert not os.path.lexists(box.run_dir / "power.resp")


def test_the_rounds_state_is_what_the_answer_says_none_when_it_does_not_and_empty_when_unreadable(box):
    cases = [('{"session":{"state":"waiting"}}', "waiting"), ('{"session":{"state":"done"},"x":1}', "done"), ('{"session":{}}', "none"), ('{"session":null}', "none"),
             ('{}', "none"), ('{"session":{"state":false}}', "none"), ('{"session":{"state":5}}', "5"), ('{"session":"x"}', ""), ("not json", ""), ("", "")]
    body = "".join(f"printf '%s' '{c}' > \"$NT/in\"; attended_keep \"$NT/in\"; echo \"{i}=$(cat \"$RUN_DIR/attended.round\")\"\n" for i, (c, _) in enumerate(cases))
    body += 'attended_keep "$NT/nothing"; echo "gone=$(cat "$RUN_DIR/attended.round")"; echo "next=$([ -e "$RUN_DIR/attended.round.next" ] && echo yes || echo no)"'
    got = box.run(body).kv()
    assert got == {**{str(i): want for i, (_, want) in enumerate(cases)}, "gone": "", "next": "no"}
    assert (box.run_dir / "attended.round").read_text() == "\n", "unreadable: one empty line, never 'none'"


# --- attended_power_check -------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_kept_power_request_is_handed_to_power_check_as_the_response_and_the_response_is_restored(box):
    (box.run_dir / "power.resp").write_text('{"power_action":"reboot"}')
    r = box.run('RESP=original; attended_power_check; echo "rc=$?"; echo "RESP=$RESP"')
    assert r.kv() == {"rc": "0", "RESP": "original"}
    assert box.lines("pc.calls") == [f"PC RESP={box.run_dir}/power.taken"]
    assert (box.run_dir / "power.taken").read_text() == '{"power_action":"reboot"}' and not (box.run_dir / "power.resp").exists()
    (box.run_dir / "power.resp").write_text("again")
    r = box.run('unset RESP; attended_power_check; echo "after=<${RESP-unset}>"')
    assert r.lines == ["after=<>"], "an unset response comes back as an empty one, not as the request's file"


def test_nothing_is_done_without_a_request_or_with_an_empty_one(box):
    r = box.run('attended_power_check; echo "none=$?"')
    assert r.kv() == {"none": "0"} and box.text("pc.calls") == ""
    (box.run_dir / "power.resp").write_text("")
    r = box.run('attended_power_check; echo "empty=$?"')
    assert r.kv() == {"empty": "0"} and box.text("pc.calls") == "" and (box.run_dir / "power.resp").exists() and not (box.run_dir / "power.taken").exists()


def test_a_request_that_cannot_be_taken_is_left_alone(box):
    (box.run_dir / "power.resp").write_text("x")
    r = box.run('mv() { return 1; }; attended_power_check; echo "rc=$?"')
    assert r.kv() == {"rc": "0"} and box.text("pc.calls") == "" and (box.run_dir / "power.resp").exists()


def test_a_request_that_was_not_carried_out_is_logged_not_failed(box):
    (box.run_dir / "power.resp").write_text("x")
    box.write("pc.rc", "1")
    r = box.run('RESP=orig; attended_power_check; echo "rc=$?"; echo "RESP=$RESP"')
    assert r.lines == ["LOG:power: request received during an attended wait but not executed", "rc=0", "RESP=orig"]
    (box.run_dir / "power.resp").write_text("x")
    box.write("pc.rc", "0")
    r = box.run('attended_power_check; echo "rc=$?"')
    assert r.lines == ["rc=0"]


# --- the beat's number ----------------------------------------------------------------------------------------------------------------------------------------------------


def test_the_beat_is_a_positive_whole_number_of_seconds_or_the_default_said_on_stderr(box):
    values = ["", "0", "00", "05", "007", "0.2", "1.5", "abc", "-3", " 5", "5 ", "5s", "10", "5", "1", "30", "100", "9", "19", "90", "8"]
    body = "".join(f"o=$(attended_secs NAME_{i} '{v}' 9 2>>\"$NT/err\"); echo \"{i}=$o\"\n" for i, v in enumerate(values))
    r = box.run(body)
    good = {"10", "5", "1", "30", "100", "9", "19", "90", "8"}
    assert r.kv() == {str(i): (v if v in good else "9") for i, v in enumerate(values)}
    said = [f"LOG:attended: NAME_{i}='{v}' is not a whole number of seconds -- using 9" for i, v in enumerate(values) if v not in good]
    assert box.lines("err") == said, "on stderr, once per bad value, none for a good one"


# --- the beat ---------------------------------------------------------------------------------------------------------------------------------------------------------------


def _wait_events(b: Box, at_least: int, timeout: float = 15) -> None:
    deadline = time.time() + timeout
    while len(b.events()) < at_least and time.time() < deadline:
        time.sleep(0.02)


def test_the_beat_says_hello_at_once_then_sleeps_the_beat_in_one_second_steps(box):
    r = box.run('ATTENDED_BEAT_S=3; attended_start "Q1"; waitfor \'[ "$(wc -l < "$NT/events")" -ge 10 ]\'; attended_stop; echo "pid=<$ATTENDED_PID>"')
    assert r.kv()["pid"] == "<>"
    ev = box.events()
    assert re.fullmatch(r"(WHSSS)+(W|WH|WHS|WHSS)?", ev), ev
    assert len(re.findall("WHSSS", ev)) >= 2
    assert box.lines("detach") == ["detach"]
    assert set(box.lines("sleep.args")) == {"1"}, "one second at a time"
    assert all(p["prompt"] == "ESC(Q1)" and p["waiting_for"] == "operator" for p in box.posts())


@pytest.mark.parametrize("beat", ["unset", "0", "0.2"])
def test_a_beat_that_is_not_a_whole_number_is_the_production_rate_of_ten_seconds(box, beat):
    pre = "unset ATTENDED_BEAT_S" if beat == "unset" else f"ATTENDED_BEAT_S='{beat}'"
    box.run('attended_start "Q"; waitfor \'[ "$(wc -l < "$NT/events")" -ge 22 ]\'; attended_stop', pre=pre, hooks=False, logfile=True)
    ev = box.events()
    assert box.lines("log") == ([] if beat == "unset" else [f"LOG:attended: ATTENDED_BEAT_S='{beat}' is not a whole number of seconds -- using 10"]), \
        "the default is silent; a bad value is said once, when the beat starts"
    assert re.fullmatch(r"(HSSSSSSSSSS)+(H|HS|HSS|HSSS|HSSSS|HSSSSS|HSSSSSS|HSSSSSSS|HSSSSSSSS|HSSSSSSSSS)?", ev), ev
    assert len(re.findall("HSSSSSSSSSS", ev)) >= 2


def test_the_beat_lets_go_of_the_callers_descriptors(box):
    box.run('ATTENDED_BEAT_S=2\nwatchdog_beat() { _p=$BASHPID; for i in 0 1 2; do echo "fd$i=$(readlink /proc/$_p/fd/$i)" >> "$NT/fds"; done; }\n'
            'attended_start "Q"; waitfor \'[ -s "$NT/fds" ]\'; attended_stop', hooks=False, stdin_pipe=True)
    assert box.lines("fds")[:3] == ["fd0=/dev/null", "fd1=/dev/null", "fd2=/dev/null"]


def test_a_stopped_beat_says_nothing_more_and_stopping_nothing_is_fine(box):
    r = box.run('ATTENDED_BEAT_S=2; attended_stop; echo "idle=$?"; attended_start "Q"; p=$ATTENDED_PID; waitfor \'[ -s "$NT/events" ]\'; attended_stop; echo "stop=$?"; '
                'echo "pid=<$ATTENDED_PID>"; "$REAL" 0.15; kill -0 $p 2>/dev/null; echo "alive=$?"; n=$(wc -l < "$NT/events"); "$REAL" 0.3; echo "same=$([ "$n" = "$(wc -l < "$NT/events")" ] && echo yes || echo no)"; '
                'attended_stop; echo "twice=$?"')
    assert r.kv() == {"idle": "0", "stop": "0", "pid": "<>", "alive": "1", "same": "yes", "twice": "0"}


def test_a_second_question_replaces_the_beat_instead_of_joining_it(box):
    r = box.run('ATTENDED_BEAT_S=2; attended_start "Q1"; p1=$ATTENDED_PID; waitfor \'[ "$(cnt Q1)" -ge 1 ]\'; attended_start "Q2"; p2=$ATTENDED_PID; '
                'echo "differ=$([ "$p1" != "$p2" ] && echo yes || echo no)"; c=$(cnt Q1); waitfor \'[ "$(cnt Q2)" -ge 3 ]\'; attended_stop; "$REAL" 0.1; kill -0 $p1 2>/dev/null; echo "old_alive=$?"; echo "c=$c"; echo "c_end=$(cnt Q1)"')
    kv = r.kv()
    assert kv["differ"] == "yes" and kv["old_alive"] == "1"
    assert kv["c"] == kv["c_end"], "the first question's beat was gone before the second one's first hello"
    assert box.lines("detach") == ["detach", "detach"]


def test_a_beat_whose_agent_is_gone_stops_by_itself(box):
    r = box.run('ATTENDED_BEAT_S=2; attended_start "Q"; waitfor \'[ -s "$NT/events" ]\'; echo "pid=$ATTENDED_PID"')
    pid = int(r.kv()["pid"])
    deadline = time.time() + 10
    while not _gone(pid) and time.time() < deadline:
        time.sleep(0.05)
    assert _gone(pid), "the agent (this shell) exited; an orphaned beat would feed the watchdog for a dead agent"
    before = box.events()
    time.sleep(0.3)
    assert box.events() == before


def test_a_beat_whose_agent_is_gone_ends_well(box):
    r = box.run('kill() { [ "$1" = -0 ] && return 1; builtin kill "$@"; }; ATTENDED_BEAT_S=2; attended_start "Q"; wait "$ATTENDED_PID"; echo "beat=$?"', hooks=False)
    assert r.lines == ["beat=0"], "a beat that sees its agent gone leaves without error"


def test_a_beat_that_is_not_answered_says_so_once_and_says_when_it_is_again(box):
    box.write("post.plan", "1\n1\n0\n1\n0\n0\n")
    box.run('ATTENDED_BEAT_S=1; attended_start "Q"; waitfor \'[ "$(cat "$NT/post.n")" -ge 7 ]\'; attended_stop', logfile=True, hooks=False)
    assert box.lines("log") == [
        "LOG:WARNING: attended: a beat to the server was not answered -- said once, until one is",
        "LOG:attended: the server answers the beat again (2 missed)",
        "LOG:WARNING: attended: a beat to the server was not answered -- said once, until one is",
        "LOG:attended: the server answers the beat again (1 missed)"]


def test_a_hello_that_cannot_be_built_is_a_missed_beat_too(box):
    box.write("bh.fail", "")
    box.run('ATTENDED_BEAT_S=1; attended_start "Q"; waitfor \'[ "$(wc -l < "$NT/events")" -ge 6 ]\'; rm -f "$NT/bh.fail"; waitfor \'[ "$(cat "$NT/post.n" 2>/dev/null || echo 0)" -ge 2 ]\'; attended_stop',   # the SECOND post: the first one has been answered and said so in the log
            logfile=True, hooks=False)
    log = box.lines("log")
    assert log[0] == "LOG:WARNING: attended: a beat to the server was not answered -- said once, until one is"
    assert re.fullmatch(r"LOG:attended: the server answers the beat again \(\d+ missed\)", log[1]) and len(log) == 2


# --- attended: the wait itself --------------------------------------------------------------------------------------------------------------------------------------------


def test_the_command_runs_with_its_arguments_and_its_stdout_and_exit_code_pass_through(box):
    r = box.run('ATTENDED_BEAT_S=2; out=$(attended "Q" sh -c \'echo hi; echo "$1|$2"; exit 7\' sh "a b" c); echo "rc=$?"; echo "out=<$out>"', hooks=False)
    assert r.lines == ["rc=7", "out=<hi", "a b|c>"]
    assert "ERR-OUT" not in r.err, "the closing hello's stderr is dropped"
    assert not (box.nt / "=").exists(), "the closing hello's stdout is discarded, not written to a file"


def test_a_question_is_asked_while_the_command_waits_and_a_hello_without_it_closes_the_wait(box):
    r = box.run('ATTENDED_BEAT_S=2; attended "Q" waitcnt Q 2; echo "rc=$?"; echo "stack=<${ATTENDED_STACK-unset}>"; echo "pid=<$ATTENDED_PID>"; n=$(wc -l < "$NT/events"); "$REAL" 0.3; '
                'echo "same=$([ "$n" = "$(wc -l < "$NT/events")" ] && echo yes || echo no)"', hooks=False)
    assert r.kv() == {"rc": "0", "stack": "<>", "pid": "<>", "same": "yes"}
    posts = box.posts()
    assert [p.get("prompt") for p in posts[:-1]] == ["ESC(Q)"] * (len(posts) - 1) and len(posts) >= 3
    assert "prompt" not in posts[-1] and "waiting_for" not in posts[-1], "the answered question is cleared on the server by a hello without it"


def test_a_closing_hello_that_fails_does_not_change_the_exit_code(box):
    box.write("post.plan", "22" + chr(10))
    r = box.run('ATTENDED_BEAT_S=2; attended "Q" true; echo "ok=$?"; attended "Q" sh -c "exit 5"; echo "five=$?"', hooks=False)
    assert r.kv() == {"ok": "0", "five": "5"}
    r = box.run('set -e; ATTENDED_BEAT_S=2; attended "Q" true; echo "reached"', hooks=False)
    assert r.lines == ["reached"], "a caller under `set -e` is not stopped by a closing hello that the server did not answer"


def test_the_stack_holds_the_questions_innermost_first_one_per_line(box):
    r = box.run('ATTENDED_BEAT_S=2; show() { printf "[%s]" "$ATTENDED_STACK"; }\n'
                'a=$(attended A show); b=$(attended A attended B show); c=$(attended A attended B attended C show)\n'
                'echo "a=$a"; echo "c=<$c>"; echo "after=<$ATTENDED_STACK>"', hooks=False)
    assert r.lines[0] == "a=[A" and r.lines[1] == "]"
    assert r.out.endswith("after=<>\n")
    assert "[C\nB\nA\n]" in r.out


def test_nested_questions_resume_the_outer_beat_when_the_inner_answer_comes(box):
    body = ('ATTENDED_BEAT_S=2; touch "$NT/post.body"\n'
            'cC() { waitcnt C 1; nB=$(cnt B); }\ncB() { waitcnt B 1; nA=$(cnt A); attended C cC; waitcnt B $((nB + 1)); }\n'
            'cA() { waitcnt A 1; attended B cB; waitcnt A $((nA + 1)); }\n'
            'attended A cA; echo "rc=$?"; echo "pid=<$ATTENDED_PID>"')
    r = box.run(body, hooks=False)
    assert r.kv() == {"rc": "0", "pid": "<>"}
    seq: list = []
    for p in box.posts():
        if not seq or seq[-1] != p.get("prompt"):
            seq.append(p.get("prompt"))
    assert seq == ["ESC(A)", "ESC(B)", "ESC(C)", "ESC(B)", "ESC(A)", None]


def test_the_wait_does_not_hold_the_callers_capture_open_for_the_beats_sleep(box):
    t0 = time.time()
    r = box.run('sleep() { echo S >> "$NT/events"; "$REAL" 4; }; out=$(attended "Q" echo done); echo "rc=$?"; echo "out=$out"', hooks=False, timeout=30)
    assert r.lines == ["rc=0", "out=done"]
    assert time.time() - t0 < 3, "the beat's descriptors go to /dev/null: the capture ends with the command, not with the beat's last sleep"
