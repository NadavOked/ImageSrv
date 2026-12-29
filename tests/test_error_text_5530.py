"""The raw text of a local ``OSError`` (a path, a strerror) does not reach the event journal, ``storage_transfers.error``
or ``storage_nodes.last_error`` in a push or a pull between the primary and a secondary; it goes to the server log
(SECURITY.md, "what the client sees when an action fails").

Same pattern as ``test_error_text_4919``, on the two transfer handlers (``storage_transfer.run_transfer`` and ``run_pull``)
and on the client they use (``PinnedMTLSClient.get_stream`` / ``put_stream``). Nothing here needs TLS: the client is the
real one over a scripted connection, so the code between the handler and the socket is the production code.

What is pinned:

* every local step that can raise ``OSError`` -- free-space read, ``.incoming`` folders, the partition file the client
  writes, the read-back for the sha256, fsync, the final rename, and the source files of a push -- ends the transfer
  ``failed`` with a sentence of ours ("... הפרטים ביומן השרת"), the system's text is in the log, and the secondary's
  ``last_error`` is **not** touched (the fault was this server's disk, not the secondary's answer);
* what is still a failure of the channel stays one: a refused connection or a connection dropped mid-body is recorded on
  the secondary ("לא ענה"), with a sentence of ours instead of the system's text;
* what we wrote for the operator still reaches them as it is (a sha256 mismatch, ``InterserverClientError`` alone).
"""

from __future__ import annotations

import errno
import json
import logging
import os
import sqlite3
from pathlib import Path

import pytest

from conftest import MANIFEST_256, PARTITION_BYTES, write_image
from server import db
from server.interserver import storage_client, storage_nodes, storage_transfer
from server.library.images import ImageLibrary

ENDS = "הפרטים ביומן השרת"
SECRET = "imagesrv-5530-secret"                    # an identifiable fragment of a path no operator may be shown
IMG = "img_5530a1"
FIRST, SECOND = "p1.esp.pcl.zst", "p3.win.pcl.zst"
NODE = "sn_" + "ab" * 8
MANIFEST = {**MANIFEST_256, "id": IMG, "name": "Case Image"}
TOTAL = 2 * len(PARTITION_BYTES)


def _oserror(code: int, strerror: str) -> OSError:
    return OSError(code, strerror, f"/srv/{SECRET}/images/.incoming/{IMG}/{FIRST}")


def _http(status: str, body: bytes = b"") -> bytes:
    return f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body


class _Conn:
    """A scripted connection: each request line a client sends loads the next canned answer."""

    def __init__(self, answers=(), *, reset_when_empty: bool = False, fail_send_from: int | None = None):
        self.answers = list(answers)
        self.reset_when_empty = reset_when_empty
        self.fail_send_from = fail_send_from
        self.sends = 0
        self._buf = b""

    def limit(self, *_a, **_k) -> None:
        pass

    def sendall(self, data: bytes) -> None:
        self.sends += 1
        if self.fail_send_from is not None and self.sends >= self.fail_send_from:
            raise OSError(errno.EPIPE, "Broken pipe")
        if data.startswith((b"GET ", b"PUT ")) and self.answers:
            self._buf = self.answers.pop(0)

    def recv(self, n: int) -> bytes:
        if not self._buf and self.reset_when_empty:
            raise ConnectionResetError(errno.ECONNRESET, "Connection reset by peer")
        out, self._buf = self._buf[:n], self._buf[n:]
        return out


class _Client(storage_client.PinnedMTLSClient):
    """The real client on a scripted connection; ``open`` has nothing to open and the JSON calls are answered here."""

    def __init__(self, conn: _Conn, *, manifest: dict | None = None, json_error: BaseException | None = None):
        super().__init__("127.0.0.1", 1, expected_secondary_spki="0" * 64, cert_pem=b"", key_pem=b"")
        self._conn = conn
        self.manifest = manifest
        self.json_error = json_error

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def get_json(self, path: str, token: str):
        if self.json_error is not None:
            raise self.json_error
        if path == "/images":
            return [{"id": IMG, "name": "Case Image", "size_bytes": TOTAL}]
        if path.endswith("/manifest"):
            return self.manifest
        return {"present": False}


