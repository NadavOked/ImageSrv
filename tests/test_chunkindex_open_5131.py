"""#5131 (part of #5006, part C): the receiver's shell side of an index that grows in segments (`agent/lib/restore/chunkindex.sh`).

`chunk_segments_pull` takes each segment ONCE, in order, as `segments_ready` says, into `seg.<n>` (the one local copy that
chunkcast reads the rows from and chains: condition 2). `chunk_index_open` builds the arguments of `chunkcast recv --open` from the
header the server gave over HTTPS, and fails the drawers by name when it cannot. The room stubs `http_get` with files, so the real
functions run; nothing here touches a network or a disk.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

import json
import subprocess
from pathlib import Path

from native import requires_native
from sizelimit import MAX_LINES, count_lines

ROOT = Path(__file__).resolve().parents[1]

PRELUDE = r'''
RUN_DIR="$1"; LOG_FILE="$1/log"; CHUNK_DIR="$1/chunk"; mkdir -p "$CHUNK_DIR"; HTTP_TIMEOUT=5; FAKE="$1/fake"
. agent/lib/restore/chunkindex.sh
log() { :; }
round_closed() { [ -e "$RUN_DIR/closed" ]; }
_fail_alive() { printf 'failed %s|%s\n' "$1" "$2"; }
http_get() {   # the server, in files: .../segments/3 is the state, .../segments/3/<n> a segment
    echo "$1" >> "$RUN_DIR/gets"
    case "$1" in */segments/3/*) cat "$FAKE/seg.${1##*/}" ;; */segments/3) cat "$FAKE/state.json" ;; *) return 22 ;; esac
}
sleep() { command sleep 0.05; }
'''


def _fake(tmp: Path, state: dict, segs: dict[int, bytes]) -> None:
    (tmp / "fake").mkdir(exist_ok=True)
    (tmp / "fake/state.json").write_text(json.dumps(state))
    for n, raw in segs.items():
        (tmp / f"fake/seg.{n}").write_bytes(raw)


def _sh(tmp: Path, body: str, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", PRELUDE + body, "sh", tmp.as_posix()], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, cwd=ROOT)


HEADER = {"kind": "raw", "chunk_bytes": 4194304, "head_bytes": 0, "head_zbytes": 0, "head_xxh64": "-", "data_bytes": 4194304,
          "chunks": 1, "file_zbytes": 0}


def test_chunkindex_stays_below_the_warning_line():
    assert count_lines(ROOT / "agent/lib/restore/chunkindex.sh") < MAX_LINES - 20


@requires_native("sh", "jq")
def test_every_segment_is_taken_once_in_order_and_whole(tmp_path):
    _fake(tmp_path, {"ok": True, "segments_ready": 2, "sealed": True, "failed": None}, {0: b"row0\nrow1\n", 1: b"row2\n"})
    (tmp_path / "d").mkdir()
    out = _sh(tmp_path, 'chunk_segments_pull http://s/api/v1/images/live_x/segments/3 "$RUN_DIR/d"; echo "rc=$?"')
    assert "rc=0" in out.stdout, out
    assert (tmp_path / "d/seg.0").read_bytes() == b"row0\nrow1\n" and (tmp_path / "d/seg.1").read_bytes() == b"row2\n"
    assert not list((tmp_path / "d").glob("*.part")), "a segment is whole or not there"
    gets = (tmp_path / "gets").read_text().split()
    assert [g.rsplit("/", 1)[1] for g in gets if g.count("/segments/3/")] == ["0", "1"], gets      # once each, in order


@requires_native("sh", "jq")
def test_a_stream_the_server_says_failed_ends_the_pull_with_its_reason(tmp_path):
    _fake(tmp_path, {"ok": True, "segments_ready": 1, "sealed": False, "failed": "segment 1 came again with other bytes"}, {0: b"r\n"})
    (tmp_path / "d").mkdir()
    out = _sh(tmp_path, 'chunk_segments_pull http://s/api/v1/images/live_x/segments/3 "$RUN_DIR/d"; echo "rc=$?"')
    assert "rc=1" in out.stdout, out
    assert "other bytes" in (tmp_path / "d/failed").read_text()
    assert not (tmp_path / "d/seg.0").exists(), "a failed stream is not pulled"


@requires_native("sh", "jq")
def test_a_pull_that_is_told_to_stop_stops(tmp_path):
    _fake(tmp_path, {"ok": True, "segments_ready": 0, "sealed": False, "failed": None}, {})
    (tmp_path / "d").mkdir()
    (tmp_path / "d/stop").write_text("")
    out = _sh(tmp_path, 'chunk_segments_pull http://s/api/v1/images/live_x/segments/3 "$RUN_DIR/d"; echo "rc=$?"', timeout=10)
    assert "rc=0" in out.stdout, out


_OPEN = r'''
CHUNK_OPEN=1; HTTP_TIMEOUT=5; CHUNK_SEG_POLL_S=1; CHUNK_OPEN_WAIT_S=${WAIT:-3}
chunk_segments_pull() { echo "pull $1 $2" >> "$RUN_DIR/pulls"; }
chunk_index_get http://s img_live 3 file manifest diskA diskB; echo "rc=$?"; echo "args=$CHUNK_IMAGE_ARGS"; echo "n=$CHUNK_OPEN_CHUNKS"
wait
'''


@requires_native("sh", "jq")
def test_the_header_the_server_gave_builds_the_open_arguments_and_starts_the_pull(tmp_path):
    _fake(tmp_path, {"ok": True, "segments_ready": 0, "sealed": False, "failed": None, "header": HEADER}, {})
    out = _sh(tmp_path, _OPEN).stdout
    d = f"{tmp_path.as_posix()}/chunk/p3.seg"
    assert "rc=0" in out
    assert f"args=--open {d} --open-image img_live --open-header raw,4194304,0,0,-,4194304,1,0 --raw" in out, out
    assert "n=1" in out
    assert (tmp_path / "pulls").read_text().split() == ["pull", "http://s/api/v1/images/img_live/segments/3", d]
    assert (tmp_path / "chunk/p3.args").exists(), "a drawer that comes back completes the partition with them"


@requires_native("sh", "jq")
def test_a_header_that_does_not_open_with_file_zbytes_0_fails_the_drawers_by_name(tmp_path):
    _fake(tmp_path, {"ok": True, "segments_ready": 0, "sealed": False, "failed": None, "header": {**HEADER, "file_zbytes": 7}}, {})
    out = _sh(tmp_path, _OPEN).stdout
    assert "rc=1" in out and "failed diskA diskB|מחיצה 3: כותרת האינדקס הפתוח אינה תקינה" in out, out
    assert not (tmp_path / "pulls").exists(), "nothing is pulled for a header that is refused"


@requires_native("sh", "jq")
def test_a_stream_nobody_opened_fails_the_drawers_by_name_after_the_ceiling(tmp_path):
    out = _sh(tmp_path, 'http_get() { return 22; }\n' + _OPEN.replace("${WAIT:-3}", "1"), timeout=20).stdout
    assert "rc=1" in out and "failed diskA diskB|מחיצה 3: המקור לא פתח זרם אינדקס" in out, out


_SENSE = r'''
RUN_DIR="$1"; LOG_FILE="$1/log"; CHUNK_SESSION=ses_1; mkdir -p "$1/senses"
. agent/lib/restore/rxsense.sh
log() { :; }
ONE='rxstats pkts=10 foreign=0 stray=- bad_pkt=0 dup=0 evicted=0 busy=0 bad_chunk=0 good=3 skipped=0 conflict=0 version=0'
printf 'listening\n%s ahead=4\npass ended\n' "$ONE" > "$1/p1.out"
printf 'listening\n%s ahead=5\npass ended\n' "$ONE" > "$1/p2.out"
printf 'listening\n%s\npass ended\n' "$ONE" > "$1/p3.out"
rx_sense_pass "$1/p1.out"; rx_sense_pass "$1/p2.out"; echo "open=$(ss_rx_json "$RUN_DIR/senses/ses_1")"
rx_sense_pass "$1/p3.out"; echo "plain=$(ss_rx_json "$RUN_DIR/senses/ses_1")"
'''


@requires_native("sh")
def test_ahead_is_summed_over_the_passes_that_said_it_and_not_said_is_null_not_zero(tmp_path):
    out = subprocess.run(["sh", "-c", _SENSE, "sh", tmp_path.as_posix()], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         timeout=20, cwd=ROOT).stdout.splitlines()
    got = dict(line.split("=", 1) for line in out if "=" in line)
    assert json.loads(got["open"])["ahead"] == 9, got
    assert json.loads(got["plain"])["ahead"] is None, "a pass that did not say `ahead` is not a pass with none"


@requires_native("sh")
def test_a_refused_open_index_is_exit_9_and_has_its_own_sentence(tmp_path):
    (tmp_path / "out").write_text("open rows=1 chunks=3 segments=1 chain=- chunk_b3=- file_zbytes=-\npass index-refused\n")
    script = '. agent/lib/restore/chunkrc.sh; CHUNK_OUT="$1"; _chunk_word_rc; echo "rc=$?"; _chunk_rc_why 9'
    out = subprocess.run(["sh", "-c", script, "sh", (tmp_path / "out").as_posix()], stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, timeout=20, cwd=ROOT).stdout
    assert "rc=9" in out and "האינדקס שגדל בקטעים נפסל" in out and "(rc=9)" in out, out
