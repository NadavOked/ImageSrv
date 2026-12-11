"""#5259 (child of #5179) -- chunkfeed.sh: the curl that feeds `chunkcast recv --feed`, by the values it writes.

The existing tests (test_chunkfeed_b5, test_peer_range_fill_3497) run a real chunkcast and a real curl; this file runs
the four functions alone, with a curl that only records what it was given, and asks for the exact config, the exact
flags, the files that must be gone and the process that must be ended. Mutation survivors of the existing tests are
the reason this file exists: each test below fails on a value when the line it names is neutralised (negative control:
see the PR body).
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

LIBS = agent_sources("waits", "chunkfeed")
URL = "http://srv/api/v1/images/img_1/files/p3.pcl"


def _idx(tmp_path: Path, n: int = 5) -> Path:
    p = tmp_path / "chunk" / "p3.idx"
    p.parent.mkdir(exist_ok=True)
    p.write_text("HEADER 0 0 0 0 0 0 0 5\n" + "".join(f"{k * 100} 100\n" for k in range(n)), encoding="utf-8")
    return p


def _sh(tmp_path: Path, body: str, env: str = "", stubs: str = "") -> subprocess.CompletedProcess:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    pre = (f"export CHUNK_DIR={posix(chunk)!r} CHUNK_IDX={posix(chunk / 'p3.idx')!r} LOG_FILE={posix(tmp_path / 'log')!r} "
           f"T={posix(tmp_path)!r}; {env} ")
    fake = ('log() { echo "LOG $*" >> "$LOG_FILE"; }; '
            'wait_pid() { echo "WAIT $*" >> "$T/trace"; }; '
            'curl() { echo "CURL $*" >> "$T/trace"; echo $BASHPID > "$T/curl.pid"; cp "$CHUNK_DIR/feed.curl" "$T/curl.conf"; }; ')
    return subprocess.run([BASH, "-c", pre + LIBS + fake + stubs + body], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=60, check=False)


def _log(tmp_path: Path) -> str:
    p = tmp_path / "log"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _trace(tmp_path: Path) -> list[str]:
    p = tmp_path / "trace"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _answer(tmp_path: Path, ranges) -> Path:
    p = tmp_path / "answer.json"
    p.write_text(json.dumps({"fetch_parallel": {"ranges": ranges}}), encoding="utf-8")
    return p


def _start(tmp_path: Path, ranges, *, args: str = "--feed X", env: str = "") -> subprocess.CompletedProcess:
    _idx(tmp_path)
    ans = _answer(tmp_path, ranges)
    return _sh(tmp_path, f"CHUNK_FEED_ARGS={args!r}; chunk_feed_start http://srv img_1 p3.pcl 3 {posix(ans)!r}; echo rc=$?; wait",
               env=env)


# --- chunk_feed_prepare -------------------------------------------------------------------------------------------

def test_the_switch_is_off_by_default_so_only_the_peer_flag_is_left_and_no_fifo_is_made(tmp_path):
    out = _sh(tmp_path, 'CHUNK_FEED_ARGS=stale; chunk_feed_prepare; echo "rc=$? parallel=$CHUNK_PARALLEL args=$CHUNK_FEED_ARGS"',
              stubs='chunk_peer_args() { printf "%s" "--peer-spec P"; }; ')
    assert out.stdout.strip() == "rc=0 parallel=0 args=--peer-spec P", (out.stdout, out.stderr)
    assert not (tmp_path / "chunk" / "feed.fifo").exists()


def test_with_no_peer_flag_and_the_switch_off_the_old_flags_are_gone(tmp_path):
    out = _sh(tmp_path, 'CHUNK_FEED_ARGS=stale; chunk_feed_prepare; echo "args=[$CHUNK_FEED_ARGS]"')
    assert out.stdout.strip() == "args=[]", (out.stdout, out.stderr)


def test_with_the_switch_on_a_fifo_is_made_and_the_feed_flags_follow_the_peer_flag(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    for name in ("feed.fifo", "feed.chunks", "feed.curl"):
        (chunk / name).write_text("left from the last pass")
    d = posix(chunk)
    out = _sh(tmp_path, 'chunk_feed_prepare; echo "args=$CHUNK_FEED_ARGS"; ls -l "$CHUNK_DIR" | cut -c1',
              env="CHUNK_PARALLEL=1;", stubs='chunk_peer_args() { printf "%s" "--peer-spec P"; }; ')
    assert out.stdout.splitlines()[0] == f"args=--peer-spec P --feed {d}/feed.fifo --feed-chunks {d}/feed.chunks", (out.stdout, out.stderr)
    assert (chunk / "feed.fifo").is_fifo()
    assert not (chunk / "feed.chunks").exists() and not (chunk / "feed.curl").exists()


def test_with_the_switch_on_and_no_peer_flag_the_feed_flags_stand_alone(tmp_path):
    d = posix(tmp_path / "chunk")
    out = _sh(tmp_path, 'chunk_feed_prepare; echo "args=[$CHUNK_FEED_ARGS]"', env="CHUNK_PARALLEL=1;")
    assert out.stdout.strip() == f"args=[--feed {d}/feed.fifo --feed-chunks {d}/feed.chunks]", (out.stdout, out.stderr)


def test_a_fifo_that_cannot_be_made_leaves_the_stream_alone_and_says_so(tmp_path):
    out = _sh(tmp_path, 'chunk_feed_prepare; echo "rc=$? args=[$CHUNK_FEED_ARGS]"', env="CHUNK_PARALLEL=1;",
              stubs='chunk_peer_args() { printf "%s" "--peer-spec P"; }; mkfifo() { return 1; }; ')
    assert out.stdout.strip() == "rc=0 args=[--peer-spec P]", (out.stdout, out.stderr)
    assert "HTTP beside the stream: no FIFO -- the stream alone" in _log(tmp_path)


# --- the curl of the last pass: _cfd_stop, through prepare and end ------------------------------------------------

_LIVE = ('sh -c \'trap "echo TERM > $T/marker; exit 0" TERM; while :; do sleep 0.1; done\' & p=$!; sleep 0.3; '
         'echo $p > "$CHUNK_DIR/feed.pid"; ')


def test_the_curl_of_the_last_pass_is_told_to_end_and_waited_for_within_the_helpers_ceiling(tmp_path):
    out = _sh(tmp_path, _LIVE + 'chunk_feed_prepare; echo "pid=$p"; for i in $(seq 40); do [ -f "$T/marker" ] && break; sleep 0.1; done; kill -9 $p 2>/dev/null; true')
    pid = out.stdout.split("pid=")[1].split()[0]
    assert (tmp_path / "marker").exists(), (out.stdout, out.stderr)
    assert _trace(tmp_path) == [f"WAIT {pid} 30 the HTTP feed's curl"], _trace(tmp_path)
    assert not (tmp_path / "chunk" / "feed.pid").exists()


def test_the_ceiling_for_that_wait_is_the_helpers_own(tmp_path):
    out = _sh(tmp_path, _LIVE + 'chunk_feed_prepare; echo "pid=$p"; kill -9 $p 2>/dev/null; true', env="WAIT_HELPER_S=7;")
    pid = out.stdout.split("pid=")[1].split()[0]
    assert _trace(tmp_path) == [f"WAIT {pid} 7 the HTTP feed's curl"], _trace(tmp_path)


@pytest.mark.parametrize("junk", ["abc", "12x", "-1", ""])
def test_a_pid_file_that_holds_no_number_is_removed_and_nobody_is_waited_for(tmp_path, junk):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "feed.pid").write_text(junk + "\n")
    out = _sh(tmp_path, "chunk_feed_prepare; echo rc=$?")
    assert out.stdout.strip() == "rc=0" and not (chunk / "feed.pid").exists(), (out.stdout, out.stderr)
    assert _trace(tmp_path) == []


def test_the_end_of_a_pass_ends_the_curl_logs_what_chunkcast_said_and_clears_the_files(tmp_path):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    for name in ("feed.fifo", "feed.chunks", "feed.curl", "keep.me"):
        (chunk / name).write_text("x")
    (tmp_path / "recv.out").write_text("listening\nfeed 4 1 0\npass ended\n")
    out = _sh(tmp_path, _LIVE + f'chunk_feed_end {posix(tmp_path / "recv.out")!r}; echo "rc=$? pid=$p"; for i in $(seq 40); do [ -f "$T/marker" ] && break; sleep 0.1; done; kill -9 $p 2>/dev/null; true')
    assert "rc=0" in out.stdout, (out.stdout, out.stderr)
    assert (tmp_path / "marker").exists() and not (chunk / "feed.pid").exists()
    assert sorted(x.name for x in chunk.iterdir()) == ["keep.me"]
    assert "HTTP beside the stream: chunkcast said 'feed 4 1 0'" in _log(tmp_path)


def test_a_pass_without_a_feed_line_says_nothing_of_the_feed(tmp_path):
    (tmp_path / "recv.out").write_text("listening\npass ended\n")
    out = _sh(tmp_path, f'chunk_feed_end {posix(tmp_path / "recv.out")!r}; echo rc=$?')
    assert out.stdout.strip() == "rc=0"
    assert "chunkcast said" not in _log(tmp_path)


# --- chunk_feed_start ---------------------------------------------------------------------------------------------

def test_two_ranges_become_one_curl_config_with_the_byte_range_of_each_and_the_defaults_of_the_waits(tmp_path):
    out = _start(tmp_path, [[0, 1], [3, 4]], env="HTTP_TIMEOUT=10;")      # waits.sh gives the stall 120; common.sh the timeout 10
    assert out.stdout.strip() == "rc=0", (out.stdout, out.stderr)
    block = ('url = "' + URL + '"\nrange = "{r}"\nfail\nspeed-limit = 1\nspeed-time = 120\nconnect-timeout = 10\n')
    assert (tmp_path / "curl.conf").read_text() == block.format(r="0-199") + "next\n" + block.format(r="300-499")
    assert (tmp_path / "chunk" / "feed.chunks").read_text().strip() == "0-1,3-4"
    assert not (tmp_path / "chunk" / "feed.chunks.new").exists()
    assert _trace(tmp_path) == [f"CURL -sS --fail-early -K {posix(tmp_path / 'chunk')}/feed.curl"], _trace(tmp_path)
    assert (tmp_path / "chunk" / "feed.pid").read_text().strip() == (tmp_path / "curl.pid").read_text().strip()
    assert "partition 3: HTTP beside the stream -- 2 ranges, one curl, into the same writers" in _log(tmp_path)


def test_one_range_ends_without_a_next(tmp_path):
    _start(tmp_path, [[2, 2]])
    conf = (tmp_path / "curl.conf").read_text()
    assert conf.count("url = ") == 1 and "next" not in conf and 'range = "200-299"' in conf, conf


def test_the_stall_and_connect_waits_come_from_the_agents_own_settings(tmp_path):
    _start(tmp_path, [[0, 0]], env="WAIT_STREAM_STALL_S=33; HTTP_TIMEOUT=4;")
    conf = (tmp_path / "curl.conf").read_text()
    assert "speed-time = 33\n" in conf and "connect-timeout = 4\n" in conf, conf


def test_a_tls_agent_repeats_its_trust_after_every_next(tmp_path):
    _start(tmp_path, [[0, 1], [3, 4]], env="export TLS_CONNECT=srv:443:127.0.0.1:9 TLS_CA=/ca.pem CURL_HOME=/chome;")
    conf = (tmp_path / "curl.conf").read_text()
    tls = 'cacert = "/ca.pem"\ncapath = "/chome"\nconnect-to = "srv:443:127.0.0.1:9"\nproto-redir = "=https"\n'
    assert conf.count(tls) == 1 and conf.index("next\n" + tls + "url = ") > 0, conf
    assert conf.endswith("connect-timeout = 10\n"), conf       # nothing after the last block


def test_without_the_switch_flags_nothing_is_started_even_when_the_server_said_ranges(tmp_path):
    out = _start(tmp_path, [[0, 1]], args="")
    assert out.stdout.strip() == "rc=0" and _trace(tmp_path) == []
    assert not (tmp_path / "chunk" / "feed.curl").exists() and not (tmp_path / "chunk" / "feed.chunks").exists()


@pytest.mark.parametrize("ranges", [[], "0-1", {"a": 1}, None])
def test_an_answer_whose_ranges_are_not_a_list_with_something_in_it_is_not_said_at_all(tmp_path, ranges):
    out = _start(tmp_path, ranges)
    assert out.stdout.strip() == "rc=0" and _trace(tmp_path) == []
    assert _log(tmp_path) == "", _log(tmp_path)       # the server did not say: no complaint, the stream alone


@pytest.mark.parametrize("ranges", [[[0, 1.5]], [[0, 1], ["a", 2]], [[0, "x"]]])
def test_ranges_that_are_not_whole_numbers_are_not_read_and_nothing_starts(tmp_path, ranges):
    out = _start(tmp_path, ranges)
    assert out.stdout.strip() == "rc=0" and _trace(tmp_path) == []
    assert "the server's ranges were not read -- the stream alone" in _log(tmp_path)
    assert not (tmp_path / "chunk" / "feed.chunks.new").exists() and not (tmp_path / "chunk" / "feed.chunks").exists()


@pytest.mark.parametrize("ranges", [[[0, 3], [2, 3]], [[0, 1], [3, 9]], [[7, 8]]])
def test_a_range_that_overlaps_or_is_not_in_the_index_starts_nothing_and_leaves_no_file(tmp_path, ranges):
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    (chunk / "feed.curl").write_text("the last pass's")
    out = _start(tmp_path, ranges)
    assert out.stdout.strip() == "rc=0" and _trace(tmp_path) == []
    assert "a range of the server's answer is not in the index (or not ascending)" in _log(tmp_path)
    assert sorted(p.name for p in chunk.iterdir()) == ["p3.idx"], sorted(p.name for p in chunk.iterdir())
