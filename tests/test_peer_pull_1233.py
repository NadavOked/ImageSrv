"""#1233 part three: an image goes from secondary A straight to secondary B, and the primary stays the only root of trust.

**Three real servers on loopback** (the primary is the full app; A and B are `InterserverTLSServer`s, paired for real):
the grant token, the key binding and the sha256 check are exercised over mTLS, not through fakes.

What is proved:
  * the grant: one image, one transfer, B's key only, each file once, no Range, dead on expiry and on revoke, and a
    request without a registered token is refused without a journal line (noise) while misuse of a known one is journaled;
  * B (`peer_pull`): connects pinned to A's fingerprint, checks every file against the **primary's** sha256 (A can lie
    consistently and still not get in), refuses what it cannot check, and leaves nothing behind on any failure;
  * the primary (`peer_route`): off by default; on, the image arrives from A without a single byte pushed; and each way a
    step can fail -- no source, the grant, the connection, the sha256, a lost answer -- falls back to the primary with a
    journal line that names the stage, and the image still lands, verified;
  * the token never reaches a journal or a transfer row.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import types
from pathlib import Path
from urllib.parse import quote

import pytest

pytest.importorskip("OpenSSL", reason="pyOpenSSL נדרש ל-mTLS הבין-שרתי (#740)")

from conftest import MANIFEST_256, MANIFEST_500, PARTITION_BYTES, write_image
from test_storage_transfer import _Ctx, _wait

from server import db
from server.interserver import api as interserver_api
from server.interserver import auth as interserver_auth
from server.interserver import (
    peer_grants,
    peer_pull,
    storage_client,
    storage_nodes,
    storage_transfer,
)
from server.interserver import source_routing as sr
from server.library.images import ImageLibrary, streamed_partitions

pytestmark = pytest.mark.skipif(
    not interserver_auth.can_export_keying_material(),
    reason="אין יכולת tls-exporter (pyOpenSSL) — channel-binding לא ניתן לאימות",
)

IMAGE = MANIFEST_256["id"]
OTHER = MANIFEST_500["id"]
FILES = [p["file"] for p in streamed_partitions(MANIFEST_256)]
USER = ("noc", "admin")
TID = "a" * 32
LIE = b"a different partition, claimed honestly by its own manifest"


# --- the three servers --------------------------------------------------------------------------------------------

def _secondary(tmp_path: Path, name: str) -> dict:
    conn = db.connect(tmp_path / f"{name}.db")
    db.set_setting(conn, storage_nodes.ROLE_KEY, "secondary")
    root = tmp_path / f"{name}_images"
    root.mkdir()
    ctx = _Ctx(conn, ImageLibrary(root), str(tmp_path / name))
    ident = storage_nodes.ensure_identity(conn, tmp_path / name, host_sans=["127.0.0.1"])
    srv = interserver_api.InterserverTLSServer(ctx, "127.0.0.1", 0, ident["cert_pem"], ident["key_pem"],
                                               data_dir=str(tmp_path / name)).start()
    return {"conn": conn, "ctx": ctx, "ident": ident, "server": srv, "port": srv.port, "root": root,
            "url": f"https://127.0.0.1:{srv.port}/api/interserver/v1"}


def _pair(server: dict, sec: dict, tmp_path: Path, label: str) -> str:
    data_dir = tmp_path / "data"
    ident = storage_nodes.ensure_identity(server["ctx"].conn, data_dir, host_sans=["127.0.0.1"])
    code = interserver_auth.open_pairing_window(sec["conn"])
    result = storage_client.pair_secondary(
        sec["url"], code=code, expected_secondary_spki=sec["ident"]["server_spki"],
        cert_pem=ident["cert_pem"], key_pem=ident["key_pem"], primary_id=ident["node_id"])
    cred_dir = data_dir / "secondaries"
    cred_dir.mkdir(parents=True, exist_ok=True)
    cred = cred_dir / f"{result['secondary_id']}.token"
    interserver_auth.write_credential_0600(cred, result["token"])
    return storage_nodes.enroll_node(
        server["ctx"].conn, USER, label=label, base_url=sec["url"], node_id=result["secondary_id"],
        pinned_spki=sec["ident"]["server_spki"], client_cert_ref=interserver_auth.certificate_ref(ident["cert_pem"]),
        credential_ref=str(cred), protocol_version="2.1")


@pytest.fixture()
def trio(server, tmp_path):
    """The primary (has every image), A (has IMAGE, on its disk) and B (empty), both paired. Routing is still off."""
    a, b = _secondary(tmp_path, "a"), _secondary(tmp_path, "b")
    write_image(a["root"], MANIFEST_256)
    nid_a, nid_b = _pair(server, a, tmp_path, "HAIFA-A"), _pair(server, b, tmp_path, "HAIFA-B")
    yield {"server": server, "a": a, "b": b, "nid_a": nid_a, "nid_b": nid_b, "data_dir": tmp_path / "data"}
    for sec in (a, b):
        with contextlib.suppress(Exception):                                 # a test may have stopped it already
            sec["server"].stop()


def _route_on(t: dict) -> None:
    conn = t["server"]["ctx"].conn
    db.set_setting(conn, sr.ENABLED, "true")
    sr.set_route(conn, t["nid_b"], USER, location="חיפה", preferred_source=t["nid_a"])


def _journal(conn) -> list[tuple[str, str]]:
    return [(r["event"], r["detail"]) for r in conn.execute("SELECT event, detail FROM journal")]


def _events(conn, prefix: str) -> list[str]:
    return [e for e, _ in _journal(conn) if e.startswith(prefix)]


def _transfer(t: dict) -> dict:
    admin = t["server"]["admin"]
    resp = admin.post(f"/api/console/storage-nodes/{t['nid_b']}/transfer", json={"image_id": IMAGE})
    assert resp.status_code == 200, resp.text
    return _wait(admin, t["nid_b"], resp.json()["id"])


def _spy_wire(monkeypatch, *, forbid_push: bool = False) -> list[dict]:
    """Records every body the primary sends to a secondary on `/pull-from-peer`; optionally makes a push impossible."""
    seen: list[dict] = []
    real = storage_client.PinnedMTLSClient.send_answer

    def spy(self, method, path, token, body, headers=None, timeout=None):
        if path == "/pull-from-peer":
            seen.append(body)
        return real(self, method, path, token, body, headers=headers, timeout=timeout)

    monkeypatch.setattr(storage_client.PinnedMTLSClient, "send_answer", spy)
    if forbid_push:
        def no_push(*_a, **_k):
            raise AssertionError("the primary pushed the image; it should have come from A")
        monkeypatch.setattr(storage_client.PinnedMTLSClient, "put_stream", no_push)
    return seen


def _image_files(root: Path, image: str = IMAGE) -> dict:
    """The partition files (bytes) and the manifest (parsed) of an image dir -- what a direct pull carries; the index
    sidecars are derived later. Parsed, because a push copies the manifest's bytes and a pull writes it again."""
    folder = root / image
    out: dict = {n: (folder / n).read_bytes() for n in FILES}
    out["manifest.json"] = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    return out


