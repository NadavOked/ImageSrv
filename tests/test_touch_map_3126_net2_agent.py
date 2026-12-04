"""#3126 (part of) -- the agent's HTTP helpers are measured: B-NET-08, B-NET-10, B-NET-19, B-NET-20 (and B-NET-11).

``common.sh`` writes one ``touch <ID>: rc=<n> ms=<n> http=<code> down=<bytes> up=<bytes> bps=<n>`` line per HTTP call
(``http_post_json`` once per 30 s while it works -- the progress loop sends every 2 s -- and every failure). The numbers
come out of curl's ``-w`` into a file, so a body on stdout and the rc are exactly what they were.

The curl here is a stub that does what the real one does with ``-w '%output{FILE}...'``: it writes the numbers to FILE.
"""

from __future__ import annotations

import re

import pytest

from native import requires_native
from test_agent import BASH
from test_touch_map_wave2_agent import Room

pytestmark = requires_native(("bash", BASH))

#: a curl that answers: body on stdout, and the -w numbers to the file the format names
CURL = r"""fmt=; while [ $# -gt 0 ]; do [ "$1" = -w ] && fmt=$2; shift; done
out=${fmt#*%output\{}; out=${out%%\}*}
[ -n "$out" ] && printf '%s\n' "$NUMBERS" > "$out"
printf '%s' "${BODY-BODY}"
exit ${RC:-0}"""


@pytest.fixture()
def room(tmp_path):
    r = Room(tmp_path)
    r.stub("curl", CURL)
    return r


def ran(proc):
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_a_get_says_its_ms_code_and_bytes_and_the_body_and_rc_are_unchanged(room):
    out = ran(room.sh('http_get http://s/x; echo " rc=$?"', env='NUMBERS="200 1234 0 5678"'))
    assert out.strip() == "BODY rc=0"
    line = room.one("B-NET-08.get")
    assert re.search(r"rc=0 ms=\d+ http=200 down=1234 up=0 bps=5678", line), line


def test_a_get_that_curl_refused_keeps_its_rc_and_says_the_code_that_came_back(room):
    out = ran(room.sh('http_get http://s/x; echo " rc=$?"', env='NUMBERS="404 0 0 0" RC=22 BODY='))
    assert out.strip() == "rc=22"
    line = room.one("B-NET-08.get")
    assert "rc=22" in line and "http=404" in line, line


def test_a_curl_that_never_ran_is_http_none_and_unknown_bytes_not_zero(room):
    room.stub("curl", "exit 7")
    out = ran(room.sh('http_get http://s/x; echo "rc=$?"'))
    assert out.strip() == "rc=7"
    line = room.one("B-NET-08.get")
    assert "rc=7" in line and "http=none down=unknown up=unknown bps=unknown" in line, line


def test_a_stream_says_the_bytes_it_moved_and_its_speed(room):
    out = ran(room.sh('http_get_stream http://s/p1 | wc -c; http_get_stream http://s/p1 > /dev/null; echo rc=$?',
                      env='NUMBERS="200 7340032 0 1048576" BODY=zzzz'))
    assert out.split() == ["4", "rc=0"]
    line = room.one("B-NET-08.stream")
    assert "down=7340032" in line and "bps=1048576" in line, line


def test_a_stream_that_stalled_is_a_failed_line_and_the_rc_stays(room):
    out = ran(room.sh('http_get_stream http://s/p1 > /dev/null; echo rc=$?', env='NUMBERS="200 100 0 0" RC=28'))
    assert out.strip() == "rc=28"
    assert "rc=28" in room.one("B-NET-08.stream")


def test_a_post_that_works_is_written_once_per_window_but_a_failure_always(room):
    env = 'NUMBERS="200 10 50 0"'
    cmd = ': > $RUN_DIR/b.json; http_post_json http://s/p $RUN_DIR/b.json > /dev/null; echo "rc=$?"'
    assert ran(room.sh(cmd, env=env)).strip() == "rc=0"
    room.set_uptime("101.00 1.0")
    assert ran(room.sh(cmd, env=env)).strip() == "rc=0"                   # 1 s later: the same window, no second line
    assert len(room.touch_lines("B-NET-08.post")) == 1
    room.set_uptime("131.50 1.0")
    ran(room.sh(cmd, env=env))                                              # 31 s later: a second line
    assert len(room.touch_lines("B-NET-08.post")) == 2
    out = ran(room.sh(cmd, env='NUMBERS="503 0 50 0" RC=22'))
    assert out.strip() == "rc=22"                                           # the rc is the curl's, as before
    lines = room.touch_lines("B-NET-08.post")
    assert len(lines) == 3 and "rc=22" in lines[-1] and "http=503" in lines[-1] and "up=50" in lines[0], lines


