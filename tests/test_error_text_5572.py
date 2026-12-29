"""The system's text of a failure (a path in the server, a strerror, a command line) does not leave the server through
the BLAKE3 list (``readbackhash_core``) or the free-space guard of a stream (``disk_reserve.StreamGuard``).

Both were left open beside ``test_error_text_5407``:

* a build machine that sends a manifest is answered by ``directchunk.seal``, which runs ``chunkcast b3sum`` on the list
  the machine uploaded. A tool that did not run put ``[Errno 2] ...: '/path'`` into the 400, ``tasks.error`` and the
  journal;
* the list a ``chunkcast b3list`` makes (``B3Lister``) says why it has none (``Index.b3_note``);
* a pull from another secondary measures the free space while the file arrives, and the refusal travels to the primary.

The same pattern as there: one sentence of ours outward, the raw text in the server log, the failure stays a failure.
"""

from __future__ import annotations

import errno
import json
import logging
import shutil
import subprocess

import pytest

pytest.importorskip("fastapi")

from conftest import MANIFEST_256, PARTITION_BYTES, write_image
from test_direct_server import _index, _live_manifest, _setup, _token, _upload
from test_error_text_5530 import _Client, _Conn, _http
from test_fanout import xxh64_reference
from test_server_room import room, room_server  # noqa: F401 -- room_server is a fixture

from server import db
from server.agent import readbackhash_core
from server.core import ports
from server.core.tasks import TOKEN_HEADER
from server.interserver import peer_grants, peer_pull
from server.library.images import ImageLibrary
from server.storage import disk_reserve

SECRET = "imagesrv-5572-secret"                    # an identifiable fragment of a path no other machine may be shown
TOOL = f"/srv/{SECRET}/bin/chunkcast"
IMG = "img_5572a1"
EN = " -- the details are in the server log"
HE = "הפרטים ביומן השרת"


def _oserror(code: int, strerror: str) -> OSError:
    return OSError(code, strerror, TOOL)


def _clean(text: str, system_text: str) -> None:
    assert SECRET not in text and system_text not in text, text


def _in_log(caplog, system_text: str) -> None:
    assert SECRET in caplog.text and system_text in caplog.text, caplog.text


# --- seal: the manifest of a direct send, answered to the build machine -----------------------------------------------

def _b3sum(mp, outcome) -> None:
    """The tool is there; running its ``b3sum`` is what ``outcome`` says. Every other command runs as it does."""
    real = subprocess.run

    def run(argv, *a, **k):
        if list(argv) == [TOOL, "b3sum"]:
            return outcome(argv)
        return real(argv, *a, **k)

    mp.setattr(readbackhash_core.subprocess, "run", run)
    mp.setattr("server.rounds.directchunk.readbackhash.b3_tool", lambda: TOOL)


def _raise(exc):
    def outcome(_argv):
        raise exc

    return outcome


