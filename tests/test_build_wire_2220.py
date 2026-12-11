"""#2220 (פרוסה 3): מחשבי הבנייה ורענון ה-hello מחוברים לשרת (הכרעת נדב 01/12).

* `build_firewall` (הקורא של `build_fw.sync`) רץ בעליית השרת, אחרי כל שינוי ברשימת המכונות **ואחרי העברת מכונה בין קבוצות**
  (`known_macs` אינה משתנה בהעברה, ולכן שם `_sync_known_macs` אינו נקרא).
* `hello_fw.touch` נקרא מ-hello ומדיווח שהתקבל, רק למכונה רשומה; כשל = שורת יומן אחת מרוסנת, והבקשה נענית.
* `forget()` אחרי כל טעינה מחדש של חומת האש (`flush ruleset` מרוקן את `hello_macs`).
nft אמיתי אינו רץ כאן: ה-hooks מוזרקים, ו-`hello_fw.HelloSet` אמיתי מקבל `run` מזויף.
"""

from __future__ import annotations

import subprocess

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from conftest import hello_body
from server.app import create_app, create_runtime
from server.console import users
from server.net import build_fw, deploy_net, hello_fw

BUILD, OTHER = "aa:bb:cc:00:11:22", "aa:bb:cc:00:11:33"


class FakeHelloFw:
    def __init__(self, reason: str | None = None) -> None:
        self.touched: list[str] = []
        self.forgotten = 0
        self.reason = reason

    def touch(self, mac: str) -> str | None:
        self.touched.append(mac)
        return self.reason

    def forget(self) -> None:
        self.forgotten += 1


