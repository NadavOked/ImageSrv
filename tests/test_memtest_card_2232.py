"""#2232 (פרוסה 2): הכפתור והביטול של בדיקת הזיכרון בכרטיס המכונה (מוקאף 01/12), והאריזה של memtest86+ בבניית ה-payload.

הנתיב: `POST /machines/{mac}/memtest` (מנהל), `DELETE` מבטל, ו-`memtest_pending` בשורת המכונה. הקונסולה: `memtestSheet` ו-`cancelMemtest`.
האריזה: `tools/boot-payload-build.sh` מעתיק את `memtest86+x64.efi/.bin` של Debian ל-`memtest.efi/.bin` וכותב `memtest.sha256`.
"""

from __future__ import annotations

import hashlib
import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from console_src import console_js
from server.agent import memtest
from server.app import create_app
from server.console import journal_he, users

MAC = "aa:bb:cc:00:00:41"


def _boot_dir(tmp_path, *, good=True):
    d = tmp_path / "boot"
    d.mkdir()
    blobs = {"memtest.efi": b"EFI-bytes", "memtest.bin": b"BIN-bytes"}
    for name, data in blobs.items():
        (d / name).write_bytes(data)
    sums = {n: hashlib.sha256(b if good else b"other").hexdigest() for n, b in blobs.items()}
    (d / "memtest.sha256").write_text("".join(f"{h}  {n}\n" for n, h in sums.items()), encoding="ascii")
    return d


