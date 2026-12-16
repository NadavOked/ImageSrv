"""#5455 (child of #5173) -- powerbtn.sh: the machine's power button, decided by the agent (#1918).

The real functions run in bash against a temp RUN_DIR; nothing touches a device, sysfs or the real power road. The neighbours are stubs that only record:
`log` (a line in the log file), `safe_poweroff` (a line in spo.calls, its exit code and POWEROFF_WHY set by the test), `cancel_request` (cancel.calls),
`console_post` (post.calls, with the CONSOLE_JAR it saw; the answer's http code is the test's), `date` (the test's clock, NOW) and, for the watch loop,
`sleep`/`power_tick`. So "the machine powered off" is "safe_poweroff was called with 'power button'", and no background process outlives its test.

The contract each test asks about:
* power_writing: what writes now -> `kind|can_stop` (1 = nothing writes); a state it cannot read is "unknown|0", never idle.
* power_press: nothing writes = off; a write = a numbered question (power.ask) and the write goes on; a question already up stays; a stop already under way is not asked again.
* power_answer: only the question on the screen (its nonce); keep clears it; stop only when the write has a stop of its own, and is recorded in power.stop.
* power_stop: the stop that already exists for each kind. power_stop_wait: off once nothing writes, never past the ceiling, a restore's own end is srgui.sh's.
"""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
WHO = "מכפתור ההפעלה של המחשב"
FAIL_WOL = "המחשב לא כובה: Wake-on-LAN לא נדרך בכרטיס הרשת, ובלעדיו אי אפשר להדליק אותו מרחוק."
PRE = """
RUN_DIR={run}; LOG_FILE=$RUN_DIR/agent.log; export RUN_DIR LOG_FILE
. {core}/jsonq.sh; . {core}/powerbtn.sh
log() {{ printf '%s\\n' "$*" >> "$LOG_FILE"; }}
safe_poweroff() {{ echo "$*" >> "$RUN_DIR/spo.calls"; POWEROFF_WHY=${{SPO_WHY:-}}; return "${{SPO_RC:-0}}"; }}
cancel_request() {{ echo "$1|$2" >> "$RUN_DIR/cancel.calls"; return "${{CANCEL_RC:-0}}"; }}
console_post() {{ echo "$1|$2|$3|$CONSOLE_JAR" >> "$RUN_DIR/post.calls"; echo "${{POST_CODE-200}}"; }}
date() {{ echo "${{NOW:-1000}}"; }}
"""


