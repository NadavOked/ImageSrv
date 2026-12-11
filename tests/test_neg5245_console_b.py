"""#5245 (child of #5176, wave 2 of #2215): behavioural tests for server/console email_alerts, grubpw, learning, net and
remote_api, written for the mutations the existing tests did not catch.

The routers are built on their own with a database and a tiny ASGI wrapper that stands in for the console session
(`auth.PEER_SCOPE_KEY`): one header says who asks, and no full server is needed.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from server import db
from server.console import (
    auth,
    grubpw,
    learning,
    login_guard,
    remote_api,
    remote_mode,
    users,
)
from server.console import email_alerts as email_api
from server.console import net as net_api
from server.learn import tuning, wiring
from server.system import email_alerts, email_config, email_oauth

MAC = "aa:bb:cc:00:00:01"
ADMIN = {"x-test-role": "admin"}
DEPLOY = {"x-test-role": "deploy"}


class _Session:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            role = dict(scope["headers"]).get(b"x-test-role")
            if role:
                scope[auth.PEER_SCOPE_KEY] = (
                    "noc" if role == b"admin" else "labtech",
                    role.decode(),
                )
        await self.app(scope, receive, send)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def _client(*routers) -> TestClient:
    app = FastAPI()
    for router in routers:
        app.include_router(router)
    return TestClient(_Session(app), raise_server_exceptions=False)


def _events(conn, event: str) -> list[str]:
    return [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = ? ORDER BY id", (event,))]


# ============================================================ email_alerts

URL = "/api/console/email-alerts"


def _mail(conn, tmp_path, **ctx_extra):
    ctx = SimpleNamespace(conn=conn, data_dir=tmp_path, **ctx_extra)
    return ctx, _client(email_api.create_email_router(ctx))


def _relay(client, **extra) -> str:
    got = client.post(
        f"{URL}/accounts",
        json={
            "provider": "relay",
            "host": "mail.college.test",
            "port": 25,
            "from_addr": "imagesrv@college.test",
            **extra,
        },
        headers=ADMIN,
    )
    assert got.status_code == 200, got.text
    return got.json()["account_id"]


def _pw_account(client, password="s3cret", **extra) -> str:
    got = client.post(
        f"{URL}/accounts",
        json={
            "provider": "custom",
            "host": "mail.college.test",
            "port": 587,
            "security": "starttls",
            "auth": "password",
            "username": "svc",
            "from_addr": "imagesrv@college.test",
            "password": password,
            **extra,
        },
        headers=ADMIN,
    )
    assert got.status_code == 200, got.text
    return got.json()["account_id"]


def _make_oauth(conn, account_id: str) -> None:
    doc, _ = email_config.load(conn)
    for acc in doc["accounts"]:
        if acc["id"] == account_id:
            acc["auth"] = "oauth"
    email_config.save(conn, doc)


def test_without_a_data_directory_saving_an_account_is_503(conn):
    client = _client(email_api.create_email_router(SimpleNamespace(conn=conn, data_dir=None)))
    got = client.post(f"{URL}/accounts", json={"provider": "relay", "host": "h.test"}, headers=ADMIN)
    assert got.status_code == 503


def test_a_broken_settings_document_is_409_on_every_write_and_the_view_still_loads(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    db.set_setting(conn, email_config.SETTING, "{not json")
    assert client.post(f"{URL}/accounts", json={"provider": "relay"}, headers=ADMIN).status_code == 409
    assert client.post(f"{URL}/rules", json={}, headers=ADMIN).status_code == 409
    got = client.get(URL, headers=ADMIN).json()
    assert got["config_error"] and got["accounts"] == []


@pytest.mark.parametrize(
    "method,path",
    [
        ("put", "/accounts/acc_nope"),
        ("delete", "/accounts/acc_nope"),
        ("post", "/accounts/acc_nope/test"),
        ("post", "/accounts/acc_nope/oauth/start"),
        ("post", "/accounts/acc_nope/oauth/poll"),
        ("delete", "/accounts/acc_nope/oauth"),
        ("put", "/rules/rule_nope"),
        ("delete", "/rules/rule_nope"),
    ],
)
def test_an_unknown_account_or_rule_is_404(conn, tmp_path, method, path):
    _ctx, client = _mail(conn, tmp_path)
    kwargs = {"json": {"to": "a@b.test"}} if method in ("put", "post") else {}
    assert getattr(client, method)(URL + path, headers=ADMIN, **kwargs).status_code == 404


def test_the_view_says_whether_the_alert_thread_runs_and_whether_a_login_is_open(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    assert client.get(URL, headers=ADMIN).json()["running"] is False
    assert client.get(URL, headers=ADMIN).json()["accounts"][0]["oauth_pending"] is False
    ctx.email_alerts = SimpleNamespace(running=True)
    assert client.get(URL, headers=ADMIN).json()["running"] is True
    ctx.email_alerts = SimpleNamespace(running=False)
    assert client.get(URL, headers=ADMIN).json()["running"] is False
    monkeypatch.setattr(ctx.email_oauth_flows, "is_open", lambda account_id: account_id == acc)
    assert client.get(URL, headers=ADMIN).json()["accounts"][0]["oauth_pending"] is True


def test_at_most_max_accounts_accounts_and_one_more_is_400(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    for _ in range(email_config.MAX_ACCOUNTS):
        _relay(client)
    over = client.post(f"{URL}/accounts", json={"provider": "relay", "host": "h.test"}, headers=ADMIN)
    assert over.status_code == 400 and str(email_config.MAX_ACCOUNTS) in over.json()["detail"]


def test_at_most_max_rules_rules_and_one_more_is_400(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    for _ in range(email_config.MAX_RULES):
        assert client.post(f"{URL}/rules", json={"account_id": acc}, headers=ADMIN).status_code == 200
    over = client.post(f"{URL}/rules", json={"account_id": acc}, headers=ADMIN)
    assert over.status_code == 400 and str(email_config.MAX_RULES) in over.json()["detail"]


def test_an_account_used_by_a_rule_cannot_be_deleted_and_an_unused_one_loses_its_password(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    used, unused = _pw_account(client), _pw_account(client, "other")
    client.post(f"{URL}/rules", json={"account_id": used, "name": "mine"}, headers=ADMIN)
    refused = client.delete(f"{URL}/accounts/{used}", headers=ADMIN)
    assert refused.status_code == 409 and "mine" in refused.json()["detail"]
    pw = email_config.secret_path(tmp_path, unused, "password")
    assert pw.exists()
    assert client.delete(f"{URL}/accounts/{unused}", headers=ADMIN).status_code == 200
    assert not pw.exists()
    assert [a["id"] for a in email_config.load(conn)[0]["accounts"]] == [used]
    assert _events(conn, "email_alerts_settings")[-1] == f"חשבון {unused} נמחק"


def test_deleting_an_account_cancels_its_open_login(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    cancelled = []
    monkeypatch.setattr(ctx.email_oauth_flows, "cancel", lambda account_id: cancelled.append(account_id))
    client.delete(f"{URL}/accounts/{acc}", headers=ADMIN)
    assert cancelled == [acc]


def test_retargeting_an_account_cancels_the_login_and_drops_the_stored_secrets(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _pw_account(client)
    cancelled, dropped = [], []
    monkeypatch.setattr(ctx.email_oauth_flows, "cancel", lambda account_id: cancelled.append(account_id))
    monkeypatch.setattr(email_oauth.TOKENS, "drop", lambda account_id: dropped.append(account_id))
    got = client.put(f"{URL}/accounts/{acc}", json={"host": "other.college.test"}, headers=ADMIN)
    assert got.status_code == 200
    assert cancelled == [acc] and dropped == [acc]
    assert not email_config.secret_path(tmp_path, acc, "password").exists()
    assert _events(conn, "email_alerts_password_cleared")


def test_an_edit_that_does_not_retarget_cancels_nothing(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _pw_account(client)
    cancelled = []
    monkeypatch.setattr(ctx.email_oauth_flows, "cancel", lambda account_id: cancelled.append(account_id))
    client.put(f"{URL}/accounts/{acc}", json={"name": "renamed"}, headers=ADMIN)
    assert cancelled == [] and email_config.secret_path(tmp_path, acc, "password").exists()


class _Result:
    def __init__(self, ok, code=250, message="", refused=()):
        self.ok, self.code, self.message, self.refused = (
            ok,
            code,
            message,
            list(refused),
        )

    def summary(self):
        return f"code {self.code}"


@pytest.mark.parametrize("ok,word", [(True, "נשלח — "), (False, "נכשל — ")])
def test_the_test_mail_answers_with_the_result_and_journals_sent_or_failed(conn, tmp_path, monkeypatch, ok, word):
    _ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    monkeypatch.setattr(email_alerts, "probe_message", lambda c, a, to, lang: "MSG")
    monkeypatch.setattr(
        email_alerts,
        "send_from",
        lambda a, d, to, msg, http=None: _Result(ok, 250 if ok else 554, "m", ["x@y"]),
    )
    got = client.post(f"{URL}/accounts/{acc}/test", json={"to": "n@college.test"}, headers=ADMIN)
    assert got.json() == {
        "ok": ok,
        "code": 250 if ok else 554,
        "message": "m",
        "refused": ["x@y"],
    }
    assert _events(conn, "email_test") == [f"{acc} → n@college.test: {word}code {250 if ok else 554}"]


def test_the_test_mail_refuses_an_unknown_language_a_bad_address_an_incomplete_account_and_a_blocked_one(
    conn, tmp_path, monkeypatch
):
    _ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    monkeypatch.setattr(email_alerts, "send_from", lambda *a, **k: pytest.fail("must not send"))
    post = lambda body: client.post(f"{URL}/accounts/{acc}/test", json=body, headers=ADMIN)
    assert post({"to": "n@college.test", "lang": "xx"}).status_code == 400
    assert post({"to": "not-an-address"}).status_code == 400
    monkeypatch.setattr(email_config, "blocked_reason", lambda a, d: "blocked because")
    blocked = post({"to": "n@college.test"})
    assert blocked.status_code == 409 and blocked.json()["detail"] == "blocked because"
    no_from = client.post(f"{URL}/accounts", json={"provider": "relay", "host": "h.test"}, headers=ADMIN).json()["account_id"]
    monkeypatch.undo()
    monkeypatch.setattr(email_alerts, "send_from", lambda *a, **k: pytest.fail("must not send"))
    got = client.post(f"{URL}/accounts/{no_from}/test", json={"to": "n@college.test"}, headers=ADMIN)
    assert got.status_code == 400 and "כתובת שולח" in got.json()["detail"] and "מארח" not in got.json()["detail"]


def test_the_login_start_needs_an_oauth_account_and_a_provider_failure_is_502_and_journaled(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    assert client.post(f"{URL}/accounts/{acc}/oauth/start", headers=ADMIN).status_code == 409
    _make_oauth(conn, acc)

    def boom(account, data_dir):
        raise email_oauth.OAuthError("the public reason")

    monkeypatch.setattr(ctx.email_oauth_flows, "start", boom)
    got = client.post(f"{URL}/accounts/{acc}/oauth/start", headers=ADMIN)
    assert got.status_code == 502 and got.json()["detail"] == "the public reason"
    assert _events(conn, "email_oauth_failed") == [f"{acc}: the public reason"]


def test_the_login_start_returns_what_the_flow_gives(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    _make_oauth(conn, acc)
    monkeypatch.setattr(
        ctx.email_oauth_flows,
        "start",
        lambda account, data_dir: {
            "user_code": "AB12",
            "dir": str(data_dir) == str(tmp_path),
        },
    )
    assert client.post(f"{URL}/accounts/{acc}/oauth/start", headers=ADMIN).json() == {
        "user_code": "AB12",
        "dir": True,
    }


@pytest.mark.parametrize(
    "result,event,detail",
    [
        ({"state": "connected"}, "email_oauth_connected", "acc"),
        ({"state": "error", "message": "denied"}, "email_oauth_failed", "acc: denied"),
        ({"state": "pending"}, None, None),
    ],
)
def test_the_login_poll_journals_connected_and_error_and_nothing_while_pending(
    conn, tmp_path, monkeypatch, result, event, detail
):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client, name="acc")
    monkeypatch.setattr(ctx.email_oauth_flows, "poll", lambda account, data_dir: dict(result))
    assert client.post(f"{URL}/accounts/{acc}/oauth/poll", headers=ADMIN).json() == result
    rows = [(e, d) for e in ("email_oauth_connected", "email_oauth_failed") for d in _events(conn, e)]
    assert rows == ([] if event is None else [(event, detail)])


def test_a_provider_error_while_polling_is_an_error_state_with_the_public_text(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client, name="acc")

    def boom(account, data_dir):
        raise email_oauth.OAuthError("pub")

    monkeypatch.setattr(ctx.email_oauth_flows, "poll", boom)
    assert client.post(f"{URL}/accounts/{acc}/oauth/poll", headers=ADMIN).json() == {
        "state": "error",
        "message": "pub",
    }
    assert _events(conn, "email_oauth_failed") == ["acc: pub"]


def test_disconnecting_removes_the_token_file_cancels_the_login_and_a_missing_file_is_fine(conn, tmp_path, monkeypatch):
    ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    cancelled = []
    monkeypatch.setattr(ctx.email_oauth_flows, "cancel", lambda account_id: cancelled.append(account_id))
    token = email_config.secret_path(tmp_path, acc, "oauth")
    token.parent.mkdir(parents=True, exist_ok=True)
    token.write_text("{}", encoding="utf-8")
    assert client.delete(f"{URL}/accounts/{acc}/oauth", headers=ADMIN).status_code == 200
    assert not token.exists() and cancelled == [acc]
    assert client.delete(f"{URL}/accounts/{acc}/oauth", headers=ADMIN).status_code == 200


def test_a_recipient_needs_an_account_and_the_first_creates_the_default_rule_the_second_does_not(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    assert client.post(f"{URL}/recipients", json={"address": "a@college.test"}, headers=ADMIN).status_code == 409
    _relay(client)
    first = client.post(
        f"{URL}/recipients",
        json={"address": "a@college.test", "lang": "en"},
        headers=ADMIN,
    ).json()
    second = client.post(f"{URL}/recipients", json={"address": "b@college.test"}, headers=ADMIN).json()
    assert first["rule_created"] is True and second["rule_created"] is False
    assert second["rule_id"] == first["rule_id"]
    assert [(r["address"], r["lang"]) for r in second["rules"][0]["recipients"]] == [
        ("a@college.test", "en"),
        ("b@college.test", "he"),
    ]
    assert client.post(f"{URL}/recipients", json={"address": "no"}, headers=ADMIN).status_code == 400


def test_a_rule_can_be_changed_and_deleted_and_only_that_rule_goes(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    acc = _relay(client)
    one = client.post(f"{URL}/rules", json={"account_id": acc, "name": "one"}, headers=ADMIN).json()["rule_id"]
    two = client.post(f"{URL}/rules", json={"account_id": acc, "name": "two"}, headers=ADMIN).json()["rule_id"]
    changed = client.put(f"{URL}/rules/{one}", json={"min_severity": "err"}, headers=ADMIN)
    assert changed.status_code == 200
    by_id = {r["id"]: r for r in changed.json()["rules"]}
    assert by_id[one]["min_severity"] == "err" and by_id[two]["min_severity"] == "warn"
    left = client.delete(f"{URL}/rules/{one}", headers=ADMIN).json()["rules"]
    assert [r["id"] for r in left] == [two]
    assert _events(conn, "email_alerts_settings")[-1] == f"כלל {one} נמחק"


def test_the_history_is_the_alert_history_and_every_route_is_admin_only(conn, tmp_path):
    _ctx, client = _mail(conn, tmp_path)
    assert client.get(f"{URL}/history", headers=ADMIN).json() == email_alerts.history(conn)
    for method, path in (
        ("get", ""),
        ("get", "/history"),
        ("post", "/accounts"),
        ("post", "/recipients"),
        ("post", "/rules"),
        ("delete", "/rules/x"),
        ("delete", "/accounts/x/oauth"),
        ("post", "/accounts/x/oauth/poll"),
    ):
        call = getattr(client, method)
        assert call(URL + path, headers=DEPLOY).status_code == 403
        assert call(URL + path).status_code == 401


# ============================================================ grubpw

GRUB = "/api/console/grub-password"
PASSWORD = "Gr0ub-Passw0rd"


def _grub(conn, tmp_path, *, content=PASSWORD, none=False):
    path = tmp_path / "grub.pw"
    if content is not None:
        path.write_text(content, encoding="ascii")
    ctx = SimpleNamespace(conn=conn)
    return path, _client(grubpw.create_grub_password_router(ctx, None if none else path))


def test_revealing_the_password_gives_user_and_password_uncached_and_journals_who_without_the_value(conn, tmp_path):
    path, client = _grub(conn, tmp_path)
    got = client.post(GRUB, headers=ADMIN)
    assert got.status_code == 200
    assert got.json() == {"user": "imagesrv", "password": PASSWORD}
    assert got.headers["cache-control"] == "no-store"
    assert _events(conn, "grub_password_viewed") == [str(path)]
    row = conn.execute("SELECT user, detail FROM journal WHERE event = 'grub_password_viewed'").fetchone()
    assert row["user"] == "noc" and PASSWORD not in row["detail"]


def test_a_server_without_a_password_file_is_404_on_both_routes(conn, tmp_path):
    _path, client = _grub(conn, tmp_path, none=True)
    assert client.post(GRUB, headers=ADMIN).status_code == 404
    assert client.post(GRUB + "/saved", headers=ADMIN).status_code == 404
    assert db.get_setting(conn, grubpw.SAVED_KEY) is None


@pytest.mark.parametrize("content", [None, "has a space", "", "\n"])
def test_an_unreadable_or_unusable_password_file_is_503_with_our_sentence_and_nothing_is_recorded(conn, tmp_path, content):
    _path, client = _grub(conn, tmp_path, content=content)
    for route in (GRUB, GRUB + "/saved"):
        got = client.post(route, headers=ADMIN)
        assert got.status_code == 503 and got.json()["detail"] == grubpw.UNREAD
        assert str(tmp_path) not in got.text
    assert db.get_setting(conn, grubpw.SAVED_KEY) is None
    assert _events(conn, "grub_password_viewed") == [] and _events(conn, "grub_password_saved") == []


def test_marking_saved_records_the_file_fingerprint_and_journals_it(conn, tmp_path):
    path, client = _grub(conn, tmp_path)
    got = client.post(GRUB + "/saved", headers=ADMIN)
    assert got.status_code == 200 and got.json() == {"saved": True}
    assert db.get_setting(conn, grubpw.SAVED_KEY) == grubpw.fingerprint(path)
    assert _events(conn, "grub_password_saved") == [str(path)]
    assert PASSWORD not in db.get_setting(conn, grubpw.SAVED_KEY)


def test_the_fingerprint_follows_the_modification_time_and_not_only_the_inode(tmp_path):
    path = tmp_path / "f"
    path.write_text("x", encoding="ascii")
    os.utime(path, ns=(10**18, 10**18))
    first = grubpw.fingerprint(path)
    os.utime(path, ns=(10**18, 10**18 + 5))
    second = grubpw.fingerprint(path)
    assert first != second
    assert first.split(":")[0] == second.split(":")[0]
    assert first.endswith(":" + str(10**18)) and second.endswith(":" + str(10**18 + 5))


def test_the_reminder_is_warn_until_saved_ok_after_and_warn_again_for_a_new_file(conn, tmp_path):
    path, client = _grub(conn, tmp_path)
    assert grubpw.reminder(conn, None) is None
    assert grubpw.reminder(conn, path)[0] == "warn"
    client.post(GRUB + "/saved", headers=ADMIN)
    assert grubpw.reminder(conn, path)[0] == "ok"
    os.utime(path, ns=(10**18, 10**18 + 7))
    assert grubpw.reminder(conn, path)[0] == "warn"
    state, detail = grubpw.reminder(conn, tmp_path / "gone")
    assert state == "unknown" and "gone" in detail


def test_the_grub_password_routes_are_admin_only(conn, tmp_path):
    _path, client = _grub(conn, tmp_path)
    for route in (GRUB, GRUB + "/saved"):
        assert client.post(route, headers=DEPLOY).status_code == 403
        assert client.post(route).status_code == 401
    assert _events(conn, "grub_password_viewed") == [] and _events(conn, "grub_password_saved") == []


# ============================================================ learning

API = "/api/console"


def _learn(conn):
    ctx = SimpleNamespace(conn=conn)
    router = APIRouter(prefix=API)
    _user, admin_only = auth.dependencies(conn)
    learning.register(router, ctx, admin_only)
    conn.execute(
        "INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, ?, 'grp_BUILD', ?)",
        (MAC, "pc-01", db.now_iso()),
    )
    conn.commit()
    return _client(router)


def test_the_learning_status_is_what_tuning_reports(conn):
    client = _learn(conn)
    assert client.get(f"{API}/learning", headers=ADMIN).json() == tuning.status(conn)


def test_reverting_one_change_passes_its_id_and_the_user_and_returns_the_count(conn, monkeypatch):
    client = _learn(conn)
    calls = []
    monkeypatch.setattr(
        tuning,
        "revert",
        lambda c, change_id, user: calls.append((c, change_id, user)) or 3,
    )
    got = client.post(f"{API}/learning/changes/7/revert", headers=ADMIN)
    assert got.json() == {"reverted": 3} and calls == [(conn, 7, "noc")]


def test_reverting_all_passes_none_as_the_id(conn, monkeypatch):
    client = _learn(conn)
    calls = []
    monkeypatch.setattr(
        tuning,
        "revert",
        lambda c, change_id, user: calls.append((change_id, user)) or 5,
    )
    assert client.post(f"{API}/learning/revert-all", headers=ADMIN).json() == {"reverted": 5}
    assert calls == [(None, "noc")]


@pytest.mark.parametrize(
    "path,method",
    [
        ("/learning/revert-all", "post"),
        ("/learning/changes/1/revert", "post"),
        (f"/machines/{MAC}/learning", "post"),
    ],
)
def test_a_refusal_from_tuning_keeps_its_status_and_its_text(conn, monkeypatch, path, method):
    client = _learn(conn)

    def refuse(*args):
        raise tuning.Refused(409, "no thanks")

    monkeypatch.setattr(tuning, "revert", refuse)
    monkeypatch.setattr(tuning, "answer_offer", refuse)
    got = getattr(client, method)(API + path, json={"action": "x"}, headers=ADMIN)
    assert got.status_code == 409 and got.json()["detail"] == "no thanks"


def test_an_answer_to_an_offer_goes_with_the_canonical_mac_the_action_and_the_user(conn, monkeypatch):
    client = _learn(conn)
    calls = []
    monkeypatch.setattr(
        tuning,
        "answer_offer",
        lambda c, mac, action, user: calls.append((mac, action, user)),
    )
    got = client.post(
        f"{API}/machines/{MAC.upper()}/learning",
        json={"action": "accept"},
        headers=ADMIN,
    )
    assert got.json() == {"ok": True} and calls == [(MAC, "accept", "noc")]
    client.post(f"{API}/machines/{MAC}/learning", json=["accept"], headers=ADMIN)
    assert calls[-1] == (MAC, None, "noc")


@pytest.mark.parametrize("mac", ["aa:bb:cc:00:00:99", "not-a-mac"])
def test_an_unregistered_or_malformed_mac_is_404_for_the_offer_and_the_wiring(conn, monkeypatch, mac):
    client = _learn(conn)
    monkeypatch.setattr(tuning, "answer_offer", lambda *a: pytest.fail("must not answer"))
    monkeypatch.setattr(wiring, "advice", lambda *a: pytest.fail("must not advise"))
    assert client.post(f"{API}/machines/{mac}/learning", json={"action": "x"}, headers=ADMIN).status_code == 404
    assert client.get(f"{API}/machines/{mac}/wiring", headers=ADMIN).status_code == 404


def test_the_wiring_advice_is_asked_for_the_canonical_mac(conn, monkeypatch):
    client = _learn(conn)
    seen = []
    monkeypatch.setattr(wiring, "advice", lambda c, mac: seen.append(mac) or {"advice": "none"})
    assert client.get(f"{API}/machines/{MAC.upper()}/wiring", headers=ADMIN).json() == {"advice": "none"}
    assert seen == [MAC]


def test_every_learning_route_is_admin_only(conn):
    client = _learn(conn)
    for method, path in (
        ("get", "/learning"),
        ("post", "/learning/revert-all"),
        ("post", "/learning/changes/1/revert"),
        ("post", f"/machines/{MAC}/learning"),
        ("get", f"/machines/{MAC}/wiring"),
    ):
        call = getattr(client, method)
        kwargs = {"json": {}} if method == "post" and "learning" in path and "machines" in path else {}
        assert call(API + path, headers=DEPLOY, **kwargs).status_code == 403
        assert call(API + path, **kwargs).status_code == 401


# ============================================================ net

NET = "/api/console/net"
MAC2 = "aa:bb:cc:00:00:02"


def _net(conn):
    return _client(net_api.create_net_router(SimpleNamespace(conn=conn)))


def _seed_device(conn, mac, last_seen, **cols):
    conn.execute(
        "INSERT INTO net_devices (mac, ip, description, first_seen, last_seen) VALUES (?, '10.0.0.5', 'd', ?, ?)",
        (mac, "2026-01-01T00:00:00Z", last_seen),
    )
    for name, value in cols.items():
        conn.execute(f"UPDATE net_devices SET {name} = ? WHERE mac = ?", (value, mac))
    conn.commit()


def test_the_list_is_newest_first_and_says_who_is_registered_and_where_in_boot(conn):
    client = _net(conn)
    _seed_device(conn, MAC, "2026-01-01T10:00:00Z")
    _seed_device(conn, MAC2, "2026-01-01T12:00:00Z")
    conn.execute(
        "INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, 'pc-01', 'grp_BUILD', ?)",
        (MAC, db.now_iso()),
    )
    conn.execute(
        "INSERT INTO boot_steps (mac, step, idx, at, first_at) VALUES (?, 'grub', 1, ?, ?)",
        (MAC, "2026-01-01T10:00:00Z", "2026-01-01T10:00:00Z"),
    )
    conn.commit()
    rows = client.get(NET, headers=ADMIN).json()
    assert [r["mac"] for r in rows] == [MAC2, MAC]
    new, old = rows
    assert (new["registered"], new["name"], new["group_id"], new["role"]) == (
        False,
        None,
        None,
        None,
    )
    assert (old["registered"], old["name"], old["group_id"], old["role"]) == (
        True,
        "pc-01",
        "grp_BUILD",
        "build",
    )
    assert old["group_label"] and old["boot"] == net_api.boottrace.describe("grub", "2026-01-01T10:00:00Z")
    assert new["boot"] is None


@pytest.mark.parametrize("stored,shown", [(None, None), (0, False), (1, True)])
def test_secure_boot_is_unknown_false_or_true_as_measured(conn, stored, shown):
    _seed_device(
        conn,
        MAC,
        "2026-01-01T10:00:00Z",
        secure_boot=stored,
        firmware="uefi",
        disk_probe="drives",
        agent_version="v1",
    )
    row = _net(conn).get(NET, headers=ADMIN).json()[0]
    assert row["secure_boot"] is shown
    assert (row["firmware"], row["disk_probe"], row["agent_version"]) == (
        "uefi",
        "drives",
        "v1",
    )


def test_any_logged_in_user_may_read_the_list_but_only_admin_may_write(conn):
    client = _net(conn)
    assert client.get(NET, headers=DEPLOY).status_code == 200
    assert client.get(NET).status_code == 401
    for method, path in (("post", ""), ("put", f"/{MAC}"), ("delete", f"/{MAC}")):
        call = getattr(client, method)
        kwargs = {"json": {}} if method != "delete" else {}
        assert call(NET + path, headers=DEPLOY, **kwargs).status_code == 403
        assert call(NET + path, **kwargs).status_code == 401


def test_adding_by_hand_normalizes_strips_and_stores_a_blank_ip_as_null(conn):
    client = _net(conn)
    got = client.post(
        NET,
        json={
            "mac": "AA-BB-CC-00-00-01",
            "ip": "  10.1.2.3 ",
            "description": "  lab pc  ",
        },
        headers=ADMIN,
    )
    assert got.status_code == 200 and got.json() == {"mac": MAC}
    row = conn.execute("SELECT ip, description FROM net_devices WHERE mac = ?", (MAC,)).fetchone()
    assert (row["ip"], row["description"]) == ("10.1.2.3", "lab pc")
    client.post(NET, json={"mac": MAC2, "ip": "   "}, headers=ADMIN)
    assert conn.execute("SELECT ip FROM net_devices WHERE mac = ?", (MAC2,)).fetchone()["ip"] is None
    assert _events(conn, "net_add") == [MAC, MAC2]
    assert conn.execute("SELECT machine, user FROM journal WHERE event = 'net_add'").fetchone()["user"] == "noc"


def test_adding_a_bad_mac_is_400_and_writes_nothing(conn):
    client = _net(conn)
    assert client.post(NET, json={"mac": "nope"}, headers=ADMIN).status_code == 400
    assert client.post(NET, json={}, headers=ADMIN).status_code == 400
    assert conn.execute("SELECT COUNT(*) FROM net_devices").fetchone()[0] == 0 and _events(conn, "net_add") == []


def test_adding_again_changes_only_the_description(conn):
    client = _net(conn)
    client.post(NET, json={"mac": MAC, "ip": "10.1.1.1", "description": "first"}, headers=ADMIN)
    before = conn.execute("SELECT * FROM net_devices WHERE mac = ?", (MAC,)).fetchone()
    client.post(NET, json={"mac": MAC, "ip": "10.9.9.9", "description": "second"}, headers=ADMIN)
    after = conn.execute("SELECT * FROM net_devices WHERE mac = ?", (MAC,)).fetchone()
    assert after["description"] == "second"
    assert (after["ip"], after["first_seen"]) == ("10.1.1.1", before["first_seen"])


def test_describing_sets_the_stripped_text_and_journals_it(conn):
    client = _net(conn)
    _seed_device(conn, MAC, "2026-01-01T10:00:00Z")
    got = client.put(f"{NET}/{MAC.upper()}", json={"description": "  the door  "}, headers=ADMIN)
    assert got.json() == {"ok": True}
    assert conn.execute("SELECT description FROM net_devices WHERE mac = ?", (MAC,)).fetchone()[0] == "the door"
    assert _events(conn, "net_describe") == [f"{MAC} " + "  the door  "]


@pytest.mark.parametrize("mac", [MAC2, "not-a-mac"])
def test_describing_or_forgetting_an_unknown_device_is_404_and_a_malformed_mac_to_forget_is_400(conn, mac):
    client = _net(conn)
    assert client.put(f"{NET}/{mac}", json={"description": "x"}, headers=ADMIN).status_code == 404
    assert client.delete(f"{NET}/{mac}", headers=ADMIN).status_code == (400 if mac == "not-a-mac" else 404)
    assert _events(conn, "net_describe") == [] and _events(conn, "net_forget") == []


def test_forgetting_removes_only_that_device_and_journals(conn):
    client = _net(conn)
    _seed_device(conn, MAC, "2026-01-01T10:00:00Z")
    _seed_device(conn, MAC2, "2026-01-01T11:00:00Z")
    assert client.delete(f"{NET}/{MAC.upper()}", headers=ADMIN).json() == {"ok": True}
    assert [r["mac"] for r in conn.execute("SELECT mac FROM net_devices")] == [MAC2]
    assert _events(conn, "net_forget") == [MAC]
    assert conn.execute("SELECT machine FROM journal WHERE event = 'net_forget'").fetchone()["machine"] == MAC


# ============================================================ remote_api

REMOTE = "/api/console/remote"
OLD_PW, NEW_PW = "Old-passw0rd!x", "New-passw0rd!y"


def _remote(conn, *, on=True, tls=None):
    if on:
        db.set_setting(conn, remote_mode.SETTING, "true")
    ctx = SimpleNamespace(conn=conn, data_dir=None)
    users.create(conn, "labtech", OLD_PW, "deploy", "test", check_policy=False)
    return _client(remote_api.create_remote_router(ctx, tls=tls))


def test_the_remote_me_route_names_the_user_and_the_role_for_deploy_and_admin(conn):
    client = _remote(conn)
    assert client.get(f"{REMOTE}/me", headers=DEPLOY).json() == {
        "username": "labtech",
        "role": "deploy",
    }
    assert client.get(f"{REMOTE}/me", headers=ADMIN).json() == {
        "username": "noc",
        "role": "admin",
    }
    assert client.get(f"{REMOTE}/me").status_code == 401


def test_with_the_switch_off_every_route_is_403_with_the_off_text_and_the_image_list_too(conn, monkeypatch):
    client = _remote(conn, on=False)
    monkeypatch.setattr(remote_api, "list_images", lambda ctx: [{"id": "img"}])
    for path in ("/me", "/images"):
        for headers in (DEPLOY, ADMIN):
            got = client.get(REMOTE + path, headers=headers)
            assert got.status_code == 403 and got.json()["detail"] == remote_mode.OFF_HE
        assert client.get(REMOTE + path).status_code == 401
    db.set_setting(conn, remote_mode.SETTING, "true")
    assert client.get(f"{REMOTE}/images", headers=DEPLOY).json() == [{"id": "img"}]


def test_the_room_router_is_built_for_remote_with_its_own_prefix_and_the_short_route_list(conn, monkeypatch):
    seen = {}

    def fake(ctx, **kwargs):
        seen.update(kwargs)
        return APIRouter()

    monkeypatch.setattr(remote_api, "create_room_router", fake)
    _remote(conn)
    assert seen["origin"] == "remote" and seen["prefix"] == "/room" and seen["only"] is remote_api.ROOM_ROUTES
    assert ("POST", "/wake") in remote_api.ROOM_ROUTES and (
        "POST",
        "/start",
    ) in remote_api.ROOM_ROUTES
    assert ("POST", "/missing/{mac}/poweroff") not in remote_api.ROOM_ROUTES


def test_the_wake_route_exists_under_remote_and_the_typed_poweroff_does_not(conn):
    client = _remote(conn)
    assert client.post(f"{REMOTE}/room/wake", json={}, headers=DEPLOY).status_code not in (404, 405)
    assert client.post(f"{REMOTE}/room/missing/{MAC}/poweroff", json={}, headers=DEPLOY).status_code in (404, 405)


class _Spy:
    def __init__(self, monkeypatch):
        self.failures, self.cleared = [], []
        real_fail, real_clear = login_guard.record_failure, login_guard.clear
        monkeypatch.setattr(
            login_guard,
            "record_failure",
            lambda c, u, ip, *a, **k: (
                self.failures.append((u, ip)),
                real_fail(c, u, ip, *a, **k),
            )[1],
        )
        monkeypatch.setattr(
            login_guard,
            "clear",
            lambda c, u, ip: (self.cleared.append((u, ip)), real_clear(c, u, ip))[1],
        )


def _change(client, current=OLD_PW, new=NEW_PW):
    return client.post(
        f"{REMOTE}/me/password",
        json={"current_password": current, "new_password": new},
        headers=DEPLOY,
    )


def test_changing_the_own_password_works_clears_the_counter_and_hands_a_remote_cookie(conn, monkeypatch):
    client = _remote(conn)
    spy = _Spy(monkeypatch)
    got = _change(client)
    assert got.status_code == 200 and got.json() == {"ok": True}
    assert users.verify(conn, "labtech", NEW_PW) is not None and users.verify(conn, "labtech", OLD_PW) is None
    assert spy.failures == [] and [u for u, _ip in spy.cleared] == ["labtech"]
    session = auth.read_session(conn, got.cookies.get(auth.COOKIE_NAME))
    assert session is not None and (
        session.username,
        session.role,
        session.purpose,
    ) == ("labtech", "deploy", auth.PURPOSE_REMOTE)


def test_a_wrong_current_password_is_400_counts_as_a_failed_guess_and_changes_nothing(conn, monkeypatch):
    client = _remote(conn)
    spy = _Spy(monkeypatch)
    got = _change(client, current="Wr0ng-password!")
    assert got.status_code == 400 and got.json()["detail"] == "הסיסמה הנוכחית שגויה"
    assert [u for u, _ip in spy.failures] == ["labtech"] and spy.cleared == []
    assert users.verify(conn, "labtech", OLD_PW) is not None
    assert auth.COOKIE_NAME not in got.cookies


def test_a_weak_new_password_is_400_and_is_not_a_failed_guess(conn, monkeypatch):
    client = _remote(conn)
    spy = _Spy(monkeypatch)
    got = _change(client, new="short")
    assert got.status_code == 400 and "8" in got.json()["detail"]
    assert spy.failures == [] and users.verify(conn, "labtech", OLD_PW) is not None


def test_a_body_that_is_not_an_object_is_400(conn):
    client = _remote(conn)
    got = client.post(f"{REMOTE}/me/password", json=["x"], headers=DEPLOY)
    assert got.status_code == 400


@pytest.mark.parametrize("retry,header", [(30, "30"), (None, None)])
def test_a_blocked_user_gets_the_guard_status_and_text_and_retry_after_only_when_known(conn, monkeypatch, retry, header):
    client = _remote(conn)

    def blocked(c, user, ip, *a, **k):
        raise login_guard.LoginBlocked(429, "wait please", retry)

    monkeypatch.setattr(login_guard, "check", blocked)
    monkeypatch.setattr(
        users,
        "change_own_password",
        lambda *a: pytest.fail("must not try the password"),
    )
    got = _change(client)
    assert got.status_code == 429 and got.json()["detail"] == "wait please"
    assert got.headers.get("retry-after") == header
