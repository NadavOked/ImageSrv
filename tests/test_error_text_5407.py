"""The raw text of a local ``OSError`` (a path in the server, a strerror) does not leave the server for **another machine**:
not in the answer a build machine gets for an upload of a direct send, not in what a secondary answers the primary, and
not in the journal or ``tasks.error`` the operator reads. It goes to the server log of the server where it happened
(SECURITY.md, "what the client sees when an action fails").

Same pattern as ``test_error_text_4919``, on the other side of the wire:

* ``directchunk`` -- the upload of a chunk index, a BLAKE3 list or a head frame: the answer (400), ``tasks.error`` and the
  journal carry one sentence of ours ("... the details are in the server log"); the status and the failed task stay;
* ``peer_pull`` (a secondary pulling from another) -- the staging folder, the connection, the download and the rename:
  the error the primary gets and the journal of the secondary carry our sentence, with the same code and status;
* ``interserver.api`` -- the file a secondary serves, the free space it reads, a location it could not measure, and the
  tunnel to a machine's monitor;
* ``peer_route`` (the primary asking a secondary to pull) -- the text it writes to its own journal.

What still reaches the other side as it was: a sentence of ours (``InterserverClientError`` alone, the refusal of a
grant, the sha256 mismatch) -- written for the operator, not taken from the system.
"""

from __future__ import annotations

import errno
import json
import logging
import socket
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from conftest import MANIFEST_256, PARTITION_BYTES, write_image
from test_direct_server import HEAD, _index, _setup, _token, _upload
from test_server_room import room, room_server  # noqa: F401 -- room_server is a fixture

from server import db
from server.core import ports
from server.core.tasks import TOKEN_HEADER
from server.interserver import api as interserver_api
from server.interserver import peer_grants, peer_pull, peer_route, storage_client, storage_nodes
from server.library.images import ImageLibrary
from server.rounds import directchunk

SECRET = "imagesrv-5407-secret"                    # an identifiable fragment of a path no other machine may be shown
IMG = "img_5407a1"
FIRST = "p1.esp.pcl.zst"


def _oserror(code: int, strerror: str) -> OSError:
    return OSError(code, strerror, f"/srv/{SECRET}/images/.incoming/{IMG}/{FIRST}")


def _clean(text: str, strerror: str) -> None:
    assert SECRET not in text and strerror not in text, text


class _Ctx:
    def __init__(self, conn, library):
        self.conn = conn
        self.library = library
        self.store = type("_Store", (), {})()


@pytest.fixture()
def ctx(tmp_path):
    conn = db.connect(tmp_path / "s.db")
    root = tmp_path / "images"
    root.mkdir()
    return _Ctx(conn, ImageLibrary(root))


# --- directchunk: the upload of a direct send, answered to the build machine ------------------------------------------

DETAILS = "-- the details are in the server log"