class _Ctx:
    def __init__(self, conn, library, data_dir):
        self.conn = conn
        self.store = type("_Store", (), {})()
        self.library = library
        self.data_dir = data_dir


@pytest.fixture()
def env(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "primary.db")
    root = tmp_path / "primary_images"
    root.mkdir()
    secondary_root = tmp_path / "secondary_images"
    secondary_root.mkdir()
    write_image(secondary_root, MANIFEST)
    manifest = json.loads((secondary_root / IMG / "manifest.json").read_text(encoding="utf-8"))
    ctx = _Ctx(conn, ImageLibrary(root), str(tmp_path / "data"))
    with db._write_lock, db.writing(conn):
        conn.execute(
            "INSERT INTO storage_nodes (id, label, base_url, node_id, credential_ref, enrolled_at)"
            " VALUES (?, 'HAIFA', 'https://127.0.0.1:1/api/interserver/v1', ?, 'cred', ?)",
            (NODE, NODE, db.now_iso()))

    def transfer(direction: str) -> str:
        tid = f"t{direction}5530"
        with db._write_lock, db.writing(conn):
            conn.execute(
                "INSERT INTO storage_transfers (id, node_id, image_id, image_name, state, bytes_sent, bytes_total,"
                " error, started_by, created_at, updated_at, direction, location_id)"
                " VALUES (?, ?, ?, ?, 'queued', 0, ?, NULL, 'noc', ?, ?, ?, 'loc_local')",
                (tid, NODE, IMG, IMG if direction == "pull" else "Case Image",
                 0 if direction == "pull" else TOTAL, db.now_iso(), db.now_iso(), direction))
        return tid

    def use(client) -> None:
        monkeypatch.setattr(storage_nodes, "node_client", lambda *_a, **_k: (client, "t" * 64))

    def pull(client) -> str:
        use(client)
        tid = transfer("pull")
        storage_transfer.run_pull(ctx, ctx.data_dir, tid)
        return tid

    def push(client) -> str:
        write_image(root, MANIFEST)
        use(client)
        tid = transfer("push")
        storage_transfer.run_transfer(ctx, ctx.data_dir, tid)
        return tid

    class Env:
        pass

    e = Env()
    e.ctx, e.root, e.manifest, e.pull, e.push = ctx, root, manifest, pull, push

    def seen(tid: str) -> dict:
        row = conn.execute("SELECT state, error FROM storage_transfers WHERE id = ?", (tid,)).fetchone()
        journal = " | ".join(r["detail"] for r in conn.execute(
            "SELECT detail FROM journal WHERE event = 'storage_transfer_failed'"))
        last = conn.execute("SELECT last_error FROM storage_nodes WHERE id = ?", (NODE,)).fetchone()["last_error"]
        return {"state": row["state"], "error": row["error"] or "", "journal": journal, "last_error": last}

    e.seen = seen
    return e


def _pull_client(env, *, answers=None, **kw) -> _Client:
    both = [_http("200 OK", PARTITION_BYTES)] * 2 if answers is None else answers
    return _Client(_Conn(both), manifest=env.manifest, **kw)


def _clean(seen: dict, strerror: str) -> None:
    for text in (seen["error"], seen["journal"]):
        assert SECRET not in text and strerror not in text, text
    assert seen["error"].endswith(ENDS), seen["error"]


def _in_log(caplog, strerror: str) -> None:
    assert SECRET in caplog.text and strerror in caplog.text


def _only(path: Path, name: str, parent: str | None = None) -> bool:
    return path.name == name and (parent is None or path.parent.name == parent)


# --- the pull handler: every local step ---------------------------------------------------------------------

def test_a_clean_pull_is_done(env):
    seen = env.seen(env.pull(_pull_client(env)))
    assert seen["state"] == "done", seen
    assert (env.root / IMG / FIRST).read_bytes() == PARTITION_BYTES


