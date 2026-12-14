"""#5258 (child of #5179) -- linewait.sh: the lines the whole-round tests walk past, by value.

test_line_wait_3181 reports the body and the answer at the same second, with a clean run directory. So a stale body
from an earlier wait, a clock that went back, a file with garbage in it, `partial`, and the three marks that
line_wait_off must remove were never told apart from the plain case. Each test fails on a value when the line it
names is neutralised (negative control: see the PR body). The harness is that file's: the real linewait.sh.
"""

from __future__ import annotations

from test_line_wait_3181 import _wait  # noqa: F401 -- the harness is that file's
from test_line_wait_3181 import pytestmark  # noqa: F401 -- jq and bash, as there

NOTHING = '''line '{"queue_left": 0, "insert": {}, "next_name": null}' '''
FILES = 'echo "files=$(ls "$RUN_DIR" | grep \'^linewait\' | tr \'\\n\' \',\')"'


def test_a_disk_being_written_removes_all_three_marks_of_the_wait_and_only_those(tmp_path):
    got = _wait(tmp_path, f'''tick; report; tick; line '{{"queue_left": 2, "insert": {{}}}}'; tick; {FILES}
        : > "$RUN_DIR/other"; line_wait_off; {FILES}; ls "$RUN_DIR" | grep -c '^other$' ''')
    assert got["ticks"][-3:] == ["files=linewait,linewait.on,linewait.told,", "files=", "1"], got


def test_a_machine_that_ended_partial_or_done_does_not_wait_either(tmp_path):
    for state in ("partial", "done"):
        got = _wait(tmp_path / state, f'echo {state} > "$RUN_DIR/state"; tick')
        assert got["ticks"] == [f"rc=1 state={state} asks=no"], (state, got)
        assert f"המכונה כבר דיווחה {state} -- היא אינה ממתינה לדיסק" in got["log"], got["log"]


def test_a_mark_with_garbage_in_it_is_a_question_asked_long_ago(tmp_path):
    """`1x` is not a time: it is read as 0, so the question has waited the whole clock -- the 60 seconds are over."""
    got = _wait(tmp_path, 'echo 1x > "$RUN_DIR/linewait"; tick')
    assert got["ticks"] == ["rc=1 state= asks=no"], got
    assert "השרת לא ענה תוך 60 שניות" in got["log"], got["log"]


def test_a_clock_set_back_is_not_a_negative_wait_and_the_question_is_still_told(tmp_path):
    """The mark says 1000; the clock reads 500. The report says 0 seconds, the wait is 0 seconds, and the answer to
    that report is read -- not left unread because -500 is smaller than any number the report could say."""
    got = _wait(tmp_path, f'''tick; clock 500; report; tick; {NOTHING}; tick''')
    assert got["ticks"] == ["rc=0 state=writing asks=yes", "rc=0 state=writing asks=yes",
                            "rc=1 state=writing asks=no"], got


def _stale(tmp_path, said: int):
    """A body that says `said` seconds, 10 seconds into a question; the answer is `nothing left`."""
    return _wait(tmp_path, f'''tick; clock 1010; printf '{{"line_wait":{{"s":{said}}}}}' > "$RUN_DIR/progress.json"
        {NOTHING}; tick; tick; tick''')


def test_a_body_that_is_older_than_this_question_is_not_the_question(tmp_path):
    """The body left by an earlier wait says 11 seconds; this question is 10 old. Its answer is not for us."""
    got = _stale(tmp_path, 11)
    assert got["ticks"] == ["rc=0 state=writing asks=yes"] * 4, got


def test_a_body_that_says_as_many_seconds_as_the_question_has_lasted_is_the_question(tmp_path):
    got = _stale(tmp_path, 10)
    assert got["ticks"][:2] == ["rc=0 state=writing asks=yes"] * 2, got
    assert got["ticks"][2] == "rc=1 state=writing asks=no", got


def test_a_body_that_says_fewer_seconds_than_the_question_has_lasted_is_the_question(tmp_path):
    got = _stale(tmp_path, 5)
    assert got["ticks"][:2] == ["rc=0 state=writing asks=yes"] * 2, got
    assert got["ticks"][2] == "rc=1 state=writing asks=no", got


def test_the_report_says_nothing_when_the_mark_is_not_a_number(tmp_path):
    got = _wait(tmp_path, '''echo abc > "$RUN_DIR/linewait"; echo "json=[$(line_wait_json)]"
        : > "$RUN_DIR/linewait"; echo "json=[$(line_wait_json)]"; echo 990 > "$RUN_DIR/linewait"
        echo "json=[$(line_wait_json)]"''')
    assert got["ticks"] == ["json=[]", "json=[]", 'json=[,"line_wait":{"s":10}]'], got


def test_a_waiting_machine_asks_for_a_look_at_the_drawers_on_every_tick_after_the_first(tmp_path):
    PLUG = 'echo "plug=$([ -e "$CHUNK_DIR/plug" ] && echo y || echo n)"'
    got = _wait(tmp_path, f"tick; {PLUG}; tick; {PLUG}; rm -f \"$CHUNK_DIR/plug\"; tick; {PLUG}")
    assert got["ticks"] == ["rc=0 state=writing asks=yes", "plug=n", "rc=0 state=writing asks=yes", "plug=y",
                            "rc=0 state=writing asks=yes", "plug=y"], got
