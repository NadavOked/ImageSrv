"""#5260 (child of #5179) -- rxsense.sh: the counters of a chunk pass and of the HTTP fetch, added up across the round and told as JSON.

The existing tests (test_chunkcast_rxstats_3064, test_brain_agent_senses_3064, test_brain_drawer_tune_3816) run the main flows. This
file runs every function alone on a RUN_DIR it builds, and asks for the exact sums file, the exact JSON, the sentences in the
log, and what each unreadable value does to the sums. Mutation survivors of the existing tests are the reason this file
exists: each test below fails on a value when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "awk", "sed"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("rxsense")
STUBS = 'log() { echo "$*" >> "$T/log"; }\n_chunk_taken() { cat "$T/taken" 2>/dev/null; }\n'
# The keys come from the script itself (RX_KEYS), so a key added there (ahead, #5006) cannot leave this file behind (#5310).
RXSENSE = Path(__file__).resolve().parent.parent / "agent" / "lib" / "restore" / "rxsense.sh"
KEYS = re.search(r'^RX_KEYS="([^"]+)"', RXSENSE.read_text(encoding="utf-8"), re.M).group(1).split()
LINE = "rxstats pkts=100 foreign=1 stray=2 bad_pkt=3 dup=4 evicted=5 busy=6 bad_chunk=7 good=8 skipped=9 conflict=10 version=11"


def _sh(tmp_path: Path, body: str, env: str = "CHUNK_SESSION=S1;") -> dict:
    run = tmp_path / "run"
    (tmp_path / "chunk").mkdir(exist_ok=True)
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'lf')!r} CHUNK_DIR={posix(tmp_path / 'chunk')!r} "
              f"SYSROOT={posix(tmp_path / 'sys')!r}; {env} " + LIBS + STUBS + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    log = tmp_path / "log"
    return {"out": proc.stdout, "err": proc.stderr, "log": log.read_text(encoding="utf-8").splitlines() if log.exists() else []}


def _sum(tmp_path: Path, name: str = "rx.sum", session: str = "S1") -> list[str]:
    f = tmp_path / "run" / "senses" / session / name
    return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


def _out(tmp_path: Path, text: str) -> Path:
    f = tmp_path / "out.txt"
    f.write_text(text, encoding="utf-8", newline="\n")
    return f


# --- _rx_dir -----------------------------------------------------------------------------------------------------------

def test_the_directory_of_a_session_is_made_and_named(tmp_path):
    got = _sh(tmp_path, '_rx_dir; echo "[rc=$?]"')
    assert got["out"] == f"{posix(tmp_path)}/run/senses/S1[rc=0]\n", got
    assert (tmp_path / "run" / "senses" / "S1").is_dir()


@pytest.mark.parametrize("session", ["", "a b", "a/b", "a*", "../x", "a;b"])
def test_a_session_that_is_not_a_plain_name_has_no_directory(tmp_path, session):
    got = _sh(tmp_path, '_rx_dir; echo "[rc=$?]"', env=f"CHUNK_SESSION={session!r};")
    assert got["out"] == "[rc=1]\n" and not (tmp_path / "run" / "senses").exists(), got


@pytest.mark.parametrize("session", ["abc", "ABC", "a1", "a_b", "a.b", "a-b", "_", "-", "."])
def test_a_session_of_letters_digits_dot_dash_and_underscore_is_a_name(tmp_path, session):
    assert _sh(tmp_path, '_rx_dir > /dev/null; echo "[rc=$?]"', env=f"CHUNK_SESSION={session};")["out"] == "[rc=0]\n"


def test_no_session_variable_at_all_is_no_directory(tmp_path):
    assert _sh(tmp_path, '_rx_dir; echo "[rc=$?]"', env="unset CHUNK_SESSION;")["out"] == "[rc=1]\n"


# --- rx_sense_pass ---------------------------------------------------------------------------------------------------------

def _pass(tmp_path: Path, text: str, env: str = "CHUNK_SESSION=S1;") -> dict:
    return _sh(tmp_path, f'rx_sense_pass {posix(_out(tmp_path, text))}; echo "rc=$?"', env=env)


def test_a_first_pass_writes_the_counts_of_the_line_in_the_order_of_the_keys(tmp_path):
    got = _pass(tmp_path, "hello\n" + LINE + "\nbye\n")
    assert got["out"].strip() == "rc=0"
    told = dict(kv.split("=") for kv in LINE.split()[1:])
    assert _sum(tmp_path) == ["passes 1", "read 1"] + [f"{k} {told.get(k, '-')}" for k in KEYS], _sum(tmp_path)   # a key the line does not name is "-"
    assert [k for k in KEYS if k not in told] == ["ahead"], "only a pass that was open says `ahead` (#5006); the line here is not one"
    assert got["log"] == ["chunk pass rx: " + LINE[len("rxstats "):]], got["log"]


def test_a_second_pass_adds_to_the_first_and_the_last_rxstats_line_of_a_pass_is_the_one_that_counts(tmp_path):
    _pass(tmp_path, LINE + "\n")
    _pass(tmp_path, "rxstats pkts=1 good=1\n" + LINE.replace("pkts=100", "pkts=50") + "\n")
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["passes"] == "2" and s["read"] == "2" and s["pkts"] == "150" and s["good"] == "16", s


def test_a_pass_with_no_rxstats_line_counts_the_pass_but_not_the_read_and_says_it_is_an_older_binary(tmp_path):
    _pass(tmp_path, LINE + "\n")
    got = _pass(tmp_path, "nothing here\n")
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["passes"] == "2" and s["read"] == "1" and s["pkts"] == "100", s
    assert got["log"][-1] == "chunk pass rx: this chunkcast did not say its counters (an older binary)", got["log"]


def test_a_first_pass_with_no_line_has_the_two_counters_and_no_keys(tmp_path):
    _pass(tmp_path, "nothing\n")
    assert _sum(tmp_path) == ["passes 1", "read 0"], _sum(tmp_path)


def test_a_key_that_is_not_in_the_line_is_unknown_from_then_on(tmp_path):
    _pass(tmp_path, "rxstats pkts=5\n")
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["pkts"] == "5" and s["foreign"] == "-" and s["version"] == "-", s
    _pass(tmp_path, LINE + "\n")                                    # known now, but a sum that has a hole is still a hole
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["pkts"] == "105" and s["foreign"] == "-", s


@pytest.mark.parametrize("value", ["x", "1.5", "-3", "", "5x"])
def test_a_value_that_is_not_digits_makes_the_key_unknown(tmp_path, value):
    _pass(tmp_path, f"rxstats pkts={value} good=2\n")
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["pkts"] == "-" and s["good"] == "2", s


def test_a_key_that_is_unknown_stays_unknown_in_the_next_pass(tmp_path):
    _pass(tmp_path, "rxstats pkts=x\n")
    _pass(tmp_path, "rxstats pkts=7\n")
    assert dict(x.split() for x in _sum(tmp_path))["pkts"] == "-"


def test_a_pass_that_comes_after_an_older_binary_keeps_what_was_counted_and_forgets_no_key(tmp_path):
    _pass(tmp_path, "rxstats pkts=5 good=3\n")
    _pass(tmp_path, "no counters\n")
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["pkts"] == "5" and s["good"] == "3" and s["passes"] == "2" and s["read"] == "1" and s["foreign"] == "-", s


def test_big_counts_are_added_without_rounding(tmp_path):
    _pass(tmp_path, "rxstats pkts=4000000000\n")
    _pass(tmp_path, "rxstats pkts=4000000000\n")
    assert dict(x.split() for x in _sum(tmp_path))["pkts"] == "8000000000"


def test_a_session_that_is_not_a_name_counts_nothing_and_still_ends_well(tmp_path):
    got = _pass(tmp_path, LINE + "\n", env="CHUNK_SESSION='a b';")
    assert got["out"].strip() == "rc=0" and got["log"] == [] and not (tmp_path / "run").exists(), got


def test_a_line_value_may_have_an_equals_sign_inside_and_the_key_is_what_comes_before_the_first_one(tmp_path):
    _pass(tmp_path, "rxstats pkts=5=6 good=2\n")
    s = dict(x.split() for x in _sum(tmp_path))
    assert s["pkts"] == "5" and s["good"] == "2", s


def test_a_sums_file_that_cannot_be_made_is_said_in_the_log_and_the_pass_still_ends_well(tmp_path):
    (tmp_path / "run" / "senses" / "S1" / "rx.sum.new").mkdir(parents=True)        # a directory where the new sums go
    got = _pass(tmp_path, LINE + "\n")
    assert got["out"].strip() == "rc=0", got
    assert got["log"][-1] == "chunk pass rx: the counters were not added to the round's sums", got["log"]


# --- ss_rx_json ---------------------------------------------------------------------------------------------------------

def _rx_json(tmp_path: Path, sums: str | None) -> str:
    d = tmp_path / "d"
    d.mkdir(exist_ok=True)
    if sums is not None:
        (d / "rx.sum").write_text(sums, encoding="utf-8", newline="\n")
    return _sh(tmp_path, f"ss_rx_json {posix(d)}")["out"]


def test_no_sums_or_empty_sums_are_null(tmp_path):
    assert _rx_json(tmp_path, None) == "null"
    assert _rx_json(tmp_path, "") == "null"


def test_the_sums_are_told_as_json_with_every_key_in_order(tmp_path):
    sums = "passes 3\nread 2\n" + "".join(f"{k} {i}\n" for i, k in enumerate(KEYS, 1))
    expect = '{"passes":3,"read":2,' + ",".join(f'"{k}":{i}' for i, k in enumerate(KEYS, 1)) + "}"
    assert _rx_json(tmp_path, sums) == expect


def test_an_unknown_key_or_one_that_is_missing_is_null(tmp_path):
    out = _rx_json(tmp_path, "passes 3\nread 2\npkts 5\nforeign -\n")
    assert out.startswith('{"passes":3,"read":2,"pkts":5,"foreign":null,"stray":null,') and out.endswith(f'"{KEYS[-1]}":null' + "}"), out


def test_no_read_pass_is_only_the_two_counters(tmp_path):
    assert _rx_json(tmp_path, "passes 3\nread 0\npkts 5\n") == '{"passes":3,"read":0}'


# --- rx_http_begin and rx_http_note ---------------------------------------------------------------------------------------

def _uptime(tmp_path: Path, text: str) -> None:
    p = tmp_path / "sys" / "proc"
    p.mkdir(parents=True, exist_ok=True)
    (p / "uptime").write_text(text)


def test_the_clock_of_a_fetch_is_the_first_field_of_the_uptime(tmp_path):
    _uptime(tmp_path, "123.45 999.9\n")
    assert _sh(tmp_path, 'rx_http_begin; echo "[$RX_HTTP_T0]"')["out"] == "[123.45]\n"


def test_no_uptime_is_no_clock(tmp_path):
    assert _sh(tmp_path, 'rx_http_begin; echo "[$RX_HTTP_T0]"')["out"] == "[]\n"


def _note(tmp_path: Path, *, ranges: str | None = "0-9,20-29\n", curl: str | None = None, rc: str | None = "0\n", taken: str | None = "5\n",
          t0: str | None = "100.2", now: str | None = "103.6", apply_rc: str = "0", session: str = "S1") -> dict:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    if ranges is not None:
        (chunk / "fetch.ranges").write_text(ranges)
    if curl is None and ranges is not None:
        curl = 'url = "u"\nrange = "0-99"\nfail\nnext\nurl = "u"\nrange = "100-149"\nfail\n'
    if curl is not None:
        (chunk / "fetch.curl").write_text(curl)
    if rc is not None:
        (chunk / "fetch.rc").write_text(rc)
    if taken is not None:
        (tmp_path / "taken").write_text(taken)
    if now is not None:
        _uptime(tmp_path, f"{now} 1.0\n")
    pre = f"RX_HTTP_T0={t0}; " if t0 is not None else "unset RX_HTTP_T0; "
    return _sh(tmp_path, pre + f'rx_http_note {apply_rc}; echo "rc=$?"', env=f"CHUNK_SESSION={session};")


def _http(tmp_path: Path) -> dict:
    return dict(x.split() for x in _sum(tmp_path, "http.sum"))


def test_a_fetch_is_told_in_the_log_and_added_to_the_sums(tmp_path):
    got = _note(tmp_path)
    assert got["out"].strip() == "rc=0"
    assert got["log"] == ["chunk fetch http: 2 ranges, 150 bytes asked, 5 chunks taken, 3s, curl rc=0, apply rc=0"], got["log"]
    assert _sum(tmp_path, "http.sum") == ["fetches 1", "ranges 2", "req_bytes 150", "taken 5", "secs 3", "curl_rc 0", "curl_failed 0"], _sum(tmp_path, "http.sum")


def test_two_fetches_are_added_up_and_the_curl_code_is_the_last_ones(tmp_path):
    _note(tmp_path)
    _note(tmp_path, rc="22\n", apply_rc="7")
    h = _http(tmp_path)
    assert h == {"fetches": "2", "ranges": "4", "req_bytes": "300", "taken": "10", "secs": "6", "curl_rc": "22", "curl_failed": "1"}, h


def test_a_failed_curl_is_counted_once_per_fetch_and_a_clean_one_is_not(tmp_path):
    _note(tmp_path, rc="0\n")
    _note(tmp_path, rc="28\n")
    _note(tmp_path, rc="28\n")
    assert _http(tmp_path)["curl_failed"] == "2"


def test_the_seconds_are_the_difference_of_the_uptimes_rounded_to_a_whole_number(tmp_path):
    _note(tmp_path, t0="10.4", now="10.6")
    assert _http(tmp_path)["secs"] == "0"
    _note(tmp_path / "x", t0="10.0", now="11.5") if (tmp_path / "x").mkdir() is None else None
    assert _http(tmp_path / "x")["secs"] == "2" or _http(tmp_path / "x")["secs"] == "1"


def test_a_clock_that_went_backwards_is_unknown_seconds(tmp_path):
    got = _note(tmp_path, t0="200.0", now="100.0")
    assert "-s, curl rc=0" in got["log"][0] and _http(tmp_path)["secs"] == "-", got["log"]


def test_equal_clocks_are_zero_seconds_and_not_unknown(tmp_path):
    _note(tmp_path, t0="100.0", now="100.0")
    assert _http(tmp_path)["secs"] == "0"


@pytest.mark.parametrize("t0", [None, "", "abc"])
def test_no_start_clock_or_one_that_is_not_a_number_is_unknown_seconds(tmp_path, t0):
    _note(tmp_path, t0=t0)
    assert _http(tmp_path)["secs"] == "-"


def test_no_end_clock_is_unknown_seconds(tmp_path):
    _note(tmp_path, now=None)
    assert _http(tmp_path)["secs"] == "-"


@pytest.mark.parametrize("field, kwargs, key", [("curl rc", {"rc": None}, "curl_rc"), ("curl rc", {"rc": "x\n"}, "curl_rc"), ("taken", {"taken": None}, "taken"),
                                                  ("taken", {"taken": "x\n"}, "taken")])
def test_a_value_that_was_not_read_is_a_dash_in_the_log_and_unknown_in_the_sums(tmp_path, field, kwargs, key):
    got = _note(tmp_path, **kwargs)
    assert "-" in _http(tmp_path)[key] and f"{field}=-" in got["log"][0].replace("curl rc=-", "curl rc=-") or "- chunks taken" in got["log"][0], got["log"]


def test_no_bytes_asked_when_the_curl_config_is_missing(tmp_path):
    got = _note(tmp_path, curl="", ranges="0-9\n")
    assert ", - bytes asked," in got["log"][0] and _http(tmp_path)["req_bytes"] == "-", got["log"]


def test_the_curl_config_of_one_range_is_that_ranges_length(tmp_path):
    _note(tmp_path, curl='range = "5-14"\n')
    assert _http(tmp_path)["req_bytes"] == "10"


def test_lines_of_the_config_that_are_not_ranges_do_not_count(tmp_path):
    _note(tmp_path, curl='url = "range = 0-9"\n  range = "0-9"\nrange = "0-9"\n')
    assert _http(tmp_path)["req_bytes"] == "10"


def test_no_ranges_file_is_zero_ranges_and_still_a_line(tmp_path):
    got = _note(tmp_path, ranges=None, curl='range = "0-9"\n')
    assert got["log"][0].startswith("chunk fetch http: 0 ranges, 10 bytes asked"), got["log"]


def test_an_unknown_value_stays_unknown_after_a_later_good_fetch(tmp_path):
    _note(tmp_path, taken=None)
    _note(tmp_path)
    assert _http(tmp_path)["taken"] == "-" and _http(tmp_path)["fetches"] == "2" and _http(tmp_path)["ranges"] == "4"


def test_a_session_that_is_not_a_name_notes_nothing(tmp_path):
    got = _note(tmp_path, session="'a b'")
    assert got["out"].strip() == "rc=0" and got["log"] == [] and not (tmp_path / "run").exists(), got


def test_the_sums_that_could_not_be_made_are_said_in_the_log(tmp_path):
    (tmp_path / "run" / "senses" / "S1" / "http.sum.new").mkdir(parents=True)
    got = _note(tmp_path)
    assert got["out"].strip() == "rc=0" and got["log"][-1] == "chunk fetch http: the fetch was not added to the round's sums", got["log"]


# --- ss_http_json ---------------------------------------------------------------------------------------------------------

def _http_json(tmp_path: Path, sums: str | None) -> str:
    d = tmp_path / "d"
    d.mkdir(exist_ok=True)
    if sums is not None:
        (d / "http.sum").write_text(sums, encoding="utf-8", newline="\n")
    return _sh(tmp_path, f"ss_http_json {posix(d)}")["out"]


def test_no_http_sums_or_empty_ones_are_null(tmp_path):
    assert _http_json(tmp_path, None) == "null"
    assert _http_json(tmp_path, "") == "null"


def test_the_http_sums_are_told_as_json(tmp_path):
    sums = "fetches 2\nranges 4\nreq_bytes 300\ntaken 10\nsecs 6\ncurl_rc 22\ncurl_failed 1\n"
    assert _http_json(tmp_path, sums) == '{"fetches":2,"ranges":4,"req_bytes":300,"taken":10,"secs":6,"curl_rc":22,"curl_failed":1}'


def test_an_unknown_or_missing_value_is_null_but_the_fetch_counts_are_numbers(tmp_path):
    sums = "fetches 2\nranges -\ncurl_failed 0\n"
    assert _http_json(tmp_path, sums) == '{"fetches":2,"ranges":null,"req_bytes":null,"taken":null,"secs":null,"curl_rc":null,"curl_failed":0}'


# --- the survivors of the first run: no sums is `null` and a success --------------------------------------------------------

@pytest.mark.parametrize("fn, name", [("ss_rx_json", "rx.sum"), ("ss_http_json", "http.sum")])
def test_no_sums_or_empty_ones_are_null_and_not_an_error(tmp_path, fn, name):
    d = tmp_path / "d"
    d.mkdir()
    assert _sh(tmp_path, f'{fn} {posix(d)}; echo "[rc=$?]"')["out"].strip() == "null[rc=0]"
    (d / name).write_text("")
    assert _sh(tmp_path, f'{fn} {posix(d)}; echo "[rc=$?]"')["out"].strip() == "null[rc=0]"
