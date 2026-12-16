"""#5624 -- the capture's measure (``shrink_before_capture`` / ``_shrink_direct`` -> ``shrink_plan``) from a source in Fast Startup.

#5620 taught the local clone's measure to ask ``ntfsresize --info`` once more with ``-f`` when the volume is flagged "scheduled for
check" and the probe itself says 14 (hibernated). The capture's own call of ``shrink_plan`` on the live partition (shrink.sh, before the RAM
view of #2213 exists) did not ask: reproduced on origin/main with a real hibernated NTFS image, ``shrink_plan`` returned 1 with
"Run chkdsk /f ... or see option -f", and the capture stopped before the view. The same stub as test_lc_hibernated_dirty_5620:
``DIRTY=1`` makes ``ntfsresize`` refuse without ``-f``. A source the probe does not call hibernated never gets ``-f``.
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_cloner_gui import BASH
from test_lc_hibernated_dirty_5620 import FORCED, HEAD, PLAIN
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))

#: the capture's own steps after a plan, answered: no server memory, the operator says "plain" (full size) / no answer
STUBS = ('shrink_records_refresh() { :; }; shrink_pending_for() { return 1; }; shrink_question() { echo q; }; '
         'shrink_ask_channel() { echo plain; }; shrink_ask() { echo cancel; }; attended() { shift; "$@"; }; '
         'cp "$LC/inv/sda.parts" "$RUN_DIR/parts.txt"; ')
SHOW = ('echo "rc=$?"; echo "err=$SHRINK_ERROR"; echo "plan=$([ -s "$RUN_DIR/shrink.plan" ] && echo yes || echo no)"; '
        'echo "read=$(tr "\\n" ";" < "$RUN_DIR/ntfsresize.log" 2>/dev/null)"')


def _capture(tmp_path, rc: int, *, direct: bool = False, **env) -> dict[str, str]:
    pre = f"SRC_RC={rc}; " + HEAD + STUBS + ('CAPTURE_SINK=discard; echo sda > "$RUN_DIR/capture.unhib"; ' if direct else "")
    out = run(tmp_path, pre + 'shrink_before_capture sda "$RUN_DIR/parts.txt" 512; ' + SHOW, **env)
    assert out.returncode == 0, out.stderr
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)


@pytest.mark.parametrize("direct", [False, True])
def test_a_hibernated_source_flagged_for_check_is_measured_with_f_in_the_capture(tmp_path, direct):
    got = _capture(tmp_path, 14, direct=direct, DIRTY="1")
    assert got["rc"] == "0" and got["err"] == "" and got["plan"] == "yes", got
    assert got["read"] == PLAIN + FORCED, got            # the strict question first


@pytest.mark.parametrize("direct", [False, True])
def test_when_even_f_gives_no_minimum_the_capture_is_refused_by_name_with_the_remedy(tmp_path, direct):
    got = _capture(tmp_path, 14, direct=direct, DIRTY="1", FORCE_FAIL="1")
    assert got["rc"] == "1" and got["plan"] == "no", got
    assert "במצב שינה של Windows" in got["err"] and "powercfg /h off" in got["err"], got
    assert got["read"] == PLAIN + FORCED, got


@pytest.mark.parametrize("rc", [0, 2])
def test_a_source_the_probe_does_not_call_hibernated_never_gets_f_in_the_capture(tmp_path, rc):
    got = _capture(tmp_path, rc, DIRTY="1")
    assert got["rc"] == "1" and FORCED not in got["read"] and got["plan"] == "no", got


def test_a_hibernated_source_that_answers_plainly_is_not_asked_twice_in_the_capture(tmp_path):
    got = _capture(tmp_path, 14)
    assert got["rc"] == "0" and got["read"] == PLAIN, got
