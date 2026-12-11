"""#5246 (child of #5176, wave 2 of #2215): behavioural tests for server/console timesync, timezone, ups, usb and welcome,
written for the mutations the existing tests did not catch.

The routers are built on their own with a database and a tiny ASGI wrapper that stands in for the console session
(`auth.PEER_SCOPE_KEY`): one header says who asks, and no full server is needed.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import db
from server.console import auth, usb, welcome
from server.console import timesync as timesync_api
from server.console import timezone as timezone_api
from server.console import ups as ups_api
from server.console.settings_rules import BOOLEAN_SETTINGS
from server.system import email_config, timesync, timezone, ups

ADMIN = {"x-test-role": "admin"}
DEPLOY = {"x-test-role": "deploy"}
API = "/api/console"


class _Session:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            role = dict(scope["headers"]).get(b"x-test-role")
            if role:
                scope[auth.PEER_SCOPE_KEY] = ("noc" if role == b"admin" else "labtech", role.decode())
        await self.app(scope, receive, send)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def _client(router, prefix: str = "") -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix=prefix)
    return TestClient(_Session(app), raise_server_exceptions=False)


def _events(conn, event: str) -> list[str]:
    return [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = ? ORDER BY id", (event,))]


def _admin_only(client, calls):
    for method, path, body in calls:
        call = getattr(client, method)
        kwargs = {"json": body} if method == "post" else {}
        assert call(path, headers=DEPLOY, **kwargs).status_code == 403, (method, path)
        assert call(path, **kwargs).status_code == 401, (method, path)


# ============================================================ timesync

TRACKING_OK = "Reference ID    : C0A80001 (ntp.test)\nLeap status     : Normal\nSystem time     : 0.000012000 seconds fast of NTP time\n"
SOURCES_OK = ("MS Name/IP address         Stratum Poll Reach LastRx Last sample\n"
              "===============================================================================\n"
              "^* ntp.test                      2   6   377    12   +15us[  +20us] +/-   20ms\n")


class Hooks(dict):
    """A hooks dict that remembers what was called, and fails where it is told to."""

    def __init__(self, tracking=TRACKING_OK, sources=SOURCES_OK, fail=None, rtc=True):
        super().__init__()
        self.calls, self.fail = [], dict(fail or {})
        for name in ("ensure_confdir", "write", "write_server", "write_manual", "restart", "sleep"):
            self[name] = self._make(name, None)
        self["set_time"] = self._make("set_time", rtc)
        self["tracking"] = self._make("tracking", tracking)
        self["sources"] = self._make("sources", sources)
        self["network_reason"] = lambda: None
        self["now"] = lambda: "2026-12-11T10:00:00+00:00"

    def _make(self, name, value):
        def hook(*args):
            self.calls.append((name, *args))
            if name in self.fail:
                raise self.fail[name]
            return value
        return hook

    def names(self):
        return [c[0] for c in self.calls]


def _ts(conn, hooks):
    ctx = SimpleNamespace(conn=conn)
    return _client(timesync_api.create_timesync_router(ctx, hooks))


def test_the_time_view_gives_servers_mode_manual_moment_and_the_measured_status(conn):
    hooks = Hooks()
    client = _ts(conn, hooks)
    got = client.get(f"{API}/timesync", headers=ADMIN).json()
    assert (got["ntp_servers"], got["mode"], got["manual_at"]) == ("", "auto", "")
    assert got["status"]["synchronized"] is True and got["status"]["server"] == "ntp.test"
    db.set_setting(conn, timesync.SETTING, "ntp.college.test")
    assert client.get(f"{API}/timesync", headers=ADMIN).json()["mode"] == "org"
    timesync.save(conn, "", "2026-11-09T12:32:00+00:00")
    got = client.get(f"{API}/timesync", headers=ADMIN).json()
    assert (got["mode"], got["manual_at"]) == ("manual", "2026-11-09T12:32:00+00:00")


def test_every_time_route_is_admin_only(conn):
    client = _ts(conn, Hooks())
    _admin_only(client, [("get", f"{API}/timesync", None), ("post", f"{API}/timesync", {}), ("post", f"{API}/timesync/check", {})])


def test_a_new_time_server_is_written_applied_saved_and_journaled_with_the_old_one(conn):
    hooks = Hooks()
    client = _ts(conn, hooks)
    got = client.post(f"{API}/timesync", json={"ntp_servers": " ntp.college.test  10.0.0.1 "}, headers=ADMIN)
    assert got.status_code == 200
    body = got.json()
    assert (body["ntp_servers"], body["mode"]) == ("ntp.college.test 10.0.0.1", "org") and body["status"]["synchronized"] is True
    assert ("write", "ntp.college.test 10.0.0.1") in hooks.calls and "restart" in hooks.names()
    assert timesync.configured(conn) == "ntp.college.test 10.0.0.1"
    assert _events(conn, "timesync_changed") == ["אוטומטי → ntp.college.test 10.0.0.1"]
    client.post(f"{API}/timesync", json={"ntp_servers": ""}, headers=ADMIN)
    assert _events(conn, "timesync_changed")[-1] == "ntp.college.test 10.0.0.1 → אוטומטי"
    assert conn.execute("SELECT user FROM journal WHERE event = 'timesync_changed'").fetchone()["user"] == "noc"


def test_a_bad_server_is_400_and_touches_nothing(conn):
    hooks = Hooks()
    client = _ts(conn, hooks)
    got = client.post(f"{API}/timesync", json={"ntp_servers": "not a valid_host!"}, headers=ADMIN)
    assert got.status_code == 400 and "כתובת שרת זמן לא תקינה" in got.json()["detail"]
    assert hooks.calls == [] and timesync.configured(conn) == "" and _events(conn, "timesync_changed") == []


@pytest.mark.parametrize("fail,text", [
    ({"write": OSError("disk on fire /etc/chrony")}, "שינוי מקור השעה נכשל — הפרטים ביומן השרת"),
    ({"restart": RuntimeError("our own sentence")}, "our own sentence")])
def test_a_failed_apply_is_500_with_our_sentence_is_journaled_and_not_saved(conn, fail, text):
    client = _ts(conn, Hooks(fail=fail))
    got = client.post(f"{API}/timesync", json={"ntp_servers": "ntp.college.test"}, headers=ADMIN)
    assert got.status_code == 500 and got.json()["detail"] == text
    assert "disk on fire" not in got.text
    assert _events(conn, "timesync_change_failed") == [text]
    assert timesync.configured(conn) == "" and _events(conn, "timesync_changed") == []


def test_a_status_that_cannot_be_read_after_the_change_is_500_and_the_change_is_not_saved(conn):
    client = _ts(conn, Hooks(fail={"tracking": OSError("no chronyc")}))
    got = client.post(f"{API}/timesync", json={"ntp_servers": "ntp.college.test"}, headers=ADMIN)
    assert got.status_code == 500 and "לא נקרא" in got.json()["detail"]
    assert timesync.configured(conn) == ""


def test_the_manual_time_is_set_in_the_servers_zone_saved_as_manual_and_journaled(conn):
    hooks = Hooks()
    client = _ts(conn, hooks)
    db.set_setting(conn, timezone.SETTING, "Asia/Jerusalem")
    got = client.post(f"{API}/timesync", json={"mode": "manual", "time": "2026-11-09 14:32"}, headers=ADMIN)
    assert got.status_code == 200
    epoch = int(datetime(2026, 11, 9, 12, 32, tzinfo=UTC).timestamp())
    assert ("set_time", epoch) in hooks.calls
    assert hooks.names().index("write_manual") < hooks.names().index("set_time")
    body = got.json()
    assert body["mode"] == "manual" and body["rtc_written"] is True and body["manual_at"] == "2026-11-09T12:32:00+00:00"
    assert body["ntp_servers"] == "" and body["status"]["synchronized"] is True
    assert _events(conn, "timesync_changed") == ["אוטומטי → ידני, 09/11/2026 14:32"]


def test_the_journal_says_when_the_hardware_clock_was_not_written_and_what_the_old_source_was(conn):
    client = _ts(conn, Hooks(rtc=False))
    db.set_setting(conn, timezone.SETTING, "UTC")
    db.set_setting(conn, timesync.SETTING, "ntp.college.test")
    got = client.post(f"{API}/timesync", json={"mode": "manual", "time": "2026-11-09T14:32"}, headers=ADMIN)
    assert got.status_code == 200 and got.json()["rtc_written"] is False
    assert _events(conn, "timesync_changed") == ["ntp.college.test → ידני, 09/11/2026 14:32 (שעון החומרה לא נכתב)"]
    again = client.post(f"{API}/timesync", json={"mode": "manual", "time": "2026-11-10 08:00"}, headers=ADMIN)
    assert again.status_code == 200
    assert _events(conn, "timesync_changed")[-1].startswith("ידני → ידני, 10/11/2026 08:00")


@pytest.mark.parametrize("value", ["yesterday", "", "2026-02-31 10:00", "1999-01-01 00:00"])
def test_a_manual_time_that_is_not_a_time_is_400_and_nothing_is_set(conn, value):
    hooks = Hooks()
    client = _ts(conn, hooks)
    got = client.post(f"{API}/timesync", json={"mode": "manual", "time": value}, headers=ADMIN)
    assert got.status_code == 400
    assert hooks.calls == [] and timesync.mode(conn) == "auto"


def test_an_unreadable_zone_is_500_with_our_sentence_and_nothing_is_set(conn):
    hooks = Hooks()
    client = _ts(conn, hooks)
    db.set_setting(conn, timezone.SETTING, "Nowhere/Land")
    got = client.post(f"{API}/timesync", json={"mode": "manual", "time": "2026-11-09 14:32"}, headers=ADMIN)
    assert got.status_code == 500 and "Nowhere/Land" in got.json()["detail"] and "יומן השרת" in got.json()["detail"]
    assert hooks.calls == [] and timesync.mode(conn) == "auto"


def test_a_failure_while_setting_the_manual_time_is_500_journaled_and_not_saved(conn):
    client = _ts(conn, Hooks(fail={"set_time": OSError("rtc busy")}))
    db.set_setting(conn, timezone.SETTING, "UTC")
    got = client.post(f"{API}/timesync", json={"mode": "manual", "time": "2026-11-09 14:32"}, headers=ADMIN)
    assert got.status_code == 500 and got.json()["detail"] == "שינוי מקור השעה נכשל — הפרטים ביומן השרת"
    assert "rtc busy" not in got.text
    assert _events(conn, "timesync_change_failed") == [got.json()["detail"]]
    assert timesync.mode(conn) == "auto" and _events(conn, "timesync_changed") == []


def test_checking_now_returns_the_measured_answer(conn):
    got = _ts(conn, Hooks()).post(f"{API}/timesync/check", headers=ADMIN)
    assert got.status_code == 200 and got.json()["ok"] is True and got.json()["server"] == "ntp.test"


def test_a_time_server_that_never_answers_is_504_with_the_sentence(conn):
    hooks = Hooks(tracking="Leap status     : Not synchronised\nSystem time     : 0.0 seconds fast of NTP time\n")
    got = _ts(conn, hooks).post(f"{API}/timesync/check", headers=ADMIN)
    assert got.status_code == 504 and got.json()["detail"] == "שרת הזמן לא ענה תוך 15 שניות"


def test_any_other_failure_while_checking_is_500_with_our_sentence_only(conn, monkeypatch):
    def boom(hooks):
        raise ValueError("raw detail /etc/secret")

    monkeypatch.setattr(timesync, "check_now", boom)
    got = _ts(conn, Hooks()).post(f"{API}/timesync/check", headers=ADMIN)
    assert got.status_code == 500 and got.json()["detail"] == "שינוי מקור השעה נכשל — הפרטים ביומן השרת"
    assert "raw detail" not in got.text


# ============================================================ timezone

ZONES = ["Asia/Jerusalem", "Europe/London", "UTC"]


class ZoneHooks(dict):
    def __init__(self, system="Asia/Jerusalem", error=None, sticks=True):
        super().__init__()
        self.set_calls = []
        self.system = system

        def set_timezone(zone):
            self.set_calls.append(zone)
            if error is None and sticks:
                self.system = zone
            return error

        self["timezone"] = lambda: self.system
        self["set_timezone"] = set_timezone


@pytest.fixture
def zones(monkeypatch):
    monkeypatch.setattr(timezone, "zones", lambda root=None: list(ZONES))


def _tz(conn, hooks):
    return _client(timezone_api.create_timezone_router(SimpleNamespace(conn=conn), hooks))


def test_the_zone_view_has_the_saved_zone_what_the_system_says_and_the_list(conn, zones):
    client = _tz(conn, ZoneHooks(system="UTC"))
    assert client.get(f"{API}/timezone", headers=ADMIN).json() == {"zone": "Asia/Jerusalem", "system": "UTC", "zones": ZONES}
    db.set_setting(conn, timezone.SETTING, "Europe/London")
    assert client.get(f"{API}/timezone", headers=ADMIN).json()["zone"] == "Europe/London"


def test_an_unreadable_zone_list_is_500_with_our_sentence_and_not_the_os_text(conn, monkeypatch):
    def boom(root=None):
        raise OSError("/usr/share/zoneinfo: permission denied")

    monkeypatch.setattr(timezone, "zones", boom)
    got = _tz(conn, ZoneHooks()).get(f"{API}/timezone", headers=ADMIN)
    assert got.status_code == 500 and got.json()["detail"] == "רשימת אזורי הזמן לא נקראה — הפרטים ביומן השרת"
    assert "zoneinfo" not in got.text


def test_changing_the_zone_sets_the_system_saves_the_setting_and_journals_old_to_new(conn, zones):
    hooks = ZoneHooks()
    got = _tz(conn, hooks).post(f"{API}/timezone", json={"zone": " UTC "}, headers=ADMIN)
    assert got.status_code == 200 and got.json() == {"ok": True, "zone": "UTC"}
    assert hooks.set_calls == ["UTC"]
    assert db.get_setting(conn, timezone.SETTING) == "UTC"
    assert _events(conn, "timezone_changed") == ["Asia/Jerusalem → UTC"]
    assert conn.execute("SELECT user FROM journal WHERE event = 'timezone_changed'").fetchone()["user"] == "noc"


@pytest.mark.parametrize("body", [{"zone": "Mars/Olympus"}, {"zone": ""}, {"zone": 5}, {"zone": None}, {}, {"zone": ["UTC"]}])
def test_an_unknown_zone_is_400_before_the_machine_is_touched(conn, zones, body):
    hooks = ZoneHooks()
    got = _tz(conn, hooks).post(f"{API}/timezone", json=body, headers=ADMIN)
    assert got.status_code == 400 and "אזור זמן לא מוכר" in got.json()["detail"]
    assert hooks.set_calls == [] and db.get_setting(conn, timezone.SETTING) is None


@pytest.mark.parametrize("hooks,shown", [
    (ZoneHooks(error="timedatectl: access denied"), "timedatectl: access denied"),
    (ZoneHooks(sticks=False), "השינוי לא אומת")])
def test_a_change_the_system_did_not_take_is_500_journaled_and_not_saved(conn, zones, hooks, shown):
    got = _tz(conn, hooks).post(f"{API}/timezone", json={"zone": "UTC"}, headers=ADMIN)
    assert got.status_code == 500 and got.json()["detail"].startswith("אזור הזמן לא שונה: ") and shown in got.json()["detail"]
    assert db.get_setting(conn, timezone.SETTING) is None and _events(conn, "timezone_changed") == []
    [failed] = _events(conn, "timezone_change_failed")
    assert failed.startswith("Asia/Jerusalem → UTC: ") and shown in failed


def test_every_zone_route_is_admin_only(conn, zones):
    _admin_only(_tz(conn, ZoneHooks()), [("get", f"{API}/timezone", None), ("post", f"{API}/timezone", {"zone": "UTC"})])


# ============================================================ ups

UPS = f"{API}/ups"
UPS_VARS = {"ups.status": "OL CHRG", "battery.charge": "98", "battery.runtime": "1500"}


class UpsHooks(dict):
    def __init__(self, fail=None, vars_=None, read_error=None):
        super().__init__()
        self.calls, self.fail = [], dict(fail or {})
        for name in ("write", "start_usb", "stop_usb"):
            self[name] = self._make(name)
        self["sleep"] = lambda seconds: None

        def read(target):
            self.calls.append(("read", str(target)))
            if read_error is not None:
                raise read_error
            return dict(UPS_VARS if vars_ is None else vars_)

        self["read"] = read

    def _make(self, name):
        def hook(*args):
            self.calls.append((name, *args))
            if name in self.fail:
                raise self.fail[name]
        return hook


class Monitor:
    def __init__(self):
        self.ticks = 0

    def health(self):
        return "ok", "mains power"

    def snapshot(self):
        return {"charge": 98}

    def tick(self):
        self.ticks += 1


def _ups(conn, hooks, monitor=None):
    ctx = SimpleNamespace(conn=conn)
    if monitor is not None:
        ctx.ups = monitor
    return _client(ups_api.create_ups_router(ctx, hooks))


def test_the_ups_view_without_a_monitor_says_not_checked_and_with_one_gives_its_reading(conn):
    got = _ups(conn, UpsHooks()).get(UPS, headers=ADMIN).json()
    assert got == {"mode": "none", "target": "", "modes": ups.MODES_HE, "usb_target": ups.USB_TARGET,
                   "state": None, "detail": None, "reading": None}
    got = _ups(conn, UpsHooks(), Monitor()).get(UPS, headers=ADMIN).json()
    assert (got["state"], got["detail"], got["reading"]) == ("ok", "mains power", {"charge": 98})


def test_a_network_ups_is_read_saved_journaled_and_the_monitor_ticks_once(conn):
    hooks, monitor = UpsHooks(), Monitor()
    got = _ups(conn, hooks, monitor).post(UPS, json={"mode": "net", "target": "ups@10.0.0.5"}, headers=ADMIN)
    assert got.status_code == 200
    body = got.json()
    assert (body["mode"], body["target"]) == ("net", "ups@10.0.0.5") and body["applied"]["error"] is None
    assert body["applied"]["read"] == ups.describe(ups.reading(UPS_VARS))
    assert ("read", "ups@10.0.0.5") in hooks.calls and monitor.ticks == 1
    assert _events(conn, "ups_config_changed") == ["אין UPS → רשת — שרת NUT (ups@10.0.0.5)"]
    assert conn.execute("SELECT user FROM journal WHERE event = 'ups_config_changed'").fetchone()["user"] == "noc"


def test_turning_the_ups_off_reads_nothing_and_says_so(conn):
    got = _ups(conn, UpsHooks(), Monitor()).post(UPS, json={"mode": "none"}, headers=ADMIN).json()
    assert got["applied"] == {"read": None, "error": None} and got["mode"] == "none"


def test_a_ups_that_does_not_answer_is_applied_with_the_error_text_in_the_answer(conn):
    hooks = UpsHooks(read_error=ups.UpsError("no answer from the ups"))
    got = _ups(conn, hooks).post(UPS, json={"mode": "net", "target": "ups@10.0.0.5"}, headers=ADMIN)
    assert got.status_code == 200 and got.json()["applied"] == {"read": None, "error": "no answer from the ups"}
    assert got.json()["mode"] == "net"


@pytest.mark.parametrize("body", [{"mode": "wifi"}, {}, {"mode": "net", "target": "no-at-sign"}, {"mode": "net"}])
def test_an_unknown_mode_or_a_bad_target_is_400_and_nothing_is_touched(conn, body):
    hooks, monitor = UpsHooks(), Monitor()
    got = _ups(conn, hooks, monitor).post(UPS, json=body, headers=ADMIN)
    assert got.status_code == 400 and "UPS" in got.json()["detail"]
    assert hooks.calls == [] and monitor.ticks == 0 and ups.configured(conn) == ("none", None)


def test_a_failed_apply_is_500_with_the_fixed_sentence_is_journaled_and_not_saved(conn):
    hooks, monitor = UpsHooks(fail={"start_usb": OSError("systemctl: secret path")}), Monitor()
    got = _ups(conn, hooks, monitor).post(UPS, json={"mode": "usb"}, headers=ADMIN)
    assert got.status_code == 500 and got.json()["detail"] == ups_api.CONFIG_FAILED
    assert "secret path" not in got.text
    assert _events(conn, "ups_config_failed") == [ups_api.CONFIG_FAILED]
    assert ups.configured(conn) == ("none", None) and monitor.ticks == 0 and _events(conn, "ups_config_changed") == []


def test_every_ups_route_is_admin_only(conn):
    _admin_only(_ups(conn, UpsHooks()), [("get", UPS, None), ("post", UPS, {"mode": "none"})])


# ============================================================ usb

IMG_BYTES = b"imagesrv usb image " * 500


def _publish(tmp_path, *, name="imagesrv-usb.img", data=IMG_BYTES, manifest=None, sha_line=None):
    base = tmp_path / "usb"
    base.mkdir(exist_ok=True)
    (base / "imagesrv-usb.img").write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    (base / "imagesrv-usb.img.sha256").write_text(sha_line if sha_line is not None else f"{sha}  {name}\n", encoding="utf-8")
    meta = {"size": len(data), "sha256": sha, "version": "v1.2.3", "built_at": "2026-12-01T10:00:00Z", "bios": True}
    (base / "imagesrv-usb.json").write_text(json.dumps(meta if manifest is None else manifest), encoding="utf-8")
    return base, sha


def test_a_published_image_is_available_with_its_facts(tmp_path):
    _base, sha = _publish(tmp_path)
    assert usb.usb_status(tmp_path) == {"available": True, "file": "imagesrv-usb.img", "sha256": sha, "size": len(IMG_BYTES),
                                        "version": "v1.2.3", "built_at": "2026-12-01T10:00:00Z", "bios": True}


def test_bios_is_true_only_when_the_manifest_says_exactly_true(tmp_path):
    for value, shown in ((True, True), ("yes", False), (1, False), (None, False)):
        sha = hashlib.sha256(IMG_BYTES).hexdigest()
        _publish(tmp_path, manifest={"size": len(IMG_BYTES), "sha256": sha, "bios": value})
        assert usb.usb_status(tmp_path)["bios"] is shown


def test_nothing_built_says_so_and_gives_the_build_command(tmp_path):
    got = usb.usb_status(tmp_path)
    assert got == {"available": False, "reason": "לא נבנה בשרת הזה", "build": usb.BUILD_HINT}


@pytest.mark.parametrize("what,reason", [
    ("no_sha", "קובץ ה-SHA256 לא נקרא"),
    ("binary_sha", "קובץ ה-SHA256 לא נקרא"),
    ("bad_sha_text", "אינו בפורמט"),
    ("upper_sha", "אינו בפורמט"),
    ("not_img_name", "אינו בפורמט"),
    ("no_manifest", "המניפסט לא נקרא"),
    ("bad_manifest_json", "המניפסט לא נקרא"),
    ("manifest_list", "אינו תואם"),
    ("manifest_size", "אינו תואם"),
    ("manifest_sha", "אינו תואם"),
    ("corrupt", "פגום")])
def test_every_missing_or_inconsistent_piece_is_unavailable_with_its_own_reason(tmp_path, what, reason):
    base, sha = _publish(tmp_path)
    if what == "no_sha":
        (base / "imagesrv-usb.img.sha256").unlink()
    elif what == "binary_sha":
        (base / "imagesrv-usb.img.sha256").write_bytes(b"\xff\xfe\x00bad")
    elif what == "bad_sha_text":
        (base / "imagesrv-usb.img.sha256").write_text("zz  imagesrv-usb.img\n", encoding="utf-8")
    elif what == "upper_sha":
        (base / "imagesrv-usb.img.sha256").write_text(f"{sha.upper()}  imagesrv-usb.img\n", encoding="utf-8")
    elif what == "not_img_name":
        (base / "imagesrv-usb.img.sha256").write_text(f"{sha}  notes.txt\n", encoding="utf-8")
    elif what == "no_manifest":
        (base / "imagesrv-usb.json").unlink()
    elif what == "bad_manifest_json":
        (base / "imagesrv-usb.json").write_text("{nope", encoding="utf-8")
    elif what == "manifest_list":
        (base / "imagesrv-usb.json").write_text("[]", encoding="utf-8")
    elif what == "manifest_size":
        (base / "imagesrv-usb.json").write_text(json.dumps({"size": 1, "sha256": sha}), encoding="utf-8")
    elif what == "manifest_sha":
        (base / "imagesrv-usb.json").write_text(json.dumps({"size": len(IMG_BYTES), "sha256": "0" * 64}), encoding="utf-8")
    elif what == "corrupt":
        (base / "imagesrv-usb.img").write_bytes(b"X" * len(IMG_BYTES))
    got = usb.usb_status(tmp_path)
    assert got["available"] is False and reason in got["reason"], got
    assert str(tmp_path) not in got["reason"]


def test_a_file_changed_after_it_was_hashed_is_hashed_again(tmp_path):
    base, _sha = _publish(tmp_path)
    assert usb.usb_status(tmp_path)["available"] is True
    img = base / "imagesrv-usb.img"
    stat = img.stat()
    img.write_bytes(b"Z" * len(IMG_BYTES))
    os.utime(img, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000_000))
    assert "פגום" in usb.usb_status(tmp_path)["reason"]


def test_the_download_serves_the_file_under_the_name_in_the_sha_line(conn, tmp_path):
    _publish(tmp_path, name="college-usb.img")
    client = _client(usb.create_usb_router(SimpleNamespace(conn=conn), tmp_path))
    got = client.get(f"{API}/usb-clone/download", headers=ADMIN)
    assert got.status_code == 200 and got.content == IMG_BYTES
    assert got.headers["content-type"] == "application/octet-stream"
    assert "college-usb.img" in got.headers["content-disposition"]


def test_the_sha_route_gives_the_checksum_line_as_an_attachment(conn, tmp_path):
    _base, sha = _publish(tmp_path)
    client = _client(usb.create_usb_router(SimpleNamespace(conn=conn), tmp_path))
    got = client.get(f"{API}/usb-clone/sha256", headers=ADMIN)
    assert got.status_code == 200 and got.text == f"{sha}  imagesrv-usb.img\n"
    assert got.headers["content-disposition"] == 'attachment; filename="imagesrv-usb.img.sha256"'
    assert got.headers["content-type"].startswith("text/plain")


def test_the_status_route_is_the_status_and_both_downloads_are_404_with_the_reason_when_unavailable(conn, tmp_path):
    client = _client(usb.create_usb_router(SimpleNamespace(conn=conn), tmp_path))
    assert client.get(f"{API}/usb-clone", headers=ADMIN).json() == usb.usb_status(tmp_path)
    for path in ("download", "sha256"):
        got = client.get(f"{API}/usb-clone/{path}", headers=ADMIN)
        assert got.status_code == 404
        assert got.json() == {"ok": False, "error": "לא נבנה בשרת הזה", "code": "usb_unavailable"}


def test_every_usb_route_is_admin_only(conn, tmp_path):
    _publish(tmp_path)
    client = _client(usb.create_usb_router(SimpleNamespace(conn=conn), tmp_path))
    _admin_only(client, [("get", f"{API}/usb-clone", None), ("get", f"{API}/usb-clone/download", None),
                         ("get", f"{API}/usb-clone/sha256", None)])


# ============================================================ welcome

WELCOME = f"{API}/welcome"
BOOL = "cloner_beep"


def _news_file(directory, version="9.9.9", doc=None):
    doc = doc or {"title": "What is new", "sections": [{"title": "Sound", "text": "t", "items": [
        {"label": "Beep", "text": "x", "setting": BOOL}, {"label": "Note", "text": "y", "setting": "not_a_switch"}]}]}
    (directory / f"v{version}.json").write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def news(tmp_path, monkeypatch):
    directory = tmp_path / "whatsnew"
    directory.mkdir()
    monkeypatch.setattr(welcome, "WHATSNEW_DIR", directory)
    monkeypatch.setattr("server.core.version.server_version", lambda: "v9.9.9")
    return directory


def _welcome(conn):
    _, admin_only = auth.dependencies(conn)
    return _client(welcome.create_welcome_router(SimpleNamespace(conn=conn), admin_only), API)


@pytest.mark.parametrize("raw,name", [("v0.102.2", "0.102.2"), ("0.102.2", "0.102.2"), ("v1.2", None), ("v1.2.3-rc1", None),
                                      ("x1.2.3", None), ("", None), (None, None), ("v1.2.3.4", None)])
def test_a_release_name_is_the_semantic_version_or_nothing(raw, name):
    assert welcome.release_name(raw) == name


def test_a_setting_is_on_only_for_exactly_true_and_a_missing_one_follows_the_default(conn):
    on_by_default = next(k for k, v in db.DEFAULT_SETTINGS.items() if v == "true")
    assert welcome.setting_on(conn, on_by_default) is True
    db.set_setting(conn, on_by_default, "false")
    assert welcome.setting_on(conn, on_by_default) is False
    db.set_setting(conn, on_by_default, "TRUE")
    assert welcome.setting_on(conn, on_by_default) is False
    assert welcome.setting_on(conn, "no_such_setting_5246") is False
    db.set_setting(conn, "no_such_setting_5246", "true")
    assert welcome.setting_on(conn, "no_such_setting_5246") is True


def test_a_mail_account_exists_only_when_the_settings_are_readable_and_hold_one(conn):
    assert welcome.has_mail_account(conn) is False
    email_config.save(conn, {"accounts": [{"id": "acc_1"}], "rules": []})
    assert welcome.has_mail_account(conn) is True
    db.set_setting(conn, email_config.SETTING, "{broken")
    assert welcome.has_mail_account(conn) is False


def test_the_first_steps_are_the_six_switches_in_order_and_read_the_real_settings(conn):
    items = welcome.first_steps_items(conn)
    assert [i["key"] for i in items] == [s[0] for s in welcome.FIRST_STEPS]
    assert [(i["label"], i["how"], i["text"]) for i in items] == [(s[1], s[2], s[3]) for s in welcome.FIRST_STEPS]
    by = {i["key"]: i for i in items}
    for key, setting in (("beep", "cloner_beep"), ("smart", "smart_check_enabled")):
        for value in ("true", "false"):
            db.set_setting(conn, setting, value)
            assert {i["key"]: i for i in welcome.first_steps_items(conn)}[key]["on"] is (value == "true")
    for value in ("true", "false"):
        db.set_setting(conn, "learning_enabled", value)
        assert {i["key"]: i for i in welcome.first_steps_items(conn)}["learning"]["on"] is (value == "true")
    for value, shown in (('{"enabled": true}', True), ('{"enabled": false}', False), ("{broken", False)):
        db.set_setting(conn, "monitor:stations", value)
        assert {i["key"]: i for i in welcome.first_steps_items(conn)}["monitor"]["on"] is shown
    for value, shown in (("false", False), ("true", True)):
        db.set_setting(conn, "backup:enabled", value)
        assert {i["key"]: i for i in welcome.first_steps_items(conn)}["backup"]["on"] is shown
    assert all(isinstance(i["on"], bool) for i in by.values())


def test_the_mail_switch_is_disabled_and_off_without_an_account_and_follows_the_setting_with_one(conn):
    db.set_setting(conn, "email_alerts_enabled", "true")
    mail = {i["key"]: i for i in welcome.first_steps_items(conn)}["mail"]
    assert mail["disabled"] is True and mail["disabled_he"] == welcome.NO_MAIL_ACCOUNT_HE and mail["on"] is False
    email_config.save(conn, {"accounts": [{"id": "acc_1"}], "rules": []})
    mail = {i["key"]: i for i in welcome.first_steps_items(conn)}["mail"]
    assert mail["on"] is True and "disabled" not in mail
    db.set_setting(conn, "email_alerts_enabled", "false")
    assert {i["key"]: i for i in welcome.first_steps_items(conn)}["mail"]["on"] is False
    assert all("disabled" not in i for i in welcome.first_steps_items(conn) if i["key"] != "mail")


def test_the_news_of_a_version_is_cleaned_to_what_the_window_can_show(tmp_path):
    _news_file(tmp_path, doc={"title": 7, "sections": [
        {"title": "A", "text": None, "items": [
            {"label": "on", "text": None, "setting": BOOL}, {"label": "plain", "text": 5, "setting": "not_a_switch"},
            {"label": 3, "text": "no label string"}, "junk"]},
        {"title": 9, "items": []}, "junk", {"title": "B"}]})
    got = welcome.whatsnew("v9.9.9", tmp_path)
    assert got == {"version": "9.9.9", "title": "7", "sections": [
        {"title": "A", "text": "", "items": [{"label": "on", "text": "", "setting": BOOL}, {"label": "plain", "text": "5"}]},
        {"title": "B", "text": "", "items": []}]}
    assert BOOL in BOOLEAN_SETTINGS and "not_a_switch" not in BOOLEAN_SETTINGS


@pytest.mark.parametrize("doc", ["{broken", "[]", '{"sections": []}', '{"sections": "x"}', '{"title": "t"}',
                                 '{"sections": [{"text": "no title"}]}'])
def test_news_that_is_unreadable_or_empty_is_no_window(tmp_path, doc):
    (tmp_path / "v9.9.9.json").write_text(doc, encoding="utf-8")
    assert welcome.whatsnew("v9.9.9", tmp_path) is None


def test_news_needs_a_semantic_version_and_a_file(tmp_path):
    _news_file(tmp_path)
    assert welcome.whatsnew("v9.9.8", tmp_path) is None
    assert welcome.whatsnew("dev", tmp_path) is None and welcome.whatsnew(None, tmp_path) is None
    assert welcome.whatsnew("9.9.9", tmp_path)["version"] == "9.9.9"


def test_which_window_a_manager_gets_first_steps_once_then_news_once_per_version(conn, news):
    _news_file(news)
    assert welcome.pending_mode(conn, "noc", "v9.9.9") == "first_steps"
    db.set_setting(conn, welcome.FIRST_PREFIX + "noc", "9.9.9")
    assert welcome.pending_mode(conn, "noc", "v9.9.9") == "whats_new"
    assert welcome.pending_mode(conn, "someone-else", "v9.9.9") == "first_steps"
    db.set_setting(conn, welcome.NEWS_PREFIX + "noc", "9.9.9")
    assert welcome.pending_mode(conn, "noc", "v9.9.9") is None
    assert welcome.pending_mode(conn, "noc", "v9.9.10") is None   # a version with no file: no window
    _news_file(news, "9.9.10")
    assert welcome.pending_mode(conn, "noc", "v9.9.10") == "whats_new"
    assert welcome.pending_mode(conn, "noc", "dev") is None


def test_the_window_route_gives_what_is_pending_and_says_whether_news_exist(conn, news):
    client = _welcome(conn)
    got = client.get(WELCOME, headers=ADMIN).json()
    assert (got["mode"], got["version"], got["reopened"], got["whatsnew_available"]) == ("first_steps", "9.9.9", False, False)
    assert [i["key"] for i in got["items"]] == [s[0] for s in welcome.FIRST_STEPS]
    _news_file(news)
    db.set_setting(conn, welcome.FIRST_PREFIX + "noc", "9.9.9")
    got = client.get(WELCOME, headers=ADMIN).json()
    assert got["mode"] == "whats_new" and got["whatsnew_available"] is True and "items" not in got
    db.set_setting(conn, welcome.NEWS_PREFIX + "noc", "9.9.9")
    got = client.get(WELCOME, headers=ADMIN).json()
    assert got["mode"] is None and got["reopened"] is False and "items" not in got and "whatsnew" not in got


def test_reopening_from_the_help_menu_shows_the_window_again_and_the_news_carry_the_real_state(conn, news):
    client = _welcome(conn)
    _news_file(news)
    db.set_setting(conn, welcome.FIRST_PREFIX + "noc", "9.9.9")
    db.set_setting(conn, welcome.NEWS_PREFIX + "noc", "9.9.9")
    got = client.get(f"{WELCOME}?mode=first_steps", headers=ADMIN).json()
    assert got["mode"] == "first_steps" and got["reopened"] is True and len(got["items"]) == 6
    for value in ("true", "false"):
        db.set_setting(conn, BOOL, value)
        got = client.get(f"{WELCOME}?mode=whats_new", headers=ADMIN).json()
        items = got["whatsnew"]["sections"][0]["items"]
        assert got["reopened"] is True and items[0]["on"] is (value == "true") and "on" not in items[1]


def test_news_that_are_asked_for_but_missing_are_404_and_an_unknown_mode_is_400(conn, news):
    client = _welcome(conn)
    got = client.get(f"{WELCOME}?mode=whats_new", headers=ADMIN)
    assert got.status_code == 404 and "מה חדש" in got.json()["detail"]
    got = client.get(f"{WELCOME}?mode=surprise", headers=ADMIN)
    assert got.status_code == 400 and "first_steps" in got.json()["detail"]


def test_a_server_that_cannot_tell_its_version_has_no_release_and_no_news(conn, monkeypatch):
    def boom():
        raise OSError("no version file")

    monkeypatch.setattr("server.core.version.server_version", boom)
    got = _welcome(conn).get(WELCOME, headers=ADMIN).json()
    assert got["version"] is None and got["whatsnew_available"] is False and got["mode"] == "first_steps"


def test_skipping_the_first_steps_closes_both_windows_for_that_manager_and_that_version_only(conn, news):
    client = _welcome(conn)
    got = client.post(f"{WELCOME}/seen", json={"mode": "first_steps"}, headers=ADMIN)
    assert got.status_code == 200 and got.json() == {"ok": True, "version": "9.9.9"}
    assert db.get_setting(conn, welcome.FIRST_PREFIX + "noc") == "9.9.9"
    assert db.get_setting(conn, welcome.NEWS_PREFIX + "noc") == "9.9.9"
    assert db.get_setting(conn, welcome.FIRST_PREFIX + "labtech") is None


def test_closing_the_news_leaves_the_first_steps_open(conn, news):
    client = _welcome(conn)
    client.post(f"{WELCOME}/seen", json={"mode": "whats_new"}, headers=ADMIN)
    assert db.get_setting(conn, welcome.NEWS_PREFIX + "noc") == "9.9.9"
    assert db.get_setting(conn, welcome.FIRST_PREFIX + "noc") is None


def test_closing_a_window_without_a_known_version_is_recorded_as_unknown(conn, monkeypatch):
    monkeypatch.setattr("server.core.version.server_version", lambda: None)
    got = _welcome(conn).post(f"{WELCOME}/seen", json={"mode": "first_steps"}, headers=ADMIN)
    assert got.json() == {"ok": True, "version": "unknown"}
    assert db.get_setting(conn, welcome.FIRST_PREFIX + "noc") == "unknown"


@pytest.mark.parametrize("body", [{"mode": "surprise"}, {}, {"mode": None}, {"mode": ["first_steps"]}])
def test_closing_a_window_that_does_not_exist_is_400_and_records_nothing(conn, news, body):
    got = _welcome(conn).post(f"{WELCOME}/seen", json=body, headers=ADMIN)
    assert got.status_code == 400
    assert db.get_setting(conn, welcome.FIRST_PREFIX + "noc") is None and db.get_setting(conn, welcome.NEWS_PREFIX + "noc") is None


def test_every_welcome_route_is_admin_only(conn, news):
    _admin_only(_welcome(conn), [("get", WELCOME, None), ("post", f"{WELCOME}/seen", {"mode": "first_steps"})])
