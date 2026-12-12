"""#5258 (child of #5179) -- chunkrc.sh and cancel.sh: what each function answers, by value.

chunkrc.sh: the word chunkcast wrote ("pass <word>") as an exit code, and the sentence that goes with a code.
cancel.sh: who may be asked to leave a live stream, what is written when it is, and which name a drawer is
known by. Mutation survivors of the existing tests (test_chunk_rc_why_3259, test_cancel_drawer_*) are the reason
this file exists: each test below fails on a value when the line it names is neutralised
(negative control: see the PR body).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from agentlib import agent_sources
from test_agent import BASH, posix

JQ = shutil.which("jq")
pytestmark = pytest.mark.skipif(shutil.which(BASH) is None and not Path(BASH).exists(), reason="no bash")

LIBS = agent_sources("jsonq", "chunkrc", "cancel")


def _sh(tmp_path: Path, script: str) -> subprocess.CompletedProcess:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    pre = (f"export RUN_DIR={posix(run)!r} CHUNK_OUT={posix(tmp_path / 'chunk.out')!r}; "
           'log() { echo "LOG $*" >&2; }; ')
    return subprocess.run([BASH, "-c", pre + LIBS + script], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=30)


# --- chunkrc.sh ---------------------------------------------------------------------------------------------------

WORD_RC = {"ended": 0, "complete": 0, "applied": 0, "no-stream": 3, "stalled": 4, "no-target": 5,
           "stopped": 6, "another-index": 7, "bad-chunk": 8, "something-new": 2}


@pytest.mark.parametrize("word, rc", sorted(WORD_RC.items()))
def test_each_word_chunkcast_wrote_is_its_own_exit_code(tmp_path, word, rc):
    (tmp_path / "chunk.out").write_text(f"hello\npass {word}\n", encoding="utf-8")
    out = _sh(tmp_path, "_chunk_word_rc; echo rc=$?")
    assert out.stdout.split() == [f"rc={rc}"], (word, out.stdout, out.stderr)


def test_the_last_word_of_the_output_is_the_verdict(tmp_path):
    (tmp_path / "chunk.out").write_text("pass stalled\nfeed x\npass ended\n", encoding="utf-8")
    assert _sh(tmp_path, "_chunk_word_rc; echo rc=$?").stdout.split() == ["rc=0"]
    (tmp_path / "chunk.out").write_text("pass ended\npass stalled\n", encoding="utf-8")
    assert _sh(tmp_path, "_chunk_word_rc; echo rc=$?").stdout.split() == ["rc=4"]


def test_no_output_file_and_no_pass_line_are_the_generic_two(tmp_path):
    assert _sh(tmp_path, "_chunk_word_rc; echo rc=$?").stdout.split() == ["rc=2"]   # no file at all
    (tmp_path / "chunk.out").write_text("feed taken\n", encoding="utf-8")
    assert _sh(tmp_path, "_chunk_word_rc; echo rc=$?").stdout.split() == ["rc=2"]


def test_the_sentences_for_8_and_2_end_in_their_own_number_and_the_rest_is_generic(tmp_path):
    out = _sh(tmp_path, "_chunk_rc_why 8; _chunk_rc_why 2; _chunk_rc_why 11").stdout.splitlines()
    assert len(out) == 3, out
    assert out[0].endswith("(rc=8)") and "XXH64" in out[0] and "(rc=2)" not in out[0], out[0]
    assert out[1].endswith("(rc=2)") and "קובץ המצב" in out[1] and "XXH64" not in out[1], out[1]
    assert out[2] == "המקלט של מנוע החתיכות נכשל (rc=11)", out[2]


# --- cancel.sh ----------------------------------------------------------------------------------------------------

def _drawer(tmp_path: Path, drawer: str, state: str | None = "writing", **files: str) -> Path:
    d = tmp_path / "run" / "targets" / drawer
    d.mkdir(parents=True, exist_ok=True)
    if state is not None:
        (d / "state").write_text(state + "\n", encoding="utf-8")
    for name, body in files.items():
        (d / name).write_text(body, encoding="utf-8")
    return d


@pytest.mark.parametrize("dev", ["", "../sda", "sd a", "SDA", "sda;x"])
def test_a_name_that_is_not_a_drawer_name_is_refused_with_one(tmp_path, dev):
    _drawer(tmp_path, "sda")
    out = _sh(tmp_path, f'cancel_request {dev!r} "who"; echo rc=$?')
    assert out.stdout.split() == ["rc=1"], (dev, out.stdout, out.stderr)
    assert not (tmp_path / "run" / "targets" / "sda" / "cancel").exists()


@pytest.mark.parametrize("dev", ["../x", "sd a", "SDA", "sda.1"])
def test_a_name_that_leads_to_a_writing_directory_but_is_not_a_drawer_name_is_still_refused(tmp_path, dev):
    """The state file alone would let these through: the guard is the name's own shape (no path, no capitals)."""
    target = _drawer(tmp_path, "x")                      # run/targets/x: a writing drawer, and run/x below
    other = tmp_path / "run" / "x"
    other.mkdir(parents=True, exist_ok=True)
    (other / "state").write_text("writing" + chr(10))
    named = _drawer(tmp_path, dev) if "/" not in dev else None
    out = _sh(tmp_path, f'cancel_request {dev!r} "who"; echo rc=$?')
    assert out.stdout.split() == ["rc=1"], (dev, out.stdout, out.stderr)
    assert not (other / "cancel").exists() and not (target / "cancel").exists()
    assert named is None or not (named / "cancel").exists()