def _free_space(mp, env):
    mp.setattr(storage_transfer, "_free_bytes", lambda _p: (_ for _ in ()).throw(_oserror(errno.EIO, "Input/output error")))
    return "Input/output error"


def _incoming_mkdir(mp, env, nth: int = 1):
    real, calls = Path.mkdir, []

    def mkdir(self, *a, **k):
        if _only(self, IMG, ".incoming"):
            calls.append(1)
            if len(calls) == nth:
                raise _oserror(errno.EROFS, "Read-only file system")
        return real(self, *a, **k)

    mp.setattr(Path, "mkdir", mkdir)
    return "Read-only file system"


def _get_stream_mkdir(mp, env):
    return _incoming_mkdir(mp, env, nth=2)     # the first is `_pull`'s own; the second is `dest.parent.mkdir` in `get_stream`


def _get_stream_open(mp, env):
    real = Path.open

    def opened(self, mode="r", *a, **k):
        if _only(self, FIRST) and "w" in mode:
            raise _oserror(errno.EACCES, "Permission denied")
        return real(self, mode, *a, **k)

    mp.setattr(Path, "open", opened)
    return "Permission denied"


def _get_stream_write(mp, env):
    real = Path.open

    class Full:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def write(self, _data):
            raise _oserror(errno.ENOSPC, "No space left on device")

    def opened(self, mode="r", *a, **k):
        return Full() if _only(self, FIRST) and "w" in mode else real(self, mode, *a, **k)

    mp.setattr(Path, "open", opened)
    return "No space left on device"


def _stat_after_download(mp, env):
    real = Path.stat

    def stat(self, *a, **k):
        if _only(self, FIRST) and os.path.exists(self):
            raise _oserror(errno.EIO, "Input/output error")
        return real(self, *a, **k)

    mp.setattr(Path, "stat", stat)
    return "Input/output error"


def _sha(mp, env):
    mp.setattr(storage_transfer, "_sha256_file", lambda _p: (_ for _ in ()).throw(_oserror(errno.EIO, "Input/output error")))
    return "Input/output error"


def _fsync(mp, env):
    mp.setattr(storage_transfer, "fsync_file", lambda _p: (_ for _ in ()).throw(_oserror(errno.EIO, "Input/output error")))
    return "Input/output error"


def _rename(mp, env):
    real = Path.rename

    def rename(self, target):
        if _only(self, IMG, ".incoming"):
            raise _oserror(errno.EXDEV, "Invalid cross-device link")
        return real(self, target)

    mp.setattr(Path, "rename", rename)
    return "Invalid cross-device link"


def _fsync_library(mp, env):
    real = storage_transfer.fsync_dir

    def fsync_dir(path):
        if Path(path) == env.root:
            raise _oserror(errno.EIO, "Input/output error")
        return real(path)

    mp.setattr(storage_transfer, "fsync_dir", fsync_dir)
    return "Input/output error"


LOCAL_PULL_STEPS = [_free_space, _incoming_mkdir, _get_stream_mkdir, _get_stream_open, _get_stream_write,
                    _stat_after_download, _sha, _fsync, _rename, _fsync_library]


@pytest.mark.parametrize("inject", LOCAL_PULL_STEPS, ids=lambda f: f.__name__.strip("_"))
def test_a_local_oserror_in_a_pull_is_a_sentence_of_ours_and_not_a_failure_of_the_secondary(env, monkeypatch, caplog, inject):
    caplog.set_level(logging.WARNING)
    strerror = inject(monkeypatch, env)
    seen = env.seen(env.pull(_pull_client(env)))
    assert seen["state"] == "failed", seen
    _clean(seen, strerror)
    assert seen["last_error"] is None, seen              # the secondary answered; the disk that failed is ours
    _in_log(caplog, strerror)


# --- the pull handler: what stays as it was -----------------------------------------------------------------