def test_a_post_with_a_clock_that_cannot_be_read_is_never_silent(room):
    (room.sysroot / "proc" / "uptime").unlink()
    env = 'NUMBERS="200 1 1 0"'
    for _ in range(2):
        ran(room.sh(': > $RUN_DIR/b.json; http_post_json http://s/p $RUN_DIR/b.json > /dev/null', env=env))
    lines = room.touch_lines("B-NET-08.post")
    assert len(lines) == 2 and all("ms=unknown" in ln for ln in lines), lines


def test_a_boot_step_says_how_long_it_took_and_one_that_was_not_delivered_still_returns_0(room):
    out = ran(room.sh('SERVER=http://s MAC=aa:bb; trace_step grub; echo "rc=$?"', env='NUMBERS="200 0 0 0"'))
    assert out.strip() == "rc=0"
    assert "rc=0" in room.one("B-NET-10") and "http=200" in room.one("B-NET-10")
    out = ran(room.sh('SERVER=http://s MAC=aa:bb; trace_step grub; echo "rc=$?"', env='NUMBERS="000 0 0 0" RC=28'))
    assert out.strip().endswith("rc=0")
    assert "rc=28" in room.one("B-NET-10", last=True) and "was not delivered" in room.log


def test_without_touch_sh_the_http_helpers_still_work_unmeasured(room):
    out = ran(room.sh('http_get http://s/x; echo " rc=$?"', lib_dir=False, env='NUMBERS="200 1 1 1"'))
    assert out.strip() == "BODY rc=0"
    assert room.log == ""


def test_the_upload_says_its_bytes_and_speed_and_keeps_the_curl_rc(room):
    env = 'NUMBERS="200 0 9000000 3000000" SERVER=http://s TASK_TOKEN=t HTTP_STALL_TIMEOUT=5'
    out = ran(room.sh('capture_sink /dev/null task1 p1.zst > /dev/null; echo "rc=$?"', "capturesink", env=env))
    assert out.strip() == "rc=0"
    line = room.one("B-NET-19")
    assert "http=200" in line and "up=9000000" in line and "bps=3000000" in line, line
    out = ran(room.sh('capture_sink /dev/null task1 p1.zst > /dev/null; echo "rc=$?"', "capturesink",
                      env=env + ' RC=18'))
    assert out.strip() == "rc=18"
    assert "rc=18" in room.one("B-NET-19", last=True)


def test_the_manifest_put_says_the_answer_code_and_a_refusal_still_fails_the_capture(room):
    env = 'NUMBERS="409 0 800 0" SERVER=http://s TASK_TOKEN=t'
    pre = ': > $RUN_DIR/m.json; LOG_FILE=$RUN_DIR/agent.log; '
    out = ran(room.sh(pre + 'upload_manifest task1 $RUN_DIR/m.json > /dev/null; echo "rc=$?"', "capturesink",
                      env=env + ' RC=22'))
    assert out.strip() == "rc=1"
    assert (room.run / "capture.reason").read_text().strip() == "network_server"
    line = room.one("B-NET-20")
    assert "rc=22" in line and "http=409" in line and "up=800" in line, line
    out = ran(room.sh(pre + 'upload_manifest task1 $RUN_DIR/m.json > /dev/null; echo "rc=$?"', "capturesink",
                      env=env.replace("409", "202")))
    assert out.strip() == "rc=0"
    assert "http=202" in room.one("B-NET-20", last=True)


def test_the_real_curl_takes_the_format_and_a_body_stays_clean(room, tmp_path):
    """The stubs above know the format only as far as I wrote it. This is the real curl against a real server."""
    import http.server, threading   # noqa: E401, PLC0415
    (tmp_path / "srv").mkdir()
    (tmp_path / "srv" / "x").write_bytes(b"0123456789" * 100)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(tmp_path / "srv"), **kw)

        def log_message(self, *_a):
            pass
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_address[1]}"
        (room.bin / "curl").unlink()
        out = ran(room.sh(f'http_get {url}/x | wc -c; http_get_stream {url}/x | wc -c; http_get {url}/nope | wc -c; '
                          f'http_get {url}/nope > /dev/null; echo rc=$?'))
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert out.split()[:2] == ["1000", "1000"] and out.split()[-1] == "rc=22", out     # the body is the body, nothing else in it
    assert "down=1000" in room.one("B-NET-08.get") and "http=200" in room.one("B-NET-08.get")
    assert "down=1000" in room.one("B-NET-08.stream")
    assert "http=404" in room.one("B-NET-08.get", last=True) and "rc=22" in room.one("B-NET-08.get", last=True)
