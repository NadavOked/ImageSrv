"""#5343 -- negative control for `deploy/console-live.sh`: "does the server answer?" (#1131).

The script runs for real, against a local HTTP server (and a local HTTPS one with a throw-away self-signed certificate), and the
tests read its exit code, its stdout (the version it saw) and its stderr (the last answer). Exit 0 only on an HTTP 200 with
`{"ok": true}` and, when a version is asked for, exactly that version; everything else is exit 1 with the last answer. The one
test that already existed (`test_installer_1131.py`) pins the happy path and three refusals; these pin the rest: usage, the URL's
trailing slash, retrying until the deadline, a fractional wait, the exact `ok`/status/version conditions, and the certificate
pinning (a pinned certificate is the only CA; no certificate = no verification, loopback only).
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

BASH = shutil.which("bash")
SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "console-live.sh"
pytestmark = pytest.mark.skipif(os.name == "nt" or BASH is None, reason="the script is bash + python3 on a POSIX host")
OPENSSL = shutil.which("openssl")


class Live:
    """A server that answers `/api/console/health/live` with the given (status, body) pairs in turn, the last one for ever."""

    def __init__(self, answers, tls: tuple[Path, Path] | None = None):
        self.answers = list(answers)
        self.paths: list[str] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                raw = self.requestline.split(" ")[1]          # self.path folds a leading "//" into "/"
                outer.paths.append(raw)
                if raw != "/api/console/health/live":
                    self.send_response(404)
                    self.end_headers()
                    return
                status, body = outer.answers[min(len(outer.paths) - 1, len(outer.answers) - 1)]
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if tls:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(str(tls[0]), str(tls[1]))
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.scheme = "https" if tls else "http"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"{self.scheme}://127.0.0.1:{self.httpd.server_address[1]}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@contextlib.contextmanager
def serving(*answers, tls=None):
    live = Live(answers, tls)
    try:
        yield live
    finally:
        live.close()


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([BASH, str(SCRIPT), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=60, stdin=subprocess.DEVNULL, check=False, env={**os.environ, "PYTHONIOENCODING": "utf-8"})


OK = (200, {"ok": True, "version": "v1.2.3"})


def test_no_argument_is_a_usage_error_with_exit_2():
    got = run()
    assert got.returncode == 2 and "usage: console-live.sh <console-url>" in got.stderr and got.stdout == ""


def test_the_url_alone_is_enough_and_the_wait_defaults_to_a_minute():
    with serving(OK) as live:
        got = run(live.url)
    assert (got.returncode, got.stdout) == (0, "v1.2.3" + chr(10))
    late = [(503, {})] * 8 + [OK]
    with serving(*late) as live:
        began = time.monotonic()
        got = run(live.url)
        took = time.monotonic() - began
    assert (got.returncode, got.stdout) == (0, "v1.2.3" + chr(10)) and 7 <= took < 30, "nine answers, a second apart: more than six seconds"


def test_the_version_it_saw_is_the_only_thing_on_stdout():
    with serving(OK) as live:
        got = run(live.url, "", "3")
    assert (got.returncode, got.stdout, got.stderr) == (0, "v1.2.3\n", "")


def test_a_trailing_slash_on_the_url_is_dropped():
    with serving(OK) as live:
        got = run(live.url + "/", "", "3")
        assert got.returncode == 0 and live.paths == ["/api/console/health/live"]


def test_a_body_without_a_version_prints_an_empty_line_when_none_is_asked_for():
    with serving((200, {"ok": True})) as live:
        got = run(live.url, "", "3")
    assert (got.returncode, got.stdout) == (0, "\n")


def test_the_asked_version_must_match_exactly_and_the_message_names_it():
    with serving(OK) as live:
        for want in ("v1.2", "v1.2.30", "V1.2.3"):
            got = run(live.url, want, "0")
            assert got.returncode == 1 and got.stdout == "" and f"(ציפינו לגרסה {want})" in got.stderr and "HTTP 200" in got.stderr, want


def test_only_a_boolean_true_is_ok():
    for body in ({"ok": 1}, {"ok": "true"}, {"ok": False}, {"ok": None}, {"version": "v1.2.3"}, {}):
        with serving((200, body)) as live:
            got = run(live.url, "", "0")
            assert got.returncode == 1 and got.stdout == "", body


def test_a_two_hundred_that_is_not_two_hundred_is_not_ok():
    with serving((201, {"ok": True, "version": "v1.2.3"})) as live:
        got = run(live.url, "", "0")
    assert got.returncode == 1 and "HTTP 201" in got.stderr and got.stdout == ""


def test_an_error_status_is_reported_by_its_exception_not_taken_for_an_answer():
    with serving((500, {"ok": True, "version": "v1.2.3"})) as live:
        got = run(live.url, "", "0")
    assert got.returncode == 1 and "HTTPError" in got.stderr and "500" in got.stderr and got.stdout == ""


def test_a_wait_of_zero_asks_once_and_a_fractional_wait_is_named_as_given():
    with serving((503, {})) as live:
        got = run(live.url, "", "0")
        assert got.returncode == 1 and len(live.paths) == 1
        assert "תוך 0 ש'" in got.stderr
    with serving((503, {})) as live:
        got = run(live.url, "", "1.5")
        assert got.returncode == 1 and "תוך 1.5 ש'" in got.stderr


def test_it_asks_again_every_second_until_the_server_answers_right():
    with serving((503, {}), (200, {"ok": False}), OK) as live:
        began = time.monotonic()
        got = run(live.url, "v1.2.3", "20")
        took = time.monotonic() - began
    assert (got.returncode, got.stdout) == (0, "v1.2.3\n") and len(live.paths) == 3
    assert took >= 1.8, "two failed answers are two pauses of a second"


def test_it_gives_up_at_the_deadline_with_the_last_answer():
    with serving((503, {})) as live:
        began = time.monotonic()
        got = run(live.url, "", "2")
        took = time.monotonic() - began
    assert got.returncode == 1 and "HTTPError" in got.stderr and 2 <= took < 9
    assert 2 <= len(live.paths) <= 3


def test_an_address_nobody_listens_on_is_named_by_its_error():
    with serving(OK) as live:
        dead = live.url
    got = run(dead, "", "0")
    assert got.returncode == 1 and dead in got.stderr and "URLError" in got.stderr


# --- the certificate -------------------------------------------------------------------------------------------------

def make_cert(directory: Path, name: str) -> tuple[Path, Path]:
    """A self-signed certificate whose name is NOT 127.0.0.1: the script pins the file, it does not check the host name."""
    cert, key = directory / f"{name}.pem", directory / f"{name}.key"
    subprocess.run([OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert), "-days", "2",
                    "-subj", f"/CN=imagesrv-{name}"], check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    return cert, key


needs_openssl = pytest.mark.skipif(OPENSSL is None, reason="needs the openssl command")


@needs_openssl
def test_the_pinned_certificate_is_the_one_ca_and_the_host_name_is_not_checked(tmp_path):
    cert, key = make_cert(tmp_path, "server")
    with serving(OK, tls=(cert, key)) as live:
        got = run(live.url, "v1.2.3", "3", str(cert))
    assert (got.returncode, got.stdout) == (0, "v1.2.3\n"), got.stderr


@needs_openssl
def test_another_certificate_does_not_pass_for_the_pinned_one(tmp_path):
    cert, key = make_cert(tmp_path, "server")
    other, _ = make_cert(tmp_path, "other")
    with serving(OK, tls=(cert, key)) as live:
        got = run(live.url, "", "0", str(other))
    assert got.returncode == 1 and "CERTIFICATE_VERIFY_FAILED" in got.stderr and got.stdout == ""


@needs_openssl
def test_without_a_certificate_nothing_is_verified_but_a_missing_file_is_an_error(tmp_path):
    cert, key = make_cert(tmp_path, "server")
    with serving(OK, tls=(cert, key)) as live:
        assert run(live.url, "", "3").returncode == 0
        got = run(live.url, "", "0", str(tmp_path / "nowhere.pem"))
    assert got.returncode != 0


@needs_openssl
def test_the_certificate_is_read_again_on_every_attempt(tmp_path):
    cert, key = make_cert(tmp_path, "server")
    stale, _ = make_cert(tmp_path, "stale")
    pinned = tmp_path / "pinned.pem"
    pinned.write_bytes(stale.read_bytes())
    with serving((503, {}), (503, {}), OK, tls=(cert, key)) as live:
        proc = subprocess.Popen([BASH, str(SCRIPT), live.url, "", "30", str(pinned)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, stdin=subprocess.DEVNULL)
        time.sleep(1.5)
        pinned.write_bytes(cert.read_bytes())        # the server swapped its certificate at first start (#1380)
        out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0 and out == "v1.2.3\n", err
