"""#5413 (child of #5169) -- prodlinegui.sh: the production line's records for the cloner's screen (#3181), run on their own.

`gui_prodline_records` is called as it is in the kiosk: `$RUN_DIR/response.json` is the hello, `$RUN_DIR/progress.reply` the newer word, and the
only stub is `disk_drawer` (slotnames.sh), which writes down what it was asked and answers `<drawer>|<connection>`. Every branch of the jq program
and of the reader is asked for the exact record. The existing test (`test_prodline_screens_3181`) reaches this function only through the whole
cloner screen; here a value that is out of shape is said not to be a record, one case at a time.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
STUB = r'''disk_drawer() { echo "[$1][$2]" >> "$T/drawer.trace"; printf 'D%s|conn-%s' "$2" "$2"; }; '''
GOOD = {"written": 14, "target": 30, "remaining": 16, "next_name": "LAB-20", "names": {"S3": "LAB-14"}, "insert": {"3": "LAB-20"}, "removable": [2]}


def _run(tmp_path: Path, hello, reply=None, *, raw_hello: str | None = None, raw_reply: str | None = None) -> tuple[list[str], list[str], int]:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    if raw_hello is not None:
        (run / "response.json").write_text(raw_hello, encoding="utf-8", newline="\n")
    elif hello != "absent":
        (run / "response.json").write_text(json.dumps({"session": {"production_line": hello}}), encoding="utf-8", newline="\n")
    if raw_reply is not None:
        (run / "progress.reply").write_text(raw_reply, encoding="utf-8", newline="\n")
    elif reply is not None:
        (run / "progress.reply").write_text(json.dumps({"production_line": reply}), encoding="utf-8", newline="\n")
    script = (f"export RUN_DIR={posix(run)!r} T={posix(tmp_path)!r}; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/gui/prodlinegui.sh; "
              + STUB + "gui_prodline_records; echo rc=$?")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    lines = proc.stdout.splitlines()
    rc = int(lines.pop().removeprefix("rc="))
    trace = tmp_path / "drawer.trace"
    return lines, (trace.read_text(encoding="utf-8").splitlines() if trace.exists() else []), rc


# --- who speaks: the hello first, then the reply ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("hello", [None, "text", [1], 5, True, "absent"])
def test_a_hello_whose_production_line_is_not_an_object_writes_nothing_whatever_the_reply_holds(tmp_path, hello):
    lines, trace, rc = _run(tmp_path, hello, GOOD)
    assert (lines, trace, rc) == ([], [], 0), "a regular round's screen does not change"


def test_a_hello_with_no_session_at_all_writes_nothing(tmp_path):
    assert _run(tmp_path, None, GOOD, raw_hello="{}")[0] == []
    assert _run(tmp_path, None, GOOD, raw_hello="not json at all")[0] == []


def test_the_hello_alone_gives_the_three_kinds_of_record_in_this_order(tmp_path):
    lines, trace, rc = _run(tmp_path, GOOD)
    assert lines == ["pline=14|30|16|1", "pline_ready=2", "pline_insert=3|D3|LAB-20"]
    assert (trace, rc) == (["[][3]"], 0), "disk_drawer is asked with no device and the port"


def test_the_reply_is_the_newer_word_when_it_holds_an_object(tmp_path):
    reply = {"written": 20, "target": 30, "remaining": 10, "next_name": "X", "insert": {"4": "LAB-21"}, "removable": [1, 5]}
    lines, _, _ = _run(tmp_path, dict(GOOD, written=9), reply)
    assert lines == ["pline=20|30|10|1", "pline_ready=1", "pline_ready=5", "pline_insert=4|D4|LAB-21"]


@pytest.mark.parametrize("reply", [None, "x", [1], 7])
def test_a_reply_whose_production_line_is_not_an_object_leaves_the_hello_speaking(tmp_path, reply):
    lines, _, _ = _run(tmp_path, GOOD, raw_reply=json.dumps({"production_line": reply}))
    assert lines == ["pline=14|30|16|1", "pline_ready=2", "pline_insert=3|D3|LAB-20"]


def test_a_reply_that_is_not_json_leaves_the_hello_speaking(tmp_path):
    assert _run(tmp_path, GOOD, raw_reply="<html>")[0] == ["pline=14|30|16|1", "pline_ready=2", "pline_insert=3|D3|LAB-20"]


def test_the_reply_wins_even_when_it_says_less_than_the_hello(tmp_path):
    lines, _, _ = _run(tmp_path, GOOD, {"written": 1, "target": 2, "remaining": 1})
    assert lines == ["pline=1|2|1|0"], "the hello's removable and insert are not mixed into the newer word"


# --- the counter ------------------------------------------------------------------------------------------------------------------------------


def test_zero_is_a_count(tmp_path):
    assert _run(tmp_path, {"written": 0, "target": 0, "remaining": 0})[0] == ["pline=0|0|0|0"]


@pytest.mark.parametrize("field,value", [("written", -1), ("target", -1), ("remaining", -1), ("written", 1.5), ("target", 2.5), ("remaining", 0.5),
                                         ("written", "3"), ("target", None), ("remaining", True), ("written", [3])])
def test_one_field_out_of_shape_makes_the_counter_unsaid_and_the_rest_still_said(tmp_path, field, value):
    line = dict(GOOD, **{field: value})
    lines, _, _ = _run(tmp_path, line)
    assert lines == ["pline_ready=2", "pline_insert=3|D3|LAB-20"]


@pytest.mark.parametrize("field", ["written", "target", "remaining"])
def test_a_missing_field_makes_the_counter_unsaid(tmp_path, field):
    line = {k: v for k, v in GOOD.items() if k != field}
    assert _run(tmp_path, line)[0] == ["pline_ready=2", "pline_insert=3|D3|LAB-20"]


@pytest.mark.parametrize("extra,flag", [
    ({"names": {"a": "b"}, "next_name": None}, 1),
    ({"names": {}, "next_name": None}, 0),
    ({"names": {}, "next_name": "LAB-1"}, 1),
    ({"names": {}, "next_name": ""}, 1),
    ({"names": ["x"], "next_name": None}, 0),
    ({"names": "x", "next_name": 5}, 0),
    ({"names": None}, 0),
    ({}, 0),
    ({"names": {"a": "b"}, "next_name": 5}, 1),
])
def test_the_flag_says_the_round_has_names_when_a_name_map_has_a_key_or_the_next_name_is_a_string(tmp_path, extra, flag):
    line = {"written": 1, "target": 2, "remaining": 1, **extra}
    assert _run(tmp_path, line)[0] == [f"pline=1|2|1|{flag}"]


# --- removable ------------------------------------------------------------------------------------------------------------------------------


def test_a_removable_port_is_a_whole_number_from_one_and_the_order_is_kept(tmp_path):
    line = {"written": 1, "target": 2, "remaining": 1, "removable": [5, 0, -1, 1.5, "2", True, None, 3, 12, [4], 1]}
    assert _run(tmp_path, line)[0] == ["pline=1|2|1|0", "pline_ready=5", "pline_ready=3", "pline_ready=12", "pline_ready=1"]


@pytest.mark.parametrize("removable", [{"1": 1}, 3, "1", None])
def test_removable_that_is_not_an_array_says_nothing(tmp_path, removable):
    assert _run(tmp_path, {"written": 1, "target": 2, "remaining": 1, "removable": removable})[0] == ["pline=1|2|1|0"]


# --- insert ---------------------------------------------------------------------------------------------------------------------------------


def test_an_insert_key_is_a_port_of_one_to_three_digits_not_starting_with_zero_and_the_value_a_non_empty_string(tmp_path):
    insert = {"3": "A", "12": "B", "999": "C", "0": "no", "01": "no", "1000": "no", "a": "no", "-1": "no", "": "no", "7": "", "8": 5, "9": None, "10": ["x"]}
    lines, trace, _ = _run(tmp_path, {"written": 1, "target": 2, "remaining": 1, "insert": insert})
    assert lines == ["pline=1|2|1|0", "pline_insert=3|D3|A", "pline_insert=12|D12|B", "pline_insert=999|D999|C"]
    assert trace == ["[][3]", "[][12]", "[][999]"]


def test_an_insert_name_keeps_its_spaces_and_loses_a_bar_and_a_line_break(tmp_path):
    insert = {"1": "LAB 14 b", "2": "A|B", "3": "C\r\nD", "4": "E\nF", "5": "G\rH", "6": "x|y|z"}
    lines, _, _ = _run(tmp_path, {"written": 1, "target": 2, "remaining": 1, "insert": insert})
    assert lines[1:] == ["pline_insert=1|D1|LAB 14 b", "pline_insert=2|D2|A B", "pline_insert=3|D3|C  D", "pline_insert=4|D4|E F", "pline_insert=5|D5|G H",
                         "pline_insert=6|D6|x y z"]


def test_the_drawer_in_an_insert_record_is_what_disk_drawer_says_before_its_bar(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "response.json").write_text(json.dumps({"session": {"production_line": {"written": 1, "target": 2, "remaining": 1, "insert": {"4": "N"}}}}), encoding="utf-8")
    script = (f"export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/gui/prodlinegui.sh; "
              "disk_drawer() { printf '0|SATA 4 (לא ממופה) · ראשי'; }; gui_prodline_records")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.splitlines()[1] == "pline_insert=4|0|N"


def test_an_insert_that_is_not_an_object_says_nothing(tmp_path):
    for insert in ([{"3": "x"}], "3", 3, None):
        assert _run(tmp_path, {"written": 1, "target": 2, "remaining": 1, "insert": insert})[0] == ["pline=1|2|1|0"]


@pytest.mark.parametrize("with_reply,source", [(False, "response.json .session.production_line"), (True, "progress.reply .production_line")])
def test_the_source_it_read_is_the_hello_until_the_reply_holds_an_object(tmp_path, with_reply, source):
    run = tmp_path / "run"
    run.mkdir()
    (run / "response.json").write_text(json.dumps({"session": {"production_line": GOOD}}), encoding="utf-8")
    if with_reply:
        (run / "progress.reply").write_text(json.dumps({"production_line": GOOD}), encoding="utf-8")
    script = (f"export RUN_DIR={posix(run)!r} T={posix(tmp_path)!r}; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/gui/prodlinegui.sh; {STUB}"
              "gui_prodline_records >/dev/null; echo \"$_pl_f $_pl_p\"")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    f, p = proc.stdout.split()
    assert (f, p) == (f"{posix(run)}/{source.split()[0]}", source.split()[1])
