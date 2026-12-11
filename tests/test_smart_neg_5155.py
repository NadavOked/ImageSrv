"""#5155: what the tests of `agent/lib/smart/` did not pin.

A mutation run (see the PR) left ten mutants alive in `smartselftest.sh` (4), `crcdelta.sh` (4) and
`diskrule.sh` (2): the cancel check before the verdict is dropped, the one-loop-at-a-time guard, the
cancel flag cleared on a new start, the wait length; the SAT retry and the timeout branch of the second
CRC read, the temperature file; an unknown fact value counting as true, and a drawer line with no device.
Each test below fails on one of them.
"""

from __future__ import annotations

from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, posix
from test_crcdelta import box, delta_file, set_after  # noqa: F401  (set_after kept for symmetry with the file it comes from)
from test_disk_rule_agent_3666 import LIB, run_sh as rule_sh
from test_smart import HEALTH_OK, full, sh
from test_smart_selftest_1970 import _calls, _env
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH))


# -- smartselftest.sh ------------------------------------------------------------------------------

def test_a_cancel_that_arrives_while_the_test_is_being_started_leaves_the_verdict_alone(tmp_path):
    (tmp_path / "run/smart").mkdir(parents=True)
    (tmp_path / "run/smart/sda.v").write_text("ok\n")
    flag = posix(tmp_path / "run/smart/selftest-cancel")
    run_sh(_env(tmp_path, f'[ "$1" = -t ] && : > {flag!r}') + "SMART_SHORT_WAIT_S=0; smart_selftest_one sda")
    assert _calls(tmp_path) == ["-t short /fake-dev/sda"], _calls(tmp_path)   # no "probe sda": nothing re-read
    assert (tmp_path / "run/smart/sda.v").exists()


def test_a_second_idle_start_does_not_start_a_second_loop(tmp_path):
    out = run_sh(_env(tmp_path) + 'SMART_SHORT_WAIT_S=30; smart_selftest_idle_start; p=$_smart_selftest_pid; '
                 'smart_selftest_idle_start; [ "$p" = "$_smart_selftest_pid" ] && echo SAME || echo DIFFERENT; '
                 'smart_selftest_cancel; sleep 1')
    assert "SAME" in out and "DIFFERENT" not in out, out


def test_a_new_start_after_a_cancel_clears_the_cancel_and_tests_the_drawers(tmp_path):
    (tmp_path / "run/smart").mkdir(parents=True)
    (tmp_path / "run/smart/selftest-cancel").write_text("")
    run_sh(_env(tmp_path) + 'SMART_SHORT_WAIT_S=0; smart_selftest_idle_start; wait "$_smart_selftest_pid"')
    assert "-t short /fake-dev/sda" in _calls(tmp_path), _calls(tmp_path)


def test_the_wait_after_a_started_test_is_ten_ticks_per_second_of_wait(tmp_path):
    run_sh(_env(tmp_path) +
                 # capped_run ticks too: count only the ticks after the start was logged, i.e. the wait itself
                 'poll_tick() { _tk=1; grep -q "self-test started" "$RUN_DIR/agent.log" && echo t >> "$RUN_DIR/ticks"; }; '
                 'SMART_SHORT_WAIT_S=1; smart_selftest_one sda')
    assert len((tmp_path / "run/ticks").read_text().split()) == 10


# -- crcdelta.sh -----------------------------------------------------------------------------------

def _replace_smartctl(t: Path, body: str) -> None:
    (t / "box" / "smartctl").write_text("#!/bin/sh\n" + body + "\n", newline="\n")


def test_a_disk_that_opens_only_through_sat_is_read_again_through_sat(tmp_path):
    base, t = box(tmp_path, 100)
    (t / "box" / "after.body").write_text(full(HEALTH_OK, crc=105), newline="\n")
    _replace_smartctl(t, f'case "$*" in *"-d sat"*) cat "{posix(t / "box")}/after.body"; exit 0 ;; esac; exit 2')
    out = sh(base + "crc_delta_measure sda")
    assert out.returncode == 0, out.stderr
    assert delta_file(t).read_text().strip() == "5", out.stdout


def test_a_smartctl_that_does_not_answer_in_time_is_said_so_and_writes_no_delta(tmp_path):
    base, t = box(tmp_path, 100)
    _replace_smartctl(t, "sleep 5")
    out = sh(base + "SMARTCTL_MAX_S=1; crc_delta_measure sda")
    assert out.returncode == 0, out.stderr
    assert not delta_file(t).exists()
    assert "did not answer within 1s" in out.stdout, out.stdout


def test_the_temperature_after_the_write_is_kept_only_when_one_was_read(tmp_path):
    base, t = box(tmp_path, 100)
    sh(base + "smart_temp_after() { echo 41; }; crc_delta_measure sda")
    temp = t / "run/targets/sda/temp_after"
    assert temp.read_text().strip() == "41"
    temp.unlink()
    sh(base + "smart_temp_after() { :; }; crc_delta_measure sda")
    assert not temp.exists()


# -- diskrule.sh -----------------------------------------------------------------------------------

def test_a_fact_that_is_empty_or_not_one_is_not_true():
    """Only "1" is true: an empty or other value of the write-slow flag must give the verdict "0" gives."""
    run = rule_sh(f'. {posix(LIB)}; for v in 0 "" 2 yes 1; do disk_rule_judge ok 0 0 0 "$v"; done')
    assert run.returncode == 0, run.stderr
    zero, empty, two, word, one = run.stdout.splitlines()
    assert zero == empty == two == word, run.stdout
    assert one != zero, run.stdout


def test_a_drawer_line_without_a_device_makes_no_record(tmp_path):
    inv = tmp_path / "inv"
    inv.mkdir()
    (inv / "a.line").write_text("1||M|S|1|ok|x\n", newline="\n")
    (inv / "b.line").write_text("1|sda|M|S|1|ok|x\n", newline="\n")
    run = rule_sh(f'. {posix(LIB)}; LC={posix(tmp_path)!r}; disk_rule_lc_records')
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    assert len(lines) == 1 and lines[0].startswith("lc_rule=sda|"), run.stdout
