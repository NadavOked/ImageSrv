"""#3124 (touch map, chunk engine): two points of `chunk_partition_drawers` / `_chunk_run` that decided without saying how.

* B-NET-15: the download of a partclone partition's map (the head of the image file) said only "not downloaded".
  Now the log carries curl's exit code, the bytes that came and the seconds, on success and on failure, and the
  failure names curl's code.
* B-TIM-05: the SIGTERM that stops the receiver when the round is closed (or no stream is coming) was sent without a
  word. Now the log says it once, with the reason, however many seconds the receiver takes to go.

The harness is test_chunkrecv_2533.py's (the real shell, the fake `chunkcast`, `curl` and server).

Negative control: `agent/lib/restore/chunkrecv.sh` back to the base -- the three log lines are gone and the failure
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
