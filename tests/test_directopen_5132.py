"""#5132 (part of #5006, part D): the source's shell side of an index that grows in segments (`agent/lib/capture/directopen.sh`).

`direct_open_stream` opens the stream on the server with the header the cut named; `direct_open_upload` puts every segment
in order and keeps the server's answer as `ack.<n>` -- the sender's licence (condition 4): an ack file exists only when the
server answered 2xx with ok:true. The room stubs `curl` with a shell function, so the real functions run and nothing
touches a network.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

import json
import subprocess
from pathlib import Path

from agentlib import agent_libs
from native import requires_native
from sizelimit import MAX_LINES, count_lines

ROOT = Path(__file__).resolve().parents[1]

PRELUDE = r'''
RUN_DIR="$1"; LOG_FILE="$1/log"; HTTP_TIMEOUT=5; HTTP_RETRIES=0; SERVER=http://s; TASK_TOKEN=tok_secret
DIRECT_OPEN_POLL_S=0.05; DIRECT_OPEN_WAIT_S=40
. agent/lib/capture/directopen.sh
log() { :; }
sleep() { command sleep 0.05; }
curl() {   # the server: records the URL, the headers and the body; REFUSE=<suffix> answers 22, BAD=<suffix> says ok:false
    for _a; do _last=$_a; case "$_a" in @*) _body=${_a#@} ;; esac; done
    printf '%s\n' "$*" >> "$RUN_DIR/curl.log"
    cp "$_body" "$RUN_DIR/put.$(printf '%s' "$_last" | tr '/:' '__')"
    case "$_last" in *"$REFUSE") [ -z "$REFUSE" ] || return 22 ;; esac
    case "$_last" in *"$BAD") [ -z "$BAD" ] || { echo '{"ok":false}'; return 0; } ;; esac
    echo '{"ok":true,"status":"new","segments_ready":1}'
}
'''

HEADER = "partclone,4194304,6,6,0123456789abcdef,8388608,2,0"


def _sh(tmp: Path, body: str, timeout: int = 60, env: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", env + PRELUDE + body, "sh", tmp.as_posix()], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, cwd=ROOT)


def _dir(tmp: Path, segs: int = 0, *, header: str | None = HEADER, index: bool = False, ended: bool = False) -> Path:
    d = tmp / "d"
    d.mkdir()
    if header is not None:
        (d / "header").write_text(header + "\n")
    for n in range(segs):
        (d / f"seg.{n}").write_text(f"{n} {n} 00000000000000{n}0 {'a' * 64}\n")
    if index:
        (d / "index").write_text("IMAGESRV-IDX\n")
    if ended:
        (tmp / "ended").write_text("")
    return d


def _put(tmp: Path, url_tail: str) -> str:
    return (tmp / f"put.http___s_api_v1_direct_tsk_1_{url_tail}").read_text()


def test_directopen_stays_below_the_warning_line():
    assert count_lines(ROOT / "agent/lib/capture/directopen.sh") < MAX_LINES - 20


@requires_native("sh")
def test_the_header_is_the_json_the_server_takes_and_file_zbytes_is_0(tmp_path):
    d = _dir(tmp_path)
    out = _sh(tmp_path, 'direct_open_header_json "$RUN_DIR/d/header"; echo "rc=$?"')
    assert out.stdout.endswith("rc=0\n"), out
    assert json.loads(out.stdout.rsplit("rc=", 1)[0]) == {
        "kind": "partclone", "chunk_bytes": 4194304, "head_bytes": 6, "head_zbytes": 6, "head_xxh64": "0123456789abcdef",
        "data_bytes": 8388608, "chunks": 2, "file_zbytes": 0}
    assert d.exists()


@requires_native("sh")
def test_a_header_that_is_not_a_header_is_nothing(tmp_path):
    for n, bad in enumerate((HEADER[:-1] + "9",                      # file_zbytes is not 0: the server derives it, never takes it
                             HEADER.replace("partclone", "ntfs"),
                             HEADER + ",1",                          # nine fields
                             HEADER.replace("4194304,6", "4194304,x"),
                             HEADER.replace("0123456789abcdef", "0123456789ABCDEG"))):
        sub = tmp_path / str(n)
        sub.mkdir()
        _dir(sub, header=bad)
        out = _sh(sub, 'direct_open_header_json "$RUN_DIR/d/header"; echo "rc=$?"')
        assert out.stdout == "rc=1\n", (bad, out)


@requires_native("sh")
def test_the_stream_is_opened_with_the_header_and_the_tasks_token(tmp_path):
    _dir(tmp_path)
    out = _sh(tmp_path, 'direct_open_stream tsk_1 3 "$RUN_DIR/d"; echo "rc=$?"')
    assert out.stdout.endswith("rc=0\n"), out
    assert json.loads(_put(tmp_path, "segments_3"))["file_zbytes"] == 0
    called = (tmp_path / "curl.log").read_text()
    assert "-X PUT" in called and "Content-Type: application/json" in called and "X-Imagesrv-Task-Token: tok_secret" in called


@requires_native("sh")
def test_a_server_that_refuses_the_open_or_a_cut_that_wrote_no_header_is_a_failure_by_name(tmp_path):
    _dir(tmp_path)
    out = _sh(tmp_path, 'REFUSE=segments/3; direct_open_stream tsk_1 3 "$RUN_DIR/d"; echo "rc=$? $DOPEN_WHY"')
    assert "rc=1" in out.stdout and "לא פתח" in out.stdout, out
    sub = tmp_path / "b"
    sub.mkdir()
    _dir(sub, header=None, ended=True)
    (sub / "d" / "ended").write_text("")
    out = _sh(sub, 'direct_open_stream tsk_1 3 "$RUN_DIR/d"; echo "rc=$? $DOPEN_WHY"')
    assert "rc=1" in out.stdout and "לא כתב כותרת" in out.stdout, out
    assert not (sub / "curl.log").exists()


@requires_native("sh")
def test_every_segment_is_put_in_order_and_its_ack_is_the_servers_answer(tmp_path):
    d = _dir(tmp_path, 3, index=True, ended=True)
    out = _sh(tmp_path, 'direct_open_upload tsk_1 3 "$RUN_DIR/d" "$RUN_DIR/ended"; echo "rc=$?"')
    assert out.stdout.endswith("rc=0\n"), out
    puts = [line.split()[-1].rsplit("/", 1)[1] for line in (tmp_path / "curl.log").read_text().splitlines()]
    assert puts == ["0", "1", "2"]
    for n in range(3):
        assert (d / f"seg.{n}").read_text() == _put(tmp_path, f"segments_3_{n}")          # the bytes of the file, as they are
        assert json.loads((d / f"ack.{n}").read_text())["ok"] is True
    assert not list(d.glob("*.part"))


@requires_native("sh")
def test_a_segment_the_server_refused_has_no_ack_and_nothing_after_it_is_put(tmp_path):
    d = _dir(tmp_path, 3, index=True, ended=True)
    out = _sh(tmp_path, 'REFUSE=segments/3/1; direct_open_upload tsk_1 3 "$RUN_DIR/d" "$RUN_DIR/ended"; echo "rc=$? $DOPEN_WHY"')
    assert "rc=1" in out.stdout and "קטע האינדקס 1" in out.stdout, out
    assert (d / "ack.0").exists() and not (d / "ack.1").exists() and not (d / "ack.1.part").exists()
    assert not (d / "ack.2").exists() and len((tmp_path / "curl.log").read_text().splitlines()) == 2


@requires_native("sh")
def test_a_2xx_that_does_not_say_ok_is_not_an_ack(tmp_path):
    d = _dir(tmp_path, 2, index=True, ended=True)
    out = _sh(tmp_path, 'BAD=segments/3/0; direct_open_upload tsk_1 3 "$RUN_DIR/d" "$RUN_DIR/ended"; echo "rc=$?"')
    assert "rc=1" in out.stdout, out
    assert not (d / "ack.0").exists()


@requires_native("sh")
def test_a_cut_that_ended_without_the_whole_index_is_not_a_complete_upload(tmp_path):
    d = _dir(tmp_path, 1, ended=True)
    out = _sh(tmp_path, 'direct_open_upload tsk_1 3 "$RUN_DIR/d" "$RUN_DIR/ended"; echo "rc=$? $DOPEN_WHY"')
    assert "rc=1" in out.stdout and "בלי אינדקס שלם" in out.stdout, out
    assert (d / "ack.0").exists()               # what was whole was put; the verdict is still a failure


@requires_native("sh")
def test_segments_that_come_while_the_upload_runs_are_put_as_they_come(tmp_path):
    """The reason for the mode: the upload starts with one segment, and the rest arrive later. The upload waits, puts each one
    when it appears, and ends only after the cut says it ended and the index is there."""
    d = _dir(tmp_path, 1)
    script = '''
direct_open_upload tsk_1 3 "$RUN_DIR/d" "$RUN_DIR/ended" & up=$!
command sleep 0.4; [ ! -e "$RUN_DIR/d/ack.1" ] || echo "ack of a segment that was not there"
printf '1 1 0000000000000010 %s\\n' "$(printf 'b%.0s' $(seq 64))" > "$RUN_DIR/d/seg.1"
command sleep 0.4; kill -0 "$up" 2>/dev/null && echo "still waiting for the end"
: > "$RUN_DIR/d/index"; : > "$RUN_DIR/ended"
wait "$up"; echo "rc=$?"
'''
    out = _sh(tmp_path, script)
    assert out.stdout.endswith("rc=0\n") and "still waiting for the end" in out.stdout and "not there" not in out.stdout, out
    assert (d / "ack.0").exists() and (d / "ack.1").exists()


def test_the_agent_sources_it():
    """A library the agent does not source is an error of the room (agentlib), as it would be a missing function on a machine."""
    assert agent_libs("directopen") == ["directopen"]
