"""#2067 / #2993 -- the build machine's own work (a capture, a direct send) ends with its tune.

Nadav 23/10: "also on the build machine: a beep at the end (success / failure) of a capture, a restore and a direct
send". The tunes were there (roundbeep.sh, the build machine is a role it plays for), but `do_task` and
`direct_send_task` never asked for one: a build machine that finished a capture was silent (#2993), and a speaker
that is missing left no line on the server. Behavioural, under busybox ash: the real `do_task` and
`direct_send_task` with their collaborators stubbed; the real `event_beep` writes to a fake "PC Speaker" node.
"""

from __future__ import annotations

import pytest

from test_agent import AGENT
from test_beeps_2067 import _function, expected, frequencies, prelude, run_ash

TASK_SH = AGENT / "lib/core/task.sh"
DIRECT_SH = AGENT / "lib/capture/directsend.sh"

COMMON_STUBS = """
    for fn in job_reset ui_clear ui_header progress_loop capture_gui_take touch_begin touch_end target_set hold_beat; do eval "$fn() { :; }"; done
    json_disk() { json_get "$1" "$2"; }
    report_final() { cp "$RUN_DIR/beeps" "$RUN_DIR/beeps.at-report" 2>/dev/null; echo report >> "$RUN_DIR/order"; return 0; }
    agent_log_send() { echo "log:$1" >> "$RUN_DIR/order"; }
    build_end_ask() { echo "ask:$1" >> "$RUN_DIR/order"; }
    ui_error_hold() { echo "held:$1" >> "$RUN_DIR/order"; }
    hold_unheard() { echo unheard >> "$RUN_DIR/order"; }
    SERVER=unused; MAC=aa:bb:cc:dd:ee:ff
"""


def _task_script(tmp_path, kind: str, ok: bool) -> str:
    (tmp_path / "task.json").write_text(
        f'{{"role":"build","task":{{"type":"{kind}","id":"tsk_1","disk":"sda","name":"x"}}}}', encoding="utf-8")
    script = prelude(tmp_path, role="build") + 'RESP="$RUN_DIR/task.json"\n' + COMMON_STUBS
    if kind == "capture":
        script += _function(TASK_SH, "do_task", "build_end_ask() {")
        script += f"""
            ui_screen_ours() {{ return 0; }}; gui_parent() {{ return 0; }}
            capture_disk() {{ return {0 if ok else 1}; }}; upload_manifest() {{ return 0; }}
            do_task; wait
        """
    else:
        script += (DIRECT_SH.read_text(encoding="utf-8").split("\ndirect_send_task() {", 1)[0].split("\n_direct_failed() {")[0]
                   + "direct_send_task() {" + DIRECT_SH.read_text(encoding="utf-8").split("\ndirect_send_task() {", 1)[1])
        script += f"""
            direct_send_run() {{ return {0 if ok else 1}; }}; shrink_restore_source() {{ return 0; }}
            capture_unhib_note() {{ return 0; }}
            direct_send_task tsk_1; wait
        """
    return script


@pytest.mark.parametrize("kind", ["capture", "direct"])
@pytest.mark.parametrize("ok,tune", [(True, "success"), (False, "failure")])
def test_the_build_machines_work_ends_with_its_tune(tmp_path, kind, ok, tune):
    run_ash(_task_script(tmp_path, kind, ok))
    assert frequencies(tmp_path) == expected(tune)
    # asked before the report (never after it, behind the network), and the log tail goes up after it
    assert f"{tune}|requested" in (tmp_path / "beeps.at-report").read_text()
    order = (tmp_path / "order").read_text().split()
    assert order[:2] == ["report", "log:tsk_1"], order


def test_a_build_machine_without_a_speaker_says_so_in_the_log_that_goes_to_the_server(tmp_path):
    script = _task_script(tmp_path, "capture", True)
    (tmp_path / "sys/event5/device/name").write_text("Power Button" + chr(10), encoding="utf-8")   # no "PC Speaker" any more
    run_ash(script)
    assert "beep success: no PC speaker (pcspkr) -- not heard" in (tmp_path / "agent.log").read_text()
    assert (tmp_path / "order").read_text().split()[:2] == ["report", "log:tsk_1"]   # the log tail carrying that line goes up
    assert not (tmp_path / "dev/input/event5").exists() or frequencies(tmp_path) == []
