"""#3118 (part of) -- disk and net touch points of the touch map that were still unmeasured, verified against main (08/12).

Server:
* A-NET-24: an inter-server transfer that ENDED WELL says its bytes and its time (``touch interserver put|get``); a failed one
  said its bytes already (``secondary connection dropped after N bytes``).
* A-DSK-20: the capture preflight's free-space read says the value and the time (``touch capture space``); an unread value is
  ``unknown`` -- not 0 and not the ask.
* A-DSK-29: the VM capture's cut of one partition (a zstd per chunk) is one line (``touch vm capture cut``) with its bytes,
  or ``failed=<exception>``.
* A-NET-33: the health probes (``ss``, ...) are one line a window: calls, failed, ms_total, ms_max.

Agent (C): B-DSK-60 (chunkcut: an earlier index that cannot be removed is said) and B-DSK-56 (chunkcast: a state file that
cannot be opened is said -- the keeper thread ignores the return code).
"""

from __future__ import annotations

import logging
import subprocess

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("OpenSSL", reason="pyOpenSSL is needed for the inter-server mTLS")

from server.core import touch
from server.library import capture
from server.system import health
from server.vm import vmdisk
from test_capture_preflight import preflight   # noqa: F401  (also brings the pytest.mark of the module's reserve)
from test_storage_client_timeouts_1286 import (   # noqa: F401
    _client, _put, _run_bounded, _stream, fast, secondaries)
from test_vmdisk_brain_level_3686 import _Host

TOUCH = "imagesrv.touch"


def lines(caplog, name):
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


# --- A-NET-24 -------------------------------------------------------------------------------------------------------


def test_a_put_that_ended_well_says_its_bytes_and_time(secondaries, fast, seen):
    client = _client(secondaries(_put(0.0)))

    def push():
        with client:
            return client.put_stream("/images/img", "t" * 64, [b"y" * 3000], 3000)

    value, error, _ = _run_bounded(push)
    assert error is None and value == {"ok": True, "id": "img"}
    (line,) = lines(seen, "interserver put")
    assert "bytes=3000" in line and "status=200" in line and "ms=unknown" not in line


def test_a_get_that_ended_well_says_its_bytes_and_time(secondaries, fast, seen, tmp_path):
    client = _client(secondaries(_stream(4000, 4, 0.0)))
    dest = tmp_path / "part.zst"

    def pull():
        with client:
            return client.get_stream("/images/x/files/p1", "t" * 64, dest)

    value, error, _ = _run_bounded(pull)
    assert error is None and value == 4000
    (line,) = lines(seen, "interserver get")
    assert "bytes=4000" in line and "status=200" in line and "resumed_from" not in line


def test_a_put_that_the_secondary_refused_says_no_success_line(secondaries, fast, seen):
    def refuse(conn, stop):
        from test_storage_client_timeouts_1286 import _read_request
        _read_request(conn)
        body = b'{"detail": "no room"}'
        conn.sendall(b"HTTP/1.1 507 Insufficient\r\nContent-Length: %d\r\n\r\n" % len(body) + body)

    client = _client(secondaries(refuse))

    def push():
        with client:
            return client.put_stream("/images/img", "t" * 64, [b"y" * 10], 10)

    _, error, _ = _run_bounded(push)
    assert error is not None
    assert lines(seen, "interserver put") == []          # a transfer that did not end well is not a measurement of one


# --- A-DSK-20 -------------------------------------------------------------------------------------------------------


@pytest.mark.system_reserve
def test_the_preflight_says_the_free_space_it_read(server, monkeypatch, seen):
    _, response = preflight(server, monkeypatch, [{"index": 2, "used_bytes": 1000}], free=53_300_000_000)
    assert response.status_code == 200
    (line,) = lines(seen, "capture space")
    assert "free=53300000000" in line and "used=1000" in line and "ms=unknown" not in line


@pytest.mark.system_reserve
def test_an_unreadable_free_space_is_unknown_not_zero(server, monkeypatch, seen):
    _, response = preflight(server, monkeypatch, [{"index": 2, "used_bytes": 1000}], free=OSError("no statvfs"))
    assert response.json()["status"] == "unchecked"
    (line,) = lines(seen, "capture space")
    assert "free=unknown" in line and "free=0" not in line


# --- A-DSK-29 -------------------------------------------------------------------------------------------------------


def test_the_vm_capture_cut_of_a_partition_is_one_line_with_its_bytes(tmp_path, seen):
    vmdisk.capture_partition(_Host(b"" * 4096), "unknown", "/dev/loop7", tmp_path / "p2.msr.pcl.zst", tmp_path, 2,
                             lambda _n: None)
    (line,) = lines(seen, "vm capture cut")
    assert "part=2" in line and "fs=unknown" in line and "bytes=5" in line and "failed" not in line


def test_a_vm_capture_cut_whose_zstd_hung_says_failed_and_still_raises(tmp_path, seen):
    class Hung:
        returncode = None

        def communicate(self, data=None, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired("zstd", timeout)
            return b"", None

        def kill(self):
            pass

    class Host(_Host):
        def popen(self, argv, **kw):
            return Hung() if argv[0] == "zstd" else super().popen(argv, **kw)

    with pytest.raises(vmdisk.DiskError, match="zstd did not finish a chunk"):
        vmdisk.capture_partition(Host(b"" * 4096), "unknown", "/dev/loop7", tmp_path / "p2.msr.pcl.zst", tmp_path, 2,
                                 lambda _n: None)
    (line,) = lines(seen, "vm capture cut")
    assert "part=2" in line and "failed=CutProblem" in line


# --- A-NET-33 -------------------------------------------------------------------------------------------------------


def test_health_commands_are_a_line_a_window_with_calls_and_failures(monkeypatch, seen):
    monkeypatch.setattr(health, "_RUN_METER", touch.Meter("health command", every_s=0))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "x\n", ""))
    assert health._run(["ss", "-ulnp"]) == "x\n"

    def boom(*a, **k):
        raise FileNotFoundError("ss")

    monkeypatch.setattr(subprocess, "run", boom)
    assert health._run(["ss", "-ltnp"]) == ""             # the answer callers get is unchanged
    ok, bad = lines(seen, "health command")
    assert "calls=1 failed=0" in ok and "calls=1 failed=1" in bad