# --- the grant (server A) -----------------------------------------------------------------------------------------

def _issue(t: dict, *, image: str = IMAGE, transfer: str = TID, spki: str | None = None, token: str | None = None) -> str:
    """What the primary does: registers a grant on A over its normal parent channel. Returns the token."""
    token = token or peer_grants.new_token()
    conn = t["server"]["ctx"].conn
    client, parent_token = storage_nodes.node_client(conn, t["data_dir"], storage_nodes.node_row(conn, t["nid_a"]))
    with client:
        status, answer = client.send_answer("POST", "/pull-grants", parent_token, {
            "token_hash": peer_grants.token_hash(token), "image_id": image, "transfer_id": transfer,
            "grantee_spki": spki or t["b"]["ident"]["server_spki"]})
    assert status == 200, answer
    return token


def _read(t: dict, who: dict, token: str, name: str, dest: Path, *, image: str = IMAGE) -> bytes:
    """What B does: one GET of one file from A with the grant token, presenting `who`'s certificate."""
    client = storage_client.PinnedMTLSClient("127.0.0.1", t["a"]["port"], expected_secondary_spki=t["a"]["ident"]["server_spki"],
                                             cert_pem=who["ident"]["cert_pem"], key_pem=who["ident"]["key_pem"])
    with client:
        client.get_stream(f"/images/{image}/files/{quote(name, safe='')}", token, dest)
    return dest.read_bytes()


def test_a_grant_serves_each_file_once_to_the_key_it_names(trio, tmp_path):
    token = _issue(trio)
    assert _read(trio, trio["b"], token, FILES[0], tmp_path / "f0") == PARTITION_BYTES
    assert _read(trio, trio["b"], token, FILES[1], tmp_path / "f1") == PARTITION_BYTES       # the other file: its own first read
    with pytest.raises(storage_client.InterserverClientError, match=r"\(403\).*כבר הוגש"):
        _read(trio, trio["b"], token, FILES[0], tmp_path / "again")


