"""#2219 -- the server updates the stick's software, and a stick pulled at any moment still boots.

The stick here is two directories (the boot partition, the data partition) and the two pointers'
"sectors" are the pointer files themselves: reading sector N reads the file the manifest says sits
there, writing it rewrites that file whole -- a sector is written or it is not.

What a boot loader does is modelled by ``FakeStick.boots``: per loader, the slot its pointer names,
and that slot **is a whole version** only when both files are byte for byte one of the releases this
test knows. Anything else is a stick that does not boot -- the one outcome that must never happen.

Everything goes through ``GET /api/console/usb-stick`` and ``POST /api/console/usb-stick/update``:
on a tree without the update, these fail on what the page answers, not on an import.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import types
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from server.usbstick import device  # noqa: E402
from test_usb_stick_1920 import BASE, STICK  # noqa: E402

# the update fsyncs a directory and reads a sector with O_DIRECT: the server is Linux, and so are these
pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stick update runs on the server: Linux only")

OLD, NEW = "v0.92.0", "v0.93.0"
SECTORS = {"grub": 4100, "syslinux": 4101}
POINTER_FILES = {"grub": "imagesrv/slot.cfg", "syslinux": "imagesrv/slot.sys"}
NAMES = ("vmlinuz", "initrd.img")


def release_files(version: str) -> dict[str, bytes]:
    return {"vmlinuz": f"kernel of {version}\n".encode() * 300, "initrd.img": f"initramfs of {version}\n".encode() * 4000}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slot_json(name: str, version: str, seq: int) -> bytes:
    files = release_files(version)
    doc = {"slot": name, "version": version, "seq": seq,
           "files": {n: {"sha256": sha(files[n]), "bytes": len(files[n])} for n in NAMES}}
    return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode()


def pointer(loader: str, slot: str) -> bytes:
    """The sector as tools/usb/slots.sh writes it -- spelled out here, not taken from the server's module."""
    head = {"grub": f"set slot={slot}\n",
            "syslinux": f"KERNEL /imagesrv/{slot}/vmlinuz\nINITRD /imagesrv/{slot}/initrd.img\n"}[loader]
    head += f"# imagesrv-slot-pointer {loader} -- one sector, rewritten in place (#2219)\n"
    return (head + "\n" * (512 - len(head))).encode("ascii")


class Pulled(OSError):
    def __init__(self):
        super().__init__(errno.EIO, "the stick was pulled")


