"""#5260 (child of #5179) -- chunkfetch.sh: what the HTTP fetch writes for curl, what it starts, what it says and what it leaves.

The existing tests (test_chunk_fetch_ok_4653 and the ones that run the whole receive loop) look at `fetch.ok` and at the
happy path. This file runs `_chunk_fetch`, `_chunk_fetch_tell` and `_chunk_taken` alone, with `curl`, `chunkcast`, `_chunk_run`
and `_chunk_tell` replaced by stubs that write down what they were given, and asks for the curl config text, the command
lines, the files that stay and the sentences. Mutation survivors of the existing tests are the reason this file exists:
each test below fails on a value when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "jq", "awk"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("chunkfetch")
STUBS = r'''
log() { echo "$*" >> "$T/log"; }
curl() { echo "curl $*" >> "$T/trace"; cp "$CHUNK_DIR/fetch.curl" "$T/curl.cfg" 2>/dev/null; return "${CURL_RC:-0}"; }
chunkcast() { echo "chunkcast $*" >> "$T/trace"; cat > /dev/null; return "${APPLY_RC:-0}"; }
_chunk_run() { echo "run [$*] tell=[$CHUNK_TELL] out=[$CHUNK_OUT] pid_file=[$(cat "$CHUNK_DIR/apply.pid" 2>/dev/null | tr -d '\n')]" >> "$T/trace"; wait "$2"; }
_chunk_tell() { echo "tell $*" >> "$T/trace"; return "${TELL_RC:-0}"; }
'''
IDX = "IMAGESRV-IDX 2 raw 4194304 0 0 - 12582912 3 150\n" + "".join(f"{k * 50} 50 {k:016x}\n" for k in range(3))


def _run(tmp_path: Path, body: str, *, answer=None, env: str = "", idx: str = IDX, extra: str = "") -> dict:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    (chunk / "p3.idx").write_text(idx, encoding="ascii", newline="\n")
    if answer is not None:
        (chunk / "answer.json").write_text(answer if isinstance(answer, str) else json.dumps(answer))
    state = chunk / "p3.state"
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(tmp_path)!r} LOG_FILE={posix(tmp_path / 'lf')!r}; "
              f"CHUNK_DIR={posix(chunk)!r}; CHUNK_STATE={posix(state)!r}; CHUNK_IDX={posix(chunk / 'p3.idx')!r}; "
              f"CHUNK_IMAGE_ARGS='--img A'; WAIT_STREAM_STALL_S=77; HTTP_TIMEOUT=13; {env} " + LIBS + STUBS + extra + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"out": proc.stdout.strip(), "err": proc.stderr, "trace": read("trace"), "log": read("log"), "chunk": chunk, "tmp": tmp_path}


FETCH = '_chunk_fetch http://srv img file 3 2 "sda sdb" /dev/n1 /dev/n2; echo "rc=$?"'


def test_the_tell_interval_is_twenty_seconds_unless_the_run_says_other(tmp_path):
    assert _run(tmp_path, 'echo "[$CHUNK_FETCH_TELL_S]"')["out"] == "[20]"
    (tmp_path / "x").mkdir()
    assert _run(tmp_path / "x", 'echo "[$CHUNK_FETCH_TELL_S]"', env="CHUNK_FETCH_TELL_S=5;")["out"] == "[5]"


# --- _chunk_taken ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, said", [("1234\n", "1234"), ("", ""), ("12x\n", ""), ("x\n", ""), ("-5\n", "")])
def test_what_chunkcast_says_it_took_is_a_number_or_nothing(tmp_path, text, said):
    (tmp_path / "chunk").mkdir()
    (tmp_path / "chunk" / "p3.state.taken").write_text(text)
    assert _run(tmp_path, 'echo "[$(_chunk_taken)]"')["out"] == f"[{said}]"


def test_no_taken_file_is_nothing_taken_and_nothing_on_stderr(tmp_path):
    got = _run(tmp_path, 'echo "[$(_chunk_taken)]"')
    assert got["out"] == "[]" and got["err"] == ""


# --- _chunk_fetch: before anything is started --------------------------------------------------------------------------

def test_an_answer_that_cannot_be_read_stops_the_fetch_before_curl_and_leaves_no_word_of_an_earlier_one(tmp_path):
    (tmp_path / "chunk").mkdir()
    (tmp_path / "chunk" / "fetch.ok").write_text("2:1\n")
    got = _run(tmp_path, FETCH, answer="not json")
    assert got["out"] == "rc=1" and got["trace"] == [] and not (got["chunk"] / "fetch.ok").exists(), got


def test_an_answer_with_no_ranges_says_so_and_starts_nothing(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": []})
    assert got["out"] == "rc=1" and got["trace"] == []
    assert "chunk fetch: the server's answer names no ranges" in got["log"], got["log"]


def test_a_range_that_is_not_in_the_index_says_so_and_starts_nothing(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[1, 5]]})
    assert got["out"] == "rc=1" and got["trace"] == []
    assert "chunk fetch: a range of the server's answer is not in the index" in got["log"], got["log"]


def test_a_second_range_that_is_not_in_the_index_fails_the_whole_fetch(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 0], [2, 9]]})
    assert got["out"] == "rc=1" and got["trace"] == []


# --- _chunk_fetch: the curl config ------------------------------------------------------------------------------------

def test_every_range_is_a_block_of_the_curl_config_with_the_exact_byte_range_and_the_ceilings_of_the_run(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 1], [2, 2]]})
    assert got["out"] == "rc=0", got
    cfg = (tmp_path / "curl.cfg").read_text()
    assert cfg == ('url = "http://srv/api/v1/images/img/files/file"\nrange = "0-99"\nfail\nspeed-limit = 1\nspeed-time = 77\nconnect-timeout = 13\n'
                   'next\n'
                   'url = "http://srv/api/v1/images/img/files/file"\nrange = "100-149"\nfail\nspeed-limit = 1\nspeed-time = 77\nconnect-timeout = 13\n'), cfg


def test_a_tls_connect_adds_the_four_lines_of_the_connection_after_every_next_and_not_to_the_first_block(tmp_path):
    _run(tmp_path, FETCH, answer={"ranges": [[0, 0], [2, 2]]}, env="export TLS_CONNECT=host:443:1.2.3.4:443 TLS_CA=/ca.pem CURL_HOME=/chome;")
    cfg = (tmp_path / "curl.cfg").read_text().split("\n")
    assert cfg.count("next") == 1 and cfg.index("next") == 6, cfg
    after = cfg[cfg.index("next") + 1:cfg.index("next") + 5]
    assert after == ['cacert = "/ca.pem"', 'capath = "/chome"', 'connect-to = "host:443:1.2.3.4:443"', 'proto-redir = "=https"'], cfg
    assert "cacert" not in "\n".join(cfg[:6]), cfg


def test_no_tls_connect_adds_nothing_to_the_config(tmp_path):
    _run(tmp_path, FETCH, answer={"ranges": [[0, 0], [2, 2]]})
    assert "cacert" not in (tmp_path / "curl.cfg").read_text()


def test_a_range_with_both_ends_in_the_index_is_one_whole_block_whatever_its_length(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 2]]})
    assert got["out"] == "rc=0"
    assert 'range = "0-149"' in (tmp_path / "curl.cfg").read_text()


# --- _chunk_fetch: what is started ------------------------------------------------------------------------------------

def test_curl_and_chunkcast_are_started_with_exactly_these_arguments(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 1]]}, env="CHUNKCAST_WRITE_STALL_MS=4500;")
    c = str(got["chunk"])
    assert f"curl -sS --fail-early -K {c}/fetch.curl" in got["trace"], got["trace"]
    assert f"chunkcast apply --part 3 --img A --state {c}/p3.state --chunks-file {c}/fetch.ranges --evict-ms 4500 /dev/n1 /dev/n2" in got["trace"], got["trace"]


def test_without_a_write_stall_the_evict_flag_is_not_given(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 1]]})
    line = next(t for t in got["trace"] if t.startswith("chunkcast apply"))
    assert "--evict-ms" not in line and line.endswith("/dev/n1 /dev/n2"), line


def test_the_answer_file_of_the_caller_is_used_when_it_names_one(tmp_path):
    (tmp_path / "chunk").mkdir()
    (tmp_path / "other.json").write_text(json.dumps({"ranges": [[1, 1]]}))
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 0]]}, env=f"CHUNK_ANSWER={posix(tmp_path / 'other.json')!r};")
    assert (got["chunk"] / "fetch.ranges").read_text() == "1-1\n"


def test_the_run_is_told_the_title_the_pass_the_pid_file_and_the_output_file(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 1]]})
    run = next(t for t in got["trace"] if t.startswith("run ["))
    assert run.startswith("run [ההורדה של מחיצה 3 (מעבר 2) "), run
    assert " 3 sda sdb]" in run and "tell=[2]" in run and f"out=[{got['chunk']}/apply.out]" in run, run
    assert "pid_file=[" in run and "pid_file=[]" not in run, run


def test_the_pid_file_is_gone_after_the_run_and_the_taken_count_and_the_last_rc_are_this_fetchs(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "p3.state.taken").write_text("999\n")
    (chunk / "fetch.rc").write_text("77\n")
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 1]]})
    assert not (got["chunk"] / "apply.pid").exists() and not (got["chunk"] / "p3.state.taken").exists()
    assert (got["chunk"] / "fetch.rc").read_text() == "0\n" and (got["chunk"] / "apply.out").read_text() == ""


# --- _chunk_fetch: what it says and what it records ---------------------------------------------------------------------

def test_the_log_line_counts_the_ranges_and_gives_both_return_codes(tmp_path):
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 0], [2, 2]]}, env="CURL_RC=23; APPLY_RC=5;")
    assert "chunk fetch: 2 ranges: curl rc=23, apply rc=5" in got["log"], got["log"]


def test_a_curl_that_left_no_return_code_is_a_question_mark_and_not_an_ok(tmp_path):
    (tmp_path / "chunk" / "fetch.rc").mkdir(parents=True)                # the code cannot be written, so it cannot be read
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 0]]})
    assert "chunk fetch: 1 ranges: curl rc=?, apply rc=0" in got["log"], got["log"]
    assert (got["chunk"] / "fetch.ok").read_text() == "2:0\n"


def test_a_pass_of_zero_chars_is_still_the_passes_word(tmp_path):
    got = _run(tmp_path, '_chunk_fetch http://srv img file 3 "" "sda" /dev/n1; echo "rc=$?"', answer={"ranges": [[0, 0]]})
    assert (got["chunk"] / "fetch.ok").read_text() == ":1\n"


def test_the_http_hooks_run_in_order_and_the_note_is_given_the_apply_rc_when_they_exist(tmp_path):
    hooks = 'rx_http_begin() { echo "begin" >> "$T/trace"; }\nrx_http_note() { echo "note $1" >> "$T/trace"; }\n'
    got = _run(tmp_path, FETCH, answer={"ranges": [[0, 1]]}, env="APPLY_RC=5;", extra=hooks)
    tr = got["trace"]
    assert tr[0] == "begin" and tr[-1] == "note 5", tr
    assert tr.index("begin") < min(i for i, t in enumerate(tr) if t.startswith("curl"))


def test_the_http_hooks_are_not_needed(tmp_path):
    assert _run(tmp_path, FETCH, answer={"ranges": [[0, 1]]})["out"] == "rc=0"


# --- _chunk_fetch_tell ----------------------------------------------------------------------------------------------------

STATE = "chunkcast-state 1\n/dev/n1 ok 40 -\n/dev/n2 ok 2 -\n/dev/n3 failed 99 -\n"


def _tell(tmp_path: Path, state: str | None, *, taken: str | None = None, env: str = "", extra: str = "") -> dict:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    if state is not None:
        (chunk / "p3.state").write_text(state)
    if taken is not None:
        (chunk / "p3.state.taken").write_text(taken)
    return _run(tmp_path, '_chunk_fetch_tell 2 3 sda sdb; echo "rc=$? fetched=[$CHUNK_FETCHED] received=[$CHUNK_RECEIVED]"', env=env, extra=extra)


def test_the_durable_count_is_the_sum_of_the_ok_rows_after_the_header_and_the_log_says_both_numbers(tmp_path):
    got = _tell(tmp_path, STATE, taken="55\n")
    assert "chunk fetch: partition 3 (pass 2): 42 chunks durable on the drawers -- told to the server (55 taken from the stream)" in got["log"], got["log"]
    assert "tell fetching 2 3 sda sdb" in got["trace"], got["trace"]


def test_no_state_file_is_no_count_and_a_question_mark_in_the_log(tmp_path):
    got = _tell(tmp_path, None)
    assert got["log"][0] == "chunk fetch: partition 3 (pass 2): ? chunks durable on the drawers -- told to the server (? taken from the stream)", got["log"]


def test_a_header_only_state_has_zero_durable_chunks_not_a_missing_count(tmp_path):
    got = _tell(tmp_path, "chunkcast-state 1\n")
    assert "partition 3 (pass 2): 0 chunks durable on the drawers -- told to the server (? taken from the stream)" in got["log"][0], got["log"]


def test_the_two_counts_are_forgotten_after_the_tell_whatever_it_returned(tmp_path):
    got = _tell(tmp_path, STATE, taken="55\n", env="TELL_RC=3;")
    assert got["out"] == "rc=3 fetched=[] received=[]", got["out"]


def test_a_tell_that_succeeded_hands_the_drawers_to_the_hold_when_there_is_one(tmp_path):
    hold = 'chunk_hold_take() { echo "hold $*" >> "$T/trace"; }\n'
    got = _tell(tmp_path, STATE, extra=hold)
    assert got["out"].startswith("rc=0") and "hold 2 3 sda sdb" in got["trace"], got["trace"]


def test_a_tell_that_failed_does_not_reach_the_hold_and_its_code_is_the_answer(tmp_path):
    hold = 'chunk_hold_take() { echo "hold $*" >> "$T/trace"; }\n'
    got = _tell(tmp_path, STATE, env="TELL_RC=1;", extra=hold)
    assert got["out"].startswith("rc=1") and not any(t.startswith("hold") for t in got["trace"]), got["trace"]


def test_no_hold_function_is_no_error(tmp_path):
    assert _tell(tmp_path, STATE)["out"].startswith("rc=0")


# --- chunk_fetch_json: only the pass that ended says whether its fetch was ok -------------------------------------------------

@pytest.mark.parametrize("state", ["started", "fetching", "", "ending", "Ended", "ended2"])
def test_a_message_that_is_not_the_end_of_the_pass_says_nothing_of_the_fetch_even_when_a_fetch_ok_is_there_and_is_not_an_error(tmp_path, state):
    (tmp_path / "chunk").mkdir()
    (tmp_path / "chunk" / "fetch.ok").write_text("2:1")
    got = _run(tmp_path, f'chunk_fetch_json "{state}" 2; echo "[rc=$?]"')
    assert got["out"] == "[rc=0]", got


@pytest.mark.parametrize("ok, want", [("2:1", ',"fetch_ok":true'), ("2:0", ',"fetch_ok":false'), ("3:1", ""), ("2:2", ""), ("", ""), ("22:1", "")])
def test_the_end_of_a_pass_says_whether_that_passs_fetch_was_ok_and_nothing_of_another_pass_and_succeeds(tmp_path, ok, want):
    (tmp_path / "chunk").mkdir()
    (tmp_path / "chunk" / "fetch.ok").write_text(ok)
    got = _run(tmp_path, 'chunk_fetch_json ended 2; echo "[rc=$?]"')
    assert got["out"] == f"{want}[rc=0]", got


def test_the_end_of_a_pass_with_no_fetch_ok_file_says_nothing_and_succeeds(tmp_path):
    assert _run(tmp_path, 'chunk_fetch_json ended 2; echo "[rc=$?]"')["out"] == "[rc=0]"
