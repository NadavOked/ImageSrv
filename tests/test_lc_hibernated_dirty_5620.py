"""#5620 -- a local clone from a Windows left in Fast Startup is not refused at the measure, when the target is smaller.

Repro (16/12, QEMU, the Issue): a source whose ``ntfs-3g.probe`` says 14 (hibernated) and a smaller target was rejected at the measure with
``ntfsresize --info gave no minimum: Run chkdsk /f and please try again, or see option -f.`` -- before the RAM view of #2208 (which drops the
hibernation and then shrinks) was ever reached. The words are ntfsresize's for a volume flagged "scheduled for check"
(``VOLUME_IS_DIRTY``), which ``--info`` (and ``-n -s``, the budget on the view) refuse to read without ``-f``. Reproduced here with the real
tool, on a hibernated NTFS image: plain ``--info`` prints exactly that and ``--info -f`` prints "You might resize at N bytes".

The fix asks once more, with ``-f`` (still read-only, no action), and only for a source the probe itself calls hibernated; hiberfil.sys is
still counted, so the answer is an upper bound, and the shrink itself runs on the view after the drop (#2208). A volume that is not
hibernated keeps its refusal (never ``-f``), and when the answer with ``-f`` is also none, the source is refused by name with the
Windows-side remedy -- nothing is guessed (principle 5).

The tools are stubs that behave as the real one did: with ``DIRTY=1`` ``ntfsresize`` refuses without ``-f``.
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_cloner_gui import BASH, posix
from test_lc_faststartup_shrink_2208 import HIB, MEASURE, TOOLS, shrink
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))

_OLD_STUB = ('ntfsresize() { echo "$*" >> "$RUN_DIR/ntfsresize.log"; echo "You might resize at 100000000000 bytes or 100000 MB '
             '(freeing 300000 MB)."; }')
assert _OLD_STUB in MEASURE, "test_lc_faststartup_shrink_2208.MEASURE changed: update the stub here"
#: as the real tool: DIRTY=1 -> "scheduled for check" without -f; FORCE_FAIL=1 -> no minimum even with it
STUB = r'''ntfsresize() {
    echo "$*" >> "$RUN_DIR/ntfsresize.log"
    case " $* " in *" -f "*) [ -z "${FORCE_FAIL:-}" ] || { echo "ERROR: still no"; return 1; } ;;
        *) [ -z "${DIRTY:-}" ] || { echo "ERROR: Volume is scheduled for check."; echo "Run chkdsk /f and please try again, or see option -f."; return 1; } ;; esac
    echo "You might resize at 100000000000 bytes or 100000 MB (freeing 300000 MB)."
}'''
HEAD = MEASURE.replace(_OLD_STUB, STUB).split("lc_measure sda;")[0]
SHOW = ('echo "verdict=$(lc_verdict_for sda sdb)"; echo "read=$(tr "\\n" ";" < "$RUN_DIR/ntfsresize.log" 2>/dev/null)"; '
        'echo "plan=$([ -s "$LC/measure/sda.plan" ] && echo yes || echo no)"')


def _measure(tmp_path, rc: int, **env):
    out = run(tmp_path, f"SRC_RC={rc}; " + HEAD + "lc_measure sda; " + SHOW, **env)
    assert out.returncode == 0, out.stderr
    got = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    agent_log = tmp_path / "run" / "agent.log"
    return got, agent_log.read_text(encoding="utf-8") if agent_log.exists() else ""


PLAIN, FORCED = "--info --no-progress-bar /dev/sda1;", "--info -f --no-progress-bar /dev/sda1;"


def test_a_hibernated_source_flagged_for_check_is_measured_with_f(tmp_path):
    got, log = _measure(tmp_path, 14, DIRTY="1")
    assert got["verdict"].split("|")[0] == "shrink", got
    assert got["read"] == PLAIN + FORCED, got            # the strict question first, then the same with -f
    assert got["plan"] == "yes", got                    # the plan is the measure's, reused by the run
    assert "hibernated (probe 14) and --info refused: Run chkdsk /f" in log and "measuring again with -f (#5620)" in log, log


def test_a_hibernated_source_that_answers_plainly_is_not_asked_twice(tmp_path):
    got, _ = _measure(tmp_path, 14)
    assert got["read"] == PLAIN and got["verdict"].split("|")[0] == "shrink", got


def test_when_even_f_gives_no_minimum_the_source_is_refused_by_name_with_the_remedy(tmp_path):
    got, log = _measure(tmp_path, 14, DIRTY="1", FORCE_FAIL="1")
    verdict, _, reason = got["verdict"].partition("||")
    assert verdict == "unchecked" and "במצב שינה של Windows" in reason and "powercfg /h off" in reason, got
    assert got["read"] == PLAIN + FORCED and got["plan"] == "no", got
    assert "sda" not in reason, reason                  # a drawer's screen names no device (#2084)
    assert "ntfsresize --info gave no minimum" in log, log


@pytest.mark.parametrize("rc", [0, 2, 15])
def test_a_source_the_probe_does_not_call_hibernated_never_gets_f(tmp_path, rc):
    """Clean (0) with a flagged volume is not a Fast Startup; a dirty one (15) and an unread one (2) are refused earlier, by name."""
    got, _ = _measure(tmp_path, rc, DIRTY="1")
    assert FORCED not in got["read"], got
    assert got["verdict"].split("|")[0] == "unchecked" and got["plan"] == "no", got


def test_the_plan_the_run_makes_without_the_measures_cache_does_the_same(tmp_path):
    """lc_shrink_plan (lcplan.sh) calls shrink_plan too, when the source screen's plan is not there to reuse."""
    out = run(tmp_path, "SRC_RC=14; " + HEAD + 'mkdir -p "$LC/run"; cp "$LC/inv/sda.parts" "$LC/run/parts.txt"; '
              'lc_shrink_plan sda; echo "rc=$?"; echo "plan=$(wc -l < "$LC/run/shrink.plan")"; echo "err=$LC_ERROR"; '
              'echo "read=$(tr "\\n" ";" < "$RUN_DIR/ntfsresize.log")"', DIRTY="1")
    assert out.returncode == 0, out.stderr
    got = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    assert got["rc"] == "0" and got["plan"].strip() == "1" and got["read"] == PLAIN + FORCED, (got, out.stdout)