def test_a_grant_is_useless_with_any_other_certificate_and_is_not_burned_by_trying(trio, tmp_path):
    token = _issue(trio)
    primary_like = {"ident": storage_nodes.identity(trio["server"]["ctx"].conn)}            # a real, valid, different key
    with pytest.raises(storage_client.InterserverClientError, match=r"\(403\).*אחר"):
        _read(trio, primary_like, token, FILES[0], tmp_path / "x")
    assert _read(trio, trio["b"], token, FILES[0], tmp_path / "ok") == PARTITION_BYTES       # B still can: the refusal marked nothing
    assert "storage_peer_grant_refused" in _events(trio["a"]["conn"], "storage_peer_grant")  # a known token used wrongly is journaled


def test_a_grant_is_for_one_image(trio, tmp_path):
    write_image(trio["a"]["root"], MANIFEST_500)
    token = _issue(trio)
    with pytest.raises(storage_client.InterserverClientError, match=r"\(403\).*אימג' אחר"):
        _read(trio, trio["b"], token, MANIFEST_500["partitions"][0]["file"], tmp_path / "x", image=OTHER)


def test_an_unregistered_token_is_refused_and_is_not_a_journal_line(trio, tmp_path):
    before = len(_journal(trio["a"]["conn"]))
    with pytest.raises(storage_client.InterserverClientError, match=r"\(403\).*אינו מוכר"):
        _read(trio, trio["b"], peer_grants.new_token(), FILES[0], tmp_path / "x")
    assert len(_journal(trio["a"]["conn"])) == before


def test_a_grant_is_dead_after_revoke(trio, tmp_path):
    token = _issue(trio)
    conn = trio["server"]["ctx"].conn
    client, parent_token = storage_nodes.node_client(conn, trio["data_dir"], storage_nodes.node_row(conn, trio["nid_a"]))
    with client:
        status, answer = client.send_answer("POST", "/pull-grants/revoke", parent_token, {"transfer_id": TID})
    assert (status, answer["revoked"]) == (200, 1)
    with pytest.raises(storage_client.InterserverClientError, match=r"\(403\)"):
        _read(trio, trio["b"], token, FILES[0], tmp_path / "x")


def test_a_grant_that_expired_before_the_first_read_is_dead(trio, tmp_path, monkeypatch):
    monkeypatch.setattr(peer_grants, "START_TTL_S", 0.0)
    token = _issue(trio)
    with pytest.raises(storage_client.InterserverClientError, match=r"\(403\).*פג תוקפו"):
        _read(trio, trio["b"], token, FILES[0], tmp_path / "x")


def test_a_grant_read_refuses_a_range(trio, tmp_path):
    token = _issue(trio)
    partial = tmp_path / "partial"
    partial.write_bytes(PARTITION_BYTES[:3])                      # the client then asks for "bytes=3-"
    with pytest.raises(storage_client.InterserverClientError, match=r"\(400\).*Range"):
        _read(trio, trio["b"], token, FILES[0], partial)


def test_only_the_parent_can_register_a_grant(trio):
    """B is a secondary, with a valid certificate -- and still not A's parent."""
    b = trio["b"]
    client = storage_client.PinnedMTLSClient("127.0.0.1", trio["a"]["port"], expected_secondary_spki=trio["a"]["ident"]["server_spki"],
                                             cert_pem=b["ident"]["cert_pem"], key_pem=b["ident"]["key_pem"])
    with client:
        status, _ = client.send_answer("POST", "/pull-grants", "x" * 64, {
            "token_hash": "0" * 64, "image_id": IMAGE, "transfer_id": TID, "grantee_spki": b["ident"]["server_spki"]})
    assert status == 401


def test_a_grant_for_an_image_a_does_not_have_is_refused(trio):
    conn = trio["server"]["ctx"].conn
    client, parent_token = storage_nodes.node_client(conn, trio["data_dir"], storage_nodes.node_row(conn, trio["nid_a"]))
    with client:
        status, answer = client.send_answer("POST", "/pull-grants", parent_token, {
            "token_hash": "0" * 64, "image_id": OTHER, "transfer_id": TID, "grantee_spki": "1" * 64})
    assert (status, answer["code"]) == (404, "peer_grant_no_image")


