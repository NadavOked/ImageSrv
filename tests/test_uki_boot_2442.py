"""#2442, slice 2: the per-server key, the signed UKI served from /boot, and the GRUB (UEFI) entry that tries it and,
when it does not start, falls -- in the open -- to the kernel and initrd of today, with a journal line.

What this does not show is a real shim and a real signed image: that is the metal's check (see the PR)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("cryptography")

from cryptography import x509
from fastapi.testclient import TestClient

from boot import uki
from boot.grub_menu import GrubConfig, _kernel_cmdline, render
from server.app import create_boot_app, create_console_app, create_runtime
from server.console import users

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("uki_keygen", ROOT / "tools" / "uki_keygen.py")
keygen = importlib.util.module_from_spec(_spec)
sys.modules["uki_keygen"] = keygen
_spec.loader.exec_module(keygen)

BASE = "http://10.44.12.10:7712"
CFG = GrubConfig(server_base=BASE)
BUILD = "aa:bb:cc:00:00:10"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def put_uki(root: Path, name: str = "uki.efi", *, recovery: bool = False, cmdline: str | None = None,
            config: GrubConfig = CFG) -> bytes:
    """A boot dir the way tools/uki_build.py leaves it: kernel, initrd, the image and the record next to it."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "vmlinuz").write_bytes(b"KERNEL")
    (root / "initrd.img").write_bytes(b"INITRD")
    image = b"MZ-signed-uki" * 100
    (root / name).write_bytes(image)
    record = {"cmdline": cmdline or _kernel_cmdline(config, recovery=recovery), "kernel_sha256": _sha(b"KERNEL"),
              "initrd_sha256": _sha(b"INITRD"), "uki_sha256": _sha(image), "cert_sha256": "0" * 64,
              "verified_with": "sbverify --cert"}
    (root / (name + ".json")).write_text(json.dumps(record), encoding="utf-8")
    return image


def answer(**over) -> dict:
    base = {"schema": 1, "known": True, "role": "classroom", "task": {"type": "clone_to_disk"}, "session": None}
    base.update(over)
    return base


# --- the key -------------------------------------------------------------------------------------


def test_a_key_is_made_once_per_server_outside_the_repository(tmp_path):
    made = keygen.make(tmp_path / "keys", "srv-a")
    key, cert = Path(made["key"]), Path(made["cert"])
    pair = x509.load_pem_x509_certificate(cert.read_bytes())
    assert "srv-a" in pair.subject.rfc4514_string()
    if os.name == "posix":
        assert key.stat().st_mode & 0o777 == 0o600
    assert key.read_bytes().decode() not in json.dumps(made), "the key is never printed or returned"
    other = keygen.make(tmp_path / "keys", "srv-b")
    assert Path(other["key"]).read_bytes() != key.read_bytes(), "every server has its own key"


def test_a_server_that_has_a_key_is_not_given_a_second_one(tmp_path):
    first = keygen.make(tmp_path, "srv-a")
    before = Path(first["key"]).read_bytes()
    with pytest.raises(keygen.Refused, match="never replaced"):
        keygen.make(tmp_path, "srv-a")
    assert Path(first["key"]).read_bytes() == before


def test_a_key_directory_inside_the_repository_is_refused_and_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.setattr(keygen, "REPO", tmp_path)
    with pytest.raises(keygen.Refused, match="inside the repository"):
        keygen.make(tmp_path / "keys", "srv-a")
    assert not (tmp_path / "keys").exists()


@pytest.mark.parametrize("name", ["", "../x", "a b", "a/b", ".hidden", "x" * 64])
def test_a_server_id_that_is_not_a_plain_name_is_refused(tmp_path, name):
    with pytest.raises(keygen.Refused):
        keygen.make(tmp_path, name)


def test_the_repository_ignores_what_a_key_looks_like():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert re.search(r"^\*\.key$", text, re.M) and re.search(r"^uki-keys/$", text, re.M)


# --- what may be offered -------------------------------------------------------------------------


def test_a_verified_uki_built_from_these_files_for_this_cmdline_is_offered(tmp_path):
    put_uki(tmp_path)
    put_uki(tmp_path, "uki-recovery.efi", recovery=True)
    config = uki.with_uki(CFG, tmp_path)
    assert (config.uki_path, config.uki_recovery_path) == ("/boot/uki.efi", "/boot/uki-recovery.efi")


def test_no_uki_file_is_silent_and_changes_nothing(tmp_path, caplog):
    (tmp_path / "vmlinuz").write_bytes(b"KERNEL")
    with caplog.at_level(logging.WARNING, logger="imagesrv.boot"):
        assert uki.with_uki(CFG, tmp_path) == CFG
        assert uki.with_uki(CFG, None) == CFG
    assert not caplog.records


@pytest.mark.parametrize("what, expect", [
    ("no_record", "record next to it"),
    ("image_replaced", "uki_sha256"),
    ("kernel_updated", "kernel_sha256"),
    ("initrd_updated", "initrd_sha256"),
    ("other_server", "cmdline"),
    ("kernel_missing", "could not be read"),
])
def test_a_uki_that_is_not_the_one_for_these_files_is_not_offered_and_the_log_says_why(tmp_path, caplog, what, expect):
    put_uki(tmp_path)
    if what == "no_record":
        (tmp_path / "uki.efi.json").unlink()
    elif what == "image_replaced":
        (tmp_path / "uki.efi").write_bytes(b"another image")
    elif what == "kernel_updated":
        (tmp_path / "vmlinuz").write_bytes(b"KERNEL-2")
    elif what == "initrd_updated":
        (tmp_path / "initrd.img").write_bytes(b"INITRD-2")
    elif what == "other_server":
        put_uki(tmp_path, config=GrubConfig(server_base="http://10.99.0.1:7712"))
    else:
        (tmp_path / "vmlinuz").unlink()
    with caplog.at_level(logging.WARNING, logger="imagesrv.boot"):
        config = uki.with_uki(CFG, tmp_path)
    assert config.uki_path is None
    assert expect in caplog.text and "not offered" in caplog.text