@pytest.fixture()
def box(tmp_path, images_root, clock):
    """השרת המלא עם תיקיית אתחול שיש בה memtest תקין, מנהל, ומשתמש deploy."""
    from fakesend import Recorder

    app = create_app(tmp_path / "data", images_root, "http://10.44.12.10:7712", now_fn=clock,
                     sender_runner=Recorder(block=True), boot_dir=_boot_dir(tmp_path),
                     health_hooks={"interfaces": lambda: []})
    ctx = app.state.ctx
    users.create(ctx.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    users.create(ctx.conn, "labtech", "deploy-pass-1", "deploy", by="test", check_policy=False)
    admin = TestClient(app)
    assert admin.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
    assert admin.post("/api/console/machines", json={"mac": MAC, "name": "build-41", "group_id": "grp_BUILD"}).status_code == 200
    yield {"admin": admin, "ctx": ctx, "app": app, "tmp": tmp_path}
    ctx.chunk.close()


def _row(box) -> dict:
    return next(m for m in box["admin"].get("/api/console/machines").json() if m["mac"] == MAC)


def _events(box) -> list[str]:
    return [r["event"] for r in box["admin"].get("/api/console/journal").json()]


def test_the_request_arms_one_memtest_and_the_machine_row_says_so(box) -> None:
    assert _row(box)["memtest_pending"] is False
    r = box["admin"].post(f"/api/console/machines/{MAC}/memtest")
    assert r.status_code == 200 and r.json() == {"requested": True, "ttl_s": memtest.TTL_S}
    assert memtest.armed(box["ctx"].conn, MAC) and _row(box)["memtest_pending"] is True
    assert "memtest_requested" in _events(box)


def test_cancel_takes_the_request_down_and_a_second_cancel_says_there_was_none(box) -> None:
    box["admin"].post(f"/api/console/machines/{MAC}/memtest")
    assert box["admin"].delete(f"/api/console/machines/{MAC}/memtest").json() == {"cancelled": True}
    assert not memtest.armed(box["ctx"].conn, MAC) and _row(box)["memtest_pending"] is False
    assert box["admin"].delete(f"/api/console/machines/{MAC}/memtest").json() == {"cancelled": False}
    assert _events(box).count("memtest_cancelled") == 1


def test_a_server_without_the_binary_refuses_and_arms_nothing(box) -> None:
    (box["tmp"] / "boot" / "memtest.bin").unlink()
    r = box["admin"].post(f"/api/console/machines/{MAC}/memtest")
    assert r.status_code == 409 and "memtest86+" in r.json()["detail"]
    assert not memtest.armed(box["ctx"].conn, MAC) and "memtest_requested" not in _events(box)


@pytest.mark.parametrize("mac, status", [("not-a-mac", 400), ("aa:bb:cc:00:00:99", 404)])
def test_a_bad_or_unregistered_mac_is_refused(box, mac, status) -> None:
    assert box["admin"].post(f"/api/console/machines/{mac}/memtest").status_code == status


def test_a_classroom_machine_is_refused_v2(box, classrooms_on) -> None:
    assert box["admin"].post("/api/console/groups", json={"id": "grp_LAB9", "label": "LAB9", "role": "classroom"}).status_code == 200
    other = "aa:bb:cc:00:00:42"
    assert box["admin"].post("/api/console/machines", json={"mac": other, "name": "05", "group_id": "grp_LAB9"}).status_code == 200
    assert box["admin"].post(f"/api/console/machines/{other}/memtest").status_code == 403
    assert not memtest.armed(box["ctx"].conn, other)


def test_a_deploy_user_may_neither_request_nor_cancel(box) -> None:
    deploy = TestClient(box["app"])
    assert deploy.post("/api/console/login", json={"username": "labtech", "password": "deploy-pass-1"}).status_code == 200
    assert deploy.post(f"/api/console/machines/{MAC}/memtest").status_code == 403
    assert deploy.delete(f"/api/console/machines/{MAC}/memtest").status_code == 403
    assert not memtest.armed(box["ctx"].conn, MAC)


def test_pending_lists_only_requests_that_have_not_expired_and_says_none_when_unread(box) -> None:
    conn = box["ctx"].conn
    memtest.arm(conn, MAC, now="2026-12-01T10:00:00")
    memtest.arm(conn, "aa:bb:cc:00:00:43", now="2026-12-01T09:00:00")
    assert memtest.pending(conn, now="2026-12-01T10:30:00") == {MAC: "2026-12-01T10:00:00"}

    class Broken:
        def execute(self, *a, **k):
            import sqlite3
            raise sqlite3.OperationalError("locked")

    assert memtest.pending(Broken()) is None


def test_the_new_events_have_a_hebrew_line() -> None:
    for event in ("memtest_requested", "memtest_cancelled"):
        assert journal_he.EVENTS_HE[event]


def test_the_console_has_the_sheet_the_cancel_and_the_pending_card() -> None:
    js = console_js()
    assert "function memtestSheet(" in js and "function cancelMemtest(" in js
    assert 'post("/machines/" + encodeId(m.mac) + "/memtest"' in js and 'del("/machines/" + encodeId(m.mac) + "/memtest")' in js
    assert "m.memtest_pending === true" in js and "בטל את הבדיקה" in js
    assert "danger: true" not in js[js.index("function memtestSheet("):js.index("function cancelMemtest(")]   # עקביות 01/12: אדום רק להרסני


# -- האריזה: tools/boot-payload-build.sh --------------------------------------------------------

from test_boot_payload_1230 import _host, _host_env, _with_payload_builder, install_stub_lab_gate  # noqa: E402
from native import requires_native  # noqa: E402
from test_installer_1131 import BASH, posix, run_bash  # noqa: E402

needs_bash = requires_native(("bash", BASH), why="boot-payload-build.sh is bash")


def _payload(tmp_path, *, memtest_files: bool, extra=""):
    host = _host(tmp_path)
    if memtest_files:                                      # Debian's memtest86+ package puts them in /boot (the kernel dir)
        (host / "kernels" / "memtest86+x64.efi").write_bytes(b"EFI-package-bytes")
        (host / "kernels" / "memtest86+x64.bin").write_bytes(b"BIN-package-bytes")
    tree = tmp_path / "tree"
    _with_payload_builder(tree)
    install_stub_lab_gate(tree)
    http = tmp_path / "http"
    flags = tmp_path / "initrd.flags"
    flags.write_text(f"--skip-apt --output {posix(http)}/initrd.img" + chr(10), encoding="utf-8", newline=chr(10))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    script = (f'bash "{posix(tree / "tools" / "boot-payload-build.sh")}" --http-root "{posix(http)}" --flags-file "{posix(flags)}"'
              f' --manifest "{posix(host / "etc" / "iso-release.json")}" --no-agent-ca {extra}')
    env = {**_host_env(host), "IMAGESRV_DATA_DIR": posix(tmp_path / "data")}
    return run_bash(script, tmp_path, bindir, env=env), http


@needs_bash
def test_the_payload_build_copies_memtest_and_writes_sha256_that_the_server_accepts(tmp_path) -> None:
    result, http = _payload(tmp_path, memtest_files=True)
    assert result.returncode == 0, result.stderr
    assert (http / "memtest.efi").read_bytes() == b"EFI-package-bytes" and (http / "memtest.bin").read_bytes() == b"BIN-package-bytes"
    assert memtest.unavailable(http) is None                       # אותו מאמת שהשרת מריץ לפני שהוא מפנה מכונה
    assert not list(http.glob("*.new"))


@needs_bash
def test_without_the_package_the_build_says_so_and_leaves_no_half_files(tmp_path) -> None:
    result, http = _payload(tmp_path, memtest_files=False)
    assert result.returncode == 0 and "memtest86+ is not installed" in result.stderr
    assert not (http / "memtest.sha256").exists() and memtest.unavailable(http)


@needs_bash
def test_a_build_that_requires_memtest_fails_by_name_and_keeps_the_previous_payload(tmp_path) -> None:
    result, http = _payload(tmp_path, memtest_files=False, extra="--require-memtest")
    assert result.returncode != 0 and "memtest86+" in result.stderr
    assert not (http / "initrd.img").exists()                      # לא הוחלף דבר