def test_a_connection_refused_is_still_a_failure_of_the_secondary_with_one_sentence_of_ours(env, caplog):
    caplog.set_level(logging.WARNING)
    client = _pull_client(env, json_error=ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"))
    seen = env.seen(env.pull(client))
    assert seen["state"] == "failed"
    assert "Connection refused" not in seen["error"] + seen["journal"]
    assert seen["error"].endswith(ENDS)
    assert seen["last_error"] == seen["error"]           # "לא ענה" is still recorded on the secondary


def test_a_connection_reset_in_the_middle_of_a_file_is_still_a_failure_of_the_secondary(env, caplog):
    caplog.set_level(logging.WARNING)
    conn = _Conn([b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n"], reset_when_empty=True)
    seen = env.seen(env.pull(_Client(conn, manifest=env.manifest)))
    assert seen["state"] == "failed"
    assert "החיבור למשני נותק" in seen["error"] and seen["error"].endswith(ENDS)
    assert "Connection reset" not in seen["error"] + seen["journal"]
    assert seen["last_error"] == seen["error"]
    assert "Connection reset by peer" in caplog.text


def test_an_exception_that_is_not_ours_gets_one_fixed_sentence_and_is_not_a_contact_failure(env, caplog):
    caplog.set_level(logging.WARNING)
    client = _pull_client(env, json_error=sqlite3.OperationalError(f"unable to open /srv/{SECRET}/primary.db"))
    seen = env.seen(env.pull(client))
    assert seen["state"] == "failed"
    assert SECRET not in seen["error"] + seen["journal"] and seen["error"].endswith(ENDS)
    assert seen["last_error"] is None
    assert SECRET in caplog.text


def test_a_sentence_of_ours_still_reaches_the_operator_as_it_is(env):
    wrong = _http("200 OK", b"not the bytes the manifest names")
    seen = env.seen(env.pull(_pull_client(env, answers=[wrong, wrong])))
    assert seen["state"] == "failed"
    assert "אימות נכשל" in seen["error"] and "sha256" in seen["error"]
    assert seen["error"] in seen["journal"]
    assert seen["last_error"] is None                    # the secondary answered; a wrong hash is not a lost channel


def test_an_interserver_client_error_alone_still_reaches_the_operator_and_is_a_contact_failure(env):
    seen = env.seen(env.pull(_pull_client(env, json_error=storage_client.InterserverClientError("החיבור אינו פתוח"))))
    assert seen["error"] == "החיבור אינו פתוח" and seen["last_error"] == "החיבור אינו פתוח"


# --- the push handler -----------------------------------------------------------------------------------------

def _push_client(**kw) -> _Client:
    return _Client(_Conn([_http("100 Continue")], **kw))


def test_a_local_read_error_in_a_push_is_a_sentence_of_ours_and_not_a_failure_of_the_secondary(env, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)

    def tar_stream(_folder, _image_id):
        yield b"x" * 10
        raise _oserror(errno.EIO, "Input/output error")

    monkeypatch.setattr("server.library.archive.tar_stream", tar_stream)
    seen = env.seen(env.push(_push_client()))
    assert seen["state"] == "failed", seen
    _clean(seen, "Input/output error")
    assert "החיבור למשני נותק" not in seen["error"]      # it was not the connection
    assert seen["last_error"] is None
    _in_log(caplog, "Input/output error")


def test_a_connection_that_drops_in_a_push_is_still_a_failure_of_the_secondary(env, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr("server.library.archive.tar_stream", lambda _f, _i: iter([b"x" * 10]))
    seen = env.seen(env.push(_push_client(fail_send_from=2)))      # the first send is the request head
    assert seen["state"] == "failed"
    assert "החיבור למשני נותק" in seen["error"] and seen["error"].endswith(ENDS)
    assert "Broken pipe" not in seen["error"] + seen["journal"]
    assert seen["last_error"] == seen["error"]
    assert "Broken pipe" in caplog.text


# --- the client itself ----------------------------------------------------------------------------------------

def _get(tmp_path, conn: _Conn, **kw):
    client = _Client(conn)
    dest = tmp_path / "incoming" / "deeper" / FIRST
    return client.get_stream(f"/images/{IMG}/files/{FIRST}", "t" * 64, dest, **kw), dest


def test_get_stream_says_a_local_disk_failure_in_a_sentence_of_ours(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    # the folder the destination sits in is made by `get_stream`; the first call to ``mkdir`` raises
    real = Path.mkdir

    def mkdir(self, *a, **k):
        if self.name == "deeper":
            raise _oserror(errno.EROFS, "Read-only file system")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "mkdir", mkdir)
    with pytest.raises(storage_client.InterserverClientError) as caught:
        _get(tmp_path, _Conn([_http("200 OK", PARTITION_BYTES)]))
    assert SECRET not in str(caught.value) and "Read-only" not in str(caught.value) and str(caught.value).endswith(ENDS)
    assert SECRET in caplog.text and "Read-only file system" in caplog.text
    assert not (tmp_path / "incoming" / "deeper").exists()


def test_get_stream_says_an_unreadable_partial_file_in_a_sentence_of_ours(tmp_path, monkeypatch):
    dest = tmp_path / "incoming" / "deeper" / FIRST
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"part")
    real = Path.stat

    def stat(self, *a, **k):
        if self.name == FIRST:
            raise _oserror(errno.EIO, "Input/output error")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "stat", stat)
    with pytest.raises(storage_client.InterserverClientError) as caught:
        _get(tmp_path, _Conn([_http("206 Partial Content", PARTITION_BYTES)]))
    assert SECRET not in str(caught.value) and "Input/output" not in str(caught.value)
    assert "נותק" not in str(caught.value) and str(caught.value).endswith(ENDS)


def test_get_stream_says_a_failed_progress_callback_on_the_local_disk_in_a_sentence_of_ours(tmp_path):
    def progress(_n):
        raise _oserror(errno.EIO, "Input/output error")      # what the free-space guard of a pull raises

    with pytest.raises(storage_client.InterserverClientError) as caught:
        _get(tmp_path, _Conn([_http("200 OK", PARTITION_BYTES)]), on_progress=progress)
    assert SECRET not in str(caught.value) and "Input/output" not in str(caught.value)
    assert str(caught.value).endswith(ENDS)


def test_get_stream_still_says_a_dropped_connection_as_a_connection_failure(tmp_path):
    conn = _Conn([b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n"], reset_when_empty=True)
    with pytest.raises(storage_client.InterserverClientError) as caught:
        _get(tmp_path, conn)
    assert "החיבור למשני נותק" in str(caught.value) and "Connection reset" not in str(caught.value)


def test_get_stream_still_writes_the_file_when_nothing_fails(tmp_path):
    got, dest = _get(tmp_path, _Conn([_http("200 OK", PARTITION_BYTES)]))
    assert got == len(PARTITION_BYTES) and dest.read_bytes() == PARTITION_BYTES


def test_put_stream_says_a_local_read_failure_in_a_sentence_of_ours_and_not_as_a_dropped_connection(caplog):
    caplog.set_level(logging.WARNING)

    def chunks():
        yield b"abc"
        raise _oserror(errno.EIO, "Input/output error")

    with pytest.raises(storage_client.InterserverClientError) as caught:
        _Client(_Conn([_http("100 Continue")])).put_stream(f"/images/{IMG}", "t" * 64, chunks(), 10)
    assert SECRET not in str(caught.value) and "Input/output" not in str(caught.value)
    assert "נותק" not in str(caught.value) and str(caught.value).endswith(ENDS)
    assert SECRET in caplog.text


def test_put_stream_still_says_a_failed_send_as_a_dropped_connection():
    with pytest.raises(storage_client.InterserverClientError) as caught:
        _Client(_Conn([_http("100 Continue")], fail_send_from=2)).put_stream(f"/images/{IMG}", "t" * 64, iter([b"abc"]), 3)
    assert "החיבור למשני נותק" in str(caught.value) and "Broken pipe" not in str(caught.value)