@pytest.mark.parametrize("state", ["done", "verifying", "failed", "cancelled", "queued"])
def test_a_drawer_that_is_not_writing_is_refused_with_one(tmp_path, state):
    d = _drawer(tmp_path, "sda", state)
    out = _sh(tmp_path, 'cancel_request sda "who"; echo rc=$?')
    assert out.stdout.split() == ["rc=1"], (state, out.stdout)
    assert not (d / "cancel").exists() and not (d / "cancel.next").exists()


def test_a_drawer_with_no_state_file_is_refused_with_one(tmp_path):
    _drawer(tmp_path, "sda", None)
    assert _sh(tmp_path, 'cancel_request sda "who"; echo rc=$?').stdout.split() == ["rc=1"]


def test_a_writing_drawer_is_asked_with_the_text_it_was_given_and_nothing_else_is_left(tmp_path):
    d = _drawer(tmp_path, "sdb")
    out = _sh(tmp_path, 'cancel_request sdb "על ידי nadav"; echo rc=$?')
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert (d / "cancel").read_text(encoding="utf-8") == "על ידי nadav\n"
    assert not (d / "cancel.next").exists(), "the temporary file is renamed, not copied"


def test_a_drawer_already_asked_answers_two_and_keeps_its_first_request(tmp_path):
    d = _drawer(tmp_path, "sdb", cancel="ממסך מחשב השיכפול\n")
    out = _sh(tmp_path, 'cancel_request sdb "על ידי nadav"; echo rc=$?')
    assert out.stdout.split() == ["rc=2"], out.stdout
    assert (d / "cancel").read_text(encoding="utf-8") == "ממסך מחשב השיכפול\n"


def _reply(tmp_path: Path, text: str) -> None:
    (tmp_path / "run").mkdir(exist_ok=True)
    (tmp_path / "run" / "progress.reply").write_text(text, encoding="utf-8")


@pytest.mark.skipif(JQ is None, reason="jq is not installed")
def test_the_server_names_who_asked_in_who_he_and_the_drawer_is_asked_with_exactly_that(tmp_path):
    d = _drawer(tmp_path, "sdb")
    _reply(tmp_path, '{"cancel":[{"dev":"sdb","who_he":"על ידי nadav","who":"WRONG"}]}')
    out = _sh(tmp_path, "cancel_from_reply; echo rc=$?")
    assert out.stdout.split()[-1] == "rc=0", out.stderr
    assert (d / "cancel").read_text(encoding="utf-8") == "על ידי nadav\n"
    assert out.stderr.count("LOG sdb: cancel asked על ידי nadav") == 1, out.stderr


@pytest.mark.skipif(JQ is None, reason="jq is not installed")
def test_a_request_that_was_refused_or_repeated_is_not_logged_as_asked(tmp_path):
    _drawer(tmp_path, "sdb", "verifying")
    _drawer(tmp_path, "sdc", cancel="first\n")
    _reply(tmp_path, '{"cancel":[{"dev":"sdb","who_he":"x"},{"dev":"sdc","who_he":"y"}]}')
    out = _sh(tmp_path, "cancel_from_reply; echo rc=$?")
    assert out.stdout.split()[-1] == "rc=0" and "cancel asked" not in out.stderr, (out.stdout, out.stderr)
    assert (tmp_path / "run" / "targets" / "sdc" / "cancel").read_text(encoding="utf-8") == "first\n"


@pytest.mark.parametrize("reply", [None, ""])
def test_no_answer_or_an_empty_one_is_no_request_and_not_a_failure(tmp_path, reply):
    d = _drawer(tmp_path, "sdb")
    if reply is not None:
        _reply(tmp_path, reply)
    out = _sh(tmp_path, "cancel_from_reply; echo rc=$?")
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert not (d / "cancel").exists()


@pytest.mark.skipif(JQ is None, reason="jq is not installed")
def test_an_answer_with_no_cancel_list_is_no_request(tmp_path):
    d = _drawer(tmp_path, "sdb")
    _reply(tmp_path, '{"ok":true}')
    out = _sh(tmp_path, "cancel_from_reply; echo rc=$?")
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert not (d / "cancel").exists()


@pytest.mark.skipif(JQ is None, reason="jq is not installed")
def test_a_drawer_back_under_another_name_is_asked_under_the_name_its_dev_file_holds(tmp_path):
    """The server says sda; sda's own directory is another drawer now, and the one the round called sda is sdc."""
    a = _drawer(tmp_path, "sda", dev="sdb\n")      # the drawer that was called sda is asked as sda's `dev`
    c = _drawer(tmp_path, "sdc", dev="sda\n")
    _reply(tmp_path, '{"cancel":[{"dev":"sda","who_he":"על ידי nadav"}]}')
    out = _sh(tmp_path, "cancel_from_reply; echo rc=$?")
    assert out.stdout.split()[-1] == "rc=0", out.stderr
    assert (c / "cancel").read_text(encoding="utf-8") == "על ידי nadav\n", "the dev file decides"
    assert not (a / "cancel").exists(), "not the directory of the same name"


def test_cancel_target_gives_the_directory_whose_dev_file_holds_the_name_else_the_name_itself(tmp_path):
    _drawer(tmp_path, "sdb", dev="sdx\n")
    _drawer(tmp_path, "sdc", dev="sdy\n")
    out = _sh(tmp_path, "echo \"[$(cancel_target sdx)][$(cancel_target sdy)][$(cancel_target sdz)]\"; echo rc=$?")
    assert out.stdout.split() == ["[sdb][sdc][sdz]", "rc=0"], out.stdout
    out = _sh(tmp_path, "echo \"[$(cancel_target sdb)]\"")
    assert out.stdout.split() == ["[sdb]"], "a name no dev file holds is its own directory"


def test_cancel_target_with_no_targets_returns_the_name_it_was_given(tmp_path):
    assert _sh(tmp_path, 'cancel_target sdq; echo rc=$?').stdout.split() == ["sdqrc=0"]
