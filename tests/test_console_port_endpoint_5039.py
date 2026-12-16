"""#5039: `POST /api/console/ports/console-port` ו-`.../confirm` -- הרשאה, 503 בלי מבצע, ואישור לפי הפורט שבו הגיעה הבקשה."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.net import console_port_exec  # noqa: E402
from test_port_toggles import FakeListeners, _build  # noqa: E402

BASE, CONFIRM = "/api/console/ports/console-port", "/api/console/ports/console-port/confirm"


class FakeMgr:
    """מנהל מאזינים שרושם: הסוקטים האמיתיים נבדקים ב-test_console_port_exec_5039.py."""

    def __init__(self):
        self.calls: list[tuple] = []

    def spec(self, port_id):
        return {"port": 443, "hosts": ["10.44.0.1"]}

    def request_add_open(self, port_id, factories, *, port, hosts, timeout=None):
        self.calls.append(("add_open", port_id, port))

    def request_promote(self, port_id, from_id, timeout=None):
        self.calls.append(("promote", port_id, from_id))

    def request_drop(self, port_id, timeout=None):
        self.calls.append(("drop", port_id))


@pytest.fixture()
def built(tmp_path, images_root, clock, monkeypatch):
    monkeypatch.setattr("server.net.console_port.probe_in_use", lambda p: False)
    mgr, holder = FakeMgr(), {}
    t = _build(tmp_path, images_root, clock, FakeListeners(), extra_hooks={"console_port_swap": lambda: holder.get("swap")})
    holder["swap"] = console_port_exec.ConsolePortSwap(
        mgr, tmp_path / "state", factories_for=lambda p: ([], []), round_active=lambda: False,
        in_use=lambda p: False, guard_active=lambda: (True, "active"))
    t.update(mgr=mgr, holder=holder, state=tmp_path / "state")
    return t


def test_without_an_executor_in_the_process_the_swap_answers_503_and_opens_nothing(built):
    built["holder"].clear()
    resp = built["admin"].post(BASE, json={"port": 8444})
    assert resp.status_code == 503 and "לא הוחלף דבר" in resp.json()["detail"]
    assert built["mgr"].calls == []


def test_only_an_admin_may_start_or_confirm(built):
    assert built["deploy"].post(BASE, json={"port": 8444}).status_code == 403
    assert built["deploy"].post(CONFIRM).status_code == 403
    assert built["mgr"].calls == []


def test_start_opens_a_second_listener_and_reports_the_window(built):
    resp = built["admin"].post(BASE, json={"port": 8444})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True and body["window_s"] == 60 and body["pending"]["new"] == 8444
    assert built["mgr"].calls == [("add_open", "http_console_swap", 8444)]
    assert built["admin"].get(BASE).json()["pending"]["new"] == 8444


def test_a_refusal_is_an_answer_with_the_reason_not_an_error(built):
    resp = built["admin"].post(BASE, json={"port": 7700})
    assert resp.status_code == 200 and resp.json()["ok"] is False and resp.json()["reason"]
    assert built["mgr"].calls == []


def test_the_confirmation_counts_only_when_the_request_arrived_on_the_new_port(built):
    assert built["admin"].post(BASE, json={"port": 8444}).json()["ok"]
    on_old = built["admin"].post("http://testserver:80" + CONFIRM).json()
    assert on_old["committed"] is False and on_old["action"] == "KEEP"
    assert ("promote", "http_console", "http_console_swap") not in built["mgr"].calls
    on_new = built["admin"].post("http://testserver:8444" + CONFIRM).json()
    assert on_new["committed"] is True
    assert built["mgr"].calls[-1] == ("promote", "http_console", "http_console_swap")
