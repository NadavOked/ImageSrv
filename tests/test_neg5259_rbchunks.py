"""#5259 (child of #5179) -- rbchunks.sh: the chunks a read-back found different, as the list the report carries.

rb_bad_list (one partition's differing chunks, bounded), rb_bad_full (the image's list fetched for it), rb_chunks_keep
(what is kept of the verdict) and rb_chunks_json (the two fields of the report). The existing tests run the whole
read-back; this file runs the four functions alone and asks for the exact files and the exact JSON. Mutation survivors
of the existing tests are the reason this file exists: each test below fails on a value when the line it names is
neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from test_agent import BASH, posix

pytestmark = pytest.mark.skipif(shutil.which(BASH) is None and not Path(BASH).exists(), reason="no bash")

LIBS = agent_sources("rbchunks")
H = [f"{k:064x}" for k in range(80)]          # the image's list: chunk k has the hash k


def _sh(tmp_path: Path, body: str, env: str = "", stubs: str = "") -> subprocess.CompletedProcess:
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True, exist_ok=True)
    (tmp_path / "run" / "readback" / "sdb").mkdir(parents=True, exist_ok=True)
    pre = f"export RUN_DIR={posix(tmp_path / 'run')!r} LOG_FILE={posix(tmp_path / 'log')!r}; {env} "
    return subprocess.run([BASH, "-c", pre + 'log() { echo "LOG $*" >> "$LOG_FILE"; }; ' + LIBS + stubs + body],
                          capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=30, check=False)


def _lists(tmp_path: Path, bad: set[int], n: int = 8) -> tuple[Path, Path, Path]:
    """The image's list (a hash a line), the disk's read-back lines (`c <k> <hash>`), and the folder for the results."""
    srv, rb, out = tmp_path / "srv.list", tmp_path / "rb.out", tmp_path / "out"
    out.mkdir(parents=True, exist_ok=True)
    srv.write_text("".join(H[k] + "\n" for k in range(n)))
    rb.write_text("".join(f"c {k} {'f' * 64 if k in bad else H[k]}\n" for k in range(n)))
    return srv, rb, out


def _bad(tmp_path: Path, part: str, bad: set[int], env: str = "", n: int = 8, pre_bad: str | None = None) -> tuple[str, Path]:
    srv, rb, out = _lists(tmp_path, bad, n)
    if pre_bad is not None:
        (out / "bad").write_text(pre_bad)
    res = _sh(tmp_path, f"rb_bad_list {part!r} {posix(srv)!r} {posix(rb)!r} {posix(out)!r}; echo rc=$?", env)
    return res.stdout.strip(), out


# --- rb_bad_list ---------------------------------------------------------------------------------------------------

def test_every_chunk_that_differs_is_named_with_its_partition_and_is_added_to_the_drawers_list(tmp_path):
    rc, out = _bad(tmp_path, "3", {0, 2, 7}, pre_bad="1 4\n")
    assert rc == "rc=0"
    assert (out / "bad.3").read_text() == "3 0\n3 2\n3 7\n"
    assert (out / "bad").read_text() == "1 4\n3 0\n3 2\n3 7\n"


def test_the_list_is_cut_at_the_bound_and_the_default_bound_is_64(tmp_path):
    rc, out = _bad(tmp_path, "3", set(range(70)), n=70)
    assert rc == "rc=0" and len((out / "bad.3").read_text().splitlines()) == 64
    rc, out = _bad(tmp_path / "b", "3", set(range(10)), env="RB_BAD_MAX=3;", n=10)
    assert (out / "bad.3").read_text() == "3 0\n3 1\n3 2\n"


def test_a_partition_where_nothing_differs_leaves_the_others_lines_and_no_file_of_its_own(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "bad.3").write_text("3 1\n")                  # left from an earlier look at this partition
    rc, out = _bad(tmp_path, "3", set(), pre_bad="1 4\n")
    assert rc == "rc=0" and not (out / "bad.3").exists()
    assert (out / "bad").read_text() == "1 4\n"


def test_a_list_that_could_not_be_written_whole_takes_the_drawers_list_away_not_half_of_it(tmp_path):
    rc, out = _bad(tmp_path, "3", {1, 2}, env="RB_BAD_MAX=0;", pre_bad="1 4\n")       # chunks differ, none may be named
    assert rc == "rc=0" and not (out / "bad").exists()


@pytest.mark.parametrize("part", ["", "x", "3x", "-1"])
def test_a_partition_that_is_not_a_number_names_nothing(tmp_path, part):
    rc, out = _bad(tmp_path, part, {1})
    assert rc == "rc=0" and sorted(p.name for p in out.iterdir()) == [], sorted(p.name for p in out.iterdir())


def test_only_c_lines_with_a_chunk_number_are_compared(tmp_path):
    srv, rb, out = _lists(tmp_path, set())
    rb.write_text(f"h 1 {'f' * 64}\nc abc {'f' * 64}\nc 1 {H[1]}\nx\n")
    _sh(tmp_path, f"rb_bad_list 3 {posix(srv)!r} {posix(rb)!r} {posix(out)!r}")
    assert sorted(p.name for p in out.iterdir()) == []


def test_the_first_chunk_of_the_list_is_chunk_zero(tmp_path):
    _, out = _bad(tmp_path, "5", {0})
    assert (out / "bad.5").read_text() == "5 0\n"


# --- rb_bad_full ---------------------------------------------------------------------------------------------------

def _full(tmp_path: Path, bad: set[int], fetch_ok: bool = True) -> tuple[str, Path]:
    srv, rb, out = _lists(tmp_path, bad)
    stub = (f'_rb_fetch() {{ echo "FETCH $*" >> {posix(tmp_path / "calls")!r}; [ {int(fetch_ok)} = 1 ] || return 1; '
            f'cp {posix(srv)!r} "$2"; }}; ')
    (out / "rb.out").write_text(rb.read_text())
    res = _sh(tmp_path, f"rb_bad_full 3 abcd 7 {posix(out)!r}; echo rc=$?", stubs=stub)
    return res.stdout.strip(), out


def test_the_list_that_is_fetched_is_the_one_the_disks_lines_are_compared_with(tmp_path):
    rc, out = _full(tmp_path, {2, 5})
    assert rc == "rc=0" and (out / "bad.3").read_text() == "3 2\n3 5\n"
    assert (tmp_path / "calls").read_text().splitlines() == [f"FETCH 3 {posix(out)}/srv.3 abcd 7"]


def test_a_list_that_did_not_come_down_names_nothing_and_says_so(tmp_path):
    rc, out = _full(tmp_path, {2}, fetch_ok=False)
    assert rc == "rc=0" and not (out / "bad.3").exists() and not (out / "bad").exists()


# --- rb_chunks_keep ------------------------------------------------------------------------------------------------

def _keep(tmp_path: Path, verdict: str, bad: str | None, old: bool = True) -> Path:
    t = tmp_path / "run" / "targets" / "sdb"
    t.mkdir(parents=True, exist_ok=True)
    if old:
        (t / "rb_chunks").write_text("9 9\n")
    if bad is not None:
        (tmp_path / "run" / "readback" / "sdb").mkdir(parents=True, exist_ok=True)
        (tmp_path / "run" / "readback" / "sdb" / "bad").write_text(bad)
    res = _sh(tmp_path, f"rb_chunks_keep sdb {verdict!r}; echo rc=$?")
    assert res.stdout.strip() == "rc=0", (res.stdout, res.stderr)
    return t / "rb_chunks"


@pytest.mark.parametrize("verdict", ["verified|x", "sampled|x"])
def test_a_check_that_passed_leaves_an_empty_list_in_place_of_the_old_one(tmp_path, verdict):
    f = _keep(tmp_path, verdict, "3 1\n")
    assert f.exists() and f.read_text() == ""


def test_a_failed_check_keeps_the_chunks_it_named(tmp_path):
    f = _keep(tmp_path, "failed|x", "3 1\n3 2\n")
    assert f.read_text() == "3 1\n3 2\n"


@pytest.mark.parametrize("bad", [None, ""])
def test_a_failed_check_that_named_nothing_leaves_no_list_not_an_empty_one(tmp_path, bad):
    assert not _keep(tmp_path, "failed|x", bad).exists()


@pytest.mark.parametrize("verdict", ["notrun|x", "failed", "", "other|y"])
def test_any_other_verdict_leaves_no_list_and_the_old_one_is_gone(tmp_path, verdict):
    assert not _keep(tmp_path, verdict, "3 1\n").exists()


# --- rb_chunks_json -------------------------------------------------------------------------------------------------

def _json(tmp_path: Path, text: str | None, env: str = "") -> str:
    t = tmp_path / "run" / "targets" / "sdb"
    t.mkdir(parents=True, exist_ok=True)
    if text is not None:
        (t / "rb_chunks").write_text(text)
    return _sh(tmp_path, "rb_chunks_json sdb; echo", env).stdout.rstrip("\n")


def test_no_list_file_is_no_field_at_all(tmp_path):
    assert _json(tmp_path, None) == ""


def test_an_empty_list_file_is_a_check_that_passed_and_has_an_empty_list_and_no_offset(tmp_path):
    assert _json(tmp_path, "") == ',"readback_failed_chunks":[]'


def test_the_chunks_are_listed_in_the_files_order_and_the_first_bad_offset_is_the_lowest_of_them(tmp_path):
    got = _json(tmp_path, "3 5\n3 2\n", "RB_CHUNK_BYTES=100;")
    assert json.loads("{" + got[1:] + "}") == {"readback_failed_chunks": [{"partition": 3, "chunk_index": 5}, {"partition": 3, "chunk_index": 2}],
                                              "readback_first_bad_offset": {"partition": 3, "offset": 200}}


@pytest.mark.parametrize("lines", [["2 5", "2 3", "3 1", "1 9", "1 7"], ["1 7", "1 9", "2 3", "2 5", "3 1"], ["3 1", "2 5", "1 9", "2 3", "1 7"]])
def test_the_first_bad_one_is_the_lowest_partition_and_in_it_the_lowest_chunk_whatever_the_order(tmp_path, lines):
    d = json.loads("{" + _json(tmp_path, "\n".join(lines) + "\n", "RB_CHUNK_BYTES=1000;")[1:] + "}")
    assert d["readback_first_bad_offset"] == {"partition": 1, "offset": 7000}
    assert [(c["partition"], c["chunk_index"]) for c in d["readback_failed_chunks"]] == [tuple(int(x) for x in ln.split()) for ln in lines]


def test_the_chunk_size_of_the_offset_is_4_mib_unless_the_run_says_other(tmp_path):
    d = json.loads("{" + _json(tmp_path, "0 3\n")[1:] + "}")
    assert d["readback_first_bad_offset"] == {"partition": 0, "offset": 3 * 4194304}


def test_lines_that_are_not_two_numbers_are_left_out_and_a_file_of_nothing_else_is_no_evidence(tmp_path):
    d = json.loads("{" + _json(tmp_path, "x y\n4 2\n4\n")[1:] + "}")
    assert d["readback_failed_chunks"] == [{"partition": 4, "chunk_index": 2}]
    assert _json(tmp_path, "x y\nzz\n") == ""


def test_no_list_file_is_no_field_and_the_function_ends_well(tmp_path):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True, exist_ok=True)
    res = _sh(tmp_path, "rb_chunks_json sdb; echo \"rc=$?\"")
    assert res.stdout == "rc=0\n" and res.stderr == "", (res.stdout, res.stderr)


def test_a_copy_of_the_list_that_failed_half_way_leaves_no_list_at_all(tmp_path):
    t = tmp_path / "run" / "targets" / "sdb"
    t.mkdir(parents=True, exist_ok=True)
    (tmp_path / "run" / "readback" / "sdb").mkdir(parents=True, exist_ok=True)
    (tmp_path / "run" / "readback" / "sdb" / "bad").write_text("3 1\n3 2\n")
    res = _sh(tmp_path, "rb_chunks_keep sdb 'failed|x'; echo \"rc=$?\"", stubs='cp() { printf "3 1" > "$2"; return 1; }; ')
    assert res.stdout.strip() == "rc=0" and not (t / "rb_chunks").exists(), (res.stdout, res.stderr)
