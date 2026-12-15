"""#5197 -- the four py/path-injection sinks CodeQL flagged on public PR #333.

The guards existed but sat away from the sink (or checked one variable while the action ran on another), so
the scanner did not see them. Each site now resolves the path (`realpath`), checks it against the root, and
acts on the **resolved** value. What is pinned here is behaviour, not the shape of the code:

* ``_clear_incoming`` (storage_transfer.py rmtree/exists): acts on the path it checked; a symlink out of
  `.incoming`, or to a sibling, or a `..`, removes nothing.
* ``PinnedMTLSClient.get_stream`` (storage_client.py mkdir): a destination that resolves outside its root is
  refused before the network is touched and before any folder or file is created.
* ``peer_pull._download`` (peer_pull.py stat): a manifest name that resolves outside `incoming` is refused
  before ``get_stream`` is called.

Nothing is written outside ``tmp_path``. Symlinks need a POSIX host (the lab VM).
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path

import pytest

from server.interserver import peer_pull, storage_client, storage_transfer


def _symlink(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, link, target_is_directory=target.is_dir())


# --- storage_transfer._clear_incoming (alerts 1334 rmtree, 1335 exists) ------------------------------------

def test_clear_incoming_removes_the_folder_and_acts_on_the_path_it_checked(tmp_path, monkeypatch):
    real = tmp_path / "real"
    staging = real / ".incoming" / "img1"
    staging.mkdir(parents=True)
    (staging / "p1.bin").write_bytes(b"x" * 10)
    link = tmp_path / "link"                                   # the library root reached through a symlink
    _symlink(link, real)
    seen: list[str] = []
    real_rmtree = shutil.rmtree

    def spy(path, *args, **kwargs):
        seen.append(os.fspath(path))
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", spy)
    storage_transfer._clear_incoming(link / ".incoming" / "img1")
    assert not staging.exists()
    assert seen == [os.path.realpath(staging)], seen            # the checked value, not the unresolved one


def test_clear_incoming_removes_a_plain_staging_folder(tmp_path):
    staging = tmp_path / "lib" / ".incoming" / "img1"
    staging.mkdir(parents=True)
    (staging / "p1.bin").write_bytes(b"x")
    storage_transfer._clear_incoming(staging)
    assert not staging.exists()
    assert (tmp_path / "lib" / ".incoming").is_dir()


def test_clear_incoming_refuses_a_symlink_out_of_incoming(tmp_path, caplog):
    area = tmp_path / "lib" / ".incoming"
    area.mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.bin").write_bytes(b"keep")
    _symlink(area / "img1", victim)
    with caplog.at_level(logging.WARNING):
        storage_transfer._clear_incoming(area / "img1")
    assert (victim / "keep.bin").read_bytes() == b"keep"
    assert "not cleared" in caplog.text


def test_clear_incoming_refuses_a_symlink_to_a_sibling_staging_folder(tmp_path, caplog):
    """A symlink child of `.incoming` resolves to a sibling inside `.incoming`: the old `rmtree(path)` never followed
    it, and acting on the resolved value must not start to. Nothing is removed, and the log says it was refused."""
    area = tmp_path / "lib" / ".incoming"
    other = area / "other"
    other.mkdir(parents=True)
    (other / "keep.bin").write_bytes(b"keep")
    _symlink(area / "img1", other)
    with caplog.at_level(logging.WARNING):
        storage_transfer._clear_incoming(area / "img1")
    assert (other / "keep.bin").read_bytes() == b"keep"
    assert "not cleared" in caplog.text


def test_clear_incoming_refuses_a_dotdot_that_leaves_incoming(tmp_path, caplog):
    area = tmp_path / "lib" / ".incoming"
    area.mkdir(parents=True)
    victim = tmp_path / "lib" / "victim"
    victim.mkdir()
    (victim / "keep.bin").write_bytes(b"keep")
    with caplog.at_level(logging.WARNING):
        storage_transfer._clear_incoming(area / ".." / "victim")
    assert (victim / "keep.bin").read_bytes() == b"keep"
    assert "not cleared" in caplog.text


# --- storage_client.PinnedMTLSClient.get_stream (alert 1333 mkdir) ------------------------------------------

class _Conn:
    """A connection that answers one 200 with `body`, and remembers whether anything was sent."""

    def __init__(self, body: bytes = b"hello"):
        self.sent: list[bytes] = []
        self._buf = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body

    def limit(self, *_a, **_k) -> None:
        pass

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def recv(self, n: int) -> bytes:
        out, self._buf = self._buf[:n], self._buf[n:]
        return out


def _client(conn: _Conn) -> storage_client.PinnedMTLSClient:
    client = storage_client.PinnedMTLSClient("127.0.0.1", 1, expected_secondary_spki="0" * 64, cert_pem=b"", key_pem=b"")
    client._conn = conn
    return client


def test_get_stream_refuses_a_destination_that_is_a_symlink_out_of_its_folder(tmp_path):
    inside = tmp_path / "incoming"
    inside.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    _symlink(inside / "p1.bin", outside / "stolen.bin")        # a dangling link: following it would create the file
    conn = _Conn()
    with pytest.raises(storage_client.InterserverClientError):
        _client(conn).get_stream("/images/x/files/p1", "t" * 64, inside / "p1.bin")
    assert not (outside / "stolen.bin").exists()
    assert conn.sent == []                                     # refused before the network was touched


def test_get_stream_with_a_root_refuses_dotdot_and_creates_no_folder(tmp_path):
    root = tmp_path / "incoming"
    root.mkdir()
    conn = _Conn()
    with pytest.raises(storage_client.InterserverClientError):
        _client(conn).get_stream("/images/x/files/p1", "t" * 64, root / ".." / "newdir" / "p1.bin", root=root)
    assert not (tmp_path / "newdir").exists()                  # the mkdir sink did not run
    assert conn.sent == []


def test_get_stream_with_a_root_refuses_a_symlinked_subfolder_out_of_it(tmp_path):
    root = tmp_path / "incoming"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    _symlink(root / "sub", outside)
    conn = _Conn()
    with pytest.raises(storage_client.InterserverClientError):
        _client(conn).get_stream("/images/x/files/p1", "t" * 64, root / "sub" / "p1.bin", root=root)
    assert list(outside.iterdir()) == []
    assert conn.sent == []


@pytest.mark.parametrize("with_root", [False, True])
def test_get_stream_still_writes_a_destination_inside_its_folder(tmp_path, with_root):
    root = tmp_path / "incoming"
    dest = root / "deeper" / "p1.bin"                           # the parent is created, as before
    got = _client(_Conn(b"hello")).get_stream("/images/x/files/p1", "t" * 64, dest, **({"root": root} if with_root else {}))
    assert got == 5
    assert dest.read_bytes() == b"hello"


# --- peer_pull._download (alert 1349 stat) --------------------------------------------------------------------

class _FakeClient:
    streams: list[Path] = []

    def __init__(self, *_a, **_k):
        pass

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def get_stream(self, _path, _token, dest, **_kw) -> int:
        _FakeClient.streams.append(Path(dest))
        Path(dest).write_bytes(b"data")
        return 4


def _download(tmp_path, monkeypatch, files, prepare=None):
    _FakeClient.streams = []
    monkeypatch.setattr(peer_pull.storage_nodes, "identity", lambda _conn: {"cert_pem": b"", "key_pem": b""})
    monkeypatch.setattr(peer_pull.storage_client, "PinnedMTLSClient", _FakeClient)
    root = tmp_path / "lib"
    incoming = root / ".incoming" / "img1"
    incoming.mkdir(parents=True)
    if prepare is not None:
        prepare(incoming)
    req = {"host": "127.0.0.1", "port": 1, "spki": "0" * 64, "token": "t", "deadline": 3600.0}
    ctx = type("Ctx", (), {"conn": None})()
    return incoming, peer_pull._download(ctx, "img1", req, files, incoming, root, time.monotonic())


def test_download_refuses_a_manifest_name_that_leaves_incoming(tmp_path, monkeypatch):
    with pytest.raises(peer_pull.PeerPullError):
        _download(tmp_path, monkeypatch, ["../escape.bin"])
    assert _FakeClient.streams == []
    assert not (tmp_path / "lib" / ".incoming" / "escape.bin").exists()


def test_download_refuses_a_name_that_is_a_symlink_out_of_incoming(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(peer_pull.PeerPullError):
        _download(tmp_path, monkeypatch, ["p1.bin"], prepare=lambda inc: _symlink(inc / "p1.bin", outside / "stolen.bin"))
    assert _FakeClient.streams == []
    assert not (outside / "stolen.bin").exists()


def test_download_of_plain_names_still_counts_the_bytes_on_disk(tmp_path, monkeypatch):
    incoming, done = _download(tmp_path, monkeypatch, ["p1.bin", "p2.bin"])
    assert done == 8
    assert sorted(p.name for p in incoming.iterdir()) == ["p1.bin", "p2.bin"]
    assert all(p.parent == incoming for p in _FakeClient.streams)