# --- the grant book, on a fake clock ------------------------------------------------------------------------------

class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _book():
    clock = _Clock()
    book = peer_grants.GrantBook(clock)
    token = peer_grants.new_token()
    book.issue(hashed=peer_grants.token_hash(token), image_id=IMAGE, transfer_id=TID, grantee_spki="b" * 64)
    return clock, book, token


def test_the_book_the_start_window_and_the_transfer_window_are_different_clocks():
    clock, book, token = _book()
    clock.now += peer_grants.START_TTL_S - 1
    book.authorize(token, peer_spki="b" * 64, image_id=IMAGE, filename="f1")               # started just in time ...
    clock.now += peer_grants.TRANSFER_TTL_S - 1
    book.authorize(token, peer_spki="b" * 64, image_id=IMAGE, filename="f2")               # ... and then has the long window
    clock.now += 2
    with pytest.raises(peer_grants.GrantRefused) as err:
        book.authorize(token, peer_spki="b" * 64, image_id=IMAGE, filename="f3")
    assert err.value.code == "peer_grant_unknown"


def test_the_book_never_started_dies_at_the_start_window():
    clock, book, token = _book()
    clock.now += peer_grants.START_TTL_S + 1
    with pytest.raises(peer_grants.GrantRefused) as err:
        book.authorize(token, peer_spki="b" * 64, image_id=IMAGE, filename="f1")
    assert err.value.code == "peer_grant_unknown"


@pytest.mark.parametrize("kwargs, code", [
    ({"peer_spki": "c" * 64}, "peer_grant_wrong_peer"), ({"peer_spki": ""}, "peer_grant_wrong_peer"),
    ({"image_id": OTHER}, "peer_grant_wrong_image")])
def test_the_book_each_binding_is_checked(kwargs, code):
    _, book, token = _book()
    args = {"peer_spki": "b" * 64, "image_id": IMAGE, "filename": "f1", **kwargs}
    with pytest.raises(peer_grants.GrantRefused) as err:
        book.authorize(token, **args)
    assert err.value.code == code


def test_the_book_spki_case_does_not_matter_and_the_filename_is_once():
    _, book, token = _book()
    book.authorize(token, peer_spki="B" * 64, image_id=IMAGE, filename="f1")
    with pytest.raises(peer_grants.GrantRefused) as err:
        book.authorize(token, peer_spki="b" * 64, image_id=IMAGE, filename="f1")
    assert err.value.code == "peer_grant_file_served"


@pytest.mark.parametrize("hashed, spki, transfer", [("zz", "b" * 64, TID), ("0" * 64, "short", TID), ("0" * 64, "b" * 64, "no")])
def test_the_book_refuses_a_malformed_grant(hashed, spki, transfer):
    with pytest.raises(peer_grants.GrantRefused) as err:
        peer_grants.GrantBook().issue(hashed=hashed, image_id=IMAGE, transfer_id=transfer, grantee_spki=spki)
    assert err.value.code == "peer_grant_bad_request"


def test_the_book_is_bounded_and_a_duplicate_is_refused(monkeypatch):
    monkeypatch.setattr(peer_grants, "MAX_GRANTS", 2)
    book = peer_grants.GrantBook()
    for n in range(2):
        book.issue(hashed=f"{n:064x}", image_id=IMAGE, transfer_id=TID, grantee_spki="b" * 64)
    with pytest.raises(peer_grants.GrantRefused) as full:
        book.issue(hashed=f"{9:064x}", image_id=IMAGE, transfer_id=TID, grantee_spki="b" * 64)
    with pytest.raises(peer_grants.GrantRefused) as dup:
        book.issue(hashed=f"{0:064x}", image_id=IMAGE, transfer_id=TID, grantee_spki="b" * 64)
    assert (full.value.code, dup.value.code) == ("peer_grant_full", "peer_grant_bad_request")


# --- server B: pulling from A, checked against the primary's manifest --------------------------------------------------

def _body(t: dict, granted: str, **over) -> dict:
    manifest = {k: v for k, v in t["server"]["ctx"].library.get(IMAGE).items() if not k.startswith("_")}
    total = sum((Path(t["server"]["ctx"].library.get(IMAGE)["_dir"]) / f).stat().st_size for f in FILES)
    body = {"image_id": IMAGE, "transfer_id": TID, "location_id": "loc_local", "token": granted,
            "source": {"url": t["a"]["url"], "spki": t["a"]["ident"]["server_spki"]},
            "manifest": manifest, "total_bytes": total, "deadline_seconds": 60}
    body.update(over)
    return body