# --- the GRUB entry ------------------------------------------------------------------------------

WITH = GrubConfig(server_base=BASE, uki_path="/boot/uki.efi", uki_recovery_path="/boot/uki-recovery.efi")


def test_the_agent_entry_tries_the_uki_on_uefi_before_the_kernel_and_goes_on_to_the_kernel_when_it_fails():
    text = render(answer(), WITH)
    assert 'if [ "$grub_platform" = "efi" ]; then\n        insmod chain' in text
    first = text.index("chainloader (http,10.44.12.10:7712)/boot/uki.efi")
    assert text.index("imagesrv_trace http-ok") < first < text.index("imagesrv_trace pre-linux") < text.index("linux (http")
    block = text[first - 400:text.index("imagesrv_trace pre-linux")]
    assert "for attempt in 1 2 3" in block and "boot\n        fi" in block
    # the failure is in the open: a line on the screen and one to the server's journal, and the kernel path follows
    assert "did not start. Continuing with the kernel and initrd." in block
    assert 'cat "(http,10.44.12.10:7712)/boot/uki-fail?mac=${net_default_mac}"' in block
    assert text.index("uki-fail") < text.index("linux (http")
    # the UKI never replaces the kernel path in the file: it is still there
    assert "linux (http,10.44.12.10:7712)/boot/vmlinuz" in text and "initrd (http,10.44.12.10:7712)/boot/initrd.img" in text


def test_the_uki_line_carries_nothing_of_the_machine_and_the_file_stays_ascii():
    text = render(answer(role="build"), WITH)
    line = next(l for l in text.splitlines() if "uki.efi" in l and "chainloader" in l)
    assert line.strip() == "if chainloader (http,10.44.12.10:7712)/boot/uki.efi"
    assert text.isascii()
    for forbidden in ("b4:2e", "task", "clone_to_disk"):
        assert forbidden not in text.split("menuentry")[1], forbidden


def test_without_a_verified_uki_the_file_is_the_file_of_today():
    assert render(answer(), CFG) == render(answer(), GrubConfig(server_base=BASE, uki_path=None))
    assert "uki" not in render(answer(), CFG)


def test_the_recovery_entry_uses_the_recovery_image_and_the_graphic_screen_uses_none():
    only_normal = GrubConfig(server_base=BASE, uki_path="/boot/uki.efi")
    assert "uki-recovery" not in render(answer(), WITH)
    # a role with the graphic screen boots another initrd than the one the UKI holds
    gui = GrubConfig(server_base=BASE, uki_path="/boot/uki.efi", gui_initrd_path="/boot/initrd.img.gui")
    assert "uki.efi" not in render(answer(role="cloner"), gui)
    assert "uki.efi" in render(answer(role="classroom"), only_normal)


# --- /boot ---------------------------------------------------------------------------------------


@pytest.fixture()
def env(tmp_path, images_root):
    from fakesend import Recorder                                  # noqa: PLC0415

    boot = tmp_path / "bootdir"
    image = put_uki(boot)
    rt = create_runtime(tmp_path / "data", images_root, BASE, boot_dir=boot,
                        sender_runner=Recorder(block=True), wol_send=lambda _: None)
    users.create(rt.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    console = TestClient(create_console_app(rt))
    assert console.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
    assert console.post("/api/console/machines/import",
                        json={"group_id": "grp_BUILD", "text": f"{BUILD} m0\n"}).status_code == 200
    yield {"rt": rt, "boot": TestClient(create_boot_app(rt)), "bootdir": boot, "image": image}
    rt.ctx.chunk.stop()


def _menu(env, mac=BUILD) -> str:
    response = env["boot"].get(f"/boot/menu?mac={mac}")
    assert response.status_code == 200
    return response.text


def _boot_directions(env) -> int:
    rows = env["rt"].conn.execute("SELECT detail FROM journal WHERE event = 'uki_boot_failed'").fetchall()
    return len(rows)


def test_the_menu_offers_the_uki_the_server_verified_and_serves_it_with_its_length(env):
    # a build machine with no task has the auto-boot entry, so it has the agent entry too
    assert "chainloader (http,testserver" not in _menu(env)
    text = _menu(env)
    assert "/boot/uki.efi" in text
    response = env["boot"].get("/boot/uki.efi")
    assert response.status_code == 200 and response.content == env["image"]
    assert response.headers["Content-Length"] == str(len(env["image"]))


def test_a_uki_that_went_stale_is_not_in_the_menu_any_more(env):
    (env["bootdir"] / "vmlinuz").write_bytes(b"A NEWER KERNEL")
    assert "uki.efi" not in _menu(env)
    assert "linux (http" in _menu(env)


def test_the_failure_route_journals_one_line_per_machine_and_answers_like_a_step(env):
    response = env["boot"].get(f"/boot/uki-fail?mac={BUILD}")
    assert response.status_code == 200 and response.content == b"."
    env["boot"].get(f"/boot/uki-fail?mac={BUILD}")
    assert _boot_directions(env) == 1, "the same machine again within minutes is one line"
    assert env["boot"].get("/boot/uki-fail?mac=not-a-mac").status_code == 200
    assert _boot_directions(env) == 1
