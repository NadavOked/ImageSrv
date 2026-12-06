"""#404 slice 2: the server side of a one-time ISO boot -- the request, the answer's `iso_boot`, and what
/boot serves to iPXE (the script by MAC, and the ISO with Range).

Every way it cannot work ends where the machine ends today, in the open: no `iso_boot` in the answer, the
request `failed` with its reason in the console, and a journal line."""

from __future__ import annotations

import hashlib
import json

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from boot import iso_serve
from server.app import create_boot_app, create_console_app, create_runtime
from server.console import users
from server.db import set_setting
from server.library import iso_boot, isos

BUILD = "aa:bb:cc:00:00:10"
OTHER = "aa:bb:cc:00:00:11"
CLONER = "aa:bb:cc:00:00:20"


def _iso(*, boot: bool = True, size: int = 300_000) -> bytes:
    body = bytearray(b"\xa5" * size)
    body[:isos.PVD_AT] = b"\0" * isos.PVD_AT
    body[isos.PVD_AT:isos.PVD_AT + 7] = b"\x01CD001\x01"
    if boot:
        body[isos.BOOT_AT:isos.BOOT_AT + len(isos.BOOT_RECORD)] = isos.BOOT_RECORD
    return bytes(body)


def _admit(store, tmp_path, name, raw):
    temp = tmp_path / f"{name}.tmp"
    temp.write_bytes(raw)
    return store.admit(temp, name=name, folder="", filename=f"{name}.iso", size=len(raw),
                       sha256=hashlib.sha256(raw).hexdigest(), user="noc")