def _pull(t: dict, body: dict) -> dict:
    return peer_pull.run(t["b"]["ctx"], image_id=IMAGE, body=body)


def _failed(t: dict, body: dict) -> peer_pull.PeerPullError:
    with pytest.raises(peer_pull.PeerPullError) as err:
        _pull(t, body)
    assert IMAGE not in t["b"]["ctx"].library.scan(), "nothing may enter the library on a failure"
    assert not (t["b"]["root"] / storage_transfer.INCOMING / IMAGE).exists(), "nothing may be left in the staging area"
    return err.value


def _lie_at_a(t: dict) -> None:
    """A serves other bytes, **and** its own manifest agrees with them: only the primary's sha256 can catch it."""
    folder = Path(t["a"]["ctx"].library.get(IMAGE)["_dir"])
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for part in manifest["partitions"]:
        if part.get("file"):
            (folder / part["file"]).write_bytes(LIE)
            part["sha256"] = hashlib.sha256(LIE).hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def test_b_pulls_from_a_and_the_image_lands_verified(trio):
    done = _pull(trio, _body(trio, _issue(trio)))
    assert done["ok"] is True and done["id"] == IMAGE
    assert _image_files(trio["b"]["root"]) == _image_files(Path(trio["server"]["ctx"].library.root))
    assert not (trio["b"]["root"] / storage_transfer.INCOMING / IMAGE).exists()
    assert _events(trio["b"]["conn"], "storage_peer_pull") == ["storage_peer_pull_done"]


def test_b_refuses_an_a_that_lies_even_when_the_lie_is_consistent(trio):
    _lie_at_a(trio)
    err = _failed(trio, _body(trio, _issue(trio)))
    assert err.code == "peer_sha" and "הראשי" in err.detail
    assert _events(trio["b"]["conn"], "storage_peer_pull") == ["storage_peer_pull_failed"]


def test_b_refuses_the_wrong_fingerprint_for_a(trio):
    """The primary sent a fingerprint that is not A's key: the TLS handshake fails, and nothing is requested."""
    body = _body(trio, _issue(trio))
    body["source"]["spki"] = "e" * 64
    assert _failed(trio, body).code == "peer_connect"
    assert not peer_grants.book_of(trio["a"]["ctx"])._grants[peer_grants.token_hash(body["token"])].started


def test_b_cannot_connect_to_a_that_is_down(trio):
    body = _body(trio, _issue(trio))
    trio["a"]["server"].stop()
    assert _failed(trio, body).code == "peer_connect"


def test_b_reports_a_refused_token_as_a_refused_token(trio):
    token = _issue(trio)
    trio["a"]["ctx"]._peer_grants._grants.clear()                 # A forgot it (a restart does exactly this)
    assert _failed(trio, _body(trio, token)).code == "peer_grant_refused"


def test_b_stops_at_its_own_deadline(trio, monkeypatch):
    ticks = iter([0.0] + [10_000.0] * 50)
    monkeypatch.setattr(peer_pull, "time", types.SimpleNamespace(monotonic=lambda: next(ticks)))
    err = _failed(trio, _body(trio, _issue(trio), deadline_seconds=5))
    assert err.code == "peer_timeout" and "5" in err.detail


def test_b_without_room_refuses_before_the_first_byte(trio, monkeypatch):
    monkeypatch.setattr(storage_transfer, "_free_bytes", lambda _path: 1)
    token = _issue(trio)
    assert _failed(trio, _body(trio, token)).code == "peer_space"
    assert not peer_grants.book_of(trio["a"]["ctx"])._grants[peer_grants.token_hash(token)].started


def test_b_refuses_an_image_it_already_has(trio):
    write_image(trio["b"]["root"], MANIFEST_256)
    with pytest.raises(peer_pull.PeerPullError) as err:
        _pull(trio, _body(trio, _issue(trio)))
    assert err.value.code == "peer_exists"


def test_b_refuses_what_it_cannot_check(trio):
    body = _body(trio, _issue(trio))
    body["manifest"]["db_update"] = {"file": "db.auth"}
    assert _failed(trio, body).code == "peer_unsupported"


def test_b_refuses_a_second_pull_of_the_same_image(trio):
    peer_pull._busy.add(IMAGE)
    try:
        assert _failed(trio, _body(trio, _issue(trio))).code == "peer_busy"
    finally:
        peer_pull._busy.discard(IMAGE)