def _send_manifest(room_server):
    opened = _setup(room_server)
    task_id = opened["task_id"]
    index = _index()
    assert _upload(room_server, task_id, "index", 1, index).status_code == 200
    manifest = _live_manifest()
    manifest["partitions"][0]["index_xxh64"] = xxh64_reference(index)
    manifest["partitions"][0]["chunk_b3"] = "0" * 64
    answer = room_server["anon"].put(f"/api/v1/direct/{task_id}/manifest", content=json.dumps(manifest).encode(),
                                     headers={TOKEN_HEADER: _token(room_server, task_id)})
    conn = room_server["ctx"].conn
    task = conn.execute("SELECT state, error FROM tasks WHERE id = ?", (task_id,)).fetchone()
    said = " | ".join(r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'direct_failed'"))
    return answer, task, said


@pytest.mark.parametrize("failure, system_text", [
    (_oserror(errno.ENOENT, "No such file or directory"), "No such file or directory"),
    (_oserror(errno.EACCES, "Permission denied"), "Permission denied"),
    (subprocess.TimeoutExpired([TOOL, "b3sum"], 120), "timed out"),
], ids=["no-such-file", "not-allowed", "timeout"])
def test_a_list_that_could_not_be_checked_is_refused_with_a_sentence_of_ours(
        room_server, monkeypatch, caplog, failure, system_text):
    caplog.set_level(logging.WARNING)
    _b3sum(monkeypatch, _raise(failure))
    answer, task, said = _send_manifest(room_server)
    assert answer.status_code == 400, answer.text                        # the status is unchanged
    detail = answer.json()["detail"]
    assert detail == f"partition 1: the BLAKE3 list was not checked (chunkcast b3sum did not run{EN})"
    assert task["state"] == "failed" and task["error"] == detail and detail in said
    for text in (answer.text, task["error"], said):
        _clean(text, system_text)
    _in_log(caplog, system_text)


def test_a_tool_that_exits_with_an_error_is_still_said_by_its_exit_code(room_server, monkeypatch):
    _b3sum(monkeypatch, lambda argv: subprocess.CompletedProcess(argv, 3, b"", b""))
    answer, task, _said = _send_manifest(room_server)
    assert answer.status_code == 400 and task["state"] == "failed"
    assert answer.json()["detail"] == "partition 1: the BLAKE3 list was not checked (chunkcast b3sum exited 3)"


# --- B3Lister: the four places its own tool can fail ------------------------------------------------------------------

class _Pipe:
    def __init__(self, on_write=None, on_close=None):
        self.on_write, self.on_close = on_write, on_close

    def write(self, _data):
        if self.on_write is not None:
            raise self.on_write

    def close(self):
        if self.on_close is not None:
            raise self.on_close


class _Proc:
    """A ``chunkcast b3list`` that fails where the test says."""
    killed = False

    def __init__(self, *, on_write=None, on_close=None, on_wait=None, rc: int = 0):
        self.stdin, self.on_wait, self.rc = _Pipe(on_write, on_close), on_wait, rc
        self.done = False

    def wait(self, timeout=None):
        if self.on_wait is not None and timeout is not None:
            raise self.on_wait
        self.done = True
        return self.rc

    def poll(self):
        return self.rc if self.done else None

    def kill(self):
        self.killed = True


def _finish(monkeypatch, popen) -> str:
    monkeypatch.setattr(readbackhash_core.subprocess, "Popen", popen)
    lister = readbackhash_core.B3Lister(TOOL)
    lister.write(b"data")
    with pytest.raises(readbackhash_core.B3Problem) as caught:
        lister.finish(1)
    return str(caught.value)


def _cannot_start(*_a, **_k):
    raise _oserror(errno.ENOENT, "No such file or directory")


@pytest.mark.parametrize("popen, what, system_text", [
    (_cannot_start, "chunkcast b3list did not start", "No such file or directory"),
    (lambda *a, **k: _Proc(on_write=_oserror(errno.EPIPE, "Broken pipe")),
     "chunkcast b3list stopped taking the stream", "Broken pipe"),
    (lambda *a, **k: _Proc(on_close=_oserror(errno.EIO, "Input/output error")),
     "chunkcast b3list did not take the end of the stream", "Input/output error"),
    (lambda *a, **k: _Proc(on_wait=subprocess.TimeoutExpired([TOOL, "b3list"], 600)),
     "chunkcast b3list did not finish", "timed out"),
], ids=["start", "write", "close", "timeout"])
def test_a_list_that_was_not_made_says_why_in_a_sentence_of_ours(monkeypatch, caplog, popen, what, system_text):
    caplog.set_level(logging.WARNING)
    said = _finish(monkeypatch, popen)
    assert said == what + EN, said
    _clean(said, system_text)
    _in_log(caplog, system_text)


def test_a_list_tool_that_exits_with_an_error_is_still_said_by_its_exit_code(monkeypatch):
    assert _finish(monkeypatch, lambda *a, **k: _Proc(rc=2)) == "chunkcast b3list exited 2"


def test_a_list_tool_that_did_not_finish_is_killed(monkeypatch):
    proc = _Proc(on_wait=subprocess.TimeoutExpired([TOOL, "b3list"], 600))
    _finish(monkeypatch, lambda *a, **k: proc)
    assert proc.killed


# --- the free-space guard of a stream ---------------------------------------------------------------------------------

def test_a_guard_that_cannot_measure_refuses_in_a_sentence_of_ours(caplog):
    caplog.set_level(logging.WARNING)

    def broken():
        raise _oserror(errno.EIO, "Input/output error")

    guard = disk_reserve.StreamGuard(broken, "המשיכה משרת משנה אחר", every=1)
    with pytest.raises(disk_reserve.ReserveReached) as caught:
        guard.wrote(1)
    said = str(caught.value)
    assert said == f"המשיכה משרת משנה אחר נעצרה: לא ניתן לקרוא כמה מקום פנוי בשרת — {HE}", said
    _clean(said, "Input/output error")
    _in_log(caplog, "Input/output error")


class _Ctx:
    def __init__(self, conn, library):
        self.conn = conn
        self.library = library
        self.store = type("_Store", (), {})()


class _Pieces(_Conn):
    """The headers in one read and the body in the next: the progress is reported while the file arrives."""

    def __init__(self, pieces):
        super().__init__()
        self.pieces = list(pieces)

    def recv(self, n: int) -> bytes:
        return self.pieces.pop(0) if self.pieces else b""


def test_a_pull_whose_free_space_cannot_be_read_tells_the_primary_without_the_system_text(
        tmp_path, monkeypatch, caplog):
    """The real client and the real guard: the measure fails only once the download started, so the refusal is the
    guard's and not the free-space check before it."""
    caplog.set_level(logging.WARNING)
    primary = tmp_path / "primary_images"
    primary.mkdir()
    manifest = {**MANIFEST_256, "id": IMG, "name": "Case Image"}
    write_image(primary, manifest)
    manifest = json.loads((primary / IMG / "manifest.json").read_text(encoding="utf-8"))
    root = tmp_path / "images"
    root.mkdir()
    ctx = _Ctx(db.connect(tmp_path / "s.db"), ImageLibrary(root))
    head, body = _http("200 OK", PARTITION_BYTES).split(b"\r\n\r\n", 1)

    def broken(_path):
        raise _oserror(errno.EIO, "Input/output error")

    class _Source(_Client):
        def __init__(self, *_a, **_k):
            super().__init__(_Pieces([head + b"\r\n\r\n", body]))

        def open(self) -> None:
            monkeypatch.setattr(shutil, "disk_usage", broken)

    monkeypatch.setattr(disk_reserve, "STREAM_CHECK_EVERY", 1)
    monkeypatch.setattr(peer_pull.storage_nodes, "identity", lambda _conn: {"cert_pem": b"", "key_pem": b""})
    monkeypatch.setattr(peer_pull.storage_client, "PinnedMTLSClient", _Source)
    body_in = {"token": peer_grants.PREFIX + "a" * 40, "source": {"spki": "ab" * 32,
               "url": f"https://127.0.0.1:{ports.INTERSERVER}/api/interserver/v1"},
               "transfer_id": "a" * 32, "deadline_seconds": 600, "total_bytes": 2 * len(PARTITION_BYTES),
               "manifest": manifest, "location_id": "loc_local", "image_id": IMG}
    with pytest.raises(peer_pull.PeerPullError) as caught:
        peer_pull.run(ctx, image_id=IMG, body=body_in)
    err = caught.value
    journal = " | ".join(r["detail"] for r in ctx.conn.execute(
        "SELECT detail FROM journal WHERE event = 'storage_peer_pull_failed'"))
    assert err.code == "peer_download" and HE in err.detail and "מקום פנוי" in err.detail, (err.code, err.detail)
    for text in (err.detail, journal):
        _clean(text, "Input/output error")
    _in_log(caplog, "Input/output error")
    assert ctx.library.get(IMG) is None                                  # nothing entered the library