# --- the budget on the view (lcsnap.sh): the same flag stops `ntfsresize -n -s` before the drop ---------------------------

#: the fake of test_lc_readonly_source, plus the flag: -n without -f is refused while DIRTY is set
VIEW_STUB = r'''
ntfsresize() {
    ord "ntfsresize $*"
    case "$*" in
        "-n "*) case " $* " in *" -f "*) [ -z "${FORCE_FAIL:-}" ] || return 1 ;;
                    *) [ -z "${DIRTY:-}" ] || { echo "ERROR: Volume is scheduled for check."; return 1; } ;; esac
                echo "Needed relocations : 25600 (105 MB)"; echo "The read-only test run ended successfully." ;;
        "-s "*) cat > /dev/null; echo "Needed relocations : 25600 (105 MB)" ;;
    esac
}
'''


def test_a_hibernated_view_flagged_for_check_is_budgeted_with_f_then_dropped_and_shrunk(tmp_path):
    got, order, run_dir = shrink(tmp_path, HIB + VIEW_STUB + "DIRTY=1; ")
    view = f"{posix(run_dir / 'devroot')}/mapper/lc-src-3"
    new = next(l.split()[3] for l in order if l.startswith("ntfsresize -n -s"))
    assert got["rc"] == "0" and got["path"] == "snapshot" and got["unhib"] == "unhibernated", (got, order)
    plain, forced = f"ntfsresize -n -s {new} --no-progress-bar {view}", f"ntfsresize -n -s {new} -f --no-progress-bar {view}"
    i_drop = next(i for i, l in enumerate(order) if l.startswith(f"ntfs-3g -o remove_hiberfile {view} "))
    assert order.index(plain) < order.index(forced) < i_drop < order.index(f"ntfsresize -s {new} --no-progress-bar {view}"), order


def test_a_view_that_is_not_hibernated_is_never_budgeted_with_f(tmp_path):
    got, order, _ = shrink(tmp_path, TOOLS.replace('echo 14 > "$RUN_DIR/probe.sdc3"\n', "") + VIEW_STUB + "DIRTY=1; ")
    assert got["rc"] == "1" and got["path"] == "refused", (got, order)
    assert "ntfsresize -n לא אמר כמה צריך להזיז" in got["error"] and "המקור לא נכתב" in got["error"], got
    assert not any(" -f " in l for l in order if l.startswith("ntfsresize")), order


def test_a_hibernated_view_that_is_refused_even_with_f_is_refused_by_name_and_nothing_is_dropped(tmp_path):
    got, order, _ = shrink(tmp_path, HIB + VIEW_STUB + "DIRTY=1; FORCE_FAIL=1; ")
    assert got["rc"] == "1" and got["path"] == "refused", (got, order)
    assert "ntfsresize -n לא אמר כמה צריך להזיז" in got["error"] and "המקור לא נכתב" in got["error"], got
    assert sum(l.startswith("ntfsresize -n") for l in order) == 2, order
    assert not any(l.startswith(("ntfs-3g -o", "ntfsresize -s")) for l in order), order
    assert got["brd"] == "gone" and got["snapdir"] == "no", got