@pytest.mark.parametrize("change", [
    {"token": "no-prefix"}, {"token": 5}, {"source": {"url": "http://x:1", "spki": "a" * 64}},
    {"source": {"url": "https://127.0.0.1:1", "spki": "short"}}, {"transfer_id": "x"},
    {"deadline_seconds": 0}, {"deadline_seconds": peer_grants.TRANSFER_TTL_S + 1}, {"deadline_seconds": True},
    {"total_bytes": 0}, {"total_bytes": "9"}, {"manifest": None}])
def test_b_refuses_a_malformed_order_before_touching_anything(trio, change):
    assert _failed(trio, _body(trio, _issue(trio), **change)).code == "peer_bad_request"


def test_b_refuses_a_manifest_file_with_no_sha256(trio):
    body = _body(trio, _issue(trio))
    del body["manifest"]["partitions"][0]["sha256"]
    assert _failed(trio, body).code == "peer_bad_request"


def test_b_refuses_a_manifest_of_another_image(trio):
    body = _body(trio, _issue(trio))
    body["manifest"]["id"] = OTHER
    assert _failed(trio, body).code == "peer_bad_request"


def test_only_the_parent_can_order_a_pull(trio):
    a = trio["a"]                                                  # a valid secondary certificate, but not B's parent
    client = storage_client.PinnedMTLSClient("127.0.0.1", trio["b"]["port"], expected_secondary_spki=trio["b"]["ident"]["server_spki"],
                                             cert_pem=a["ident"]["cert_pem"], key_pem=a["ident"]["key_pem"])
    with client:
        status, _ = client.send_answer("POST", "/pull-from-peer", "x" * 64, _body(trio, peer_grants.new_token()))
    assert status == 401


def test_the_order_must_be_a_json_object(trio):
    conn = trio["server"]["ctx"].conn
    client, parent_token = storage_nodes.node_client(conn, trio["data_dir"], storage_nodes.node_row(conn, trio["nid_b"]))
    with client:
        status, answer = client.send_answer("POST", "/pull-from-peer", parent_token, ["not", "an", "object"])
    assert (status, answer["code"]) == (400, "peer_bad_request")


# --- the primary: routing on, and every way back --------------------------------------------------------------------

def _no_token_anywhere(t: dict, bodies: list[dict]) -> None:
    secrets = {b["token"] for b in bodies}
    assert secrets and all(s.startswith("pg_") for s in secrets)
    for sec in (t["server"]["ctx"], t["a"]["ctx"], t["b"]["ctx"]):
        blob = json.dumps(_journal(sec.conn))
        rows = json.dumps([dict(r) for r in sec.conn.execute("SELECT * FROM storage_transfers")]) if sec is t["server"]["ctx"] else ""
        assert not any(s in blob or s in rows for s in secrets)
        assert not any(peer_grants.token_hash(s) in blob for s in secrets)


def test_with_routing_on_the_image_comes_from_a_and_not_from_the_primary(trio, monkeypatch):
    _route_on(trio)
    wire = _spy_wire(monkeypatch, forbid_push=True)
    row = _transfer(trio)
    assert row["state"] == "done" and row["error"] is None, row
    assert _image_files(trio["b"]["root"]) == _image_files(Path(trio["server"]["ctx"].library.root))
    primary = _events(trio["server"]["ctx"].conn, "storage_transfer")
    assert primary == ["storage_transfer_start", "storage_transfer_peer_source", "storage_transfer_done"]
    assert _events(trio["a"]["conn"], "storage_peer") == ["storage_peer_grant"]
    assert _events(trio["b"]["conn"], "storage_peer") == ["storage_peer_pull_done"]
    assert _events(trio["b"]["conn"], "storage_image_received") == []                    # nothing was pushed to B
    # what the primary told B: A's real key fingerprint, A's address, the grant token, and its own manifest
    (body,) = wire
    assert body["source"] == {"url": trio["a"]["url"], "spki": trio["a"]["ident"]["server_spki"]}
    assert body["manifest"]["partitions"] == trio["server"]["ctx"].library.get(IMAGE)["partitions"]
    # and the grant is gone once the transfer ended, however it ended
    assert peer_grants.book_of(trio["a"]["ctx"])._grants == {}
    _no_token_anywhere(trio, wire)


