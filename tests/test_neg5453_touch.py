"""#5453 (child of #5173) -- touch.sh: the touch map's measurement (#3118), one line per touched thing, with its value.

The real functions run in bash. The clock is `$SYSROOT/proc/uptime` (a temp tree the test rewrites between the two readings), `date` is a function, and the log is `$LOG_FILE` in a temp
dir. A line is `[HH:MM:SS] touch <ID>: rc=<n> ms=<n>[ note]`; ms is the uptime delta at 10 ms resolution; an unreadable or backwards clock is `ms=unknown`, never 0.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


class Clock:
    def __init__(self, tmp_path: Path, uptime: str | None = "100.00 50.00"):
        self.t = tmp_path
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.root = tmp_path / "root"
        (self.root / "proc").mkdir(parents=True)
        self.log = tmp_path / "agent.log"
        if uptime is not None:
            (self.root / "proc" / "uptime").write_text(uptime + "\n", encoding="utf-8", newline="\n")

    def sh(self, body: str, *, pre: str = "", env_log: bool = True) -> tuple[str, str, int]:
        up = posix(self.root / "proc" / "uptime")
        script = (f"SYSROOT={posix(self.root)!r}; {'LOG_FILE=' + repr(posix(self.log)) + ';' if env_log else ''} {pre} date() {{ case \"$*\" in '-u +%H:%M:%S') echo 12:34:56 ;; *) command date \"$@\" ;; esac; }}; "
                  f". {posix(AGENT)}/lib/core/touch.sh; UP={up!r}; {body}; echo \"|rc=$?\"")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        out, _, rc = proc.stdout.rpartition("|rc=")
        return out, proc.stderr, int(rc) if rc else proc.returncode

    def lines(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


def at(c: Clock, value: str) -> str:
    return f"printf '%s\\n' '{value}' > \"$UP\""


# --- touch_clock --------------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("uptime", "ms"), [("12345.67 890.12", "12345670"), ("12.05 1.00", "12050"), ("0.00 0.00", "0"), ("0.01 0.00", "10"), ("1.10 0.0", "1100"), ("99999.99 3", "99999990"),
                                              ("7.00", "7000"), ("123.45 6.78 9", "123450"), ("12.08 3.00", "12080"), ("3.09 1.00", "3090")])
def test_the_clock_is_the_uptime_in_ms_at_10_ms_resolution(tmp_path, uptime, ms):
    c = Clock(tmp_path, uptime)
    assert c.sh('touch_clock; echo "[$_tm]"')[0].strip() == f"[{ms}]"


@pytest.mark.parametrize("uptime", [None, "", "abc def", "12.x 3", "x.12 3", "-1.50 2"])
def test_a_clock_that_cannot_be_read_is_empty_and_does_not_fail(tmp_path, uptime):
    c = Clock(tmp_path, uptime)
    out, err, rc = c.sh('_tm=stale; touch_clock; _r=$?; echo "[$_tm] $_r"')
    assert (out.strip(), err.strip(), rc) == ("[] 0", "", 0)


def test_an_uptime_line_that_ends_without_a_newline_is_not_trusted(tmp_path):
    c = Clock(tmp_path, None)
    (c.root / "proc" / "uptime").write_bytes(b"100.00 5")          # `read` fails at EOF even though the words arrived
    out, err, rc = c.sh('_tm=stale; touch_clock; _r=$?; echo "[$_tm] $_r"')
    assert (out.strip(), err.strip()) == ("[] 0", "")


def test_a_failing_command_is_logged_before_a_set_e_caller_ends(tmp_path):
    c = Clock(tmp_path)
    out, err, rc = c.sh("set -e; touch_run B-X-1 sh -c 'exit 4'; echo survived")
    assert rc == 4, "the function returns the command's rc, which then ends a `set -e` caller as it should"
    assert c.lines() and c.lines()[0].startswith("[12:34:56] touch B-X-1: rc=4 ms=")


# --- _touch_line / the log file -----------------------------------------------------------------------------------------------------------------------------------------


def test_a_line_is_stamped_with_the_utc_time_and_appended(tmp_path):
    c = Clock(tmp_path)
    c.sh('_touch_line "B-X-1: rc=0 ms=5"; _touch_line "B-X-2: rc=1 ms=6 note"')
    assert c.lines() == ["[12:34:56] touch B-X-1: rc=0 ms=5", "[12:34:56] touch B-X-2: rc=1 ms=6 note"]


def test_a_date_that_fails_stamps_dashes(tmp_path):
    c = Clock(tmp_path)
    c.sh('date() { return 1; }; _touch_line "B-X-1: rc=0 ms=5"')
    assert c.lines() == ["[--:--:--] touch B-X-1: rc=0 ms=5"]


def test_the_log_defaults_to_the_run_dir_and_an_unwritable_log_keeps_the_commands_rc(tmp_path):
    c = Clock(tmp_path)
    run = tmp_path / "run"
    run.mkdir()
    out, err, rc = c.sh(f'RUN_DIR={posix(run)}; _touch_line "B-X-1: rc=0 ms=5"', env_log=False)
    assert (run / "agent.log").read_text(encoding="utf-8") == "[12:34:56] touch B-X-1: rc=0 ms=5\n" and (err, rc) == ("", 0)
    # an unwritable log must not change what the measured command returned (its stderr noise is #5469, not pinned here)
    out, _, rc = c.sh('LOG_FILE=/nonexistent-dir/x.log; touch_run B-X-1 sh -c "exit 5" 2>/dev/null', env_log=False)
    assert rc == 5


def test_a_line_goes_to_the_log_only_not_to_the_console(tmp_path):
    c = Clock(tmp_path)
    out, err, rc = c.sh("touch_run B-X-1 true")
    assert (out, err) == ("", "")


# --- touch_run ----------------------------------------------------------------------------------------------------------------------------------------------------------


def test_run_logs_rc_and_ms_and_returns_the_commands_rc(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    out, _, rc = c.sh(f'touch_run B-DSK-16 sh -c "{at(c, "100.50 0").replace(chr(34), chr(92) + chr(34))}; exit 3"')
    assert rc == 3
    assert c.lines() == ["[12:34:56] touch B-DSK-16: rc=3 ms=500"]


@pytest.mark.parametrize("code", [0, 1, 2, 126, 127, 255])
def test_every_rc_is_logged_and_returned_as_it_is(tmp_path, code):
    c = Clock(tmp_path)
    _, _, rc = c.sh(f"touch_run B-X-1 sh -c 'exit {code}'")
    assert rc == code
    assert c.lines()[0].startswith(f"[12:34:56] touch B-X-1: rc={code} ms=")


def test_the_command_runs_exactly_as_written_with_its_words_intact_and_its_output_untouched(tmp_path):
    c = Clock(tmp_path)
    out, _, rc = c.sh("touch_run B-X-1 printf '%s|' 'a b' '' 'c'")
    assert (out, rc) == ("a b||c|", 0)


def test_the_command_runs_once(tmp_path):
    c = Clock(tmp_path)
    c.sh(f"touch_run B-X-1 sh -c 'echo x >> {posix(tmp_path)}/n'")
    assert (tmp_path / "n").read_text(encoding="utf-8") == "x\n" and len(c.lines()) == 1


def test_a_clock_that_cannot_be_read_is_unknown_never_zero(tmp_path):
    c = Clock(tmp_path, None)
    c.sh("touch_run B-X-1 true")
    assert c.lines() == ["[12:34:56] touch B-X-1: rc=0 ms=unknown"]


def test_a_clock_that_runs_backwards_is_unknown_never_negative(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    c.sh(f'touch_run B-X-1 sh -c "printf \'50.00 0\\n\' > $UP"')
    assert c.lines() == ["[12:34:56] touch B-X-1: rc=0 ms=unknown"]


def test_a_command_that_takes_no_time_is_zero_ms_when_the_clock_was_read(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    c.sh("touch_run B-X-1 true")
    assert c.lines() == ["[12:34:56] touch B-X-1: rc=0 ms=0"]


# --- touch_begin / touch_end --------------------------------------------------------------------------------------------------------------------------------------------


def test_begin_and_end_log_the_elapsed_time_the_rc_and_the_note_and_forget_the_start(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    out, _, rc = c.sh(f'touch_begin; {at(c, "102.34 0")}; touch_end B-X-9 4 two words; echo "[$TOUCH_T0]"')
    assert c.lines() == ["[12:34:56] touch B-X-9: rc=4 ms=2340 two words"] and out.strip() == "[]"


def test_an_end_without_a_begin_is_unknown(tmp_path):
    c = Clock(tmp_path)
    out, err, _ = c.sh("touch_end B-X-9 0")
    assert c.lines() == ["[12:34:56] touch B-X-9: rc=0 ms=unknown"] and err == ""


def test_a_clock_that_goes_away_between_begin_and_end_is_unknown_and_quiet(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    _, err, _ = c.sh('touch_begin; rm -f "$UP"; touch_end B-X-9 0')
    assert c.lines() == ["[12:34:56] touch B-X-9: rc=0 ms=unknown"] and err == ""


def test_a_lap_end_with_no_begin_is_unmeasured_and_quiet(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    _, err, _ = c.sh("touch_lap_reset; touch_lap_end 0; touch_lap_say B-LAP-9")
    assert c.lines() == ["[12:34:56] touch B-LAP-9: calls=1 failed=0 ms_total=0 ms_max=0 unmeasured=1"] and err == ""


def test_a_lap_whose_clock_goes_away_before_the_end_is_unmeasured_and_quiet(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    _, err, _ = c.sh('touch_lap_reset; touch_lap_begin; rm -f "$UP"; touch_lap_end 0; touch_lap_say B-LAP-8')
    assert c.lines() == ["[12:34:56] touch B-LAP-8: calls=1 failed=0 ms_total=0 ms_max=0 unmeasured=1"] and err == ""


def test_a_second_end_after_one_begin_is_unknown(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    c.sh("touch_begin; touch_end B-X-1 0; touch_end B-X-2 0")
    assert c.lines()[1] == "[12:34:56] touch B-X-2: rc=0 ms=unknown"


def test_begin_with_an_unreadable_clock_leaves_the_start_empty(tmp_path):
    c = Clock(tmp_path, None)
    out, _, _ = c.sh('TOUCH_T0=old; touch_begin; echo "[$TOUCH_T0]"')
    assert out.strip() == "[]"


def test_a_note_is_added_after_one_space_and_no_note_leaves_no_trailing_space(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    c.sh("touch_begin; touch_end B-X-1 0 one; touch_begin; touch_end B-X-2 0")
    assert c.lines() == ["[12:34:56] touch B-X-1: rc=0 ms=0 one", "[12:34:56] touch B-X-2: rc=0 ms=0"]


# --- the lap -----------------------------------------------------------------------------------------------------------------------------------------------------------


def test_reset_zeroes_the_five_counters(tmp_path):
    c = Clock(tmp_path)
    out, _, _ = c.sh('TOUCH_N=5 TOUCH_BAD=5 TOUCH_SUM=5 TOUCH_MAX=5 TOUCH_UNK=5; touch_lap_reset; echo "$TOUCH_N $TOUCH_BAD $TOUCH_SUM $TOUCH_MAX $TOUCH_UNK"')
    assert out.strip() == "0 0 0 0 0"


def test_laps_add_up_into_one_line_at_the_end(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    body = (f'touch_lap_reset; touch_lap_begin; {at(c, "100.30 0")}; touch_lap_end 0; touch_lap_begin; {at(c, "101.50 0")}; touch_lap_end 1; '
            f'touch_lap_begin; {at(c, "101.60 0")}; touch_lap_end 0; touch_lap_say B-LAP-1')
    c.sh(body)
    assert c.lines() == ["[12:34:56] touch B-LAP-1: calls=3 failed=1 ms_total=1600 ms_max=1200 unmeasured=0"]


def test_only_the_exact_string_zero_is_success_for_a_lap(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    c.sh("touch_lap_reset; for r in 0 00 1 255 ''; do touch_lap_begin; touch_lap_end \"$r\"; done; touch_lap_say B-LAP-2")
    assert c.lines() == ["[12:34:56] touch B-LAP-2: calls=5 failed=4 ms_total=0 ms_max=0 unmeasured=0"]


def test_a_lap_whose_clock_cannot_be_read_is_unmeasured_not_zero_ms(tmp_path):
    c = Clock(tmp_path, None)
    c.sh("touch_lap_reset; touch_lap_begin; touch_lap_end 0; touch_lap_begin; touch_lap_end 0; touch_lap_say B-LAP-3")
    assert c.lines() == ["[12:34:56] touch B-LAP-3: calls=2 failed=0 ms_total=0 ms_max=0 unmeasured=2"]


def test_a_lap_whose_clock_ran_backwards_is_unmeasured(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    c.sh(f'touch_lap_reset; touch_lap_begin; {at(c, "90.00 0")}; touch_lap_end 0; touch_lap_say B-LAP-4')
    assert c.lines() == ["[12:34:56] touch B-LAP-4: calls=1 failed=0 ms_total=0 ms_max=0 unmeasured=1"]


def test_the_max_is_the_longest_lap_and_a_later_shorter_one_keeps_it(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    body = (f'touch_lap_reset; touch_lap_begin; {at(c, "100.20 0")}; touch_lap_end 0; touch_lap_begin; {at(c, "100.90 0")}; touch_lap_end 0; '
            f'touch_lap_begin; {at(c, "101.00 0")}; touch_lap_end 0; touch_lap_say B-LAP-5')
    c.sh(body)
    assert c.lines() == ["[12:34:56] touch B-LAP-5: calls=3 failed=0 ms_total=1000 ms_max=700 unmeasured=0"]


def test_a_lap_with_the_same_time_as_the_max_keeps_the_max(tmp_path):
    c = Clock(tmp_path, "100.00 0")
    body = (f'touch_lap_reset; touch_lap_begin; {at(c, "100.20 0")}; touch_lap_end 0; touch_lap_begin; {at(c, "100.40 0")}; touch_lap_end 0; touch_lap_say B-LAP-6')
    c.sh(body)
    assert c.lines() == ["[12:34:56] touch B-LAP-6: calls=2 failed=0 ms_total=400 ms_max=200 unmeasured=0"]


def test_a_lap_say_before_any_lap_reports_the_zeroes(tmp_path):
    c = Clock(tmp_path)
    c.sh("touch_lap_reset; touch_lap_say B-LAP-7")
    assert c.lines() == ["[12:34:56] touch B-LAP-7: calls=0 failed=0 ms_total=0 ms_max=0 unmeasured=0"]
