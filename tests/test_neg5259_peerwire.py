"""#5259 (child of #5179) -- peerwire.sh: how a neighbour's instruction to fill reaches the cloner, is kept, handed to the stream's
receiver, and is tried once -- by the files it leaves and the answers it gives.

peer_fill_take (the server's `peer_fill` of a progress reply, kept once per id), peer_spec_write (the file the stream's receiver
reads), chunk_peer_args, peer_reply_take and peerfill_try (one try per pairing, with the time left, the list handed back).
The existing tests run the flow with a fake neighbour; this file runs the functions alone, with the neighbour's run replaced by
a stub that writes down what it was given. Mutation survivors of the existing tests are the reason this file exists: each test
below fails on a value when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from test_agent import BASH, posix

pytestmark = pytest.mark.skipif(shutil.which("jq") is None or (shutil.which(BASH) is None and not Path(BASH).exists()),
                                reason="needs jq and bash")

LIBS = agent_sources("waits", "neighborfill", "peerfill", "peerwire")
TOK = "0123456789abcdef0123456789abcdef"      # 32 hex digits
ID = "abcd1234"                               # 8 hex digits
BASE = {"id": ID, "part": 3, "ip": "10.0.0.2", "port": 4000, "me": "10.0.0.3", "token": TOK, "until_s": 600, "ranges": [[0, 3]]}


def _fresh(tmp_path: Path, name: str) -> Path:
    d = tmp_path / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sh(tmp_path: Path, body: str, env: str = "", stubs: str = "", idx: str | None = "p3.idx", chunk: bool = True) -> subprocess.CompletedProcess:
    run, ch = _fresh(tmp_path, "run"), _fresh(tmp_path, "chunk")
    _fresh(tmp_path, "nf")
    exports = f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'log')!r} T={posix(tmp_path)!r} NF_DIR={posix(tmp_path / 'nf')!r}; "
    if chunk:
        exports += f"export CHUNK_DIR={posix(ch)!r}; "
        if idx:
            exports += f"export CHUNK_IDX={posix(ch / idx)!r}; "
    fake = ('log() { echo "LOG $*" >> "$LOG_FILE"; }; ' + stubs)
    return subprocess.run([BASH, "-c", exports + env + " " + LIBS + fake + body], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=60, check=False)


def _log(tmp_path: Path) -> list[str]:
    p = tmp_path / "log"
    return [x[4:] for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def _trace(tmp_path: Path) -> list[str]:
    p = tmp_path / "trace"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _reply(tmp_path: Path, doc) -> Path:
    p = tmp_path / "reply.json"
    p.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return p


def _take(tmp_path: Path, doc, env: str = "", stubs: str = "") -> subprocess.CompletedProcess:
    r = _reply(tmp_path, doc)
    return _sh(tmp_path, f"peer_fill_take {posix(r)!r}; echo rc=$?", env, 'peer_spec_write() { echo "SPEC $1" >> "$T/trace"; }; ' + stubs)


def _pf(tmp_path: Path) -> Path:
    return tmp_path / "run" / "pfill"


# --- peer_fill_take ------------------------------------------------------------------------------------------------

def test_an_instruction_is_kept_under_the_name_of_its_serial_with_the_time_and_the_id_and_the_stream_hears_of_it(tmp_path):
    out = _take(tmp_path, {"peer_fill": {"S1-2.x": BASE}}, stubs="date() { echo 1234; }; ")
    assert out.stdout.strip() == "rc=0", (out.stdout, out.stderr)
    d = _pf(tmp_path)
    assert sorted(p.name for p in d.iterdir()) == ["S1_2_x.at", "S1_2_x.id", "S1_2_x.json"]
    assert json.loads((d / "S1_2_x.json").read_text()) == BASE
    assert (d / "S1_2_x.at").read_text() == "1234\n" and (d / "S1_2_x.id").read_text() == ID + "\n"
    assert _trace(tmp_path) == [f"SPEC {posix(d)}/S1_2_x.json"]


@pytest.mark.parametrize("doc", [{"ok": True}, {"peer_fill": {}}])
def test_a_reply_with_no_instruction_leaves_nothing(tmp_path, doc):
    out = _take(tmp_path, doc)
    assert out.stdout.strip() == "rc=0" and _trace(tmp_path) == []
    assert not (_pf(tmp_path)).exists() or list(_pf(tmp_path).iterdir()) == []


@pytest.mark.parametrize("fill", [["x"], "abc", 5])
def test_an_instruction_that_is_not_an_object_keeps_nothing_and_is_no_failure(tmp_path, fill):
    out = _take(tmp_path, {"peer_fill": fill})
    assert out.stdout.strip() == "rc=0", (out.stdout, out.stderr)
    assert _trace(tmp_path) == [] and _log(tmp_path) == [] and not list(_pf(tmp_path).iterdir())


def test_a_reply_that_is_not_json_is_a_failure_that_says_so_and_keeps_nothing(tmp_path):
    out = _take(tmp_path, '{"peer_fill": {')
    assert out.stdout.strip() == "rc=1" and _trace(tmp_path) == []
    assert "peer fill: the answer's peer_fill was not read -- nothing is kept" in _log(tmp_path)


def test_a_place_to_keep_them_that_cannot_be_made_is_a_failure(tmp_path):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "pfill").write_text("a file, not a folder")
    out = _take(tmp_path, {"peer_fill": {"S": BASE}})
    assert out.stdout.strip() == "rc=1" and _trace(tmp_path) == []


@pytest.mark.parametrize("ident, kept", [("abcdef1", False), ("abcdef12", True), ("a" * 32, True), ("a" * 33, False), ("ABCDEF12", False), ("", False)])
def test_an_instruction_is_kept_only_with_an_id_of_8_to_32_lower_case_hex_digits(tmp_path, ident, kept):
    out = _take(tmp_path, {"peer_fill": {"S": {**BASE, "id": ident}}})
    assert out.stdout.strip() == "rc=0"
    assert (_pf(tmp_path) / "S.json").exists() is kept
    assert ("an instruction to fill has no id -- not kept" in "\n".join(_log(tmp_path))) is (not kept)


def test_the_same_id_said_again_is_not_kept_again_and_a_new_one_replaces_the_old_and_its_use(tmp_path):
    d = _pf(tmp_path)
    _take(tmp_path, {"peer_fill": {"S": BASE}}, stubs="date() { echo 1000; }; ")
    (d / "S.used").write_text(ID + "\n")
    _take(tmp_path, {"peer_fill": {"S": BASE}}, stubs="date() { echo 2000; }; ")
    assert (d / "S.at").read_text() == "1000\n" and (d / "S.used").exists()           # said again: nothing changes
    _take(tmp_path, {"peer_fill": {"S": {**BASE, "id": "99999999"}}}, stubs="date() { echo 3000; }; ")
    assert (d / "S.at").read_text() == "3000\n" and (d / "S.id").read_text() == "99999999\n"
    assert not (d / "S.used").exists()                                                   # a new instruction is a new try


def test_an_instruction_whose_time_could_not_be_written_is_not_there_at_all_not_half_of_it(tmp_path):
    out = _take(tmp_path, {"peer_fill": {"S": BASE}}, stubs="date() { return 1; }; ")
    assert out.stdout.strip() == "rc=0"
    assert not (_pf(tmp_path) / "S.id").exists() and not (_pf(tmp_path) / "S.json").exists()   # no .id: it is not there; the token is gone
    assert "peer fill: abcd1234: the instruction to fill was not kept" in _log(tmp_path)
    assert _trace(tmp_path) == []


def test_two_instructions_in_one_reply_are_both_kept(tmp_path):
    _take(tmp_path, {"peer_fill": {"A": BASE, "B": {**BASE, "id": "12345678"}}})
    assert sorted(p.name for p in _pf(tmp_path).iterdir() if p.suffix == ".id") == ["A.id", "B.id"]


# --- peer_spec_write -----------------------------------------------------------------------------------------------

def _spec(tmp_path: Path, entry: dict, *, idx: str | None = "p3.idx", chunk: bool = True, env: str = "") -> subprocess.CompletedProcess:
    f = tmp_path / "entry.json"
    f.write_text(json.dumps(entry), encoding="utf-8")
    return _sh(tmp_path, f"peer_spec_write {posix(f)!r}; echo rc=$?", env, "date() { echo 1000; }; ", idx=idx, chunk=chunk)


def _written(tmp_path: Path) -> str | None:
    p = tmp_path / "chunk" / "peer.spec"
    return p.read_text() if p.exists() else None


def test_the_receivers_spec_is_the_neighbour_the_token_file_the_range_the_end_time_and_our_own_address(tmp_path):
    out = _spec(tmp_path, {**BASE, "ranges": [[2, 7], [9, 9]]})
    assert out.stdout.strip() == "rc=0", (out.stdout, out.stderr)
    d = posix(tmp_path / "chunk")
    assert _written(tmp_path) == f"10.0.0.2 4000 {d}/peer.tok 2 7 1600 10.0.0.3\n"
    assert (tmp_path / "chunk" / "peer.tok").read_text() == TOK + "\n"
    assert sorted(p.name for p in (tmp_path / "chunk").iterdir()) == ["peer.spec", "peer.tok"]


def test_the_token_is_for_its_owner_alone(tmp_path):
    _spec(tmp_path, BASE)
    assert (tmp_path / "chunk" / "peer.tok").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("kw", [{"chunk": False}, {"idx": None}, {"idx": "p4.idx"}])
def test_without_a_stream_of_this_partition_nothing_is_written(tmp_path, kw):
    out = _spec(tmp_path, BASE, **kw)
    assert out.stdout.strip() == "rc=0" and _written(tmp_path) is None


def test_without_the_stream_folder_nothing_is_written_and_nothing_is_made(tmp_path):
    f = tmp_path / "entry.json"
    f.write_text(json.dumps(BASE), encoding="utf-8")
    out = _sh(tmp_path, f"CHUNK_DIR={posix(tmp_path / 'nowhere')!r}; peer_spec_write {posix(f)!r}; echo rc=$?", idx="p3.idx")
    assert out.stdout.strip() == "rc=0" and not (tmp_path / "nowhere").exists()


@pytest.mark.parametrize("key, bad", [
    ("id", "abcd123"), ("id", "abcd 1234"), ("token", TOK[:-1]), ("token", TOK + "0"), ("token", TOK[:10] + " " + TOK[11:]),
    ("part", 65536), ("part", "x"), ("port", 1023), ("port", 65536), ("until_s", 0), ("until_s", 3601),
    ("ip", "0.0.0.0"), ("ip", "10.0.0"), ("ip", "10.0.0.256"), ("me", "0.0.0.0"), ("me", "nope"),
    ("ranges", [[5, 2]]), ("ranges", [[100000, 100001]]), ("ranges", [[-1, 2]]), ("ranges", []),
])
def test_an_entry_with_a_field_outside_what_the_receiver_may_be_handed_is_not_written(tmp_path, key, bad):
    if key == "part":                       # the stream file must be named for the part, or the check fails for another reason
        out = _spec(tmp_path, {**BASE, key: bad}, idx=f"p{bad}.idx")
    else:
        out = _spec(tmp_path, {**BASE, key: bad})
    assert out.stdout.strip() == "rc=0" and _written(tmp_path) is None, (key, bad, _written(tmp_path))


@pytest.mark.parametrize("key, good, spec_has", [
    ("part", 65535, None), ("port", 1024, "10.0.0.2 1024 "), ("port", 65535, "10.0.0.2 65535 "), ("until_s", 1, " 1001 10.0.0.3"),
    ("until_s", 3600, " 4600 10.0.0.3"), ("ranges", [[0, 0]], " 0 0 1600"), ("ranges", [[99999, 99999]], " 99999 99999 ")])
def test_the_edges_of_what_the_receiver_may_be_handed_are_written(tmp_path, key, good, spec_has):
    idx = f"p{good}.idx" if key == "part" else "p3.idx"
    _spec(tmp_path, {**BASE, key: good}, idx=idx)
    written = _written(tmp_path)
    assert written is not None, (key, good)
    if spec_has:
        assert spec_has in written, written


# --- chunk_peer_args -----------------------------------------------------------------------------------------------

def _args(tmp_path: Path, image_args: str | None, chunk: bool = True) -> str:
    env = f"CHUNK_IMAGE_ARGS={image_args!r};" if image_args is not None else ""
    return _sh(tmp_path, 'echo "[$(chunk_peer_args)]"', env, chunk=chunk).stdout.strip()


def test_a_partition_with_a_blake3_list_gets_the_peer_spec_flag(tmp_path):
    d = posix(tmp_path / "chunk")
    assert _args(tmp_path, "--index x --b3-file L --b3-file-hash H") == f"[--peer-spec {d}/peer.spec]"
    assert _args(tmp_path, "--b3-file") == f"[--peer-spec {d}/peer.spec]"                # the word alone, at both ends


@pytest.mark.parametrize("image_args", [None, "", "--index x", "--b3-file-hash H", "x--b3-file y"])
def test_a_partition_without_one_gets_no_flag_a_neighbour_is_never_trusted_by_xxh64_alone(tmp_path, image_args):
    assert _args(tmp_path, image_args) == "[]"


def test_without_a_stream_folder_there_is_no_flag(tmp_path):
    assert _args(tmp_path, "--b3-file L", chunk=False) == "[]"


# --- peer_reply_take -----------------------------------------------------------------------------------------------

def test_the_reply_goes_to_both_the_one_that_serves_and_the_one_that_keeps_whatever_either_answers(tmp_path):
    r = _reply(tmp_path, {"ok": True})
    stubs = 'peer_serve_take() { echo "SERVE $1" >> "$T/trace"; return 1; }; peer_fill_take() { echo "FILL $1" >> "$T/trace"; return 1; }; '
    out = _sh(tmp_path, f"peer_reply_take {posix(r)!r}; echo rc=$?", stubs=stubs)
    assert out.stdout.strip() == "rc=0"
    assert _trace(tmp_path) == [f"SERVE {posix(r)}", f"FILL {posix(r)}"]


# --- peerfill_try --------------------------------------------------------------------------------------------------

def _try(tmp_path: Path, *, entry: dict | None = None, ident: str | None = ID, at: int | None = 900, used: str | None = None,
         serial: str = "SER-A", part: str = "3", ranges=None, run_body: str = "", run_rc: int = 0, result: str = "", env: str = "",
         counters: bool = True, list_text: str | None = None) -> dict:
    d = _pf(tmp_path)
    d.mkdir(parents=True, exist_ok=True)
    key = serial.replace("-", "_")
    if entry is not None:
        (d / f"{key}.json").write_text(json.dumps(entry), encoding="utf-8")
    if ident is not None:
        (d / f"{key}.id").write_text(ident + "\n")
    if at is not None:
        (d / f"{key}.at").write_text(f"{at}\n")
    if used is not None:
        (d / f"{key}.used").write_text(used + "\n")
    lst = tmp_path / "list.json"
    lst.write_text(list_text if list_text is not None else json.dumps({"ranges": [[0, 9]] if ranges is None else ranges}), encoding="utf-8")
    (tmp_path / "nf").mkdir(exist_ok=True)
    if result:
        (tmp_path / "nf" / "result").write_text(result + "\n")
    state = tmp_path / "chunk" / "p3.state"
    stubs = ('date() { echo 1000; }; disk_serial() { [ "$1" = sda ] && echo ' + repr(serial) + '; }; '
             'peerfill_run() { echo "RUN $1 $(cat "$2" | tr "\\n" ,) $(jq -c . "$3") PF_STATE=$PF_STATE" >> "$T/trace"; cp "$3" "$T/run.copy"; '
             + run_body + f' return {run_rc}; }}; '
             + ('_chunk_counters() { echo "COUNTERS $*" >> "$T/trace"; }; ' if counters else ""))
    out = _sh(tmp_path, f"CHUNK_STATE={posix(state)!r}; peerfill_try sda {part} {posix(lst)!r}; echo rc=$?", env, stubs)
    assert out.stdout.strip().splitlines()[-1].startswith("rc="), (out.stdout, out.stderr)
    return {"rc": out.stdout.strip().splitlines()[-1], "trace": _trace(tmp_path), "list": json.loads(lst.read_text()) if lst.read_text().startswith("{") else lst.read_text(),
            "dir": d, "key": key, "log": _log(tmp_path), "stderr": out.stderr, "list_file": lst}


def _names(got: dict) -> list[str]:
    return sorted(p.name for p in got["dir"].iterdir())


def test_one_instruction_is_tried_once_with_the_time_left_and_the_stream_state_and_the_token_is_gone_after(tmp_path):
    got = _try(tmp_path, entry=BASE, at=900, ranges=[[0, 9], [20, 25]])
    assert got["rc"] == "rc=0", got
    state = posix(tmp_path / "chunk" / "p3.state")
    [run] = [t for t in got["trace"] if t.startswith("RUN")]
    assert run.startswith("RUN sda 0-9,20-25, ") and run.endswith(f"PF_STATE={state}"), run
    assert '"until_s":500' in run, run                                                     # 600 seconds, 100 of them gone (1000 - 900)
    assert (got["dir"] / f"{got['key']}.used").read_text() == ID + "\n"
    assert _names(got) == [f"{got['key']}.at", f"{got['key']}.id", f"{got['key']}.list", f"{got['key']}.used"], _names(got)
    assert "COUNTERS 3 sda" in got["trace"]


def test_the_state_the_neighbour_writes_into_is_the_drawers_only_while_it_runs(tmp_path):
    got = _try(tmp_path, entry=BASE, env="CHUNK_STATE=old;", run_body='echo "INSIDE $PF_STATE" >> "$T/trace";')
    assert any(t == f"INSIDE {posix(tmp_path / 'chunk' / 'p3.state')}" for t in got["trace"]), got["trace"]
    assert got["rc"] == "rc=0"


@pytest.mark.parametrize("kw", [{"serial": ""}, {"entry": None}, {"ident": None}, {"ident": ""}])
def test_without_a_serial_an_instruction_or_its_id_nothing_is_tried(tmp_path, kw):
    got = _try(tmp_path, **{"entry": BASE, **kw})
    assert got["rc"] == "rc=0" and not any(t.startswith("RUN") for t in got["trace"]), got["trace"]


def test_an_instruction_already_tried_is_not_tried_again(tmp_path):
    got = _try(tmp_path, entry=BASE, used=ID)
    assert got["rc"] == "rc=0" and got["trace"] == [] and (got["dir"] / f"{got['key']}.json").exists()


def test_an_instruction_for_another_partition_waits_for_its_turn_untouched(tmp_path):
    got = _try(tmp_path, entry={**BASE, "part": 4})
    assert got["rc"] == "rc=0" and got["trace"] == [] and not (got["dir"] / f"{got['key']}.used").exists()
    assert (got["dir"] / f"{got['key']}.json").exists()


@pytest.mark.parametrize("at, ran", [(1000 - 590, True), (1000 - 591, False), (1000 - 700, False)])
def test_ten_seconds_left_is_enough_nine_is_not(tmp_path, at, ran):
    got = _try(tmp_path, entry=BASE, at=at)
    assert any(t.startswith("RUN") for t in got["trace"]) is ran, got["trace"]
    assert got["rc"] == "rc=0"


def test_an_instruction_that_ended_before_the_cloner_got_to_it_is_answered_so_and_its_token_is_gone(tmp_path):
    got = _try(tmp_path, entry=BASE, at=100)
    assert got["rc"] == "rc=0" and not any(t.startswith("RUN") for t in got["trace"])
    assert (tmp_path / "run" / "targets" / "sda" / "pf_result").read_text() == f"{ID} none the instruction ended before this cloner got to it\n"
    assert not (got["dir"] / f"{got['key']}.json").exists()
    assert any("the instruction ended before this cloner got to it -- all of it over HTTP" in line for line in got["log"]), got["log"]


def test_an_instruction_with_no_time_written_is_taken_as_ended(tmp_path):
    got = _try(tmp_path, entry=BASE, at=None)
    assert got["rc"] == "rc=0" and not any(t.startswith("RUN") for t in got["trace"])
    assert (tmp_path / "run" / "targets" / "sda" / "pf_result").exists()


def test_a_missing_list_or_one_that_has_nothing_in_it_is_all_over_http_and_the_token_is_gone(tmp_path):
    for n, lst in enumerate([{"ranges": []}, {"list_text": "not json"}]):
        sub = tmp_path / f"c{n}"
        got = _try(sub, entry=BASE, **lst)
        assert got["rc"] == "rc=0" and not any(t.startswith("RUN") for t in got["trace"]), got["trace"]
        assert any("the instruction or the list was not read -- all of it over HTTP" in line for line in got["log"]), got["log"]
        assert not (got["dir"] / f"{got['key']}.json").exists() and not (got["dir"] / f"{got['key']}.run").exists()


def test_what_the_neighbour_said_is_passed_on_to_the_server_only_when_it_said_something(tmp_path):
    _try(tmp_path, entry=BASE, result=f"{ID} ok served")
    assert (tmp_path / "run" / "targets" / "sda" / "pf_result").read_text() == f"{ID} ok served\n"
    sub = tmp_path / "quiet"
    _try(sub, entry=BASE)
    assert not (sub / "run" / "targets" / "sda" / "pf_result").exists()


def test_a_run_that_could_not_read_its_context_leaves_the_list_as_it_was_and_answers_nothing_more(tmp_path):
    got = _try(tmp_path, entry=BASE, run_body=': > "$2";', run_rc=2)
    assert got["rc"] == "rc=0" and got["list"] == {"ranges": [[0, 9]]}, got
    assert not any(t.startswith("COUNTERS") for t in got["trace"])


def test_a_list_the_neighbour_left_that_is_not_a_list_leaves_the_servers_list_as_it_was(tmp_path):
    got = _try(tmp_path, entry=BASE, run_body='echo garbage > "$2";')
    assert got["rc"] == "rc=0" and got["list"] == {"ranges": [[0, 9]]}
    assert any("the list a neighbour left is not a list -- all of it over HTTP" in line for line in got["log"]), got["log"]


def test_what_the_neighbour_filled_is_taken_off_the_servers_list_and_what_is_left_goes_on_over_http(tmp_path):
    got = _try(tmp_path, entry=BASE, run_body='printf "2-3\\n7-9\\n" > "$2";')
    assert got["rc"] == "rc=0" and got["list"] == {"ranges": [[2, 3], [7, 9]]}, got
    assert not got["list_file"].with_name("list.json.new").exists()


def test_a_neighbour_that_filled_everything_leaves_an_empty_list_and_the_answer_that_nothing_is_left(tmp_path):
    got = _try(tmp_path, entry=BASE, run_body=': > "$2";')
    assert got["rc"] == "rc=1" and got["list"] == {"ranges": []}, got


def test_the_counters_are_asked_for_the_partition_then_the_drawer_and_only_where_the_stream_has_an_index(tmp_path):
    got = _try(tmp_path, entry=BASE)
    assert [t for t in got["trace"] if t.startswith("COUNTERS")] == ["COUNTERS 3 sda"]
    sub = tmp_path / "noidx"
    got = _try(sub, entry=BASE, env="unset CHUNK_IDX;")
    assert not any(t.startswith("COUNTERS") for t in got["trace"]), got["trace"]
