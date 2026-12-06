"""#2219 (part 1) -- the stick page says which ImageSrv is on the stick, and looking writes nothing.

The page's own tests, apart from tests/test_usb_stick_software_2219.py (the rules): these go through
``GET /api/console/usb-stick`` with a stick of two directories, and name nothing of the new module --
so on a tree without it they fail on what the page answers, not on an import.
"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from server.storage import locations as sl  # noqa: E402
from server.usbstick import device  # noqa: E402
from test_usb_stick_1920 import BASE, STICK  # noqa: E402

MANIFEST = "imagesrv-usb.json"


def software_of(got: dict) -> dict:
    sw = got.get("software")
    assert isinstance(sw, dict), f"the page says nothing about the stick's software: {sorted(got)}"
    return sw


# --- the page ------------------------------------------------------------------------------------------------

class TwoPartitions:
    """The stick as two directories: the data partition and the boot partition. Every open is recorded."""

    def __init__(self, tmp_path: Path, manifest: dict | None):
        self.data, self.boot = tmp_path / "data-part", tmp_path / "boot-part"
        self.data.mkdir(); self.boot.mkdir()
        (self.data / "settings.json").write_text('{"min_free_gb": 30}', encoding="utf-8")
        (self.data / "reports").mkdir()
        # #2862: the log's sync refuses a stick whose README names no version; here, the server's own (see ``page``)
        (self.data / "README.txt").write_text("ImageSrv USB v0.100.0 -- settings.json and reports/ are written here.\r\n",
                                              encoding="utf-8")
        (self.boot / "imagesrv").mkdir()
        (self.boot / "imagesrv" / "vmlinuz").write_bytes(b"kernel" * 100)
        if manifest is not None:
            (self.boot / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
        self.opens: list[tuple[str, bool]] = []
        self.boot_error: Exception | None = None

    def scan(self):
        return device.Scan(device.CONNECTED, stick=STICK)

    @contextmanager
    def open(self, stick, *, write=False):
        self.opens.append(("data", write))
        yield self.data

    @contextmanager
    def open_boot(self, stick, **kwargs):
        self.opens.append(("boot", bool(kwargs.get("write"))))
        if self.boot_error is not None:
            raise self.boot_error
        yield self.boot

    def snapshot(self) -> dict[str, str]:
        return {f"{root.name}/{p.relative_to(root).as_posix()}": hashlib.sha256(p.read_bytes()).hexdigest()
                for root in (self.data, self.boot) for p in sorted(root.rglob("*")) if p.is_file()}


def page(tmp_path, images_root, clock, fake, *, hooks=None):
    from server.app import create_app
    from server.console import users

    injected = hooks if hooks is not None else {"scan": fake.scan, "open": fake.open, "open_boot": fake.open_boot}
    injected = {"virt": lambda: "none", **injected}     # a metal server: the real hook says "microsoft" on a CI runner and the page refuses (#2693)
    app = create_app(tmp_path / "data", images_root, "http://10.44.12.10:7712", now_fn=clock, usb_hooks=injected,
                     update_hooks={"describe": lambda repo_dir: "v0.100.0"}, repo_dir="/repo")
    users.create(app.state.ctx.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    admin = TestClient(app)
    assert admin.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
    got = admin.get(BASE)
    assert got.status_code == 200, got.text
    return got.json()


def test_the_page_says_the_sticks_version_and_opens_both_partitions_read_only(tmp_path, images_root, clock):
    fake = TwoPartitions(tmp_path, {"version": "v0.1.0", "label": "IMGSRV_USB"})
    before = fake.snapshot()
    got = page(tmp_path, images_root, clock, fake)
    sw = software_of(got)
    assert sw["stick_version"] == "v0.1.0" and sw["format"] == 1 and sw["updatable"] is False
    assert sw["state"] in ("older", "unread")          # this tree's own version is the server's: a tag, or not known here
    if sw["state"] == "older":
        assert "v0.1.0" in sw["reason"] and "צרבו אותו מחדש" in sw["reason"]
    else:
        assert "אינו יודע את הגרסה של עצמו" in sw["reason"] or "אינה תג גרסה" in sw["reason"], sw
    assert fake.opens and all(write is False for _which, write in fake.opens), fake.opens
    assert ("boot", False) in fake.opens
    assert fake.snapshot() == before, "looking at the stick changed a file on it"
    assert got["plan"] is not None                      # the log's plan is still there, beside it


@pytest.mark.parametrize("manifest,error,why", [
    (None, None, "אין imagesrv-usb.json"),
    ({"version": "v0.1.0"}, device.StickError("העיגון נכשל: boom"), "העיגון נכשל: boom"),
])
def test_a_version_that_was_not_read_is_unread_and_the_logs_plan_is_not_hidden(tmp_path, images_root, clock, manifest, error, why):
    fake = TwoPartitions(tmp_path, manifest)
    fake.boot_error = error
    got = page(tmp_path, images_root, clock, fake)
    sw = software_of(got)
    assert sw["state"] == "unread" and sw["updatable"] is False and why in sw["reason"], sw
    assert sw["stick_version"] is None
    assert got["state"] == "connected" and got["plan"] is not None and got["read_error"] is None


def test_a_stick_injected_without_a_boot_partition_never_mounts_this_hosts(tmp_path, images_root, clock, monkeypatch):
    fake = TwoPartitions(tmp_path, {"version": "v0.1.0"})
    def real_mount(*a, **k):                                                 # the real mount must never be reached
        raise AssertionError(f"the host's mount was called: {a}")
    monkeypatch.setattr(sl, "mount", real_mount)
    got = page(tmp_path, images_root, clock, fake, hooks={"scan": fake.scan, "open": fake.open})
    sw = software_of(got)
    assert sw["state"] == "unread" and "לא נפתחה" in sw["reason"], sw
    assert fake.opens == [("data", False)]


def test_no_stick_no_software(tmp_path, images_root, clock):
    fake = TwoPartitions(tmp_path, {"version": "v0.1.0"})
    fake.scan = lambda: device.Scan(device.NONE)
    got = page(tmp_path, images_root, clock, fake)
    assert got.get("software") is None and fake.opens == []