class Box:
    def __init__(self, tmp_path: Path):
        self.run = tmp_path / "run"
        (self.run / "gui").mkdir(parents=True)

    def put(self, rel: str, text: str = "") -> Path:
        p = self.run / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        return p

    def get(self, rel: str) -> str | None:
        p = self.run / rel
        return p.read_text(encoding="utf-8") if p.exists() else None

    def lines(self, rel: str) -> list[str]:
        return (self.get(rel) or "").splitlines()

    def log(self) -> list[str]:
        return self.lines("agent.log")

    def run_sh(self, body: str, **env: str) -> tuple[str, int]:
        """-> (stdout without the RC line, the exit code of `body`'s last command)"""
        exports = "".join(f"export {k}={shlex.quote(v)}; " for k, v in env.items())
        script = exports + PRE.format(run=shlex.quote(posix(self.run)), core=posix(AGENT / "lib" / "core")) + body + '\necho "RC=$?"\n'
        done = subprocess.run([BASH, "--norc", "--noprofile", "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60,
                              check=False, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        assert done.returncode == 0, done.stdout + done.stderr
        self.err = done.stderr
        head, _, tail = done.stdout.rpartition("RC=")
        return head, int(tail)

    def writing(self, **env: str) -> tuple[str, int]:
        out, rc = self.run_sh("power_writing", **env)
        return out.strip(), rc

    def capture_ready(self, tid: str = "c1", role: str = "admin") -> None:
        self.put("response.json", '{"task": {"type": "capture", "id": "%s"}}' % tid)
        self.put("gui/console.jar", "jar")
        self.put("console_login.json", '{"role": "%s"}' % role)


# --- power_writing: what writes now --------------------------------------------------------------------------------------------------------------------------------------


def test_nothing_writes_when_there_is_no_state_at_all(tmp_path):
    assert Box(tmp_path).writing() == ("", 1)


@pytest.mark.parametrize("phase,want", [("copying", "localclone|1"), ("shrinking", "localclone|1"), ("verifying", "localclone|0"), ("restoring", "localclone|0")])
def test_a_local_clone_phase_that_writes_is_a_write_and_only_copying_and_shrinking_can_be_stopped(tmp_path, phase, want):
    b = Box(tmp_path)
    b.put("lc/phase", phase + "\n")
    assert b.writing() == (want, 0)


@pytest.mark.parametrize("phase", ["idle", "done", "failed", "", "copyingx"])
def test_a_local_clone_phase_that_does_not_write_is_not_a_write(tmp_path, phase):
    b = Box(tmp_path)
    b.put("lc/phase", phase + "\n")
    assert b.writing() == ("", 1)


def test_the_local_clone_directory_is_the_one_LC_names(tmp_path):
    b = Box(tmp_path)
    b.put("other/phase", "copying\n")
    b.put("lc/phase", "idle\n")
    assert b.writing(LC=posix(b.run / "other")) == ("localclone|1", 0)


@pytest.mark.parametrize("role,head,want", [("cloner", False, "round|1"), ("cloner", True, "round|1"), ("build", True, "restore|1"), ("build", False, "restore|0"),
                                            ("classroom", False, "restore|0"), ("", False, "restore|0")])
def test_a_drawer_that_writes_is_a_round_on_a_cloner_and_a_restore_that_can_be_stopped_only_with_the_build_restore_screen(tmp_path, role, head, want):
    b = Box(tmp_path)
    b.put("targets/sdb/state", "writing\n")
    if head:
        b.put("gui/restore.head", "sda\nx\n")
    assert b.writing(D_ROLE=role) == (want, 0)


def test_an_empty_restore_head_is_not_a_restore_screen(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sdb/state", "writing\n")
    b.put("gui/restore.head", "")
    assert b.writing(D_ROLE="build") == ("restore|0", 0)


@pytest.mark.parametrize("role,want", [("cloner", "round|0"), ("build", "restore|0")])
def test_a_drawer_that_only_verifies_is_a_write_that_cannot_be_stopped(tmp_path, role, want):
    b = Box(tmp_path)
    b.put("targets/sdb/state", "verifying\n")
    assert b.writing(D_ROLE=role) == (want, 0)


@pytest.mark.parametrize("first,second", [("sda", "sdb"), ("sdb", "sda")])
def test_a_drawer_that_writes_beats_one_that_verifies_whatever_the_order(tmp_path, first, second):
    b = Box(tmp_path)
    b.put(f"targets/{first}/state", "verifying\n")
    b.put(f"targets/{second}/state", "writing\n")
    assert b.writing(D_ROLE="cloner") == ("round|1", 0)


def test_drawers_that_are_done_or_failed_are_not_writing(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sda/state", "done\n")
    b.put("targets/sdb/state", "failed\n")
    assert b.writing(D_ROLE="cloner") == ("", 1)


def test_a_drawer_state_that_is_not_a_file_is_skipped_not_a_write(tmp_path):
    b = Box(tmp_path)
    (b.run / "targets/sda/state").mkdir(parents=True)
    assert b.writing(D_ROLE="cloner") == ("", 1)


def test_only_the_state_file_of_a_drawer_says_what_it_does_other_files_in_its_directory_do_not(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sda/state", "done\n")
    b.put("targets/sda/note", "writing\n")
    b.put("targets/sda/progress", "verifying\n")
    assert b.writing(D_ROLE="cloner") == ("", 1)


def test_a_drawer_state_that_cannot_be_read_is_unknown_never_idle(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sda/state", "done\n")
    b.put("targets/bad/state", "done\n")
    out, rc = b.run_sh('cat() { case "$1" in */bad/state) return 1 ;; esac; command cat "$@"; }; power_writing', D_ROLE="cloner")
    assert (out.strip(), rc) == ("unknown|0", 0)


@pytest.mark.parametrize("state", ["capturing", "waiting", "sending"])
def test_a_capture_or_a_direct_send_is_a_write_stoppable_only_when_the_console_cancel_can_be_asked(tmp_path, state):
    b = Box(tmp_path)
    b.put("state", state + "\n")
    assert b.writing() == ("capture|0", 0)
    b.capture_ready()
    assert b.writing() == ("capture|1", 0)


@pytest.mark.parametrize("state,role,want", [("writing", "cloner", "round|0"), ("verifying", "build", "restore|0"), ("naming", "cloner", "round|0"), ("staging", "classroom", "restore|0")])
def test_the_main_state_around_the_drawers_is_a_write_without_a_stop(tmp_path, state, role, want):
    b = Box(tmp_path)
    b.put("state", state + "\n")
    assert b.writing(D_ROLE=role) == (want, 0)


@pytest.mark.parametrize("state", ["idle", "done", "failed", "", "capturingx"])
def test_a_main_state_that_does_not_write_is_not_a_write(tmp_path, state):
    b = Box(tmp_path)
    b.put("state", state + "\n")
    assert b.writing(D_ROLE="cloner") == ("", 1)


def test_a_main_state_that_cannot_be_read_is_unknown_never_idle(tmp_path):
    b = Box(tmp_path)
    b.put("state", "done\n")
    out, rc = b.run_sh('cat() { case "$1" in */run/state) return 1 ;; esac; command cat "$@"; }; power_writing')
    assert (out.strip(), rc) == ("unknown|0", 0)


def test_the_local_clone_phase_is_asked_before_the_drawers_and_the_drawers_before_the_main_state(tmp_path):
    b = Box(tmp_path)
    b.put("state", "capturing\n")
    b.put("targets/sdb/state", "verifying\n")
    assert b.writing(D_ROLE="cloner") == ("round|0", 0)          # the drawers' verify beats the main state's capture
    b.put("targets/sdb/state", "writing\n")
    b.put("lc/phase", "verifying\n")
    assert b.writing(D_ROLE="cloner") == ("localclone|0", 0)     # the local clone beats the drawers


# --- power_capture_task --------------------------------------------------------------------------------------------------------------------------------------------------


def _task(b: Box, **env: str) -> tuple[str, int]:
    out, rc = b.run_sh("power_capture_task", **env)
    return out.strip(), rc


def test_the_capture_task_id_is_given_when_a_capture_runs_and_an_admin_is_signed_in(tmp_path):
    b = Box(tmp_path)
    b.capture_ready("task_7-b")
    assert _task(b) == ("task_7-b", 0)


@pytest.mark.parametrize("bad", ["", "null", "a/b", "a b", "a.b", "../x", "a;b", "x$y"])
def test_a_capture_id_that_is_not_a_plain_name_is_refused(tmp_path, bad):
    b = Box(tmp_path)
    b.capture_ready()
    b.put("response.json", '{"task": {"type": "capture", "id": "%s"}}' % bad)
    assert _task(b) == ("", 1)


def test_an_id_made_of_every_allowed_class_is_taken(tmp_path):
    b = Box(tmp_path)
    b.capture_ready("Az09_-")
    assert _task(b) == ("Az09_-", 0)


@pytest.mark.parametrize("task", ['{"task": {"type": "send", "id": "c1"}}', '{"task": {"id": "c1"}}', '{"task": null}', "{}"])
def test_only_a_capture_task_can_be_cancelled_from_here(tmp_path, task):
    b = Box(tmp_path)
    b.capture_ready()
    b.put("response.json", task)
    assert _task(b) == ("", 1)


def test_no_answer_file_is_no_capture_task(tmp_path):
    b = Box(tmp_path)
    b.put("gui/console.jar", "jar")
    b.put("console_login.json", '{"role": "admin"}')
    assert _task(b) == ("", 1)


def test_an_empty_or_missing_console_cookie_jar_is_refused(tmp_path):
    b = Box(tmp_path)
    b.capture_ready()
    b.put("gui/console.jar", "")
    assert _task(b) == ("", 1)
    (b.run / "gui/console.jar").unlink()
    assert _task(b) == ("", 1)


def test_the_cookie_jar_is_looked_for_in_the_GUI_DIR(tmp_path):
    b = Box(tmp_path)
    b.capture_ready()
    (b.run / "gui/console.jar").unlink()
    b.put("elsewhere/console.jar", "jar")
    assert _task(b, GUI_DIR=posix(b.run / "elsewhere")) == ("c1", 0)
    assert _task(b) == ("", 1)


@pytest.mark.parametrize("login", ['{"role": "operator"}', '{"role": "deploy"}', '{"role": "Admin"}', "{}", ""])
def test_only_a_signed_in_admin_may_cancel(tmp_path, login):
    b = Box(tmp_path)
    b.capture_ready()
    b.put("console_login.json", login)
    assert _task(b) == ("", 1)


def test_no_login_file_is_no_admin(tmp_path):
    b = Box(tmp_path)
    b.capture_ready()
    (b.run / "console_login.json").unlink()
    assert _task(b) == ("", 1)


# --- power_off_now ---------------------------------------------------------------------------------------------------------------------------------------------------------


def test_off_goes_by_safe_poweroff_with_its_reason_in_the_journal(tmp_path):
    b = Box(tmp_path)
    assert b.run_sh('power_off_now "because"')[1] == 0
    assert b.lines("spo.calls") == ["power button"]
    assert b.log() == ["power button: because -- powering off"]
    assert b.get("power.fail") is None


def test_a_machine_that_stayed_on_says_why_on_the_screen_and_in_the_journal(tmp_path):
    b = Box(tmp_path)
    assert b.run_sh('power_off_now "x"', SPO_RC="1", SPO_WHY="wol")[1] == 1
    assert b.get("power.fail") == FAIL_WOL + "\n"
    assert b.log() == ["power button: x -- powering off", "power button: the machine stayed on (wol)"]


def test_a_refusal_with_no_reason_is_called_unknown(tmp_path):
    b = Box(tmp_path)
    assert b.run_sh('power_off_now "x"', SPO_RC="1")[1] == 1
    assert b.log()[-1] == "power button: the machine stayed on (unknown)"


def test_a_failure_text_that_is_already_there_is_not_overwritten(tmp_path):
    b = Box(tmp_path)
    b.put("power.fail", "השרת אמר לא\n")
    b.run_sh('power_off_now "x"', SPO_RC="1", SPO_WHY="poweroff")
    assert b.get("power.fail") == "השרת אמר לא\n"


def test_an_empty_failure_file_is_filled(tmp_path):
    b = Box(tmp_path)
    b.put("power.fail", "")
    b.run_sh('power_off_now "x"', SPO_RC="1", SPO_WHY="wol")
    assert b.get("power.fail") == FAIL_WOL + "\n"


# --- power_press -----------------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("rc", [0, 1])
def test_a_press_with_nothing_writing_powers_off_clears_the_old_question_and_returns_the_roads_answer(tmp_path, rc):
    b = Box(tmp_path)
    b.put("power.ask", "3|round|1\n")
    assert b.run_sh("power_press", SPO_RC=str(rc))[1] == rc
    assert b.lines("spo.calls") == ["power button"]
    assert b.get("power.ask") is None
    assert b.log()[0] == "power button: pressed, nothing is writing -- powering off"


def test_a_press_during_a_write_asks_with_the_next_number_and_the_write_goes_on(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    assert b.run_sh("power_press")[1] == 0
    assert b.get("power.ask") == "1|localclone|1\n"
    assert b.get("power.seq") == "1\n"
    assert b.get("power.ask.next") is None
    assert b.get("spo.calls") is None
    assert b.log() == ["power button: pressed during a localclone -- asked on the screen; the write goes on"]


def test_the_question_number_goes_on_from_the_last_one(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "verifying\n")
    b.put("power.seq", "41\n")
    b.run_sh("power_press")
    assert b.get("power.ask") == "42|localclone|0\n"
    assert b.get("power.seq") == "42\n"


def test_a_question_that_is_already_on_the_screen_stays_exactly_as_it_is(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.ask", "7|round|1\n")
    b.put("power.seq", "7\n")
    assert b.run_sh("power_press")[1] == 0
    assert b.get("power.ask") == "7|round|1\n"
    assert b.get("power.seq") == "7\n"
    assert b.log() == []


def test_an_empty_question_file_is_not_a_question(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.ask", "")
    b.run_sh("power_press")
    assert b.get("power.ask") == "1|localclone|1\n"


def test_a_press_while_the_stop_is_under_way_is_not_asked_again(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.stop", "5|localclone|\n")
    b.put("power.seq", "2\n")
    assert b.run_sh("power_press")[1] == 0
    assert b.get("power.ask") is None
    assert b.get("power.seq") == "2\n"
    assert b.get("spo.calls") is None
    assert b.log() == ["power button: pressed again -- the stop is already under way"]


def test_an_empty_stop_file_is_still_a_stop_under_way(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.stop", "")
    assert b.run_sh("power_press")[1] == 0
    assert b.get("power.ask") is None
    assert b.log() == ["power button: pressed again -- the stop is already under way"]


def test_a_question_up_beats_a_stop_under_way_and_stays_silent(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.stop", "5|localclone|\n")
    b.put("power.ask", "2|localclone|1\n")
    b.run_sh("power_press")
    assert b.log() == []


def test_a_question_that_cannot_be_written_is_a_failure_and_no_question(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    (b.run / "power.ask.next").mkdir()
    assert b.run_sh("power_press")[1] == 1
    assert b.get("power.ask") is None
    assert b.log() == []


# --- power_answer ----------------------------------------------------------------------------------------------------------------------------------------------------------


def _answer(b: Box, ask: str | None, answer: str | None, **env: str) -> int:
    if ask is not None:
        b.put("power.ask", ask)
    if answer is not None:
        b.put("ans", answer)
    return b.run_sh('power_answer "$RUN_DIR/ans"', **env)[1]


def test_keep_clears_the_question_and_the_write_goes_on(tmp_path):
    b = Box(tmp_path)
    assert _answer(b, "3|localclone|1\n", "3|keep\n") == 0
    assert b.get("power.ask") is None
    assert b.get("power.stop") is None
    assert b.log() == ["power button: continue -- the localclone goes on"]


def test_stop_on_a_local_clone_asks_its_own_stop_and_records_who_and_when(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("gui/restore.id", "r-9\n")
    assert _answer(b, "3|localclone|1\n", "3|stop\n", NOW="1234") == 0
    assert b.get("power.ask") is None
    assert b.get("power.stop") == "1234|localclone|\n"        # a stop for another kind of write carries no restore id
    assert b.get("lc/stop.req") == "stop\n"
    assert b.log() == ["power button: stop and power off -- stopping the localclone, then off"]


def test_stop_on_a_restore_names_the_restore_it_is_for(tmp_path):
    b = Box(tmp_path)
    b.put("gui/restore.id", "run-77\n")
    assert _answer(b, "4|restore|1\n", "4|stop\n", NOW="500") == 0
    assert b.get("power.stop") == "500|restore|run-77\n"
    assert b.get("power.ask") is None
    assert b.get("cancel.calls") is None and b.get("post.calls") is None   # the restore's cancel is srgui.sh's, not asked from here


def test_stop_on_a_round_cancels_every_drawer_that_writes(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sda/state", "writing\n")
    b.put("targets/sdb/state", "done\n")
    assert _answer(b, "1|round|1\n", "1|stop\n") == 0
    assert b.lines("cancel.calls") == [f"sda|{WHO}"]
    assert b.get("power.stop") == "1000|round|\n"


@pytest.mark.parametrize("ask", ["3|round|0\n", "3|localclone|\n", "3|round\n"])
def test_stop_for_a_write_with_no_stop_is_refused_and_the_question_stays(tmp_path, ask):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    assert _answer(b, ask, "3|stop\n") == 1
    assert b.get("power.ask") == ask
    assert b.get("power.stop") is None
    assert b.get("lc/stop.req") is None
    kind = ask.split("|")[1].strip()
    assert b.log() == [f"power button: 'stop' for a {kind} that has no stop -- refused"]


def test_a_stop_that_could_not_be_asked_is_not_left_under_way(tmp_path):
    b = Box(tmp_path)
    assert _answer(b, "3|capture|1\n", "3|stop\n") == 0          # no capture task here: power_stop says no
    assert b.get("power.stop") is None
    assert b.get("power.ask") is None
    assert "power button: the capture cannot be cancelled from here" in b.log()


def test_an_answer_for_another_question_is_dropped_and_the_question_stays(tmp_path):
    b = Box(tmp_path)
    assert _answer(b, "5|localclone|1\n", "4|stop\n") == 0
    assert b.get("power.ask") == "5|localclone|1\n"
    assert b.get("power.stop") is None
    assert b.log() == ["power button: a stale answer (4, the question is 5) -- dropped"]


def test_an_answer_with_an_empty_number_is_never_for_the_question(tmp_path):
    b = Box(tmp_path)
    assert _answer(b, "|localclone|1\n", "|keep\n") == 0
    assert b.get("power.ask") == "|localclone|1\n"
    assert b.log() == ["power button: a stale answer (, the question is ) -- dropped"]


@pytest.mark.parametrize("ask", [None, ""])
def test_an_answer_with_no_question_on_the_screen_is_dropped(tmp_path, ask):
    b = Box(tmp_path)
    assert _answer(b, ask, "1|stop\n") == 0
    assert b.get("power.stop") is None
    assert b.log() == ["power button: an answer with no question on the screen -- dropped"]


def test_an_answer_the_agent_does_not_know_is_dropped_and_is_an_error(tmp_path):
    b = Box(tmp_path)
    assert _answer(b, "2|round|1\n", "2|explode\n") == 1
    assert b.get("power.ask") == "2|round|1\n"
    assert b.log() == ["power button: an answer this agent does not know (explode) -- dropped"]


@pytest.mark.parametrize("answer", [None, "", "2|keep"])
def test_an_answer_file_that_is_missing_empty_or_cut_is_an_error_and_changes_nothing(tmp_path, answer):
    b = Box(tmp_path)
    assert _answer(b, "2|round|1\n", answer) == 1
    assert b.get("power.ask") == "2|round|1\n"
    assert b.log() == []


# --- power_stop ------------------------------------------------------------------------------------------------------------------------------------------------------------


def _stop(b: Box, kind: str, **env: str) -> int:
    return b.run_sh(f"power_stop {kind}", **env)[1]


@pytest.mark.parametrize("phase,asked", [("copying", True), ("shrinking", True), ("verifying", False), ("restoring", False), ("idle", False), ("", False)])
def test_a_local_clone_is_stopped_only_while_it_copies_or_shrinks(tmp_path, phase, asked):
    b = Box(tmp_path)
    b.put("lc/phase", phase + "\n")
    assert _stop(b, "localclone") == 0
    assert b.get("lc/stop.req") == ("stop\n" if asked else None)
    assert b.get("lc/stop.req.next") is None


def test_the_local_clone_stop_goes_to_the_directory_LC_names(tmp_path):
    b = Box(tmp_path)
    b.put("other/phase", "copying\n")
    assert _stop(b, "localclone", LC=posix(b.run / "other")) == 0
    assert b.get("other/stop.req") == "stop\n"


def test_a_round_stop_cancels_the_drawers_that_write_and_says_so(tmp_path):
    b = Box(tmp_path)
    for d, s in (("sda", "writing"), ("nvme0n1", "writing"), ("sdc", "verifying"), ("sdd", "failed"), ("sde", "")):
        b.put(f"targets/{d}/state", s + "\n")
    assert _stop(b, "round") == 0
    assert b.lines("cancel.calls") == [f"nvme0n1|{WHO}", f"sda|{WHO}"]
    assert b.log() == [f"nvme0n1: cancel asked {WHO}", f"sda: cancel asked {WHO}"]


def test_a_round_stop_asks_for_the_drawers_state_files_only(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sda/state", "done\n")
    b.put("targets/sda/note", "writing\n")
    assert _stop(b, "round") == 0
    assert b.get("cancel.calls") is None and b.log() == []


def test_a_drawer_whose_cancel_was_refused_is_not_announced(tmp_path):
    b = Box(tmp_path)
    b.put("targets/sda/state", "writing\n")
    assert _stop(b, "round", CANCEL_RC="2") == 0
    assert b.lines("cancel.calls") == [f"sda|{WHO}"]
    assert b.log() == []


def test_a_restore_stop_does_nothing_here(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("targets/sda/state", "writing\n")
    b.capture_ready()
    assert _stop(b, "restore") == 0
    assert b.get("lc/stop.req") is None and b.get("cancel.calls") is None and b.get("post.calls") is None and b.get("power.cancel.json") is None


def test_an_unknown_kind_is_not_stopped_by_anything(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("targets/sda/state", "writing\n")
    assert _stop(b, "mystery") == 0
    assert b.get("lc/stop.req") is None and b.get("cancel.calls") is None and b.get("post.calls") is None


def test_a_capture_is_cancelled_on_the_server_with_the_admin_cookie(tmp_path):
    b = Box(tmp_path)
    b.capture_ready("cap_1")
    assert _stop(b, "capture") == 0
    jar = posix(b.run / "gui/console.jar")
    assert b.lines("post.calls") == [f"tasks/cap_1/cancel|{posix(b.run / 'power.cancel.json')}|{posix(b.run / 'power.cancel.out')}|{jar}"]
    assert b.get("power.cancel.json") == "{}\n"
    assert b.log() == ["power button: capture cap_1 cancelled on the server"]
    assert b.get("power.fail") is None


def test_the_capture_cancel_uses_the_cookie_of_the_GUI_DIR(tmp_path):
    b = Box(tmp_path)
    b.capture_ready()
    b.put("elsewhere/console.jar", "jar")
    assert _stop(b, "capture", GUI_DIR=posix(b.run / "elsewhere")) == 0
    assert b.lines("post.calls")[0].endswith("|" + posix(b.run / "elsewhere/console.jar"))


@pytest.mark.parametrize("code,shown", [("409", "409"), ("500", "500"), ("", "000"), ("2000", "2000")])
def test_a_capture_the_server_did_not_cancel_goes_on_and_says_so_on_the_screen(tmp_path, code, shown):
    b = Box(tmp_path)
    b.capture_ready("c2")
    assert _stop(b, "capture", POST_CODE=code) == 1
    assert b.get("power.fail") == f"המחשב לא כובה: השרת לא ביטל את הקליטה (http {shown}). הקליטה ממשיכה.\n"
    assert b.log() == [f"power button: the server did not cancel capture c2 (http {shown}) -- the capture goes on"]


def test_a_capture_that_cannot_be_cancelled_from_here_asks_nothing_of_the_server(tmp_path):
    b = Box(tmp_path)
    b.capture_ready(role="operator")
    assert _stop(b, "capture") == 1
    assert b.get("post.calls") is None
    assert b.get("power.cancel.json") is None
    assert b.log() == ["power button: the capture cannot be cancelled from here"]


# --- power_stop_for_restore ------------------------------------------------------------------------------------------------------------------------------------------------


def _for_restore(b: Box, arg: str | None) -> int:
    return b.run_sh("power_stop_for_restore" + ("" if arg is None else f" {shlex.quote(arg)}"))[1]


def test_a_stop_for_this_restore_is_taken(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "10|restore|run-1\n")
    assert _for_restore(b, "run-1") == 0


@pytest.mark.parametrize("stop,arg", [("10|restore|run-1\n", "run-0"), ("10|restore|run-1\n", ""), ("10|restore|run-1\n", None), ("10|round|run-1\n", "run-1"),
                                      ("10|restore|\n", ""), ("10|restore|run-1", "run-1"), ("", "run-1")])
def test_a_stop_that_is_for_another_write_or_another_restore_or_is_cut_is_not_taken(tmp_path, stop, arg):
    b = Box(tmp_path)
    b.put("power.stop", stop)
    assert _for_restore(b, arg) == 1


def test_no_stop_at_all_is_not_a_stop_for_this_restore(tmp_path):
    assert _for_restore(Box(tmp_path), "run-1") == 1


# --- power_stop_wait -------------------------------------------------------------------------------------------------------------------------------------------------------


def _wait(b: Box, body: str = "power_stop_wait", **env: str) -> int:
    return b.run_sh(body, **env)[1]


def test_a_stop_file_that_is_cut_is_an_error(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "5|localclone")
    assert _wait(b) == 1
    assert b.get("spo.calls") is None


@pytest.mark.parametrize("restore_id,final,kept", [("run-1", None, True), ("run-1", "", True), ("run-1", "ok\n", False), ("run-2", None, False)])
def test_a_restores_stop_is_its_own_to_act_on_until_that_restore_is_over(tmp_path, restore_id, final, kept):
    b = Box(tmp_path)
    b.put("power.stop", "5|restore|run-1\n")
    b.put("gui/restore.id", restore_id + "\n")
    if final is not None:
        b.put("gui/restore.final", final)
    assert _wait(b) == 0
    assert (b.get("power.stop") is not None) == kept
    assert b.get("spo.calls") is None, "a restore is never powered off from here"
    assert b.log() == ([] if kept else ["power button: the stop was for a restore that is over (run-1) -- dropped"])


def test_a_write_that_has_not_stopped_is_waited_for_until_the_ceiling_exactly(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.stop", "1000|localclone|\n")
    assert _wait(b, NOW="2799") == 0                       # 1799 s since the stop
    assert b.get("power.stop") == "1000|localclone|\n" and b.get("power.fail") is None and b.log() == []
    assert _wait(b, NOW="2800") == 1                       # 1800 s: not powering off
    assert b.get("power.stop") is None
    assert b.get("spo.calls") is None
    assert b.get("power.fail") == "המחשב לא כובה: הכתיבה לא נעצרה תוך 30 דקות. הפרטים ביומן הסוכן.\n"
    assert b.log() == ["power button: the localclone did not stop within 1800s -- not powering off"]


def test_the_ceiling_is_POWER_STOP_S_and_its_minutes_are_said(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.stop", "0|localclone|\n")
    assert _wait(b, NOW="119", POWER_STOP_S="120") == 0
    assert _wait(b, NOW="120", POWER_STOP_S="120") == 1
    assert b.get("power.fail") == "המחשב לא כובה: הכתיבה לא נעצרה תוך 2 דקות. הפרטים ביומן הסוכן.\n"
    assert b.log() == ["power button: the localclone did not stop within 120s -- not powering off"]


def test_a_stop_with_no_time_in_it_has_waited_for_ever(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("power.stop", "|localclone|\n")
    assert _wait(b, NOW="5000") == 1
    assert b.get("power.stop") is None


def test_once_nothing_writes_the_machine_powers_off_and_the_stop_is_over(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "idle\n")
    b.put("power.stop", "1000|localclone|\n")
    assert _wait(b) == 0
    assert b.lines("spo.calls") == ["power button"]
    assert b.get("power.stop") is None
    assert b.log() == ["power button: the localclone stopped -- powering off"]


def test_a_power_off_that_failed_is_said_once_and_the_stop_is_not_kept(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|capture|\n")
    assert _wait(b, SPO_RC="1", SPO_WHY="wol") == 1
    assert b.get("power.stop") is None
    assert b.get("power.fail") == FAIL_WOL + "\n"


def test_a_round_that_ended_hands_its_end_count_the_power_off(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|round|\n")
    b.put("end.poweroff", "1\n")
    assert _wait(b) == 0
    assert b.get("end.now") == ""
    assert b.get("power.stop") is None
    assert b.get("spo.calls") is None
    assert b.log() == ["power button: the round stopped -- its end count powers off now"]


def test_an_empty_end_count_is_no_end_count(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|round|\n")
    b.put("end.poweroff", "")
    _wait(b)
    assert b.get("end.now") is None and b.get("power.stop") is not None


STEP = 'step() { power_stop_wait; echo "$NOW $? $([ -e "$RUN_DIR/spo.calls" ] && echo off || echo on)" >> "$RUN_DIR/steps"; }\n'


def test_a_round_with_no_end_count_gets_one_minute_and_then_off_from_here(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|round|\n")
    _wait(b, STEP + "NOW=2000; step; NOW=2059; step; NOW=2060; step")
    assert b.lines("steps") == ["2000 0 on", "2059 0 on", "2060 0 off"]
    assert b.lines("spo.calls") == ["power button"]
    assert b.get("power.stop") is None
    assert b.log() == ["power button: the round stopped -- powering off"]


def test_the_round_end_wait_is_POWER_ROUND_END_S(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|round|\n")
    _wait(b, STEP + "NOW=2000; step; NOW=2009; step; NOW=2010; step", POWER_ROUND_END_S="10")
    assert b.lines("steps") == ["2000 0 on", "2009 0 on", "2010 0 off"]


def test_a_new_stop_request_forgets_the_minute_of_an_earlier_one(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|round|\n")
    body = (STEP + "NOW=2000; step\n"                                                         # quiet since 2000
            'rm -f "$RUN_DIR/power.stop"; echo "5|round|1" > "$RUN_DIR/power.ask"; echo "5|stop" > "$RUN_DIR/ans"\n'
            "NOW=5000; power_answer \"$RUN_DIR/ans\"\n"                                         # a new stop, a new count
            "NOW=5030; step; NOW=5089; step; NOW=5090; step")
    _wait(b, body)
    assert b.lines("steps") == ["2000 0 on", "5030 0 on", "5089 0 on", "5090 0 off"]


def test_a_round_that_writes_again_restarts_its_minute(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|round|\n")
    body = (STEP + "NOW=2000; step\n"                                                                                    # quiet since 2000
            'mkdir -p "$RUN_DIR/targets/sda"; echo writing > "$RUN_DIR/targets/sda/state"; NOW=2030; step\n'            # writes again: the minute is forgotten
            'echo done > "$RUN_DIR/targets/sda/state"; NOW=2090; step; NOW=2149; step; NOW=2150; step')                  # quiet again since 2090
    _wait(b, body)
    assert b.lines("steps") == ["2000 0 on", "2030 0 on", "2090 0 on", "2149 0 on", "2150 0 off"]


# --- power_tick ------------------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_tick_with_nothing_to_do_does_nothing_and_succeeds(tmp_path):
    b = Box(tmp_path)
    assert b.run_sh("power_tick")[1] == 0
    assert sorted(p.name for p in b.run.iterdir()) == ["gui"]


def test_a_press_is_taken_from_the_screen_and_answered(tmp_path):
    b = Box(tmp_path)
    b.put("gui/power.press", "")
    assert b.run_sh("power_tick")[1] == 0
    assert b.get("gui/power.press") is None
    assert b.get("power.press.taken") == ""
    assert b.lines("spo.calls") == ["power button"]


def test_a_press_is_looked_for_in_the_GUI_DIR(tmp_path):
    b = Box(tmp_path)
    b.put("elsewhere/power.press", "")
    b.put("gui/power.press", "")
    b.run_sh("power_tick", GUI_DIR=posix(b.run / "elsewhere"))
    assert b.get("elsewhere/power.press") is None and b.get("gui/power.press") == ""
    assert b.lines("spo.calls") == ["power button"]


def test_a_press_whose_power_off_failed_still_leaves_the_loop_going(tmp_path):
    b = Box(tmp_path)
    b.put("gui/power.press", "")
    assert b.run_sh("power_tick", SPO_RC="1", SPO_WHY="wol")[1] == 0
    assert b.get("power.fail") == FAIL_WOL + "\n"


def test_an_answer_is_taken_from_the_screen_and_acted_on(tmp_path):
    b = Box(tmp_path)
    b.put("power.ask", "3|round|1\n")
    b.put("lc/phase", "copying\n")
    b.put("gui/power.answer", "3|keep\n")
    assert b.run_sh("power_tick")[1] == 0
    assert b.get("gui/power.answer") is None
    assert b.get("power.answer.taken") == "3|keep\n"
    assert b.get("power.ask") is None


def test_an_answer_is_looked_for_in_the_GUI_DIR(tmp_path):
    b = Box(tmp_path)
    b.put("power.ask", "3|localclone|1\n")
    b.put("lc/phase", "copying\n")
    b.put("elsewhere/power.answer", "3|keep\n")
    b.run_sh("power_tick", GUI_DIR=posix(b.run / "elsewhere"))
    assert b.get("power.ask") is None and b.get("elsewhere/power.answer") is None


def test_the_press_is_handled_before_the_answer_in_the_same_tick(tmp_path):
    b = Box(tmp_path)
    b.put("lc/phase", "copying\n")
    b.put("gui/power.press", "")
    b.put("gui/power.answer", "1|keep\n")                  # for the question this very press asks
    b.run_sh("power_tick")
    assert b.get("power.seq") == "1\n"
    assert b.get("power.ask") is None
    assert b.log()[-1] == "power button: continue -- the localclone goes on"


def test_a_stop_under_way_is_waited_on_every_tick(tmp_path):
    b = Box(tmp_path)
    b.put("power.stop", "1000|localclone|\n")
    assert b.run_sh("power_tick")[1] == 0
    assert b.lines("spo.calls") == ["power button"]
    assert b.get("power.stop") is None


def test_a_question_whose_write_has_ended_is_taken_off_the_screen(tmp_path):
    b = Box(tmp_path)
    b.put("power.ask", "3|localclone|1\n")
    assert b.run_sh("power_tick")[1] == 0
    assert b.get("power.ask") is None
    assert b.log() == ["power button: the write ended -- the question is gone"]


def test_a_question_whose_write_goes_on_stays(tmp_path):
    b = Box(tmp_path)
    b.put("power.ask", "3|localclone|1\n")
    b.put("lc/phase", "copying\n")
    b.run_sh("power_tick")
    assert b.get("power.ask") == "3|localclone|1\n"
    assert b.log() == []


# --- power_watch -----------------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("env,every", [({}, "1"), ({"POWER_TICK_S": "0.25"}, "0.25")])
def test_the_watch_ticks_and_then_sleeps_one_tick_length_for_ever(tmp_path, env, every):
    b = Box(tmp_path)
    body = ('power_tick() { echo tick >> "$RUN_DIR/seq"; }; sleep() { echo "sleep $1" >> "$RUN_DIR/seq"; _n=$((${_n:-0} + 1)); [ "$_n" -lt 3 ] || exit 0; }\n'
            "( power_watch )")
    b.run_sh(body, **env)
    assert b.lines("seq") == ["tick", f"sleep {every}"] * 3


def _wait_until(cond: str) -> str:
    return '_until() { _i=0; while ! eval "$1"; do _i=$((_i + 1)); [ "$_i" -lt 200 ] || return 1; command sleep 0.05; done; }\n' + f"_until '{cond}' || echo TIMEOUT\n"


CLEANUP = "_cleanup() { kill \"$_pwr_pid\" 2>/dev/null; wait 2>/dev/null; }; trap _cleanup EXIT\n"


def test_the_watcher_starts_once_says_so_and_does_not_start_twice(tmp_path):
    b = Box(tmp_path)
    body = (CLEANUP + 'power_tick() { echo t >> "$RUN_DIR/ticks"; }; sleep() { command sleep 0.02; }\n'
            'power_watch_start; _p1=$_pwr_pid; echo "pid1=$_p1" >> "$RUN_DIR/pids"\n'
            + _wait_until('[ -s "$RUN_DIR/ticks" ]') +
            'kill -0 "$_p1" && echo alive >> "$RUN_DIR/pids"\n'
            'power_watch_start; echo "rc2=$? same=$([ "$_pwr_pid" = "$_p1" ] && echo y || echo n)" >> "$RUN_DIR/pids"\n')
    out, _ = b.run_sh(body, POWER_TICK_S="0.02")
    assert "TIMEOUT" not in out
    pids = b.lines("pids")
    assert pids[1:] == ["alive", "rc2=0 same=y"]
    assert b.log() == [f"power button: listening ({posix(b.run)}/gui/power.press, from the GUI)"]


def test_a_dead_watcher_is_started_again(tmp_path):
    b = Box(tmp_path)
    body = (CLEANUP + 'power_tick() { echo t >> "$RUN_DIR/ticks"; }; sleep() { command sleep 0.02; }\n'
            'power_watch_start; _p1=$_pwr_pid; kill "$_p1"; wait "$_p1" 2>/dev/null\n'
            'power_watch_start; [ "$_pwr_pid" != "$_p1" ] && kill -0 "$_pwr_pid" && echo restarted >> "$RUN_DIR/pids"\n')
    b.run_sh(body)
    assert b.lines("pids") == ["restarted"]
    assert len(b.log()) == 2


def test_starting_clears_what_was_left_from_before_and_a_running_watcher_clears_nothing(tmp_path):
    b = Box(tmp_path)
    for rel in ("gui/power.press", "gui/power.answer", "power.ask", "power.stop", "power.seq"):
        b.put(rel, "old\n")
    body = (CLEANUP + 'power_tick() { :; }; sleep() { command sleep 0.02; }\n'
            'power_watch_start\n'
            'ls -A "$RUN_DIR" > "$RUN_DIR/after_run"; ls -A "$RUN_DIR/gui" > "$RUN_DIR/after_gui"\n'
            'echo again > "$RUN_DIR/power.ask"; power_watch_start\n')
    b.run_sh(body)
    left = set(b.lines("after_run")) | {"gui/" + n for n in b.lines("after_gui")}
    assert not left & {"power.ask", "power.stop", "gui/power.press", "gui/power.answer"}
    assert "power.seq" in left, "the numbering is not a request: it goes on"
    assert b.get("power.ask") == "again\n", "a watcher that is running is not restarted, and nothing is cleared"
    assert b.get("power.seq") == "old\n"


def test_starting_clears_the_press_and_the_answer_in_the_GUI_DIR_not_the_default_one(tmp_path):
    b = Box(tmp_path)
    b.put("elsewhere/power.press", "")
    b.put("elsewhere/power.answer", "1|keep\n")
    b.put("gui/power.press", "")
    b.put("gui/power.answer", "1|keep\n")
    body = CLEANUP + 'power_tick() { :; }; sleep() { command sleep 0.02; }\npower_watch_start\n'
    b.run_sh(body, GUI_DIR=posix(b.run / "elsewhere"))
    assert b.get("elsewhere/power.press") is None and b.get("elsewhere/power.answer") is None
    assert b.get("gui/power.press") == "" and b.get("gui/power.answer") == "1|keep\n"


def test_the_watcher_keeps_its_output_off_the_agents_screen(tmp_path):
    b = Box(tmp_path)
    body = (CLEANUP + 'power_tick() { echo NOISE-OUT; echo NOISE-ERR >&2; echo t >> "$RUN_DIR/ticks"; }; sleep() { command sleep 0.02; }\n'
            'power_watch_start\n' + _wait_until('[ -s "$RUN_DIR/ticks" ]'))
    done_out, _ = b.run_sh(body)
    assert "NOISE" not in done_out + b.err and "TIMEOUT" not in done_out


def test_a_press_from_before_the_watcher_is_not_a_question_and_a_press_after_it_is(tmp_path):
    b = Box(tmp_path)
    b.put("gui/power.press", "")
    body = (CLEANUP + 'eval "$(declare -f power_tick | sed "1s/power_tick/_real_tick/")"; power_tick() { _real_tick; echo t >> "$RUN_DIR/ticks"; }\n'
            'power_watch_start\n'
            + _wait_until('[ "$(wc -l < "$RUN_DIR/ticks" 2>/dev/null || echo 0)" -ge 4 ]') +
            'ls "$RUN_DIR" > "$RUN_DIR/before"\n'
            ': > "$RUN_DIR/gui/power.press"\n'
            + _wait_until('[ -s "$RUN_DIR/spo.calls" ]'))
    out, _ = b.run_sh(body, POWER_TICK_S="0.02")
    assert "TIMEOUT" not in out
    before = (b.get("before") or "").split()
    assert "power.press.taken" not in before and "spo.calls" not in before
    assert b.lines("spo.calls") == ["power button"]
