"""כיסוי tools/e2e/harness.py: תשתית הסימולציה, כשהיא נכשלת וכשהיא מצליחה.

הסימולציה המלאה (`tools/e2e_simulation.py`) רצה בנפרד ומכסה את המסלול התקין. כאן מה שהיא אינה מגיעה אליו, ושבלעדיו
סימולציה שנשברה נראית כמו "תקלה בשרת": בניית `chunkcast` שנכשלה, רשימת BLAKE3 שלא נקראה, `wait_until` שנגמר זמנו,
לקוח HTTP מול תשובה שאינה JSON או סטטוס שגיאה, ו-tracebacks שנשלפים מיומן השרת. השרת כאן הוא `http.server` אמיתי
על פורט פנוי; ה-gcc וה-chunkcast הם סקריפטים קטנים עם קוד יציאה אמיתי.
"""

from __future__ import annotations

import http.server
import json
import os
import stat
import sys
import threading
from pathlib import Path

import pytest

from tools.e2e import harness as h

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="shell-script stand-ins for gcc and chunkcast")


def _exe(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


# ---- a real HTTP server on a free port ----------------------------------------------------------------------------------

@pytest.fixture
def web():
    """Routes: /json -> 200 {"ok": true} + Set-Cookie; /text -> 200 plain; /missing -> 404; /echo -> the request as JSON."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, code, body, ctype="application/json", cookie=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(("GET", self.path, dict(self.headers), b""))
            if self.path == "/json":
                self._reply(200, b'{"ok": true}', cookie="sid=abc; Path=/")
            elif self.path == "/text":
                self._reply(200, b"not json", "text/plain")
            else:
                self._reply(404, b'{"error": "missing"}')

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            seen.append(("POST", self.path, dict(self.headers), body))
            self._reply(200, json.dumps({"got": body.decode()}).encode())

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", seen
    srv.shutdown()
    srv.server_close()


def test_the_client_keeps_the_cookie_sends_its_headers_and_reads_json(web):
    base, seen = web
    client = h.Client(base, base)
    client.headers["X-Task"] = "tok"
    assert client.json("GET", "/json") == (200, {"ok": True})
    assert client.cookie == "sid=abc"
    client.json("GET", "/json")
    assert seen[-1][2]["Cookie"] == "sid=abc" and seen[-1][2]["X-Task"] == "tok"


def test_the_client_returns_the_body_as_is_when_it_is_not_json_and_the_status_when_it_is_an_error(web):
    base, _ = web
    client = h.Client(base, base)
    assert client.json("GET", "/text") == (200, b"not json")
    assert client.json("GET", "/missing") == (404, {"error": "missing"})
    assert client.request("GET", "/missing") == (404, b'{"error": "missing"}')


def test_the_client_posts_json_or_raw_bytes_with_the_given_content_type(web):
    base, seen = web
    client = h.Client(base, base)
    status, answer = client.json("POST", "/echo", {"a": 1})
    assert status == 200 and json.loads(answer["got"]) == {"a": 1} and seen[-1][2]["Content-Type"] == "application/json"
    client.request("POST", "/echo", b"\x00raw", ctype="application/octet-stream", raw=True)
    assert seen[-1][3] == b"\x00raw" and seen[-1][2]["Content-Type"] == "application/octet-stream"


def test_the_client_routes_console_paths_to_the_console_port_and_boot_paths_to_the_boot_listener():
    client = h.Client()
    assert client._base_for("/api/console/me") == h.CONSOLE_BASE
    assert client._base_for("/console/") == h.CONSOLE_BASE
    assert client._base_for("/api/v1/agent/hello") == h.BASE
    assert client._base_for("/boot/grub.cfg") == f"http://127.0.0.1:{h.BOOT_PORT}"
    assert h.Client(h.DEAD_BASE)._base_for("/boot/grub.cfg") == h.DEAD_BASE      # a client pointed elsewhere stays there


def test_hello_is_the_agents_own_message(web):
    base, seen = web
    status, answer = h.hello(h.Client(base, base), "aa:bb:cc:00:00:01", [h.disk("sda", h.GB256, "S1", port=2)])
    body = json.loads(answer["got"])
    assert seen[-1][1] == "/api/v1/agent/hello" and body["mac"] == "aa:bb:cc:00:00:01" and body["engines"] == ["chunk"]
    assert body["disks"][0]["port"] == 2 and "port" not in h.disk("sdb", 1, "S2")


# ---- check / wait_until ----------------------------------------------------------------------------------------------------

def test_check_counts_a_pass_and_a_failure_stops_the_run_in_name(monkeypatch, capsys):
    monkeypatch.setattr(h, "passed", 0)
    h.check("one", True)
    assert h.passed == 1 and "✓ one" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="FAILED: two why"):
        h.check("two", False, "why")


def test_wait_until_returns_the_value_it_waited_for_and_names_what_never_happened(monkeypatch):
    monkeypatch.setattr(h, "passed", 0)
    state = {"n": 0}

    def eventually():
        state["n"] += 1
        return "done" if state["n"] >= 3 else None
    assert h.wait_until(eventually, "it happens", timeout=5) == "done" and h.passed == 1
    with pytest.raises(SystemExit, match="FAILED: never לא קרה תוך 0.3 שניות | extra info"):
        h.wait_until(lambda: None, "never", timeout=0.3, detail=lambda: "extra info")


# ---- chunkcast ----------------------------------------------------------------------------------------------------------------

@posix_only
def test_build_chunkcast_without_gcc_stops_the_simulation_in_name(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with pytest.raises(SystemExit, match="chunkcast לא נבנה"):
        h.build_chunkcast(tmp_path / "w")


@posix_only
def test_build_chunkcast_with_a_gcc_that_fails_says_its_exit_code_and_its_error(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _exe(bindir, "gcc", 'echo "undefined reference to ZSTD_decompress" >&2; exit 1\n')
    monkeypatch.setenv("PATH", str(bindir))
    with pytest.raises(SystemExit, match=r"(?s)gcc יצא 1.*undefined reference to ZSTD_decompress"):
        h.build_chunkcast(tmp_path / "w")


@posix_only
def test_build_chunkcast_returns_the_tool_gcc_wrote_and_remembers_it(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _exe(bindir, "gcc", 'while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done; echo built > "$out"\n')
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setattr(h, "CHUNKCAST", [])
    tool = h.build_chunkcast(tmp_path / "w")
    assert tool == tmp_path / "w" / "bin" / "chunkcast" and tool.read_text(encoding="utf-8") == "built\n"
    assert h.CHUNKCAST == [tool]


@posix_only
def test_b3_list_and_b3_sum_take_the_engines_answer_and_refuse_a_bad_one(tmp_path, monkeypatch):
    ok_list = _exe(tmp_path, "list-ok", "head -c 64 /dev/zero | tr '\\0' 'x'\n")        # two 32-byte digests
    monkeypatch.setattr(h, "CHUNKCAST", [ok_list])
    assert h.b3_list(b"data") == b"x" * 64
    for body, why in (("exit 3\n", "b3list יצא 3"), ("printf abc\n", "b3list יצא 0"), ("exit 0\n", "b3list יצא 0")):
        h.CHUNKCAST[:] = [_exe(tmp_path, "list-bad", body)]
        with pytest.raises(SystemExit, match=why):
            h.b3_list(b"data")
    h.CHUNKCAST[:] = [_exe(tmp_path, "sum-ok", "printf '%064d\\n' 7\n")]
    assert h.b3_sum(b"x") == "0" * 63 + "7"
    h.CHUNKCAST[:] = [_exe(tmp_path, "sum-bad", "echo short\n")]
    with pytest.raises(SystemExit, match="b3sum יצא 0"):
        h.b3_sum(b"x")


def test_the_sends_file_is_one_json_line_per_command_and_missing_means_none_ran(tmp_path):
    data_dir = tmp_path / "w" / "data"
    data_dir.mkdir(parents=True)
    assert h.sent_commands(data_dir) == []
    h.sends_path(tmp_path / "w").write_text('["send", "a"]\n\n["send", "b"]\n', encoding="utf-8")
    assert h.sent_commands(data_dir) == [["send", "a"], ["send", "b"]]


# ---- manifest / leases ------------------------------------------------------------------------------------------------------

def test_make_manifest_names_the_files_in_order_and_signs_each_with_its_sha():
    m = h.make_manifest(h.GB256, h.FILES_A)
    assert [p["file"] for p in m["partitions"]] == ["p1.esp.pcl.zst", "p3.windows.pcl.zst"]
    assert m["family"] == 256 and h.make_manifest(h.GB500, h.FILES_B)["family"] == 500
    esp = m["partitions"][0]
    assert esp["sha256"] == h.sha(h.FILES_A["p1.esp.pcl.zst"]) and esp["index_xxh64"] == h.INDEX_XXH64[h.FILES_A["p1.esp.pcl.zst"]]
    assert m["partitions"][1]["size_bytes"] == h.GB256 - 1085440 * 512
    assert m["total_compressed_bytes"] == sum(len(v) for v in h.FILES_A.values())


def test_write_leases_gives_every_simulated_machine_a_dnsmasq_lease_on_loopback(tmp_path):
    lines = h.write_leases(tmp_path).read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(h.SIM_MACS)
    assert all(line.split()[2] == "127.0.0.1" for line in lines) and h.UNKNOWN_MAC in lines[2]
    assert h.NO_LEASE_MAC not in "\n".join(lines)                                  # the identity guard must have one to refuse


# ---- the server log ------------------------------------------------------------------------------------------------------------

LOG = """INFO:     127.0.0.1 - "GET / HTTP/1.1" 200 OK
Traceback (most recent call last):
  File "a.py", line 1, in f
ValueError: boom
ERROR:    something after
Traceback (most recent call last):
  File "b.py", line 2, in g
KeyError: 'x'
INFO:     done
"""


def test_server_tracebacks_cuts_each_block_at_the_next_log_record_and_keeps_the_last_few():
    blocks = h.server_tracebacks(LOG)
    assert len(blocks) == 2 and blocks[0].endswith("ValueError: boom") and blocks[1].endswith("KeyError: 'x'")
    assert h.server_tracebacks(LOG, limit=1) == [blocks[1]]
    assert h.server_tracebacks("INFO: nothing\n") == []


def test_server_log_tail_puts_the_exceptions_first_and_survives_a_missing_log(tmp_path):
    assert h.server_log_tail(tmp_path) == "(אין server.log)"
    (tmp_path / "server.log").write_text(LOG, encoding="utf-8")
    tail = h.server_log_tail(tmp_path, lines=2)
    assert tail.index("ValueError: boom") < tail.index("השורות האחרונות")
    assert "חריגות בשרת: 2 סה\"כ" in tail and tail.rstrip().endswith("INFO:     done")
    (tmp_path / "server.log").write_text("INFO: quiet\n", encoding="utf-8")
    assert "חריגות" not in h.server_log_tail(tmp_path)


# ---- wait_for_server ------------------------------------------------------------------------------------------------------------

def test_responded_counts_any_http_answer_even_an_error_and_not_a_refused_connection(web):
    base, _ = web
    assert h._responded(base + "/json") is True and h._responded(base + "/missing") is True
    assert h._responded("http://127.0.0.1:1/") is False


def test_wait_for_server_needs_both_listeners_and_gives_up_at_the_deadline(web, monkeypatch):
    base, _ = web
    monkeypatch.setattr(h, "CONSOLE_BASE", base)
    monkeypatch.setattr(h, "BASE", base)
    assert h.wait_for_server(timeout=5) is True
    monkeypatch.setattr(h, "BASE", "http://127.0.0.1:1")
    assert h.wait_for_server(timeout=0.5) is False