def _state(room_server, task_id: str) -> dict:
    conn = room_server["ctx"].conn
    task = conn.execute("SELECT state, error FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return {"state": task["state"], "error": task["error"] or "",
            "journal": " | ".join(r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'direct_failed'"))}


def _put(room_server, task_id: str, what: str, part: int, body: bytes):
    return room_server["anon"].put(f"/api/v1/direct/{task_id}/{what}/{part}", content=body,
                                   headers={TOKEN_HEADER: _token(room_server, task_id)})


def _cannot_place(mp):
    def place(_raw, _target):
        raise _oserror(errno.ENOSPC, "No space left on device")

    mp.setattr(directchunk.LiveStore, "_place", staticmethod(place))
    return "No space left on device"


def _cannot_read_spool(mp):
    real = Path.read_bytes

    def read_bytes(self):
        if self.name.startswith(directchunk.SPOOL_PREFIX):
            raise _oserror(errno.EIO, "Input/output error")
        return real(self)

    mp.setattr(Path, "read_bytes", read_bytes)
    return "Input/output error"


@pytest.mark.parametrize("what, make, first", [
    ("index", _cannot_place, None),
    ("index", _cannot_read_spool, None),
    ("b3", _cannot_place, "index"),
    ("head", _cannot_place, "index"),
], ids=["index-place", "index-read", "b3-place", "head-place"])
def test_an_upload_the_server_could_not_keep_is_answered_with_a_sentence_of_ours(
        room_server, monkeypatch, caplog, what, make, first):
    opened = _setup(room_server)
    task_id = opened["task_id"]
    index = _index(kind="partclone" if what == "head" else "raw")
    if first is not None:                                                 # the index the b3 list or the head belongs to
        assert _upload(room_server, task_id, "index", 1, index, b3=False).status_code == 200
    caplog.set_level(logging.WARNING)
    strerror = make(monkeypatch)
    body = {"index": index, "b3": bytes(range(32)) * 10, "head": HEAD}[what]
    refused = _put(room_server, task_id, what, 1, body)
    assert refused.status_code == 400, refused.text                       # the status is unchanged
    detail = refused.json()["detail"]
    assert detail.startswith("partition 1: the server could not keep the") and detail.endswith(DETAILS), detail
    seen = _state(room_server, task_id)
    assert seen["state"] == "failed"                                      # a failure that stays visible, with the same sentence
    assert seen["error"] == detail and detail in seen["journal"]
    for text in (detail, seen["error"], seen["journal"]):
        _clean(text, strerror)
    assert SECRET in caplog.text and strerror in caplog.text              # the system's text is in the server log


def test_a_failed_index_store_leaves_no_index_behind(room_server, monkeypatch):
    opened = _setup(room_server)
    _cannot_place(monkeypatch)
    assert _put(room_server, opened["task_id"], "index", 1, _index()).status_code == 400
    assert room_server["ctx"].direct_chunk.store.index(opened["image_id"], 1) is None   # `seal` then refuses it, as before


def test_an_index_that_is_not_an_index_is_still_said_by_name(room_server):
    opened = _setup(room_server)
    refused = _put(room_server, opened["task_id"], "index", 1, b"not an index at all")
    assert refused.status_code == 400
    assert refused.json()["detail"].startswith("partition 1: not a format-2 chunk index (")


# --- peer_pull: a secondary pulling an image from another ----------------------------------------------------------

MANIFEST = {**MANIFEST_256, "id": IMG, "name": "Case Image"}
TOTAL = 2 * len(PARTITION_BYTES)


class _Source:
    """Stands for the client of the source secondary: ``open`` and ``get_stream`` do what the test says."""
    open_error: BaseException | None = None
    stream_error: BaseException | None = None

    def __init__(self, *_a, **_k):
        pass

    def open(self) -> None:
        if _Source.open_error is not None:
            raise _Source.open_error

    def close(self) -> None:
        pass

    def get_stream(self, _path, _token, dest, **_kw) -> int:
        if _Source.stream_error is not None:
            raise _Source.stream_error
        Path(dest).parent.mkdir(parents=True, exist_ok=True)               # as the real client does
        Path(dest).write_bytes(PARTITION_BYTES)
        return len(PARTITION_BYTES)


@pytest.fixture()
def pulling(tmp_path, ctx, monkeypatch):
    primary = tmp_path / "primary_images"
    primary.mkdir()
    write_image(primary, MANIFEST)
    manifest = json.loads((primary / IMG / "manifest.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(peer_pull.storage_nodes, "identity", lambda _conn: {"cert_pem": b"", "key_pem": b""})
    monkeypatch.setattr(peer_pull.storage_client, "PinnedMTLSClient", _Source)
    _Source.open_error = _Source.stream_error = None
    body = {"token": peer_grants.PREFIX + "a" * 40, "source": {"spki": "ab" * 32,
            "url": f"https://127.0.0.1:{ports.INTERSERVER}/api/interserver/v1"},
            "transfer_id": "a" * 32, "deadline_seconds": 600, "total_bytes": TOTAL, "manifest": manifest,
            "location_id": "loc_local", "image_id": IMG}

    def pull() -> peer_pull.PeerPullError:
        with pytest.raises(peer_pull.PeerPullError) as caught:
            peer_pull.run(ctx, image_id=IMG, body=body)
        return caught.value

    pull.ok = lambda: peer_pull.run(ctx, image_id=IMG, body=body)           # type: ignore[attr-defined]
    return pull


def _journal(ctx, event: str) -> str:
    return " | ".join(r["detail"] for r in ctx.conn.execute("SELECT detail FROM journal WHERE event = ?", (event,)))


def _staging(mp, ctx):
    real = Path.mkdir

    def mkdir(self, *a, **k):
        if self == Path(ctx.library.root):
            raise _oserror(errno.EROFS, "Read-only file system")
        return real(self, *a, **k)

    mp.setattr(Path, "mkdir", mkdir)
    return 507, "peer_space", "Read-only file system"


def _connect(_mp, _ctx):
    _Source.open_error = ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused", f"/srv/{SECRET}/sock")
    return 502, "peer_connect", "Connection refused"


def _download(_mp, _ctx):
    _Source.stream_error = _oserror(errno.EIO, "Input/output error")
    return 502, "peer_download", "Input/output error"


def _rename(mp, _ctx):
    real = Path.rename

    def rename(self, target):
        if self.name == IMG and self.parent.name == ".incoming":
            raise _oserror(errno.EXDEV, "Invalid cross-device link")
        return real(self, target)

    mp.setattr(Path, "rename", rename)
    return 500, "peer_enter", "Invalid cross-device link"


@pytest.mark.parametrize("inject", [_staging, _connect, _download, _rename], ids=lambda f: f.__name__.strip("_"))
def test_a_local_oserror_in_a_peer_pull_reaches_neither_the_primary_nor_the_journal(pulling, ctx, monkeypatch, caplog, inject):
    caplog.set_level(logging.WARNING)
    status, code, strerror = inject(monkeypatch, ctx)
    err = pulling()
    assert (err.status, err.code) == (status, code)                      # the failure and its code are unchanged
    _clean(err.detail, strerror)
    assert err.detail.endswith("הפרטים ביומן השרת"), err.detail
    journaled = _journal(ctx, "storage_peer_pull_failed")
    _clean(journaled, strerror)
    assert code in journaled and err.detail in journaled                 # a failure that stays visible
    assert SECRET in caplog.text and strerror in caplog.text             # the system's text is in the server log
    assert not (Path(ctx.library.root) / ".incoming" / IMG).exists()    # and nothing is left behind


def test_what_the_source_said_in_a_sentence_of_ours_still_reaches_the_primary(pulling, ctx):
    _Source.stream_error = storage_client.InterserverClientError(f"/images/{IMG}/files/{FIRST} נכשל (403): ההרשאה לא תקפה")
    err = pulling()
    assert (err.status, err.code) == (502, "peer_grant_refused")         # `_classify` still reads the status from the text
    assert "ההרשאה לא תקפה" in err.detail


def test_a_clean_pull_still_lands_the_image(pulling, ctx):
    answer = pulling.ok()
    assert answer["ok"] is True and answer["id"] == IMG
    assert (Path(ctx.library.root) / IMG / FIRST).read_bytes() == PARTITION_BYTES


# --- interserver.api: what a secondary answers the primary -----------------------------------------------------------

@pytest.fixture()
def no_auth(monkeypatch):
    monkeypatch.setattr(interserver_api, "authenticate_parent", lambda *_a, **_k: None)


def test_an_unreadable_file_is_a_404_with_a_sentence_of_ours(ctx, tmp_path, monkeypatch, caplog, no_auth):
    caplog.set_level(logging.WARNING)
    write_image(Path(ctx.library.root), MANIFEST)
    real = ctx.library.file_path

    class Unreadable(type(Path())):
        def stat(self, *_a, **_k):
            raise _oserror(errno.EIO, "Input/output error")

    monkeypatch.setattr(ctx.library, "file_path", lambda image_id, name: Unreadable(real(image_id, name)))
    with pytest.raises(interserver_api.PairError) as caught:
        interserver_api.image_file_plan(ctx, None, token="t", protocol_version="2.1", image_id=IMG, filename=FIRST)
    assert caught.value.status == 404
    _clean(caught.value.detail, "Input/output error")
    assert caught.value.detail.endswith("הפרטים ביומן השרת")
    assert SECRET in caplog.text and "Input/output error" in caplog.text


def test_an_unreadable_free_space_is_a_507_with_a_sentence_of_ours(ctx, monkeypatch, caplog, no_auth):
    caplog.set_level(logging.WARNING)

    def usage(_path):
        raise _oserror(errno.EIO, "Input/output error")

    monkeypatch.setattr(interserver_api.shutil, "disk_usage", usage)
    with pytest.raises(interserver_api.PairError) as caught:
        interserver_api.receive_image_precheck(ctx, None, token="t", protocol_version="2.1", image_id=IMG,
                                               content_length=1000)
    assert caught.value.status == 507
    _clean(caught.value.detail, "Input/output error")
    assert caught.value.detail.endswith("הפרטים ביומן השרת")
    assert SECRET in caplog.text


def test_a_location_that_could_not_be_measured_is_still_named_not_measured_without_the_text(ctx, tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    from server.storage import locations as sl
    other = {"id": "loc_aaaaaaaa", "name": "NAS", "type": "local", "mount_point": str(tmp_path / "nas"), "state": "connected"}
    monkeypatch.setattr(sl, "list_rows", lambda _conn: [
        {"id": sl.LOCAL_ID, "name": sl.LOCAL_NAME, "type": "local", "mount_point": str(ctx.library.root), "state": "connected"},
        other])
    monkeypatch.setattr(interserver_api.shutil, "disk_usage",
                        lambda _p: (_ for _ in ()).throw(_oserror(errno.EIO, "Input/output error")))
    said = interserver_api._space_refusal(ctx, ctx.library, sl.LOCAL_ID, need=10, keep=0, free=1)
    assert '"NAS" (loc_aaaaaaaa) — לא נמדד' in said
    _clean(said, "Input/output error")
    assert SECRET in caplog.text


class _Wire:
    def __init__(self):
        self.sent = b""

    def sendall(self, data: bytes) -> None:
        self.sent += data

    def answer(self) -> tuple[int, dict]:
        head, _, body = self.sent.partition(b"\r\n\r\n")
        return int(head.split(b" ")[1]), json.loads(body)


class _Machine:
    def settimeout(self, _t) -> None:
        pass

    def close(self) -> None:
        pass


def _tunnel(monkeypatch, connect=None, handshake=None) -> _Wire:
    from server.console import monitor as monitor_module
    mac = "aa:bb:cc:dd:ee:ff"
    monkeypatch.setattr(interserver_api, "monitor_target", lambda *_a, **_k: (mac, "127.0.0.1", "secret"))
    monkeypatch.setattr(monitor_module, "keep_alive", lambda _s: None)

    def connect_to(*_a, **_k):
        if connect is not None:
            raise connect
        return _Machine()

    def shake(_machine, _secret):
        raise handshake

    monkeypatch.setattr(socket, "create_connection", connect_to)
    monkeypatch.setattr(interserver_api, "authenticate_machine_sync", shake)
    wire = _Wire()
    server = type("_Server", (), {"ctx": None})()
    interserver_api.InterserverTLSServer._monitor_tunnel(
        server, wire, None, None, f"{interserver_api._PREFIX}/monitor/{mac}", {}, b"")
    return wire


@pytest.mark.parametrize("failure, status, kept", [
    ("connect", 502, "שירות המוניטור במכונה אינו זמין"),
    ("handshake", 512, "המוניטור לא השלים את לחיצת-היד"),
])
def test_a_monitor_tunnel_that_fails_answers_the_primary_with_a_sentence_of_ours(monkeypatch, caplog, failure, status, kept):
    caplog.set_level(logging.WARNING)
    error = ConnectionResetError(errno.ECONNRESET, "Connection reset by peer", f"/srv/{SECRET}/sock")
    wire = _tunnel(monkeypatch, connect=error if failure == "connect" else None,
                   handshake=error if failure == "handshake" else None)
    got_status, body = wire.answer()
    assert got_status == status                                           # the status is unchanged
    assert body["detail"].startswith(kept) and body["detail"].endswith("הפרטים ביומן השרת"), body
    _clean(body["detail"], "Connection reset by peer")
    assert "Connection reset by peer" in caplog.text


# --- peer_route: the primary's own journal ----------------------------------------------------------------------------

def test_a_failed_call_is_a_sentence_of_ours_in_the_primary_journal_whatever_the_error(caplog):
    caplog.set_level(logging.WARNING)
    stage = peer_route._unreachable('שרת המקור "HAIFA"', _oserror(errno.EHOSTUNREACH, "No route to host"))
    assert stage.code == "peer_unreachable"
    _clean(stage.detail, "No route to host")
    assert stage.detail.endswith("הפרטים ביומן השרת") and "לא ענה" in stage.detail
    assert SECRET in caplog.text
    ours = peer_route._unreachable("שרת היעד", storage_client.InterserverClientError("החיבור אינו פתוח"))
    assert ours.detail == "שרת היעד לא ענה: החיבור אינו פתוח"             # our own sentence, as it was


def test_a_connection_that_could_not_be_reopened_says_so_without_the_system_text(caplog):
    caplog.set_level(logging.WARNING)

    class Gone:
        def close(self) -> None:
            pass

        def open(self) -> None:
            raise _oserror(errno.ECONNREFUSED, "Connection refused")

    with pytest.raises(RuntimeError) as caught:
        peer_route._reopen(Gone())
    _clean(str(caught.value), "Connection refused")
    assert "לא נפתח מחדש" in str(caught.value) and str(caught.value).endswith("הפרטים ביומן השרת")
    assert SECRET in caplog.text