def test_with_routing_off_nothing_changes_even_with_a_preferred_source(trio, monkeypatch):
    sr.set_route(trio["server"]["ctx"].conn, trio["nid_b"], USER, location="חיפה", preferred_source=trio["nid_a"])
    wire = _spy_wire(monkeypatch)
    assert _transfer(trio)["state"] == "done"
    assert wire == []
    assert _events(trio["server"]["ctx"].conn, "storage_transfer_peer") == []
    assert _events(trio["a"]["conn"], "storage_peer") == []
    assert _events(trio["b"]["conn"], "storage_image_received") == ["storage_image_received"]   # it was pushed, as before


def _fell_back(t: dict, code: str, wire: list[dict]) -> None:
    """The transfer finished from the primary; the journal says at which stage the direct path stopped; no secret leaked."""
    primary = t["server"]["ctx"].conn
    fallbacks = [d for e, d in _journal(primary) if e == "storage_transfer_peer_fallback"]
    assert len(fallbacks) == 1 and f": {code}:" in fallbacks[0] and "מועבר מהראשי" in fallbacks[0], fallbacks
    assert _events(primary, "storage_transfer_")[-1] == "storage_transfer_done"
    assert _events(t["b"]["conn"], "storage_image_received") == ["storage_image_received"]     # the primary's push is what landed
    assert _image_files(t["b"]["root"]) == _image_files(Path(t["server"]["ctx"].library.root))
    if wire:
        _no_token_anywhere(t, wire)


def test_a_that_lies_about_the_bytes_falls_back_and_b_gets_the_real_image(trio, monkeypatch):
    _route_on(trio)
    _lie_at_a(trio)
    wire = _spy_wire(monkeypatch)
    assert _transfer(trio)["state"] == "done"
    _fell_back(trio, "peer_sha", wire)
    assert _events(trio["b"]["conn"], "storage_peer_pull") == ["storage_peer_pull_failed"]
    assert peer_grants.book_of(trio["a"]["ctx"])._grants == {}


def test_a_grant_that_a_refuses_falls_back(trio, monkeypatch):
    _route_on(trio)
    monkeypatch.setattr(peer_grants, "START_TTL_S", 0.0)          # A registers it, and it is already dead when B arrives
    wire = _spy_wire(monkeypatch)
    assert _transfer(trio)["state"] == "done"
    _fell_back(trio, "peer_grant_refused", wire)


def test_a_that_does_not_have_the_image_is_skipped_by_name(trio, monkeypatch):
    _route_on(trio)
    import shutil
    shutil.rmtree(trio["a"]["root"] / IMAGE)
    wire = _spy_wire(monkeypatch)
    assert _transfer(trio)["state"] == "done"
    _fell_back(trio, "peer_no_source", wire)
    assert wire == [] and _events(trio["a"]["conn"], "storage_peer") == []
    detail = next(d for e, d in _journal(trio["server"]["ctx"].conn) if e == "storage_transfer_peer_fallback")
    assert "HAIFA-A" in detail and "אין לו את האימג'" in detail


def test_a_that_is_down_is_skipped_by_name_and_is_not_a_yes(trio, monkeypatch):
    _route_on(trio)
    trio["a"]["server"].stop()
    wire = _spy_wire(monkeypatch)
    assert _transfer(trio)["state"] == "done"
    _fell_back(trio, "peer_no_source", wire)
    detail = next(d for e, d in _journal(trio["server"]["ctx"].conn) if e == "storage_transfer_peer_fallback")
    assert "HAIFA-A" in detail and "לא ענה" in detail


def test_an_image_with_a_file_that_cannot_be_checked_goes_from_the_primary(trio, monkeypatch):
    _route_on(trio)
    folder = Path(trio["server"]["ctx"].library.get(IMAGE)["_dir"])
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    manifest["db_update"] = {"file": FILES[0]}
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    wire = _spy_wire(monkeypatch)
    assert _transfer(trio)["state"] == "done"
    _fell_back(trio, "peer_unsupported", wire)
    assert wire == []


def test_a_lost_answer_from_b_falls_back_on_a_fresh_connection(trio, monkeypatch):
    """B's answer never came (here: the client gave up). The connection's state is then unknown, so the primary opens a
    new one -- and the push on it works."""
    _route_on(trio)
    real = storage_client.PinnedMTLSClient.send_answer
    opened = []

    def lose_it(self, method, path, token, body, headers=None, timeout=None):
        if path == "/pull-from-peer":
            raise storage_client.InterserverTimeout("אין תשובה")
        return real(self, method, path, token, body, headers=headers, timeout=timeout)

    real_open = storage_client.PinnedMTLSClient.open
    monkeypatch.setattr(storage_client.PinnedMTLSClient, "send_answer", lose_it)
    monkeypatch.setattr(storage_client.PinnedMTLSClient, "open", lambda self: (opened.append(self.port), real_open(self))[1])
    assert _transfer(trio)["state"] == "done"
    _fell_back(trio, "peer_unreachable", [])
    assert opened.count(trio["b"]["port"]) >= 2                    # the first open, and the fresh one after the lost answer
    assert peer_grants.book_of(trio["a"]["ctx"])._grants == {}


