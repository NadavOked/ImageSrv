"""#4635 (MEDIUM, safety-critical): the two findings of the security review of the UKI slice (#2442, PR #4553).

1. **The trust anchor.** On the kernel path GRUB loads the server's `ca.img` (#2966) beside the initrd, and the kernel
   unpacks it over it. A UKI carries only what was built into it, so a UKI built without that CA was offered all the same
   (`boot/uki.py` never looked at `ca.img`) and the machine booted from it with another trust anchor than the one the
   kernel path gives it. Now a UKI is offered only when its record names the `ca.img` the server serves *now*
   (`ca_sha256`, written by `tools/uki_build.py --ca-initrd`), and one built with a CA the server no longer serves is not.
2. **The failure callback.** `/boot/uki-fail` was gated less than the breadcrumb callback (`record`): it journaled for the
   server's own probe and for requests from outside the deployment vlan, for any MAC (`boot_identity_ok` answers True when
   there is no lease file at all), and it kept one dict entry per MAC the caller chose, for ever.

Negative control: PR body.
"""

from __future__ import annotations

import json
import logging

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("cryptography")

from fastapi.testclient import TestClient
from test_uki_boot_2442 import BASE, BUILD, CFG, _boot_directions, _menu, _sha, env, put_uki  # noqa: F401 -- env is a fixture

from boot import uki
from boot.grub_menu import GrubConfig
from server import app_boot
from server.agent import registry
from server.app import create_boot_app

CA = b"-----BEGIN CERTIFICATE-----\nSERVER-CA\n-----END CERTIFICATE-----\n"
SERVES_CA = GrubConfig(server_base=BASE, ca_initrd_path="/boot/ca.img")


def _put_ca(root, data: bytes = CA) -> None:
    (root / "ca.img").write_bytes(data)


def _set_record(root, name: str = "uki.efi", **fields) -> None:
    path = root / (name + ".json")
    record = json.loads(path.read_text(encoding="utf-8"))
    record.update(fields)
    path.write_text(json.dumps(record), encoding="utf-8")


# --- 1. the trust anchor -------------------------------------------------------------------------


def test_a_uki_built_without_the_ca_is_not_offered_while_the_server_serves_a_ca(tmp_path, caplog):
    put_uki(tmp_path, config=SERVES_CA)
    _put_ca(tmp_path)
    with caplog.at_level(logging.WARNING, logger="imagesrv.boot"):
        config = uki.with_uki(SERVES_CA, tmp_path)
    assert config.uki_path is None
    assert "not offered" in caplog.text and "ca" in caplog.text and "--ca-initrd" in caplog.text


def test_a_uki_built_with_the_ca_the_server_serves_is_offered(tmp_path):
    put_uki(tmp_path, config=SERVES_CA)
    _put_ca(tmp_path)
    _set_record(tmp_path, ca_sha256=_sha(CA))
    assert uki.with_uki(SERVES_CA, tmp_path).uki_path == "/boot/uki.efi"


def test_a_uki_built_with_another_ca_than_the_one_served_now_is_not_offered(tmp_path):
    put_uki(tmp_path, config=SERVES_CA)
    _put_ca(tmp_path)
    _set_record(tmp_path, ca_sha256=_sha(CA))
    _put_ca(tmp_path, CA.replace(b"SERVER-CA", b"A-NEW-CA"))   # the server's CA was replaced (ca.img stale for the UKI)
    assert uki.with_uki(SERVES_CA, tmp_path).uki_path is None


def test_a_uki_that_carries_a_ca_is_not_offered_when_the_server_serves_none(tmp_path):
    put_uki(tmp_path)
    _set_record(tmp_path, ca_sha256=_sha(CA))
    assert uki.with_uki(CFG, tmp_path).uki_path is None


def test_a_server_that_serves_no_ca_still_offers_a_uki_built_without_one(tmp_path):
    put_uki(tmp_path)
    assert uki.with_uki(CFG, tmp_path).uki_path == "/boot/uki.efi"


def test_the_menu_does_not_offer_the_uki_of_a_machine_when_a_ca_is_served_and_the_uki_lacks_it(env):
    assert "uki.efi" in _menu(env)
    _put_ca(env["bootdir"])
    text = _menu(env)
    assert "uki.efi" not in text
    assert "/boot/ca.img" in text and "linux (http" in text, "the kernel path (with the CA) is what is served"
    _set_record(env["bootdir"], ca_sha256=_sha(CA))
    assert "uki.efi" in _menu(env)


# --- 2. the failure callback ---------------------------------------------------------------------


@pytest.fixture()
def fresh(monkeypatch):
    monkeypatch.setattr(app_boot, "_uki_failed_at", {})


def test_a_failure_report_for_a_mac_that_is_not_registered_is_not_journaled_and_not_remembered(env, fresh):
    stranger = "aa:bb:cc:00:00:99"
    assert env["boot"].get(f"/boot/uki-fail?mac={stranger}").status_code == 200
    assert _boot_directions(env) == 0
    assert stranger not in app_boot._uki_failed_at
    assert env["boot"].get(f"/boot/uki-fail?mac={BUILD}").status_code == 200
    assert _boot_directions(env) == 1, "a registered machine is still journaled"


def test_a_failure_report_from_outside_the_deployment_vlan_is_not_journaled(env, fresh):
    outside = TestClient(create_boot_app(env["rt"]), base_url="http://10.99.0.1:7711")   # BASE is 10.44.12.10
    assert outside.get(f"/boot/uki-fail?mac={BUILD}").status_code == 200
    assert _boot_directions(env) == 0
    assert BUILD not in app_boot._uki_failed_at


def test_a_failure_report_of_the_servers_own_probe_is_not_journaled(env, fresh):
    own = TestClient(create_boot_app(env["rt"]), client=("127.0.0.1", 50000))
    assert own.get(f"/boot/uki-fail?mac={BUILD}", headers={"X-ImageSrv-Probe": "1"}).status_code == 200
    assert _boot_directions(env) == 0
    assert BUILD not in app_boot._uki_failed_at


def test_the_throttle_memory_is_bounded_and_forgets_the_oldest_machine_first(env, fresh, monkeypatch):
    monkeypatch.setattr(app_boot, "_UKI_FAILED_MAX", 3, raising=False)
    monkeypatch.setattr(registry, "lookup", lambda conn, mac, all_macs=None: object())
    scope = {"type": "http", "client": ("10.44.12.77", 1234), "server": ("10.44.12.10", 7711)}
    for last in range(1, 6):
        app_boot._journal_uki_failed(env["rt"], scope, f"aa:bb:cc:00:01:{last:02x}", "10.44.12.77")
    assert len(app_boot._uki_failed_at) <= 3
    assert list(app_boot._uki_failed_at) == [f"aa:bb:cc:00:01:{n:02x}" for n in (3, 4, 5)]