class FakeStick:
    def __init__(self, tmp_path: Path, *, version: str = OLD, fmt: int | None = 2, loaders=("grub", "syslinux")):
        self.boot, self.data = tmp_path / "boot-part", tmp_path / "data-part"
        (self.boot / "imagesrv" / "b").mkdir(parents=True)
        self.data.mkdir()
        (self.data / "settings.json").write_text('{"min_free_gb": 30, "drawer_slots": {"HP 8100": {"ata1": 2}}}', encoding="utf-8")
        (self.data / "reports").mkdir()
        (self.data / "reports" / "clone-20261112-101500.json").write_text('{"bytes": 1}', encoding="utf-8")
        (self.data / "server-sync").mkdir()
        (self.data / "server-sync" / "rates.json").write_text("{}", encoding="utf-8")
        self.loaders = loaders
        manifest: dict = {"product": "ImageSrv USB", "version": version, "label": "IMGSRV_USB", "install": None}
        if fmt is not None:
            manifest["format"] = fmt
        if fmt == 2:
            manifest["pointers"] = {ld: {"path": POINTER_FILES[ld], "sector": SECTORS[ld]} for ld in loaders}
            self.put_slot("a", version, 1)
            for ld in loaders:
                self.point(ld, "a")
        else:
            for n, b in release_files(version).items():
                (self.boot / "imagesrv" / n).write_bytes(b)
        (self.boot / "imagesrv-usb.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.events: list[str] = []
        self.pull_at: int | None = None          # the stick is gone from the pull_at-th device operation on
        self.ops = 0

    # --- what is on it ---------------------------------------------------------------------------------
    def put_slot(self, name: str, version: str, seq: int, *, finished: bool = True) -> None:
        d = self.boot / "imagesrv" / name
        d.mkdir(exist_ok=True)
        for n, b in release_files(version).items():
            (d / n).write_bytes(b)
        if finished:
            (d / "slot.json").write_bytes(slot_json(name, version, seq))

    def point(self, loader: str, slot: str) -> None:
        (self.boot / POINTER_FILES[loader]).write_bytes(pointer(loader, slot))

    def boots(self) -> dict[str, str | None]:
        """Per loader: the release its pointer leads to, or None -- a stick that does not boot."""
        out: dict[str, str | None] = {}
        for ld in self.loaders:
            raw = (self.boot / POINTER_FILES[ld]).read_bytes()
            slot = next((s for s in "ab" if raw == pointer(ld, s)), None)
            out[ld] = None
            for version in (OLD, NEW):
                if slot and all((self.boot / "imagesrv" / slot / n).is_file()
                                and (self.boot / "imagesrv" / slot / n).read_bytes() == b
                                for n, b in release_files(version).items()):
                    out[ld] = version
        return out

    def snapshot(self, root: Path) -> dict[str, str]:
        return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}

    # --- the device ------------------------------------------------------------------------------------
    def tick(self, what: str) -> None:
        self.ops += 1
        self.events.append(what)
        if self.pull_at is not None and self.ops >= self.pull_at:
            raise Pulled()

    def scan(self):
        return device.Scan(device.CONNECTED, stick=STICK)

    @contextmanager
    def open(self, stick, *, write=False):
        self.events.append("data:rw" if write else "data:ro")
        yield self.data

    @contextmanager
    def open_boot(self, stick, **kwargs):
        self.tick("boot:ro")
        yield self.boot

    @contextmanager
    def open_slots(self, stick, **kwargs):
        self.tick("boot:rw")
        yield self.boot

    def _sector_file(self, sector: int) -> Path:
        loader = next(ld for ld, s in SECTORS.items() if s == sector)     # any other sector: not a pointer of this stick
        return self.boot / POINTER_FILES[loader]

    def read_sector(self, stick, sector: int) -> bytes:
        self.tick(f"read:{sector}")
        return self._sector_file(sector).read_bytes()

    def write_sector(self, stick, sector: int, data: bytes) -> None:
        self.tick(f"write:{sector}")
        assert len(data) == 512, len(data)
        self._sector_file(sector).write_bytes(data)

    def hooks(self) -> dict:
        return {"scan": self.scan, "open": self.open, "open_boot": self.open_boot, "open_slots": self.open_slots,
                "read_sector": lambda stick, sector: self.read_sector(stick, sector),      # looked up at call time
                "write_sector": lambda stick, sector, data: self.write_sector(stick, sector, data)}

    @contextmanager
    def counting_fsync(self, monkeypatch):
        """Every fsync of a file or directory of the boot partition is a device operation too."""
        real = os.fsync

        def fsync(fd):
            if os.readlink(f"/proc/self/fd/{fd}").startswith(str(self.boot)):
                self.tick("fsync")
            return real(fd)
        monkeypatch.setattr(os, "fsync", fsync)
        try:
            yield
        finally:
            monkeypatch.setattr(os, "fsync", real)


def publish(data_dir: Path, version: str = NEW) -> Path:
    """<data_dir>/usb/slot, as build_usb_clone.sh --publish leaves it."""
    d = data_dir / "usb" / "slot"
    d.mkdir(parents=True, exist_ok=True)
    for n, b in release_files(version).items():
        (d / n).write_bytes(b)
    (d / "slot.json").write_bytes(slot_json("a", version, 1))
    return d