def test_a_transfer_that_lost_both_sides_fails_in_name(trio, monkeypatch):
    """B's answer is lost and B's connection cannot be reopened: the primary has no way to continue, and says so."""
    _route_on(trio)
    real = storage_client.PinnedMTLSClient.send_answer
    real_open = storage_client.PinnedMTLSClient.open
    opens = {"b": 0}

    def lose_it(self, method, path, token, body, headers=None, timeout=None):
        if path == "/pull-from-peer":
            raise storage_client.InterserverTimeout("אין תשובה")
        return real(self, method, path, token, body, headers=headers, timeout=timeout)

    def open_once(self):
        if self.port == trio["b"]["port"]:
            opens["b"] += 1
            if opens["b"] > 1:
                raise storage_client.InterserverClientError("נסגר")
        return real_open(self)

    monkeypatch.setattr(storage_client.PinnedMTLSClient, "send_answer", lose_it)
    monkeypatch.setattr(storage_client.PinnedMTLSClient, "open", open_once)
    row = _transfer(trio)
    assert row["state"] == "failed" and "לא נפתח מחדש" in row["error"], row
    assert _events(trio["b"]["conn"], "storage_image_received") == []


# --- #4937: the direct pull says what crossed and how long, as measured -------------------------------------------------

def _answer_edited(monkeypatch, edit) -> None:
    """B's answer to `/pull-from-peer` as the primary receives it, after `edit(answer)` -- a destination that miscounts or is mute."""
    real = storage_client.PinnedMTLSClient.send_answer

    def spy(self, method, path, token, body, headers=None, timeout=None):
        status, answer = real(self, method, path, token, body, headers=headers, timeout=timeout)
        if path == "/pull-from-peer":
            edit(answer)
        return status, answer

    monkeypatch.setattr(storage_client.PinnedMTLSClient, "send_answer", spy)


def _done_line(conn) -> str:
    return next(d for e, d in _journal(conn) if e == "storage_transfer_done")


def test_a_direct_pull_journals_the_bytes_and_seconds_it_measured(trio, monkeypatch):
    _route_on(trio)
    _spy_wire(monkeypatch, forbid_push=True)
    row = _transfer(trio)
    assert row["state"] == "done", row
    on_disk = sum((trio["b"]["root"] / IMAGE / f).stat().st_size for f in FILES)
    for conn, event in ((trio["b"]["conn"], "storage_peer_pull_done"), (trio["server"]["ctx"].conn, "storage_transfer_done")):
        line = next(d for e, d in _journal(conn) if e == event)
        found = re.search(r"(\d+) בייטים ב-([\d.]+) שניות", line)
        assert found is not None, line
        assert int(found.group(1)) == on_disk and float(found.group(2)) >= 0
        assert "אזהרה" not in line
    assert row["bytes_sent"] == on_disk


def test_a_destination_that_counted_other_bytes_than_the_plan_is_a_warning_and_the_count_is_kept(trio, monkeypatch):
    _route_on(trio)
    _spy_wire(monkeypatch, forbid_push=True)
    _answer_edited(monkeypatch, lambda answer: answer.update(bytes=7))
    row = _transfer(trio)
    line = _done_line(trio["server"]["ctx"].conn)
    assert row["state"] == "done" and "אזהרה" in line and "7 בייטים" in line, (row, line)
    assert row["bytes_sent"] == 7 != row["bytes_total"]


def test_a_destination_that_did_not_say_the_bytes_is_not_measured_and_not_the_plan(trio, monkeypatch):
    _route_on(trio)
    _spy_wire(monkeypatch, forbid_push=True)
    _answer_edited(monkeypatch, lambda answer: answer.pop("bytes"))
    row = _transfer(trio)
    line = _done_line(trio["server"]["ctx"].conn)
    assert row["state"] == "done" and "לא נמדד" in line, (row, line)
    assert row["bytes_sent"] != row["bytes_total"]