def _journal(conn, event: str) -> list[str]:
    return [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = ? ORDER BY id", (event,))]


@pytest.fixture()
def wired(tmp_path, images_root, clock):
    """השרת המלא עם hooks מוזרקים: מה ש-`build_firewall` קיבל, ומי נרענן."""
    from fakesend import Recorder

    seen: dict = {"build": [], "hello": FakeHelloFw(), "build_error": None}

    def build_firewall(conn):
        seen["build"].append(build_fw.build_macs(conn))
        return seen["build_error"]

    hooks = {"apply": lambda text: None, "build_firewall": build_firewall, "hello_fw": seen["hello"]}
    app = create_app(tmp_path / "data", images_root, "http://10.44.12.10:7712", now_fn=clock,
                     sender_runner=Recorder(block=True), known_macs_hooks=hooks,
                     health_hooks={"interfaces": lambda: []})
    ctx = app.state.ctx
    users.create(ctx.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    admin = TestClient(app)
    assert admin.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
    for gid, role in (("grp_BUILD2", "build"), ("grp_CLONE2", "cloner")):
        assert admin.post("/api/console/groups", json={"id": gid, "label": gid, "role": role}).status_code == 200
    seen.update(app=app, ctx=ctx, admin=admin, anon=TestClient(app))
    seen["build"].clear()
    yield seen
    ctx.chunk.close()


def _add(w, mac: str, group: str, name: str = "01"):
    r = w["admin"].post("/api/console/machines", json={"mac": mac, "name": name, "group_id": group})
    assert r.status_code == 200, r.text
    return r


# -- מחשבי הבנייה לחומת האש ---------------------------------------------------------------

def test_adding_a_build_machine_loads_it_and_a_cloner_is_not_in_the_list(wired) -> None:
    _add(wired, BUILD, "grp_BUILD2")
    assert wired["build"][-1] == [BUILD]
    _add(wired, OTHER, "grp_CLONE2")
    assert wired["build"][-1] == [BUILD]


def test_deleting_a_build_machine_reloads_the_list_without_it(wired) -> None:
    _add(wired, BUILD, "grp_BUILD2")
    assert wired["admin"].delete(f"/api/console/machines/{BUILD}").status_code == 200
    assert wired["build"][-1] == []


def test_moving_a_machine_between_groups_reloads_the_build_list(wired) -> None:
    """הבאג שהחיבור הנאיבי (רק `_sync_known_macs`) מפספס: העברה אינה משנה את known_macs."""
    _add(wired, BUILD, "grp_CLONE2")
    wired["build"].clear()
    assert wired["admin"].put(f"/api/console/machines/{BUILD}", json={"group_id": "grp_BUILD2"}).status_code == 200
    assert wired["build"] == [[BUILD]]
    assert wired["admin"].put(f"/api/console/machines/{BUILD}", json={"group_id": "grp_CLONE2"}).status_code == 200
    assert wired["build"][-1] == []


def test_a_rename_alone_does_not_reload_the_build_list(wired) -> None:
    _add(wired, BUILD, "grp_BUILD2")
    wired["build"].clear()
    assert wired["admin"].put(f"/api/console/machines/{BUILD}", json={"name": "02"}).status_code == 200
    assert wired["build"] == []


def test_a_failed_build_load_is_journaled_and_reported_to_the_console(wired) -> None:
    wired["build_error"] = "nft said no"
    r = _add(wired, BUILD, "grp_BUILD2")
    assert r.json()["network"] == {"applied": False, "error": "nft said no"}
    assert _journal(wired["ctx"].conn, "build_macs_firewall_failed") == ["nft said no"]
    moved = wired["admin"].put(f"/api/console/machines/{BUILD}", json={"group_id": "grp_CLONE2"})
    assert moved.status_code == 200 and moved.json()["network"]["error"] == "nft said no"


def test_the_build_list_is_loaded_once_at_server_start(tmp_path, images_root) -> None:
    from fakesend import Recorder

    calls: list = []
    rt = create_runtime(tmp_path / "data", images_root, "http://10.44.12.10:7712", sender_runner=Recorder(block=True),
                        wol_send=lambda _p: None,
                        known_macs_hooks={"apply": lambda text: None,
                                          "build_firewall": lambda conn: calls.append(1) or "boom"})
    try:
        assert calls == [1]
        assert _journal(rt.conn, "build_macs_firewall_failed") == ["boom"]
    finally:
        rt.ctx.chunk.stop()


def test_without_hooks_nothing_is_touched(server) -> None:
    assert server["ctx"].hello_fw is None
    server["admin"].post("/api/console/groups", json={"id": "grp_B3", "label": "b3", "role": "build"})
    r = server["admin"].post("/api/console/machines", json={"mac": BUILD, "name": "01", "group_id": "grp_B3"})
    assert r.status_code == 200 and r.json()["network"] is None


def test_the_two_new_events_have_a_hebrew_line_and_are_errors() -> None:
    from server.console import journal_he

    for event in ("build_macs_firewall_failed", "hello_fw_failed"):
        assert journal_he.EVENTS_HE[event] and event in journal_he._SEVERITY_ERR


# -- רענון ה-hello --------------------------------------------------------------------------

def test_hello_from_a_registered_machine_refreshes_it_and_an_unregistered_one_does_not(wired) -> None:
    _add(wired, BUILD, "grp_BUILD2")
    assert wired["anon"].post("/api/v1/agent/hello", json=hello_body(BUILD)).status_code == 200
    assert wired["hello"].touched == [BUILD]
    assert wired["anon"].post("/api/v1/agent/hello", json=hello_body(OTHER)).status_code == 200
    assert wired["hello"].touched == [BUILD]


def test_hello_over_another_card_refreshes_the_registered_card_too(wired) -> None:
    """#524: ה-`build_macs` נגזרת מהכרטיס הרשום, ולכן הוא מה שחייב להתרענן."""
    _add(wired, BUILD, "grp_BUILD2")
    body = hello_body(OTHER) | {"all_macs": [OTHER, BUILD]}
    assert wired["anon"].post("/api/v1/agent/hello", json=body).status_code == 200
    assert wired["hello"].touched == [OTHER, BUILD]


def test_a_report_that_was_accepted_refreshes_the_machine_mid_round(wired) -> None:
    """מכונה כותבת שולחת דיווחים ולא hello (#450): בלי רענון מהם המשוב נסגר באמצע סבב (עיקרון 4)."""
    _add(wired, BUILD, "grp_BUILD2")
    _writing_member(wired, "ses_2220", BUILD)
    _progress(wired, "ses_2220", 1 << 20, BUILD)
    assert wired["hello"].touched == [BUILD]


def test_a_report_that_was_not_accepted_does_not_refresh(wired) -> None:
    _add(wired, BUILD, "grp_BUILD2")
    body = {"session_id": "ses_none", "mac": BUILD, "state": "writing", "targets": []}
    assert wired["anon"].post("/api/v1/agent/progress", json=body).json().get("ok") is not True
    assert wired["hello"].touched == []


def test_a_failing_refresh_never_fails_the_hello_and_is_journaled_once(wired) -> None:
    _add(wired, BUILD, "grp_BUILD2")
    wired["hello"].reason = "nft said no"
    for _ in range(3):
        assert wired["anon"].post("/api/v1/agent/hello", json=hello_body(BUILD)).status_code == 200
    assert _journal(wired["ctx"].conn, "hello_fw_failed") == ["nft said no"]


def test_the_real_helloset_gets_a_real_nft_refresh_transaction(wired) -> None:
    calls: list = []

    def run(argv, **kw):
        calls.append((argv, kw.get("input")))
        return subprocess.CompletedProcess(argv, 0, "", "")

    wired["ctx"].hello_fw = hello_fw.HelloSet(run=run)
    _add(wired, BUILD, "grp_BUILD2")
    wired["anon"].post("/api/v1/agent/hello", json=hello_body(BUILD))
    assert calls and calls[0][0] == ["nft", "-f", "-"]                    # #2220: destroy + add in one transaction (07/12)
    assert f"add element inet imagesrv hello_macs {{ {BUILD} timeout " in calls[0][1]


# -- טעינה מחדש של חומת האש ------------------------------------------------------------------

@pytest.mark.parametrize("fw_result", [None, "nft -c said no"])
def test_every_firewall_reload_forgets_what_was_refreshed(tmp_path, images_root, fw_result) -> None:
    """`flush ruleset` מרוקן את `hello_macs`; בלי `forget` הרענון הבא היה מדולג כ"רועננה זה עתה" והמחשב היה נשאר חסום.
    גם אחרי כשל: ההחזרה לכללים הקודמים טוענת קובץ."""
    fake = FakeHelloFw()
    deploy = deploy_net.DeployContext(
        state=deploy_net.DeployState("cli", "eth1", "http://10.44.12.10:7712"), agent_port=7712,
        tftp_root=tmp_path / "tftp", repo_dir=tmp_path, servers_interface="eth0",
        hooks={"firewall": lambda repo, **kw: fw_result})
    app = create_app(tmp_path / "data", images_root, "http://10.44.12.10:7712", deploy=deploy,
                     known_macs_hooks={"apply": lambda text: None, "hello_fw": fake},
                     health_hooks={"interfaces": lambda: [{"name": "eth0"}, {"name": "eth1"}]})
    try:
        nic = app.state.ctx.nic_services
        before = fake.forgotten
        assert nic.hooks["firewall"](nic) == fw_result
        assert fake.forgotten == before + 1
    finally:
        app.state.ctx.chunk.stop()


def _writing_member(w, session_id: str, mac: str) -> None:
    """סבב פתוח שהמכונה חברה בו וכותבת (כמו `test_progress_online_1839`, אבל למכונה שנרשמה כאן)."""
    conn = w["ctx"].conn
    image_id = w["admin"].get("/api/console/images").json()[0]["id"]
    conn.execute(
        "INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
        " created_at, last_join_at, kind) VALUES (?, 'grp_BUILD2', ?, 'ROOM', 1, 300, 'running', 'nadav', ?, 0.0, 'multicast')",
        (session_id, image_id, "2026-10-19T19:29:30+00:00"))
    conn.execute(
        "INSERT INTO session_members (session_id, mac, state, done, bytes_written, bytes_total, updated_at)"
        " VALUES (?, ?, 'writing', 0, 0, 0, ?)", (session_id, mac, "2026-10-19T19:29:30+00:00"))
    conn.commit()


def _progress(w, session_id: str, written: int, mac: str) -> None:
    body = {"session_id": session_id, "mac": mac, "state": "writing",
            "targets": [{"dev": "sda", "state": "writing", "bytes_written": written, "bytes_total": 1 << 40}]}
    response = w["anon"].post("/api/v1/agent/progress", json=body)
    assert response.status_code == 200 and response.json().get("ok") is True, response.text