@pytest.fixture()
def env(tmp_path, images_root, clock, monkeypatch):
    from server.app import create_app
    from server.console import users

    monkeypatch.setattr("server.app_console.display_version", lambda *a, **k: types.SimpleNamespace(version=NEW))

    def make(fake: FakeStick, *, hooks: dict | None = None, published: str | None = NEW):
        data = fake.boot.parent / "server-data"          # one server per stick
        if published:
            publish(data, published)
        # "virt": a metal server -- the real hook asks systemd-detect-virt, and on a CI runner (Hyper-V) the page refuses the scan (#2693)
        app = create_app(data, images_root, "http://10.44.12.10:7712", now_fn=clock,
                         usb_hooks={"virt": lambda: "none", **(hooks if hooks is not None else fake.hooks())})
        conn = app.state.ctx.conn
        users.create(conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
        users.create(conn, "labtech", "deploy-pass-1", "deploy", by="test", check_policy=False)
        admin, deploy = TestClient(app), TestClient(app)
        assert admin.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
        assert deploy.post("/api/console/login", json={"username": "labtech", "password": "deploy-pass-1"}).status_code == 200
        return types.SimpleNamespace(admin=admin, deploy=deploy, conn=conn, fake=fake)
    return make


def plan_of(e) -> dict:
    got = e.admin.get(BASE)
    assert got.status_code == 200, got.text
    sw = got.json().get("software")
    assert isinstance(sw, dict) and isinstance(sw.get("update"), dict), f"the page has no update plan: {sw}"
    return sw


def update(e, digest: str | None = None, **body):
    digest = plan_of(e)["update"]["digest"] if digest is None else digest
    return e.admin.post(BASE + "/update", json={"digest": digest, "confirm": True, **body})


# --- the plan: read-only, and it says what would happen -------------------------------------------------

def test_the_page_says_what_an_update_would_do_and_reading_it_writes_nothing(tmp_path, env):
    fake = FakeStick(tmp_path)
    before = (fake.snapshot(fake.boot), fake.snapshot(fake.data))
    e = env(fake)
    sw = plan_of(e)
    assert (sw["state"], sw["stick_version"], sw["server_version"], sw["format"], sw["updatable"]) == ("older", OLD, NEW, 2, True)
    up = sw["update"]
    assert (up["action"], up["from_version"], up["to_version"], up["target"]) == ("update", OLD, NEW, "b"), up
    assert up["flips"] == ["grub", "syslinux"] and up["write_bytes"] == sum(len(b) for b in release_files(NEW).values())
    assert len(up["kept"]) >= 5 and any("settings.json" in k for k in up["kept"]) and any("reports/" in k for k in up["kept"])
    assert (fake.snapshot(fake.boot), fake.snapshot(fake.data)) == before, "reading the plan changed the stick"
    assert not [ev for ev in fake.events if ev in ("boot:rw", "data:rw") or ev.startswith("write:")], fake.events


def test_the_sticks_version_is_the_slot_it_boots_not_the_version_it_was_first_written_with(tmp_path, env):
    fake = FakeStick(tmp_path)                       # imagesrv-usb.json says OLD for ever
    fake.put_slot("b", NEW, 2)
    for ld in fake.loaders:
        fake.point(ld, "b")
    sw = plan_of(env(fake))
    assert (sw["state"], sw["stick_version"]) == ("same", NEW), sw
    assert sw["update"]["action"] == "none"


# --- the update -------------------------------------------------------------------------------------------

def test_an_update_writes_the_other_slot_reads_it_back_and_only_then_turns_the_pointers(tmp_path, env):
    fake = FakeStick(tmp_path)
    data_before = fake.snapshot(fake.data)
    old_slot = {n: sha((fake.boot / "imagesrv" / "a" / n).read_bytes()) for n in (*NAMES, "slot.json")}
    fixed = {p: sha((fake.boot / p).read_bytes()) for p in ("imagesrv-usb.json",)}
    e = env(fake)
    fake.events.clear()
    got = update(e)
    assert got.status_code == 200, got.text
    out = got.json()
    assert (out["state"], out["flipped"], out.get("verified")) == ("ok", ["grub", "syslinux"], True), out
    assert fake.boots() == {"grub": NEW, "syslinux": NEW}
    # the order: the slot is written (rw), read back (ro), and no sector is written before that read
    run = fake.events[fake.events.index("boot:rw"):]
    assert run[:2] == ["boot:rw", "boot:ro"], run
    assert run[2:] == ["read:4100", "write:4100", "read:4100", "read:4101", "write:4101", "read:4101", "boot:ro"], run
    # what was kept: the data partition byte for byte and never opened for writing; the old slot; the manifest
    assert fake.snapshot(fake.data) == data_before
    assert "data:rw" not in fake.events
    assert {n: sha((fake.boot / "imagesrv" / "a" / n).read_bytes()) for n in old_slot} == old_slot
    assert {p: sha((fake.boot / p).read_bytes()) for p in fixed} == fixed
    new = json.loads((fake.boot / "imagesrv" / "b" / "slot.json").read_text(encoding="utf-8"))
    assert (new["slot"], new["version"], new["seq"]) == ("b", NEW, 2), new
    after = plan_of(e)
    assert (after["state"], after["stick_version"], after["update"]["action"]) == ("same", NEW, "none"), after
    row = e.conn.execute("SELECT event, detail, user FROM journal WHERE event = 'usb_stick_update'").fetchone()
    assert row is not None and "ok" in row["detail"] and OLD in row["detail"] and NEW in row["detail"] and row["user"] == "noc"


def test_the_next_update_writes_the_slot_that_is_not_booted_now(tmp_path, env):
    fake = FakeStick(tmp_path, version="v0.91.0")
    fake.put_slot("b", OLD, 2)
    for ld in fake.loaders:
        fake.point(ld, "b")
    e = env(fake)
    assert plan_of(e)["update"]["target"] == "a"
    assert update(e).json()["state"] == "ok"
    assert fake.boots() == {"grub": NEW, "syslinux": NEW}
    assert json.loads((fake.boot / "imagesrv" / "a" / "slot.json").read_text())["seq"] == 3
    assert (fake.boot / "imagesrv" / "b" / "vmlinuz").read_bytes() == release_files(OLD)["vmlinuz"]   # the way back


def count_ops(tmp_path, env, monkeypatch) -> int:
    fake = FakeStick(tmp_path / "count")
    e = env(fake)
    digest = plan_of(e)["update"]["digest"]
    fake.ops = 0
    with fake.counting_fsync(monkeypatch):
        assert update(e, digest).json()["state"] == "ok"
    return fake.ops


def test_a_stick_pulled_at_any_moment_boots_a_whole_version_and_the_next_update_finishes(tmp_path, env, monkeypatch):
    """Every device operation of one update (each mount, each fsync, each sector read and write) is the
    moment the stick is pulled, once. After each: every loader boots OLD whole or NEW whole."""
    (tmp_path / "count").mkdir()
    total = count_ops(tmp_path, env, monkeypatch)
    assert total >= 12, total                       # 3 mounts, 4+ fsyncs, 6 sector operations
    seen = set()
    for k in range(1, total + 1):
        box = tmp_path / f"pull-{k}"
        box.mkdir()
        fake = FakeStick(box)
        data_before = fake.snapshot(fake.data)
        e = env(fake)
        digest = plan_of(e)["update"]["digest"]
        fake.ops, fake.pull_at = 0, k
        with fake.counting_fsync(monkeypatch):
            got = update(e, digest)
        if got.status_code == 409:                   # gone before the plan was read again: nothing was started
            assert k == 1 and got.json()["code"] == "usb_stick_plan_changed", (k, got.text)
            out = {"state": "failed", "error": got.json()["detail"]}
        else:
            assert got.status_code == 200, (k, got.text)
            out = got.json()
        booted = fake.boots()
        assert None not in booted.values(), f"pulled at operation {k} ({fake.events[-1]}): the stick does not boot: {booted}"
        assert fake.snapshot(fake.data) == data_before, k
        # a slot that says it is finished is finished: slot.json is the last thing written into it
        if (fake.boot / "imagesrv" / "b" / "slot.json").exists():
            whole = all((fake.boot / "imagesrv" / "b" / n).read_bytes() == b for n, b in release_files(NEW).items())
            assert whole, f"pulled at operation {k} ({fake.events[-1]}): slot b has a slot.json and is not whole"
        seen.add((out["state"], tuple(sorted(booted.items()))))
        if out["state"] != "ok":
            assert out.get("error"), out             # a stop is said, with what the stick boots now
        if out["state"] == "failed":                 # "nothing changed" is said only when nothing did
            assert booted == {"grub": OLD, "syslinux": OLD}, (k, out, booted)
        if out["state"] == "split":
            assert booted == {"grub": NEW, "syslinux": OLD}, (k, out, booted)
        # plugged in again: the plan says what is left, and it finishes
        fake.pull_at = None
        again = plan_of(e)["update"]
        if booted == {"grub": NEW, "syslinux": NEW}:
            assert again["action"] == "none", (k, again)
            continue
        assert again["action"] == ("finish" if len(set(booted.values())) == 2 else "update"), (k, booted, again)
        assert update(e).json()["state"] == "ok", k
        assert fake.boots() == {"grub": NEW, "syslinux": NEW}, k
    states = {s for s, _ in seen}
    assert {"failed", "split", "unverified"} <= states, f"the pulls never reached each kind of stop: {seen}"
    assert ("split", (("grub", NEW), ("syslinux", OLD))) in seen, seen     # between the two pointers: both whole


def test_finishing_a_split_stick_writes_only_the_pointer_that_is_behind(tmp_path, env):
    fake = FakeStick(tmp_path)
    fake.put_slot("b", NEW, 2)
    fake.point("grub", "b")                          # an update stopped between the two pointers
    e = env(fake)
    sw = plan_of(e)
    assert sw["state"] == "split" and sw["updatable"] is True and sw["stick_version"] is None, sw
    up = sw["update"]
    assert (up["action"], up["target"], up["flips"], up["write_bytes"]) == ("finish", "b", ["syslinux"], 0), up
    fake.events.clear()
    assert update(e).json()["state"] == "ok"
    assert "boot:rw" not in fake.events and [ev for ev in fake.events if ev.startswith("write:")] == ["write:4101"], fake.events
    assert fake.boots() == {"grub": NEW, "syslinux": NEW}


def test_a_split_stick_whose_new_slot_does_not_read_back_is_not_pointed_at(tmp_path, env):
    fake = FakeStick(tmp_path)
    fake.put_slot("b", NEW, 2)
    fake.point("grub", "b")
    (fake.boot / "imagesrv" / "b" / "initrd.img").write_bytes(b"torn")       # slot.json promises more than is there
    e = env(fake)
    out = update(e).json()
    assert out["state"] == "failed" and "initrd.img" in out["error"], out
    assert not [ev for ev in fake.events if ev.startswith("write:")], fake.events
    assert (fake.boot / "imagesrv" / "slot.sys").read_bytes() == pointer("syslinux", "a")


# --- what is never updated in place, and what is refused by name ----------------------------------------

@pytest.mark.parametrize("fmt", [None, 1])
def test_a_format_one_stick_is_named_and_never_written(tmp_path, env, fmt):
    fake = FakeStick(tmp_path, fmt=fmt)
    before = fake.snapshot(fake.boot)
    e = env(fake)
    sw = plan_of(e)
    assert (sw["state"], sw["format"], sw["updatable"]) == ("older", 1, False), sw
    assert sw["update"]["action"] == "refuse" and "צרבו אותו מחדש" in sw["update"]["reason"], sw["update"]
    got = update(e)
    assert got.status_code == 409 and got.json()["code"] == "usb_stick_no_update", got.text
    assert fake.snapshot(fake.boot) == before
    assert not [ev for ev in fake.events if ev == "boot:rw" or ev.startswith("write:")], fake.events


@pytest.mark.parametrize("published,stick,why", [
    (None, OLD, "אין תוכנה לדיסק-און-קי"),                    # nothing was published on this server
    ("v0.92.5", OLD, "מגרסה v0.92.5"),                         # what is published is not this server's release
    (NEW, "v0.94.0", "חדשה מגרסת השרת"),                       # never a downgrade
])
def test_what_the_server_cannot_vouch_for_is_refused_by_name(tmp_path, env, published, stick, why):
    fake = FakeStick(tmp_path, version=stick)
    before = fake.snapshot(fake.boot)
    e = env(fake, published=published)
    up = plan_of(e)["update"]
    assert up["action"] == "refuse" and why in up["reason"], up
    assert update(e).status_code == 409
    assert fake.snapshot(fake.boot) == before


def test_a_server_file_that_is_not_what_its_slot_json_says_never_becomes_a_slot(tmp_path, env):
    fake = FakeStick(tmp_path)
    e = env(fake)
    payload = fake.boot.parent / "server-data" / "usb" / "slot" / "initrd.img"
    payload.write_bytes(payload.read_bytes()[:-1] + b"X")                    # same size, another sha256
    out = update(e).json()
    assert out["state"] == "failed" and "initrd.img" in out["error"], out
    assert not (fake.boot / "imagesrv" / "b" / "slot.json").exists(), "a slot of unverified bytes was finished"
    assert fake.boots() == {"grub": OLD, "syslinux": OLD}
    assert not [ev for ev in fake.events if ev.startswith("write:")], fake.events


def test_a_sector_that_is_not_the_pointer_is_not_written(tmp_path, env):
    """The manifest says where the pointer's sector is; the update writes it only after reading the pointer there."""
    fake = FakeStick(tmp_path)
    e = env(fake)
    real = fake.read_sector
    fake.read_sector = lambda stick, sector: bytes(512) if sector == 4100 else real(stick, sector)
    out = update(e).json()
    assert out["state"] == "failed" and "אינו ההצבעה" in out["error"], out
    assert not [ev for ev in fake.events if ev.startswith("write:")], fake.events
    assert fake.boots() == {"grub": OLD, "syslinux": OLD}


def test_no_room_in_the_partition_is_said_before_anything_is_written(tmp_path, env, monkeypatch):
    fake = FakeStick(tmp_path)
    monkeypatch.setattr("server.usbstick.update._room", lambda root: 5120)
    up = plan_of(env(fake))["update"]
    assert up["action"] == "refuse" and "אין מקום" in up["reason"], up


# --- the approval -----------------------------------------------------------------------------------------

def test_an_update_needs_the_admin_the_confirmation_and_the_plan_they_saw(tmp_path, env):
    fake = FakeStick(tmp_path)
    before = fake.snapshot(fake.boot)
    e = env(fake)
    digest = plan_of(e)["update"]["digest"]
    assert e.deploy.post(BASE + "/update", json={"digest": digest, "confirm": True}).status_code == 403
    assert e.admin.post(BASE + "/update", json={"digest": digest}).status_code == 400
    assert e.admin.post(BASE + "/update", json={"digest": digest, "confirm": False}).status_code == 400
    stale = e.admin.post(BASE + "/update", json={"digest": "0" * 32, "confirm": True})
    assert stale.status_code == 409 and stale.json()["code"] == "usb_stick_plan_changed", stale.text
    fake.put_slot("b", "v0.91.0", 7, finished=True)                         # the stick changed after the summary
    changed = e.admin.post(BASE + "/update", json={"digest": digest, "confirm": True})
    assert changed.status_code == 409 and changed.json()["code"] == "usb_stick_plan_changed", changed.text
    fake_boot = fake.snapshot(fake.boot)
    assert {k: v for k, v in fake_boot.items() if not k.startswith("imagesrv/b/")} == before
    assert not [ev for ev in fake.events if ev == "boot:rw" or ev.startswith("write:")], fake.events


def test_a_stick_injected_without_the_boot_hooks_is_never_updated_through_this_host(tmp_path, env):
    fake = FakeStick(tmp_path)
    e = env(fake, hooks={"scan": fake.scan, "open": fake.open, "open_boot": fake.open_boot})
    digest = plan_of(e)["update"]["digest"]
    got = e.admin.post(BASE + "/update", json={"digest": digest, "confirm": True})
    assert got.status_code == 409 and got.json()["code"] == "usb_stick_unreadable", got.text


# --- one sector, in place: the real functions on a real file ----------------------------------------------

def test_one_sector_is_rewritten_in_place_and_read_back_from_the_file(tmp_path):
    part = tmp_path / "partition.img"
    part.write_bytes(b"".join(bytes([i]) * 512 for i in range(1, 9)))        # 8 sectors, each its own byte
    device.write_sector_of(str(part), 3, pointer("grub", "b"))
    assert device.read_sector_of(str(part), 3) == pointer("grub", "b")
    raw = part.read_bytes()
    assert len(raw) == 8 * 512 and raw[:3 * 512] == b"".join(bytes([i]) * 512 for i in range(1, 4))
    assert raw[4 * 512:] == b"".join(bytes([i]) * 512 for i in range(5, 9)), "a neighbouring sector changed"


@pytest.mark.parametrize("sector,data,why", [
    (0, b"x" * 512, "אינו בתוך"),            # the boot sector of the partition is never a pointer
    (8, b"x" * 512, "אינו בתוך"),            # past the end: nothing is appended
    (-1, b"x" * 512, "אינו בתוך"),
    (3, b"x" * 511, "סקטור שלם אחד"),
    (3, b"x" * 1024, "סקטור שלם אחד"),
])
def test_a_write_that_is_not_exactly_one_sector_inside_the_partition_is_refused(tmp_path, sector, data, why):
    part = tmp_path / "partition.img"
    part.write_bytes(b"\x07" * 8 * 512)
    with pytest.raises(device.StickError, match=why):
        device.write_sector_of(str(part), sector, data)
    assert part.read_bytes() == b"\x07" * 8 * 512