@pytest.fixture()
def env(tmp_path, images_root):
    from fakesend import Recorder                                  # noqa: PLC0415

    boot = tmp_path / "bootdir"
    boot.mkdir()
    (boot / "ipxe.efi").write_bytes(b"efi")
    (boot / "ipxe.lkrn").write_bytes(b"lkrn")
    (boot / "ipxe.build-info").write_text("ipxe_tag=v2.0.0\nboot_port=7711\n", encoding="utf-8")
    rt = create_runtime(tmp_path / "data", images_root, "http://10.44.12.10:7712", boot_dir=boot,
                        sender_runner=Recorder(block=True), wol_send=lambda _: None)
    users.create(rt.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    console = TestClient(create_console_app(rt))
    assert console.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
    for group, macs in (("grp_BUILD", [BUILD, OTHER]), ("grp_CLONERS", [CLONER])):
        text = "".join(f"{m} m{i}\n" for i, m in enumerate(macs))
        assert console.post("/api/console/machines/import", json={"group_id": group, "text": text}).status_code == 200
    store = isos.IsoStore(rt.library.root)
    raw = _iso()
    meta = _admit(store, tmp_path, "Win", raw)
    yield {"rt": rt, "console": console, "boot": TestClient(create_boot_app(rt)), "bootdir": boot,
           "iso": meta["id"], "raw": raw, "store": store, "tmp": tmp_path}
    rt.ctx.chunk.stop()


def _request(env, mac=BUILD, iso=None):
    return env["console"].post("/api/console/iso-boot", json={"mac": mac, "iso_id": iso or env["iso"]})


def _menu(env, mac=BUILD) -> str:
    response = env["boot"].get(f"/boot/menu?mac={mac}")
    assert response.status_code == 200
    return response.text


def _state(env, mac=BUILD):
    listed = env["console"].get("/api/console/iso-boot").json()["requests"]
    return next((r for r in listed if r["mac"] == mac), None)


def _journal(env, event):
    rows = env["rt"].conn.execute("SELECT detail FROM journal WHERE event = ?", (event,)).fetchall()
    return [r["detail"] for r in rows]


def test_a_request_makes_the_next_menu_an_iso_boot_and_only_that_one(env):
    assert _request(env).status_code == 200
    first = _menu(env)
    assert "--id iso {" in first and f"# iso: {env['iso']}" in first
    assert "--id iso {" not in _menu(env), "one-time: the second boot is the usual decision"
    assert _state(env)["state"] == "armed"
    assert _journal(env, "iso_boot_armed")


def test_the_request_is_for_that_machine_only(env):
    _request(env)
    assert "--id iso {" not in _menu(env, OTHER)
    assert _state(env)["state"] == "pending"


def test_a_cloner_gets_the_bios_loader_and_the_agent_as_its_fallback(env):
    assert _request(env, CLONER).status_code == 200
    text = _menu(env, CLONER)
    assert "ipxe.lkrn" in text and "function try_agent" in text and "--id local" not in text


def test_an_expired_request_fails_in_the_open_and_the_machine_boots_as_today(env):
    _request(env)
    key = iso_boot.KEY + BUILD
    row = env["rt"].conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    record = json.loads(row["value"])
    record["expires"] = 1.0
    set_setting(env["rt"].conn, key, json.dumps(record))
    assert "--id iso {" not in _menu(env)
    assert _state(env)["state"] == "failed" and "פגה" in _state(env)["reason"]
    assert _journal(env, "iso_boot_refused")


def test_a_missing_loader_is_refused_when_asked_and_when_it_vanishes_before_the_boot(env):
    (env["bootdir"] / "ipxe.efi").unlink()
    response = _request(env)
    assert response.status_code == 400 and "ipxe.efi" in response.json()["detail"]
    (env["bootdir"] / "ipxe.efi").write_bytes(b"efi")
    assert _request(env).status_code == 200
    (env["bootdir"] / "ipxe.efi").unlink()
    assert "--id iso {" not in _menu(env)
    assert _state(env)["state"] == "failed" and "ipxe.efi" in _state(env)["reason"]


def _build_info(env, text):
    (env["bootdir"] / "ipxe.build-info").write_text(text, encoding="utf-8")


def test_an_ipxe_built_for_another_port_is_refused_in_the_open(env):
    """The generic iPXE chains to `:<port>/boot/ipxe` with the port it was built for. A server on another
    --boot-port would send the machine to a port nobody listens on: the request is refused, with the reason in
    Hebrew in GET /iso-boot and a journal line, and the machine boots as it does today."""
    _build_info(env, "ipxe_tag=v2.0.0\nboot_port=9000\n")
    response = _request(env)
    assert response.status_code == 400 and "9000" in response.json()["detail"] and "7711" in response.json()["detail"]
    shown = _state(env)
    assert shown["state"] == "failed" and "נבנה לפורט 9000" in shown["reason"] and "--boot-port" in shown["reason"], shown
    assert any("נבנה לפורט 9000" in line for line in _journal(env, "iso_boot_refused"))
    assert "--id iso {" not in _menu(env)


def test_a_request_made_before_the_binary_changed_fails_at_the_menu_not_at_the_machine(env):
    assert _request(env).status_code == 200
    _build_info(env, "boot_port=9000\n")
    assert "--id iso {" not in _menu(env)
    assert _state(env)["state"] == "failed" and "נבנה לפורט 9000" in _state(env)["reason"]
    assert any("נבנה לפורט 9000" in line for line in _journal(env, "iso_boot_refused"))


@pytest.mark.parametrize("text", ["", "ipxe_tag=v2.0.0\n", "boot_port=\n", "boot_port=seven\n"])
def test_a_build_info_that_does_not_say_the_port_is_unknown_not_fine(env, text):
    _build_info(env, text)
    response = _request(env)
    assert response.status_code == 400 and "לא ניתן לדעת" in response.json()["detail"]


def test_no_build_info_at_all_is_unknown_not_fine(env):
    (env["bootdir"] / "ipxe.build-info").unlink()
    response = _request(env)
    assert response.status_code == 400 and "ipxe.build-info" in response.json()["detail"]


def test_an_iso_that_is_gone_or_has_no_boot_record_is_refused(env):
    data = _admit(env["store"], env["tmp"], "Data", _iso(boot=False))
    refused = _request(env, iso=data["id"])
    assert refused.status_code == 400 and "El Torito" in refused.json()["detail"]
    assert _request(env, iso="iso_000000").status_code == 400
    assert _request(env, iso=5).status_code == 400


def test_a_machine_with_a_round_or_a_task_keeps_the_request_for_later(env):
    _request(env)
    answer = {"schema": 1, "known": True, "role": "build", "task": {"type": "x"}, "session": None}
    claimed = iso_boot.claim(env["rt"].conn, BUILD, answer, boot_dir=env["bootdir"], boot_port=7711, iso_ok=lambda _: None,
                             would_boot=lambda c: False)
    assert claimed is None
    assert _state(env)["state"] == "pending"


def test_an_unregistered_mac_and_a_bad_mac_cannot_ask(env):
    assert _request(env, "aa:bb:cc:99:99:99").status_code == 404
    assert _request(env, "zz").status_code == 400


def test_cancel_stops_a_pending_request(env):
    _request(env)
    assert env["console"].post("/api/console/iso-boot/cancel", json={"mac": BUILD}).status_code == 200
    assert "--id iso {" not in _menu(env)
    assert env["console"].post("/api/console/iso-boot/cancel", json={"mac": BUILD}).status_code == 404


# --- what /boot serves to iPXE -------------------------------------------------------------------


def test_nothing_is_served_before_the_request_is_armed(env):
    assert env["boot"].get(f"/boot/ipxe?mac={BUILD}").status_code == 404
    assert env["boot"].get(f"/boot/iso/{env['iso']}.iso?mac={BUILD}").status_code == 404
    _request(env)
    assert env["boot"].get(f"/boot/ipxe?mac={BUILD}").status_code == 404, "pending is not armed"


def test_the_script_names_this_machines_iso_and_a_failure_ends_in_a_reboot(env):
    _request(env)
    _menu(env)
    response = env["boot"].get(f"/boot/ipxe?mac={BUILD}")
    assert response.status_code == 200
    assert f"sanboot http://10.44.12.10:7712/boot/iso/{env['iso']}.iso?mac={BUILD}" in response.text
    assert response.text.rstrip().endswith("reboot") and "goto failed" in response.text
    assert env["boot"].get(f"/boot/ipxe?mac={OTHER}").status_code == 404
    assert _journal(env, "iso_boot_script")


def test_the_iso_is_served_with_range_to_the_armed_machine_only(env):
    _request(env)
    _menu(env)
    url = f"/boot/iso/{env['iso']}.iso?mac={BUILD}"
    full = env["boot"].get(url)
    assert full.status_code == 200 and full.content == env["raw"]
    part = env["boot"].get(url, headers={"Range": "bytes=2048-4095"})
    assert part.status_code == 206 and part.content == env["raw"][2048:4096]
    assert part.headers["content-range"] == f"bytes 2048-4095/{len(env['raw'])}"
    tail = env["boot"].get(url, headers={"Range": "bytes=-100"})
    assert tail.status_code == 206 and tail.content == env["raw"][-100:]
    assert env["boot"].get(url, headers={"Range": "bytes=999999999-"}).status_code == 416
    assert env["boot"].get(f"/boot/iso/{env['iso']}.iso?mac={OTHER}").status_code == 404
    assert env["boot"].get(f"/boot/iso/iso_000000.iso?mac={BUILD}").status_code == 404


def test_head_on_the_iso_answers_the_size_to_the_armed_machine_only(env):
    """#4563: iPXE asks with HEAD first; the answer carries the size and no body."""
    _request(env)
    _menu(env)
    url = f"/boot/iso/{env['iso']}.iso?mac={BUILD}"
    head = env["boot"].head(url)
    assert head.status_code == 200 and head.content == b""
    assert head.headers["content-length"] == str(len(env["raw"])) and head.headers["accept-ranges"] == "bytes"
    assert env["boot"].head(f"/boot/iso/{env['iso']}.iso?mac={OTHER}").status_code == 404


def test_the_window_closes(env):
    _request(env)
    _menu(env)
    assert iso_boot.armed_iso(env["rt"].conn, BUILD) == env["iso"]
    assert iso_boot.armed_iso(env["rt"].conn, BUILD, now=1e12) is None
    assert iso_boot.status(env["rt"].conn, BUILD, now=1e12)["state"] == "done"


def test_the_embedded_ipxe_script_asks_the_server_with_the_cards_mac():
    """Generic (no address): the server comes from the DHCP. Tested in full in tests/test_ipxe_build_404.py."""
    text = iso_serve.embed_script()
    assert text.startswith("#!ipxe\ndhcp")
    assert "chain http://${bootsrv}:7711/boot/ipxe?mac=${net0/mac}" in text


def test_the_listing_carries_the_servers_clock_and_when_a_failure_happened(env):
    """The console counts the 15 minutes down against the server's clock, not the browser's, and hides an old failure."""
    import time

    before = time.time()
    assert _request(env).status_code == 200
    body = env["console"].get("/api/console/iso-boot").json()
    assert before - 1 <= body["now"] <= time.time() + 1
    assert _state(env)["at"] is None, "a pending request has not happened yet"
    (env["bootdir"] / "ipxe.efi").unlink()
    _menu(env)
    failed = _state(env)
    assert failed["state"] == "failed" and before - 1 <= failed["at"] <= time.time() + 1
