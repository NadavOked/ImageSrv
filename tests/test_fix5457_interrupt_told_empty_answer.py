"""#5457 -- `interrupt_told` (agent/lib/core/interrupt.sh): an EMPTY hello answer says nothing; it does not forget that the question was told.

`jq -r` on an empty file prints nothing and exits 0, so `_it_id` was empty, the `case` fell to `*)` and `interrupt.told` was removed: the next good answer that still names the
same question showed the same dialog again. The comment in the function promises "an answer that could not be read says nothing". The real function runs in bash with the real `jq`;
`attended`, `interrupt_rows` and `log` are stand-ins that record.

Negative control: on the code before the fix the empty-file and whitespace-only rows lose the marker (every other row passes on both).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
STUBS = (
    "log() { printf '%s\\n' \"$*\" >> \"$RUN_DIR/log\"; }; "
    "attended() { printf '%s\\n' \"$*\" >> \"$RUN_DIR/attended\"; return 0; }; "
    "interrupt_rows() { printf 'row\\n'; }; "
)

#: (what the answer file holds, or None = no file) -> does the marker stay?
KEEPS = [
    pytest.param("", True, id="empty-file"),
    pytest.param("\n", True, id="whitespace-only-file"),
    pytest.param("not json", True, id="not-json"),
    pytest.param("[1,2]", True, id="json-that-is-not-an-object"),
    pytest.param(None, True, id="no-file"),
    pytest.param('{"interrupt":{"round_id":"room_abc","disks":[]}}', True, id="the-same-question-again"),
    pytest.param('{"action":"wait"}', False, id="the-question-is-over"),
    pytest.param('{"interrupt":{"round_id":"none"}}', False, id="a-non-room-id"),
    pytest.param('{"interrupt":{"round_id":"room_xyz","disks":[]}}', False, id="another-question-is-told-and-replaces-it"),
]


@pytest.mark.parametrize(("answer", "marker_stays"), KEEPS)
def test_only_a_read_answer_that_ends_the_question_removes_the_told_marker(tmp_path, answer, marker_stays):
    run = tmp_path / "run"
    run.mkdir()
    (run / "interrupt.told").write_text("room_abc\n", encoding="utf-8", newline="\n")
    if answer is not None:
        (run / "resp.json").write_text(answer, encoding="utf-8", newline="\n")
    script = f"RUN_DIR={posix(run)!r}; RESP={posix(run)}/resp.json; . {posix(AGENT)}/lib/core/interrupt.sh; {STUBS} interrupt_told; echo \"|rc=$?\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.rpartition("|rc=")[2].strip() == "0" and proc.stderr == ""
    told = (run / "interrupt.told").read_text(encoding="utf-8") if (run / "interrupt.told").exists() else None
    if marker_stays:
        assert told == "room_abc\n"
    else:
        assert told != "room_abc\n"
    if answer in ("", "\n", "not json", "[1,2]", None):
        assert not (run / "attended").exists(), "an answer that could not be read shows no dialog"


def test_the_question_is_not_shown_again_after_an_empty_answer_between_two_good_ones(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    good = '{"interrupt":{"round_id":"room_abc","disks":[]}}'
    steps = [(good, 1), ("", 1), (good, 1)]
    for answer, _ in steps:
        (run / "resp.json").write_text(answer, encoding="utf-8", newline="\n")
        script = f"RUN_DIR={posix(run)!r}; RESP={posix(run)}/resp.json; . {posix(AGENT)}/lib/core/interrupt.sh; {STUBS} interrupt_told"
        subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=True)
    assert (run / "attended").read_text(encoding="utf-8").count("\n") == 1, "told once, not twice"
