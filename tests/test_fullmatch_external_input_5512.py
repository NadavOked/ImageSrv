"""#5512 -- a value that comes from outside is accepted only whole: no trailing newline.

In Python ``$`` also matches just before a final ``\\n``, so ``re.match(r"^x$", "x\\n")`` succeeds. Every
place below checks a value that comes from the agent, the console, an uploaded file or a command line with
``.match`` and a pattern that ends in ``$``; each must now use ``.fullmatch``. A value with one trailing
newline is refused where it is checked -- it is not stripped first and not accepted.

One test per place. Each test also takes the clean value through the same place, so a refusal that came
from something else (a wrong fixture) cannot pass for the fix.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
from pathlib import Path

import pytest

LF = "\n"
HEX32 = "0123456789abcdef" * 2
SHA64 = "a" * 64


# --- the agent: hello, inventory, log, restore marks ------------------------------------------------------

def test_monitor_secret_with_a_trailing_newline_is_not_well_formed():
    from server.agent.hello import well_formed_monitor_secret

    assert well_formed_monitor_secret(HEX32) is True
    assert well_formed_monitor_secret(HEX32 + LF) is False


def test_inventory_pci_id_with_a_trailing_newline_makes_the_inventory_malformed():
    from server.agent import inventory
    from test_inventory import GOOD

    good = copy.deepcopy(GOOD)
    assert inventory.well_formed(good) is not None
    bad = copy.deepcopy(GOOD)
    bad["pci"] = [bad["pci"][0] + LF] if bad["pci"] else ["8086:15bc:020000" + LF]
    assert inventory.well_formed(bad) is None


def test_log_session_id_with_a_trailing_newline_is_refused(tmp_path):
    from server import db
    from server.agent import logs, registry

    mac = "aa:bb:cc:dd:55:10"
    conn = db.connect(tmp_path / "imagesrv.db")
    registry.add_machine(conn, mac, "cloner-9", "grp_CLONERS", "test")
    body = gzip.compress(b"[10:00:01] hello\n")
    assert logs.receive(conn, mac, "ses_1", "failed", body, known=True)["ok"] is True
    got = logs.receive(conn, mac, "ses_1" + LF, "failed", body, known=True)
    assert got["ok"] is False and got["code"] == "bad_session", got


def test_restore_mark_name_with_a_trailing_newline_is_a_malformed_timeline():
    from server.agent import restore_stages

    assert restore_stages.clean([["gpt", 1.0], ["end", 2.0]]) is not None
    assert restore_stages.clean([["gpt" + LF, 1.0], ["end", 2.0]]) is None


# --- the agent: the write-check copy routes ---------------------------------------------------------------

MAC = "aa:bb:cc:dd:55:11"
REGIONS = "0:8192,16384:4096"
WHOLE = 2 * (8192 + 4096)


@pytest.fixture()
def env(tmp_path: Path, images_root: Path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from fakesend import Recorder
    from server.agent import registry
    from server.app import create_agent_app, create_runtime

    rt = create_runtime(tmp_path / "data", images_root, "http://10.44.12.10:7712",
                        sender_runner=Recorder(block=True), wol_send=lambda _p: None)
    registry.add_machine(rt.conn, MAC, "cloner-9", "grp_CLONERS", "test")
    yield rt, TestClient(create_agent_app(rt), raise_server_exceptions=False)
    rt.ctx.chunk.stop()


def _put(client, blob: bytes, **over):
    q = {"mac": MAC, "serial": "SER1", "size": 67108864, "regions": REGIONS,
         "sha256": hashlib.sha256(blob).hexdigest(), **over}
    return client.post("/api/v1/agent/write-backup", params=q, content=blob,
                       headers={"Content-Type": "application/octet-stream"})


def test_write_backup_refuses_a_regions_or_sha_with_a_trailing_newline(env):
    _rt, client = env
    blob = b"x" * WHOLE
    assert _put(client, blob).status_code == 200
    for over in ({"regions": REGIONS + LF}, {"sha256": hashlib.sha256(blob).hexdigest() + LF}):
        got = _put(client, blob, serial="SER2", **over)
        assert got.status_code == 400 and got.json()["code"] == "bad_query", (over, got.text)


def test_write_backup_long_refuses_one_region_or_sha_with_a_trailing_newline(env):
    _rt, client = env
    blob = b"y" * (8192 + 4096)
    sha = hashlib.sha256(blob).hexdigest()
    q = {"mac": MAC, "serial": "SER3", "size": 67108864, "regions": "16384:8192", "pattern": 4096, "sha256": sha}
    url = "/api/v1/agent/write-backup/long"
    head = {"Content-Type": "application/octet-stream"}
    assert client.post(url, params=q, content=blob, headers=head).status_code == 200
    for over in ({"regions": "16384:8192" + LF}, {"sha256": sha + LF}):
        got = client.post(url, params={**q, "serial": "SER4", **over}, content=blob, headers=head)
        assert got.status_code == 400 and got.json()["code"] == "bad_query", (over, got.text)


def test_write_backup_id_with_a_trailing_newline_never_reaches_the_disk(env, monkeypatch):
    from server.disks import write_backup

    rt, client = env
    blob = b"z" * WHOLE
    bid = _put(client, blob).json()["id"]
    touched = []
    real = write_backup._dir
    monkeypatch.setattr(write_backup, "_dir", lambda *a, **k: touched.append(a) or real(*a, **k))
    q = {"mac": MAC, "serial": "SER1"}
    base = "/api/v1/agent/write-backup"
    assert client.get(f"{base}/{bid}/blob", params=q).status_code == 200
    assert touched, "the clean id must reach the directory (the control)"
    touched.clear()
    got = client.get(f"{base}/{bid}%0A/blob", params=q)
    assert got.status_code == 404 and touched == [], "the id with a newline was looked up on disk"
    got = client.delete(f"{base}/{bid}%0A", params=q)
    assert got.status_code == 400 and got.json()["code"] == "bad_query", got.text
    got = client.post(f"{base}/{bid}%0A/stale", params={**q, "blocks": 1})
    assert got.status_code == 400 and got.json()["code"] == "bad_query", got.text
    assert client.delete(f"{base}/{bid}", params=q).status_code == 200


# --- the console: the write-copies release ----------------------------------------------------------------

from test_server_room import room_server  # noqa: E402,F401 -- fixture


def test_write_copy_release_refuses_a_key_or_id_with_a_trailing_newline(room_server):
    from test_write_copies_3284 import A, URL, _copy

    ctx, admin = room_server["ctx"], room_server["admin"]
    key = _copy(ctx, "WD-1", A)
    for k, b in ((key + "%0A", A), (key, A + "%0A")):
        got = admin.delete(f"{URL}/{k}/{b}")
        assert got.status_code == 400, (k, b, got.status_code, got.text)
    assert [c["serial"] for c in admin.get(URL).json()["copies"]] == ["WD-1"]
    assert admin.delete(f"{URL}/{key}/{A}").status_code == 200


# --- the agent: capture detail ----------------------------------------------------------------------------

def _partition(**over):
    return {"index": 1, "role": "data", "fs": "ntfs", "state": "done", "used_bytes": 1, "size_bytes": 2, **over}


def test_capture_partition_role_or_fs_with_a_trailing_newline_is_a_malformed_list():
    from server.library import capture_detail

    assert capture_detail.clean_partitions([_partition()]) is not None
    assert capture_detail.clean_partitions([_partition(role="data" + LF)]) is None
    assert capture_detail.clean_partitions([_partition(fs="ntfs" + LF)]) is None


def test_capture_compression_with_a_trailing_newline_is_dropped():
    from server.library import capture_detail

    keep, drop = {"compression": "zstd-3"}, {"compression": "zstd-3" + LF}
    capture_detail.sanitize([keep, drop])
    assert keep == {"compression": "zstd-3"} and "compression" not in drop


# --- the uploaded driver package --------------------------------------------------------------------------

def test_driver_manifest_name_sha_and_pci_with_a_trailing_newline_are_invalid():
    from server.library import drivers
    from test_drivers import manifest_for

    assert drivers.validate_manifest(manifest_for()) is None
    assert drivers.validate_manifest(manifest_for(name="intel-nic" + LF)) is not None
    bad_sha = manifest_for()
    bad_sha["files"][0]["sha256"] += LF
    assert drivers.validate_manifest(bad_sha) is not None
    bad_pci = manifest_for()
    bad_pci["match"] = [{"pci": ["8086:15bc:020000" + LF]}]
    assert drivers.validate_manifest(bad_pci) is not None


def test_driver_library_get_does_not_scan_for_a_name_with_a_trailing_newline(tmp_path):
    from server.library import drivers

    lib = drivers.DriverLibrary(tmp_path)
    scans = []
    lib.scan = lambda: scans.append(1) or {"intel-nic": {"name": "intel-nic"}}
    assert lib.get("intel-nic") == {"name": "intel-nic"} and scans
    scans.clear()
    assert lib.get("intel-nic" + LF) is None and scans == []


# --- the console: the UPS target --------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["ups" + LF + "@10.0.0.5", "ups@nut-host" + LF + ":3493"])
def test_ups_target_with_a_newline_before_the_separator_is_refused(text):
    from server.system import ups

    assert str(ups.parse_target("ups@nut-host:3493"))
    with pytest.raises(ValueError):
        ups.parse_target(text)


# --- the USB stick manifest and slots ---------------------------------------------------------------------

def test_stick_version_with_a_trailing_newline_is_not_a_release_nor_a_plain_version():
    from server.usbstick import slots, software

    assert software.release("1.2.3") == (1, 2, 3) and software.release("1.2.3" + LF) is None
    assert software.judge({"version": "1.2.3", "format": 1}, "1.2.3").state == software.SAME
    got = software.judge({"version": "1.2.3" + LF, "format": 1}, "1.2.3")
    assert got.state == software.UNREAD and "אין גרסה תקינה" in got.reason
    got = software.judge({"version": "1.2.3", "format": 1}, "1.2.3" + LF)
    assert got.state == software.UNREAD and "אינו יודע את הגרסה של עצמו" in got.reason

    def layout(version):
        return slots.Layout(sectors={"grub": 1}, pointing={"grub": "a"},
                            slots={"a": slots.Slot("a", version, 1, ()), "b": None})

    got = software.judge({"version": "1.2.3", "format": 2}, "1.2.3", layout("1.2.3"))
    assert got.state == software.SAME
    got = software.judge({"version": "1.2.3", "format": 2}, "1.2.3", layout("1.2.3" + LF))
    assert got.state == software.UNREAD and "אינה שלמה" in got.reason


# --- the update tag from the console ----------------------------------------------------------------------

def test_update_tag_with_a_trailing_newline_is_not_a_version():
    from server import update

    assert update.semver_key("v1.2.3") == (1, 2, 3)
    assert update.semver_key("v1.2.3" + LF) is None
