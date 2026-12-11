"""#5244 (child of #5176, wave 2 of #2215): behavioural tests for server/console totp, write_copies, boot_entries_api,
community_models and data, written for the mutations the existing tests did not catch.

The routers are built on their own with a database and a tiny ASGI wrapper that stands in for the console session
(`auth.PEER_SCOPE_KEY`), so a test says who asks (admin or deploy) in one header and needs no full server.
"""

from __future__ import annotations

import base64
import json
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from server import db
from server.agent import bootentries, cloner_cpu
from server.brain import memory_view
from server.console import auth, totp, write_copies
from server.console import community_models as community_api
from server.console import data as data_api
from server.console.boot_entries_api import CLASSROOM_V2, create_boot_entries_router
from server.disks.write_backup import _dir
from server.net import pxe_log
from server.system import community_models as community_store

MAC = "aa:bb:cc:00:00:01"
ROLE_HEADER = b"x-test-role"


class _Session:
    """Who asks: the header `x-test-role` (admin / deploy) becomes the console session of the request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            role = dict(scope["headers"]).get(ROLE_HEADER)
            if role:
                scope[auth.PEER_SCOPE_KEY] = ("noc" if role == b"admin" else "labtech", role.decode())
        await self.app(scope, receive, send)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def _client(*routers) -> TestClient:
    app = FastAPI()
    for router in routers:
        app.include_router(router)
    return TestClient(_Session(app), raise_server_exceptions=False)


ADMIN = {"x-test-role": "admin"}
DEPLOY = {"x-test-role": "deploy"}


def _group(role: str) -> str:
    return {"cloner": "grp_CLONERS", "build": "grp_BUILD", "classroom": "grp_room1"}[role]


def _machine(conn, mac: str, role: str) -> None:
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '01', ?, '2026-01-01T00:00:00+00:00')",
                 (mac, _group(role)))
    conn.commit()


# ============================================================ totp (RFC 6238, SHA-1, appendix B)

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()   # the RFC 6238 appendix B key, built here so no base32 literal sits in the tree


@pytest.mark.parametrize("when,code", [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"),
                                       (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")])
def test_the_code_is_the_rfc_6238_six_digit_code(when, code):
    assert totp.totp_code(RFC_SECRET, when=when) == code


def test_the_step_is_thirty_seconds_and_the_code_has_six_digits():
    assert (totp.STEP_SECONDS, totp.DIGITS, totp.WINDOW) == (30, 6, 1)
    assert totp.totp_code(RFC_SECRET, when=59) == totp.totp_code(RFC_SECRET, when=30)
    assert totp.totp_code(RFC_SECRET, when=59) != totp.totp_code(RFC_SECRET, when=60)


def test_the_secret_is_read_in_any_case_with_or_without_padding():
    expected = totp.totp_code(RFC_SECRET, when=59)
    assert totp.totp_code(RFC_SECRET.lower(), when=59) == expected
    assert totp.totp_code("MFRGGZDFMY", when=59) == totp.totp_code("MFRGGZDFMY======", when=59)


def test_verify_returns_the_step_it_matched_and_accepts_one_step_each_way():
    step = 1111111109 // 30
    code_now = totp.totp_code(RFC_SECRET, when=1111111109)
    assert totp.verify_totp(RFC_SECRET, code_now, when=1111111109) == step
    for delta in (-1, 1):
        shifted = totp.totp_code(RFC_SECRET, when=(step + delta) * 30)
        assert totp.verify_totp(RFC_SECRET, shifted, when=1111111109) == step + delta
    for delta in (-2, 2):
        assert totp.verify_totp(RFC_SECRET, totp.totp_code(RFC_SECRET, when=(step + delta) * 30), when=1111111109) is None


def test_the_window_can_be_narrowed_and_widened():
    step = 1111111109 // 30
    neighbour = totp.totp_code(RFC_SECRET, when=(step + 1) * 30)
    assert totp.verify_totp(RFC_SECRET, neighbour, window=0, when=1111111109) is None
    far = totp.totp_code(RFC_SECRET, when=(step - 2) * 30)
    assert totp.verify_totp(RFC_SECRET, far, window=2, when=1111111109) == step - 2


@pytest.mark.parametrize("code", ["", None, "28708", "2870822", "abcdef", "28708a"])
def test_a_code_that_is_not_six_ascii_digits_is_refused(code):
    assert totp.verify_totp(RFC_SECRET, code, when=59) is None


def test_surrounding_spaces_are_ignored_and_an_empty_secret_never_verifies():
    assert totp.verify_totp(RFC_SECRET, " 287082\n", when=59) == 59 // 30
    assert totp.verify_totp("", "287082", when=59) is None
    assert totp.verify_totp("", totp.totp_code("", when=59), when=59) is None   # even the code an empty key would give


def test_a_new_secret_is_160_bits_of_base32_and_never_repeats():
    first, second = totp.new_secret(), totp.new_secret()
    assert first != second and len(first) == 32 and first == first.upper() and "=" not in first
    assert len(totp._key(first)) == 20


def test_the_otpauth_url_carries_label_secret_and_issuer_quoted():
    assert totp.otpauth_url("a b", "SECRET") == "otpauth://totp/ImageSrv:a%20b?secret=SECRET&issuer=ImageSrv"
    assert totp.otpauth_url("u", "S", issuer="Image Srv") == "otpauth://totp/Image%20Srv:u?secret=S&issuer=Image%20Srv"


# ============================================================ write_copies (extra: the release edges)

BID = "a" * 32


def _copy_router(conn, data_dir):
    router = APIRouter(prefix="/api/console")
    _current, admin_only = auth.dependencies(conn)
    write_copies.register(router, SimpleNamespace(conn=conn, data_dir=data_dir), admin_only)
    return router


def _released(conn) -> list[str]:
    return [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'write_backup_admin_released'")]


def test_an_unreadable_record_is_still_released_and_the_journal_says_so(conn, tmp_path):
    folder = _dir(tmp_path, "WD-1")
    folder.mkdir(parents=True)
    (folder / f"{BID}.json").write_text("not json", encoding="utf-8")
    (folder / f"{BID}.bin").write_bytes(b"x")
    got = _client(_copy_router(conn, tmp_path)).delete(f"/api/console/write-copies/{folder.name}/{BID}", headers=ADMIN)
    assert got.status_code == 200 and got.json() == {"ok": True}
    assert not (folder / f"{BID}.json").exists() and not (folder / f"{BID}.bin").exists()
    assert _released(conn) == ["- serial=WD-1 id=" + BID + " stale=no -- released by noc"]


def test_an_id_that_is_not_32_hex_is_refused_even_when_a_record_of_that_name_exists(conn, tmp_path):
    folder = _dir(tmp_path, "WD-1")
    folder.mkdir(parents=True)
    (folder / "zz.json").write_text(json.dumps({"id": "zz"}), encoding="utf-8")
    got = _client(_copy_router(conn, tmp_path)).delete(f"/api/console/write-copies/{folder.name}/zz", headers=ADMIN)
    assert got.status_code == 400 and (folder / "zz.json").exists() and _released(conn) == []


def test_without_a_data_directory_the_listing_is_503_and_not_a_crash(conn):
    assert _client(_copy_router(conn, None)).get("/api/console/write-copies", headers=ADMIN).status_code == 503


def test_the_release_names_the_admin_who_asked_and_the_machine_of_the_copy(conn, tmp_path):
    folder = _dir(tmp_path, "S4-2")
    folder.mkdir(parents=True)
    meta = {"id": BID, "serial": "S4-2", "created": 1, "mac": MAC, "stale": {"blocks": 2, "at": 5}}
    (folder / f"{BID}.json").write_text(json.dumps(meta), encoding="utf-8")
    (folder / f"{BID}.bin").write_bytes(b"x")
    _client(_copy_router(conn, tmp_path)).delete(f"/api/console/write-copies/{folder.name}/{BID}", headers=ADMIN)
    assert _released(conn) == [f"{MAC} serial=S4-2 id={BID} stale=yes -- released by noc"]
    assert conn.execute("SELECT machine FROM journal WHERE event = 'write_backup_admin_released'").fetchone()[0] == MAC


# ============================================================ boot_entries_api (extra: roles, busy, permissions)

DEAD = {"num": "0003", "label": "ubuntu", "active": True, "kind": "disk", "partuuid": "1111", "dead": True}
LIVE = {"num": "0001", "label": "UEFI PXEv4", "active": True, "kind": "network", "partuuid": None, "dead": False}


def _boot_client(conn) -> TestClient:
    return _client(create_boot_entries_router(SimpleNamespace(conn=conn)))


def _report(conn, mac: str) -> None:
    bootentries.note_report(conn, mac, {"state": "ok", "order": ["0001"], "entries": [LIVE, DEAD]})


def _round(conn, state: str) -> None:
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at)"
                 " VALUES (?, 'img', 1, ?, 'noc', '2026-01-01T00:00:00+00:00')", (f"rr_{state}", state))
    conn.commit()


def _post(client, mac=MAC, nums=("0003",), headers=ADMIN):
    return client.post(f"/api/console/machines/{mac}/boot-entries/clean", json={"nums": list(nums)}, headers=headers)


@pytest.mark.parametrize("state", ["active", "closing"])
def test_a_cloner_is_busy_while_a_room_round_is_active_or_closing(conn, state):
    _machine(conn, MAC, "cloner")
    _report(conn, MAC)
    _round(conn, state)
    client = _boot_client(conn)
    assert client.get(f"/api/console/machines/{MAC}/boot-entries", headers=ADMIN).json()["busy"]
    assert _post(client).status_code == 409


def test_a_closed_round_does_not_keep_a_cloner_busy_and_the_request_is_taken(conn):
    _machine(conn, MAC, "cloner")
    _report(conn, MAC)
    _round(conn, "closed")
    got = _post(_boot_client(conn))
    assert got.status_code == 200 and got.json()["requested"] == 1


def test_a_build_machine_is_not_held_by_a_room_round(conn):
    _machine(conn, MAC, "build")
    _report(conn, MAC)
    _round(conn, "active")
    client = _boot_client(conn)
    assert client.get(f"/api/console/machines/{MAC}/boot-entries", headers=ADMIN).json()["busy"] is None
    assert _post(client).status_code == 200


def test_supported_is_true_for_build_and_cloner_and_false_for_a_classroom_station(conn):
    conn.execute("INSERT INTO groups (id, label, role) VALUES ('grp_room1', 'room', 'classroom')")
    for mac, role in (("aa:bb:cc:00:00:11", "build"), ("aa:bb:cc:00:00:12", "cloner"), ("aa:bb:cc:00:00:13", "classroom")):
        _machine(conn, mac, role)
    client = _boot_client(conn)
    got = {m: client.get(f"/api/console/machines/{m}/boot-entries", headers=ADMIN).json()["supported"]
           for m in ("aa:bb:cc:00:00:11", "aa:bb:cc:00:00:12", "aa:bb:cc:00:00:13")}
    assert list(got.values()) == [True, True, False]
    refused = _post(client, "aa:bb:cc:00:00:13")
    assert refused.status_code == 403 and refused.json()["detail"] == CLASSROOM_V2


def test_a_malformed_mac_is_400_and_an_unknown_machine_404(conn):
    client = _boot_client(conn)
    assert client.get("/api/console/machines/not-a-mac/boot-entries", headers=ADMIN).status_code == 400
    assert client.get(f"/api/console/machines/{MAC}/boot-entries", headers=ADMIN).status_code == 404


def test_the_mac_is_taken_in_any_notation(conn):
    _machine(conn, MAC, "build")
    got = _boot_client(conn).get("/api/console/machines/AA-BB-CC-00-00-01/boot-entries", headers=ADMIN)
    assert got.status_code == 200


def test_a_deploy_user_can_neither_read_nor_request(conn):
    _machine(conn, MAC, "build")
    _report(conn, MAC)
    client = _boot_client(conn)
    assert client.get(f"/api/console/machines/{MAC}/boot-entries", headers=DEPLOY).status_code == 403
    assert _post(client, headers=DEPLOY).status_code == 403
    assert client.get(f"/api/console/machines/{MAC}/boot-entries").status_code == 401


# ============================================================ community_models

def _community_client(conn) -> TestClient:
    return _client(community_api.create_community_models_router(SimpleNamespace(conn=conn)))


def test_an_upload_at_the_size_limit_is_taken_and_one_byte_over_is_413(conn, monkeypatch):
    seen = []
    monkeypatch.setattr(community_store, "MAX_BYTES", 10)
    monkeypatch.setattr(community_store, "load", lambda c, raw, via, user="": seen.append((raw, via, user)) or 3)
    client = _community_client(conn)
    ok = client.post("/api/console/community-models", content=b"x" * 10, headers=ADMIN)
    assert ok.status_code == 200 and ok.json() == {"ok": True, "models": 3}
    over = client.post("/api/console/community-models", content=b"x" * 11, headers=ADMIN)
    assert over.status_code == 413 and len(seen) == 1


def test_the_upload_is_recorded_as_an_upload_by_the_admin_who_sent_it(conn, monkeypatch):
    seen = []
    monkeypatch.setattr(community_store, "load", lambda c, raw, via, user="": seen.append((raw, via, user)) or 0)
    _community_client(conn).post("/api/console/community-models", content=b"{}", headers=ADMIN)
    assert seen == [(b"{}", "upload", "noc")]


def test_a_deploy_user_can_neither_read_nor_upload_community_models(conn):
    client = _community_client(conn)
    assert client.get("/api/console/community-models", headers=DEPLOY).status_code == 403
    assert client.post("/api/console/community-models", content=b"{}", headers=DEPLOY).status_code == 403
    assert client.get("/api/console/community-models", headers=ADMIN).status_code == 200


# ============================================================ data

def _data_client(conn) -> TestClient:
    return _client(data_api.create_console_data_router(SimpleNamespace(conn=conn)))


def test_the_machine_data_carries_cpu_and_the_pxe_verdict_since_the_last_wake(conn, monkeypatch):
    monkeypatch.setattr(cloner_cpu, "history", lambda c, mac: ["cpu", mac])
    monkeypatch.setattr(pxe_log, "since_last_wake", lambda c, mac: f"since-{mac}")
    monkeypatch.setattr(pxe_log, "verdict", lambda c, mac, since: {"verdict_for": mac, "since": since})
    got = _data_client(conn).get(f"/api/console/machines/{MAC.upper()}/data", headers=ADMIN).json()
    assert got["mac"] == MAC and got["cpu"] == ["cpu", MAC]
    assert got["pxe"] == {"verdict_for": MAC, "since": f"since-{MAC}"}


def test_an_unknown_log_is_404_and_a_malformed_mac_is_400(conn):
    client = _data_client(conn)
    assert client.get("/api/console/agent-logs/999999", headers=ADMIN).status_code == 404
    assert client.get("/api/console/machines/zz/data", headers=ADMIN).status_code == 400
    assert client.get("/api/console/machines/zz/memory", headers=ADMIN).status_code == 400


def test_the_memory_of_a_machine_is_asked_by_its_canonical_mac(conn, monkeypatch):
    monkeypatch.setattr(memory_view, "machine", lambda c, mac: {"asked": mac})
    got = _data_client(conn).get("/api/console/machines/AA-BB-CC-00-00-01/memory", headers=ADMIN)
    assert got.json() == {"asked": MAC}


def test_a_deploy_user_sees_none_of_the_machine_data(conn):
    client = _data_client(conn)
    for url in (f"/api/console/machines/{MAC}/data", f"/api/console/machines/{MAC}/memory", "/api/console/agent-logs/1"):
        assert client.get(url, headers=DEPLOY).status_code == 403
        assert client.get(url).status_code == 401
