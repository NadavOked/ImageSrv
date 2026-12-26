"""#3124 (touch map, chunk engine): two points of `chunk_partition_drawers` / `_chunk_run` that decided without saying how.

* B-NET-15: the download of a partclone partition's map (the head of the image file) said only "not downloaded".
  Now the log carries curl's exit code, the bytes that came and the seconds, on success and on failure, and the
  failure names curl's code.
* B-TIM-05: the SIGTERM that stops the receiver when the round is closed (or no stream is coming) was sent without a
  word. Now the log says it once, with the reason, however many seconds the receiver takes to go.

The harness is test_chunkrecv_2533.py's (the real shell, the fake `chunkcast`, `curl` and server).

* B-NET-16: how long the receiver took to say it listens (the socket bound, the group joined) was in no log: a slow
  start looked like a quick one. Now the log says "said it listens after N s" -- and only for a receiver that said it.

Negative control: `agent/lib/restore/chunkrecv.sh` back to the base -- the log lines are gone and the failure
message has no curl code.
"""

from __future__ import annotations

import test_chunkrecv_2533 as R

pytestmark = R.pytestmark

HEAD_BYTES = 4096
#: a partclone image: its map (the head) is fetched first. Field 3 = the type, field 6 = the head's size
PARTCLONE = R.INDEX.replace("IMAGESRV-IDX 2 raw 4194304 0 0 ", f"IMAGESRV-IDX 2 partclone 4194304 0 {HEAD_BYTES} ")
REAL = "REAL_SLEEP=1 "


def _extra(tmp_path, body: str) -> str:
    path = tmp_path / "extra.sh"
    path.write_text(body, encoding="utf-8", newline="\n")
    return f"HARNESS_EXTRA={R.posix(path)!r} "


def _head_run(tmp_path, monkeypatch, curl_rc: int) -> dict:
    assert PARTCLONE != R.INDEX, "the index header changed: the partclone variant did not take"
    monkeypatch.setattr(R, "INDEX", PARTCLONE)
    # the head's curl: HEAD_BYTES bytes, or curl's own exit code (22 = the server answered with an error)
    extra = _extra(tmp_path, f'curl() {{ trace "curl $*"; [ {curl_rc} = 0 ] || return {curl_rc}; head -c {HEAD_BYTES} /dev/zero; }}\n')
    return R._run(tmp_path, [R.RECEIVE1, R.DONE], env=REAL + extra)


def test_the_partition_map_download_says_curls_code_the_bytes_and_the_seconds(tmp_path, monkeypatch):
    got = _head_run(tmp_path, monkeypatch, 0)
    assert got["trace"][-1] == "rc=0", got
    assert f"partition 3: partition map curl rc=0, {HEAD_BYTES} of {HEAD_BYTES} bytes, " in got["log"], got["log"]


def test_a_partition_map_that_did_not_come_fails_by_name_with_curls_code(tmp_path, monkeypatch):
    got = _head_run(tmp_path, monkeypatch, 22)
    assert got["trace"][-1] == "rc=1", got
    assert "partition 3: partition map curl rc=22, 0 of " in got["log"], got["log"]
    fails = [t for t in got["trace"] if t.startswith("FAIL sda")]
    assert fails and "(curl rc=22)" in fails[0], got["trace"]
    assert not [t for t in got["trace"] if t.startswith("chunkcast recv")], "a receiver was started without the map"


# A receiver that ignores SIGTERM (a writer held by a disk): the loop sends it once a second until its own ceiling.
STUBBORN = r'''
chunkcast() {
    trace "chunkcast $*"
    case "$1" in recv) echo listening; echo stream; : > "$RUN_DIR/closed"; trap ':' TERM
                       while :; do command sleep 0.2; done ;; esac
}
'''


def test_the_sigterm_that_stops_the_receiver_is_said_once_with_why(tmp_path):
    got = R._run(tmp_path, [R.RECEIVE1, R.DONE], env=REAL + "TEST_START_CEILING=1 " + _extra(tmp_path, STUBBORN))
    said = [line for line in got["log"].splitlines() if "SIGTERM to the receiver" in line]
    assert len(said) == 1, got["log"]                      # the loop sends the signal every second, and says it once
    assert "the round is closed" in said[0] and "pid " in said[0], said
    assert "פג הזמן" in got["log"], got["log"]             # the receiver ignored it: the ceiling is what ended it, as before


# A receiver that obeys SIGTERM, but flushes for about two seconds first (chunkcast "flushes, writes its state and says stopped").
# The loop sends the signal every second: the handler ignores the repeats, as chunkcast's flag does, or each repeat would restart the flush.
SLOW_FLUSH = r'''
chunkcast() {
    trace "chunkcast $*"
    case "$1" in recv) echo listening; echo stream; : > "$RUN_DIR/closed"; trap 'trap "" TERM; command sleep 2.2; exit 6' TERM
                       while :; do command sleep 0.2; done ;; esac
}
'''


def test_how_long_the_receiver_took_to_go_after_the_sigterm_is_in_the_log(tmp_path):
    got = R._run(tmp_path, [R.RECEIVE1, R.DONE], env=REAL + "TEST_START_CEILING=30 " + _extra(tmp_path, SLOW_FLUSH))
    said = [line for line in got["log"].splitlines() if "the receiver ended" in line]
    assert len(said) == 1, got["log"]
    seconds = int(said[0].split("the receiver ended ")[1].split(" s after")[0])
    assert 2 <= seconds <= 8, said                        # the 2.2 s the fake flushed; a clock that was not read would say 0
    assert said[0].rstrip().endswith("after the SIGTERM"), said


# B-NET-16 (#3124): a receiver that takes about two seconds to say it listens (the fake's own `chunkcast`, wrapped).
SLOW_LISTEN = r'''
eval "$(declare -f chunkcast | sed '1s/^chunkcast/_chunkcast_orig/')"
chunkcast() { case "$1" in recv) command sleep 2.2 ;; esac; _chunkcast_orig "$@"; }
'''


def test_how_long_the_receiver_took_to_say_it_listens_is_in_the_log(tmp_path):
    got = R._run(tmp_path, [R.RECEIVE1, R.DONE], env=REAL + _extra(tmp_path, SLOW_LISTEN))
    said = [line for line in got["log"].splitlines() if "chunkcast recv said it listens after" in line]
    assert len(said) == 1, got["log"]
    seconds = int(said[0].split("said it listens after ")[1].split(" s")[0])
    assert seconds >= 2, said                                   # the 2.2 s the fake took; a clock that was not read would say 0
    assert "(pass 1)" in said[0] and "partition 3:" in said[0], said


def test_a_receiver_that_never_said_it_listens_has_no_listening_time(tmp_path):
    got = R._run(tmp_path, [R.RECEIVE1, R.DONE], env=REAL + "RECV_MUTE=1 TEST_START_CEILING=1 ")
    assert "never said it listens" in got["log"], got["log"]    # the harness did what the test says it did
    assert "said it listens after" not in got["log"], got["log"]
