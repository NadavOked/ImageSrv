"""Negative control for server/system/email_oauth.py and email_config.py (#5172, part D of 4).

A test here fails when the value it names is wrong: a setting key, a boundary, a
default, a message, a secret that must not leak.  Nothing here goes to the
network (the HTTP layer is a fake) and nothing here touches production code.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import urllib.error
from types import SimpleNamespace

import pytest

from server.db import connect, get_setting, set_setting
from server.interserver import auth as interserver_auth
from server.system import email_config as ec
from server.system import email_oauth as eo
from server.system import email_text

posix_only = pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")

MS_SCOPE = "https://outlook.office.com/SMTP.Send offline_access"


# --- fixtures -----------------------------------------------------------------------

@pytest.fixture(autouse=True)
def fresh_token_cache(monkeypatch):
    cache = eo._TokenCache()
    monkeypatch.setattr(eo, "TOKENS", cache)
    return cache


@pytest.fixture()
def clock(monkeypatch):
    now = SimpleNamespace(value=100.0)
    monkeypatch.setattr(eo, "time", SimpleNamespace(monotonic=lambda: now.value))
    return now


@pytest.fixture()
def notes(monkeypatch):
    seen = []
    monkeypatch.setattr(eo.touch, "note", lambda what, started, /, **fields: seen.append((what, started, fields)))
    return seen


@pytest.fixture()
def data(tmp_path):
    return tmp_path / "data"


def ms_account(**over):
    acc = {"id": "acc_1", "provider": "office365", "host": "smtp.office365.com", "port": 587,
           "security": "starttls", "auth": "oauth", "username": "u@x.test",
           "oauth_client_id": "app-1", "oauth_tenant": "organizations"}
    acc.update(over)
    return acc


class Http:
    """Scripted identity provider: answers in order, records (url, fields)."""

    def __init__(self, *answers, hook=None):
        self.answers = list(answers)
        self.calls = []
        self.hook = hook

    def __call__(self, url, fields):
        self.calls.append((url, dict(fields)))
        if self.hook:
            self.hook()
        return self.answers.pop(0)


DEVICE_OK = (200, {"device_code": "dev-1", "user_code": "ABCD", "verification_uri": "https://v.test/x",
                   "expires_in": 600, "interval": 7, "message": "go"})


# --- email_oauth.http_post ----------------------------------------------------------

class Resp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def fake_urlopen(monkeypatch, outcome):
    seen = {}

    def urlopen(req, timeout=None):
        seen["req"], seen["timeout"] = req, timeout
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(eo.urllib.request, "urlopen", urlopen)
    return seen


def test_http_post_sends_a_form_post_with_the_two_headers_and_the_default_timeout(monkeypatch, notes, clock):
    seen = fake_urlopen(monkeypatch, Resp(200, b'{"a": 1}'))
    assert eo.http_post("https://idp.test/token", {"x": "1 2", "y": "&"}) == (200, {"a": 1})
    req = seen["req"]
    assert req.full_url == "https://idp.test/token" and req.get_method() == "POST"
    assert req.data == b"x=1+2&y=%26"
    assert req.get_header("Content-type") == "application/x-www-form-urlencoded"
    assert req.get_header("Accept") == "application/json"
    assert seen["timeout"] == 15.0 and eo.TIMEOUT_SECONDS == 15.0


def test_http_post_passes_an_explicit_timeout(monkeypatch, notes, clock):
    seen = fake_urlopen(monkeypatch, Resp(200, b"{}"))
    eo.http_post("https://idp.test/t", {}, timeout=3.5)
    assert seen["timeout"] == 3.5


def test_http_post_notes_status_and_size_only_never_the_host(monkeypatch, notes, clock):
    fake_urlopen(monkeypatch, Resp(200, b'{"a": 1}'))
    eo.http_post("https://idp.test/token", {})
    assert notes == [("oauth token request", 100.0, {"status": 200, "bytes": 8})]


def test_an_empty_body_is_an_empty_object_and_counts_two_bytes(monkeypatch, notes, clock):
    fake_urlopen(monkeypatch, Resp(204, b""))
    assert eo.http_post("https://idp.test/t", {}) == (204, {})
    assert notes == [("oauth token request", 100.0, {"status": 204, "bytes": 2})]


def http_error(code, body):
    return urllib.error.HTTPError("https://idp.test/t", code, "x", {}, io.BytesIO(body))


def test_a_4xx_with_json_is_an_answer_not_an_exception(monkeypatch, notes, clock):
    fake_urlopen(monkeypatch, http_error(400, b'{"error": "authorization_pending"}'))
    assert eo.http_post("https://idp.test/t", {}) == (400, {"error": "authorization_pending"})
    assert notes == [("oauth token request", 100.0, {"status": 400})]


def test_a_4xx_with_an_empty_body_is_an_empty_object(monkeypatch, notes, clock):
    fake_urlopen(monkeypatch, http_error(400, b""))
    assert eo.http_post("https://idp.test/t", {}) == (400, {})


def test_a_4xx_that_is_not_json_names_the_code(monkeypatch, notes, clock):
    fake_urlopen(monkeypatch, http_error(502, b"<html>bad gateway</html>"))
    assert eo.http_post("https://idp.test/t", {}) == (502, {"error": "HTTP 502"})


def test_no_connection_is_an_oauth_error_that_names_the_host_but_logs_no_secret(monkeypatch, notes, clock, caplog):
    fake_urlopen(monkeypatch, urllib.error.URLError(OSError(111, "refused")))
    with caplog.at_level(logging.WARNING, logger="imagesrv.email_alerts"):
        with pytest.raises(eo.OAuthError) as exc:
            eo.http_post("https://login.example.test/token", {"refresh_token": "SECRET-RT"})
    assert "login.example.test" in str(exc.value) and "HTTPS" in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__suppress_context__
    assert notes == [("oauth token request", 100.0, {"failed": "URLError"})]
    text = caplog.text
    assert "URLError (errno 111)" in text
    assert "SECRET-RT" not in text and "login.example.test" not in text and "refused" not in text


def test_a_plain_oserror_logs_its_own_errno(monkeypatch, notes, clock, caplog):
    fake_urlopen(monkeypatch, OSError(113, "no route"))
    with caplog.at_level(logging.WARNING, logger="imagesrv.email_alerts"):
        with pytest.raises(eo.OAuthError):
            eo.http_post("https://idp.test/t", {})
    assert "OSError (errno 113)" in caplog.text


def test_a_failure_without_errno_logs_none(monkeypatch, notes, clock, caplog):
    fake_urlopen(monkeypatch, ValueError("bad url"))
    with caplog.at_level(logging.WARNING, logger="imagesrv.email_alerts"):
        with pytest.raises(eo.OAuthError):
            eo.http_post("https://idp.test/t", {})
    assert "ValueError (errno None)" in caplog.text


def test_a_200_that_is_not_json_is_a_failure_not_a_crash(monkeypatch, notes, clock):
    fake_urlopen(monkeypatch, Resp(200, b"not json"))
    with pytest.raises(eo.OAuthError):
        eo.http_post("https://idp.test/t", {})
    assert notes[-1][2] == {"failed": "JSONDecodeError"}


def test_oauth_error_public_is_the_cleaned_and_capped_text():
    err = eo.OAuthError("a\x00b   c\n" + "x" * 400)
    assert str(err).startswith("a\x00b") and err.public.startswith("a b c x")
    assert len(err.public) == 300 and err.public.endswith("…")


# --- email_oauth._endpoints ---------------------------------------------------------

def test_microsoft_endpoints_with_the_default_tenant():
    assert eo._endpoints(ms_account(oauth_tenant="")) == {
        "provider": "microsoft",
        "device": "https://login.microsoftonline.com/organizations/oauth2/v2.0/devicecode",
        "token": "https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
        "scope": MS_SCOPE}


def test_a_missing_tenant_key_is_the_default_too():
    acc = ms_account()
    del acc["oauth_tenant"]
    assert "/organizations/" in eo._endpoints(acc)["token"]


def test_microsoft_endpoints_with_a_tenant():
    ep = eo._endpoints(ms_account(oauth_tenant="college.ac.il"))
    assert ep["device"] == "https://login.microsoftonline.com/college.ac.il/oauth2/v2.0/devicecode"
    assert ep["token"] == "https://login.microsoftonline.com/college.ac.il/oauth2/v2.0/token"


def test_google_endpoints():
    ep = eo._endpoints(ms_account(provider="gmail"))
    assert ep == {"provider": "google", "device": "https://oauth2.googleapis.com/device/code",
                  "token": "https://oauth2.googleapis.com/token", "scope": "https://mail.google.com/"}


@pytest.mark.parametrize("provider", ["custom", "relay", "o365_direct", "nope", None])
def test_a_provider_without_oauth_is_refused(provider):
    with pytest.raises(eo.OAuthError, match="OAuth"):
        eo._endpoints(ms_account(provider=provider))


@pytest.mark.parametrize("client_id", ["", None])
def test_a_missing_client_id_is_refused(client_id):
    with pytest.raises(eo.OAuthError, match="client id"):
        eo._endpoints(ms_account(oauth_client_id=client_id))


def test_a_bad_tenant_is_refused_and_named():
    with pytest.raises(eo.OAuthError, match="tenant") as exc:
        eo._endpoints(ms_account(oauth_tenant="evil.com/x"))
    assert "'evil.com/x'" in str(exc.value)


def test_the_tenant_is_quoted_into_one_path_segment(monkeypatch):
    monkeypatch.setattr(ec, "valid_tenant", lambda tenant: True)
    ep = eo._endpoints(ms_account(oauth_tenant="x/../y"))
    assert ep["token"] == "https://login.microsoftonline.com/x%2F..%2Fy/oauth2/v2.0/token"


@pytest.mark.parametrize("key,url", [
    ("device", "https://evil.test/{tenant}/devicecode"),
    ("token", "https://evil.test/{tenant}/token"),
    ("device", "http://login.microsoftonline.com/{tenant}/devicecode"),
    ("token", "http://login.microsoftonline.com/{tenant}/token"),
])
def test_an_endpoint_off_the_expected_host_or_not_https_is_refused(monkeypatch, key, url):
    table = {"microsoft": dict(eo.OAUTH["microsoft"], **{key: url}), "google": eo.OAUTH["google"]}
    monkeypatch.setattr(eo, "OAUTH", table)
    with pytest.raises(eo.OAuthError, match="login.microsoftonline.com") as exc:
        eo._endpoints(ms_account())
    assert url.format(tenant="organizations") in str(exc.value)


# --- email_oauth._explain, fingerprint, xoauth2 -------------------------------------

def test_explain_joins_error_and_description():
    assert eo._explain({"error": "invalid_grant", "error_description": "code\nexpired"}) == \
        "invalid_grant — code expired"
    assert eo._explain({"error": "invalid_grant"}) == "invalid_grant"
    assert eo._explain({"error_description": "only this"}) == "only this"
    assert eo._explain({"error": "", "error_description": "d"}) == "d"


def test_explain_with_nothing_says_unexpected():
    assert eo._explain({}) == "תשובה לא צפויה"
    assert eo._explain({"error": ""}) == "תשובה לא צפויה"


def test_explain_is_capped():
    out = eo._explain({"error": "e" * 400})
    assert len(out) == 300 and out.endswith("…")


def test_the_fingerprint_is_the_retarget_fields_in_order():
    acc = ms_account()
    assert eo.fingerprint(acc) == ("office365", "smtp.office365.com", 587, "starttls", "oauth",
                                   "u@x.test", "app-1", "organizations")
    assert eo.fingerprint({}) == (None,) * 8
    assert eo.fingerprint(ms_account(name="renamed", from_addr="z@x.test")) == eo.fingerprint(acc)


def test_xoauth2_is_the_exact_string():
    assert eo.xoauth2("u@x.test", "TOK") == "user=u@x.test\x01auth=Bearer TOK\x01\x01"


# --- email_oauth.DeviceFlows.start --------------------------------------------------

def test_start_asks_the_device_endpoint_and_returns_only_what_the_operator_needs(clock):
    http = Http(DEVICE_OK)
    flows = eo.DeviceFlows(http=http, clock=lambda: 1000.0)
    out = flows.start(ms_account(), None)
    assert http.calls == [("https://login.microsoftonline.com/organizations/oauth2/v2.0/devicecode",
                           {"client_id": "app-1", "scope": MS_SCOPE})]
    assert out == {"user_code": "ABCD", "verification_uri": "https://v.test/x", "expires_in": 600,
                   "interval": 7, "message": "go"}
    assert flows.is_open("acc_1")


def test_start_defaults_interval_and_expiry():
    http = Http((200, {"device_code": "d", "user_code": "U", "interval": 0, "expires_in": None}))
    out = eo.DeviceFlows(http=http).start(ms_account(), None)
    assert (out["interval"], out["expires_in"]) == (5, 900)


def test_start_reads_interval_and_expiry_as_numbers():
    http = Http((200, {"device_code": "d", "user_code": "U", "interval": "3", "expires_in": "60"}))
    out = eo.DeviceFlows(http=http).start(ms_account(), None)
    assert (out["interval"], out["expires_in"]) == (3, 60)


def test_start_takes_the_google_spelling_of_the_uri():
    http = Http((200, {"device_code": "d", "user_code": "U", "verification_url": "https://g.test/d"}))
    assert eo.DeviceFlows(http=http).start(ms_account(), None)["verification_uri"] == "https://g.test/d"
    http = Http((200, {"device_code": "d", "user_code": "U"}))
    assert eo.DeviceFlows(http=http).start(ms_account(), None)["verification_uri"] is None


@pytest.mark.parametrize("answer", [
    (400, {"device_code": "d", "user_code": "U"}),
    (200, {"user_code": "U"}),
    (200, {"device_code": "d"}),
    (200, {"device_code": "", "user_code": "U"}),
    (200, {}),
])
def test_start_refuses_an_answer_without_both_codes(answer):
    flows = eo.DeviceFlows(http=Http(answer))
    with pytest.raises(eo.OAuthError, match=r"\(HTTP %d\)" % answer[0]):
        flows.start(ms_account(), None)
    assert not flows.is_open("acc_1")


def test_start_says_the_providers_reason():
    flows = eo.DeviceFlows(http=Http((400, {"error": "invalid_scope", "error_description": "no"})))
    with pytest.raises(eo.OAuthError) as exc:
        flows.start(ms_account(), None)
    assert str(exc.value) == "בקשת קוד ההתחברות נדחתה (HTTP 400): invalid_scope — no"


def test_a_cancel_during_start_wins():
    flows = eo.DeviceFlows(http=Http(DEVICE_OK, hook=lambda: flows.cancel("acc_1")))
    with pytest.raises(eo.OAuthError, match="בוטלה"):
        flows.start(ms_account(), None)
    assert not flows.is_open("acc_1")


def test_a_cancel_of_another_account_during_start_changes_nothing():
    flows = eo.DeviceFlows(http=Http(DEVICE_OK, hook=lambda: flows.cancel("acc_other")))
    flows.start(ms_account(), None)
    assert flows.is_open("acc_1")


def test_a_cancel_before_start_does_not_poison_it():
    flows = eo.DeviceFlows(http=Http(DEVICE_OK))
    flows.cancel("acc_1")
    flows.cancel("acc_1")
    flows.start(ms_account(), None)
    assert flows.is_open("acc_1")


def test_cancel_says_whether_there_was_one():
    flows = eo.DeviceFlows(http=Http(DEVICE_OK))
    assert flows.cancel("acc_1") is False
    flows.start(ms_account(), None)
    assert flows.is_open("acc_1") is True
    assert flows.cancel("acc_1") is True
    assert flows.is_open("acc_1") is False
    assert flows.cancel("acc_1") is False


def test_is_open_is_per_account():
    flows = eo.DeviceFlows(http=Http(DEVICE_OK))
    flows.start(ms_account(), None)
    assert flows.is_open("acc_1") and not flows.is_open("acc_2")


# --- email_oauth.DeviceFlows.poll ---------------------------------------------------

class Now:
    def __init__(self, value=1000.0):
        self.value = value

    def __call__(self):
        return self.value


def opened(*answers, now=1000.0, hook=None, **start):
    """A flow opened at ``now`` with a 600 s code, then ``answers`` for the polls."""
    http = Http(DEVICE_OK, *answers, hook=None)
    tick = Now(now)
    flows = eo.DeviceFlows(http=http, clock=tick)
    flows.start(ms_account(**start), None)
    http.hook = hook
    http.calls.clear()
    return flows, http, tick


def test_poll_without_a_request_is_idle(data):
    flows = eo.DeviceFlows(http=Http())
    assert flows.poll(ms_account(), data) == {"state": "idle", "message": "אין בקשת התחברות פתוחה"}


def test_poll_after_expiry_closes_the_request(data):
    flows, http, tick = opened()
    tick.value = 1600.1
    out = flows.poll(ms_account(), data)
    assert out["state"] == "expired" and "פג" in out["message"]
    assert not flows.is_open("acc_1") and http.calls == []


def test_poll_exactly_at_expiry_still_asks(data):
    flows, http, tick = opened((400, {"error": "authorization_pending"}))
    tick.value = 1600.0
    assert flows.poll(ms_account(), data)["state"] == "pending"
    assert len(http.calls) == 1


@pytest.mark.parametrize("change", [{"host": "smtp.evil.test"}, {"oauth_client_id": "app-2"},
                                    {"oauth_tenant": "common"}, {"username": "other@x.test"},
                                    {"port": 25}, {"security": "tls"}, {"auth": "password"},
                                    {"provider": "gmail"}])
def test_poll_after_a_retarget_cancels_without_asking(data, change):
    flows, http, _ = opened()
    out = flows.poll(ms_account(**change), data)
    assert out["state"] == "cancelled" and "שונה" in out["message"]
    assert not flows.is_open("acc_1") and http.calls == []


def test_poll_after_a_rename_still_asks(data):
    flows, http, _ = opened((400, {"error": "authorization_pending"}))
    assert flows.poll(ms_account(name="renamed"), data)["state"] == "pending"


def test_poll_asks_the_token_endpoint_with_the_device_code(data):
    flows, http, _ = opened((400, {"error": "authorization_pending"}))
    flows.poll(ms_account(), data)
    assert http.calls == [("https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
                           {"client_id": "app-1", "grant_type": eo.DEVICE_GRANT,
                            "device_code": "dev-1"})]
    assert eo.DEVICE_GRANT == "urn:ietf:params:oauth:grant-type:device_code"


def test_poll_adds_the_stored_client_secret(data):
    ec.write_secret(data, "acc_1", "oauth", json.dumps({"client_secret": "CS"}))
    flows, http, _ = opened((400, {"error": "authorization_pending"}))
    flows.poll(ms_account(), data)
    assert http.calls[0][1]["client_secret"] == "CS"


def test_poll_without_a_stored_secret_sends_none(data):
    flows, http, _ = opened((400, {"error": "authorization_pending"}))
    flows.poll(ms_account(), data)
    assert "client_secret" not in http.calls[0][1]


def test_pending_keeps_the_request_and_the_interval(data):
    flows, _, _ = opened((400, {"error": "authorization_pending"}))
    assert flows.poll(ms_account(), data) == {"state": "pending", "message": "ממתין לאישור בדפדפן",
                                              "interval": 7}
    assert flows.is_open("acc_1")


def test_slow_down_adds_five_seconds(data):
    flows, _, _ = opened((400, {"error": "slow_down"}))
    assert flows.poll(ms_account(), data)["interval"] == 12
    assert flows.is_open("acc_1")


@pytest.mark.parametrize("answer", [(400, {"error": "access_denied", "error_description": "no"}),
                                    (200, {"access_token": "at"}), (500, {})])
def test_an_answer_without_a_refresh_token_is_an_error_that_closes_and_saves_nothing(data, answer, fresh_token_cache):
    flows, _, _ = opened(answer)
    out = flows.poll(ms_account(), data)
    assert out["state"] == "error" and f"(HTTP {answer[0]})" in out["message"]
    assert not flows.is_open("acc_1")
    assert ec.read_oauth(data, "acc_1") == {} and fresh_token_cache.get("acc_1") is None


def test_the_error_message_carries_the_providers_reason(data):
    flows, _, _ = opened((400, {"error": "access_denied", "error_description": "no"}))
    assert flows.poll(ms_account(), data)["message"] == "ההתחברות נכשלה (HTTP 400): access_denied — no"


def test_connected_saves_the_refresh_token_keeps_the_client_secret_and_caches_the_access_token(data, fresh_token_cache, clock):
    ec.write_secret(data, "acc_1", "oauth", json.dumps({"client_secret": "CS"}))
    flows, _, _ = opened((200, {"refresh_token": "RT", "access_token": "AT", "expires_in": 120}))
    assert flows.poll(ms_account(), data) == {"state": "connected", "message": "החשבון מחובר"}
    assert ec.read_oauth(data, "acc_1") == {"refresh_token": "RT", "client_secret": "CS"}
    assert fresh_token_cache.get("acc_1") == "AT"
    assert not flows.is_open("acc_1")


def test_connected_without_an_access_token_caches_nothing(data, fresh_token_cache):
    flows, _, _ = opened((200, {"refresh_token": "RT"}))
    assert flows.poll(ms_account(), data)["state"] == "connected"
    assert fresh_token_cache.get("acc_1") is None


def test_a_cancel_during_the_poll_saves_nothing(data, fresh_token_cache):
    holder = {}
    flows, _, _ = opened((200, {"refresh_token": "RT", "access_token": "AT"}),
                         hook=lambda: holder["f"].cancel("acc_1"))
    holder["f"] = flows
    out = flows.poll(ms_account(), data)
    assert out["state"] == "cancelled" and "בוטלה" in out["message"]
    assert ec.read_oauth(data, "acc_1") == {} and fresh_token_cache.get("acc_1") is None


def test_a_restart_during_the_poll_saves_nothing(data, fresh_token_cache):
    holder = {}

    def restart():
        holder["f"]._open["acc_1"] = {"device_code": "dev-2", "interval": 5, "until": 9e9, "fp": ()}

    flows, _, _ = opened((200, {"refresh_token": "RT"}), hook=restart)
    holder["f"] = flows
    assert flows.poll(ms_account(), data)["state"] == "cancelled"
    assert ec.read_oauth(data, "acc_1") == {}


# --- email_oauth.save_token and the token cache -------------------------------------

def test_save_token_writes_only_the_values_that_exist(data):
    eo.save_token(data, "acc_1", "RT", "CS")
    assert ec.secret_path(data, "acc_1", "oauth").read_text() == '{"refresh_token": "RT", "client_secret": "CS"}'
    eo.save_token(data, "acc_1", "RT", None)
    assert ec.read_oauth(data, "acc_1") == {"refresh_token": "RT"}
    eo.save_token(data, "acc_1", None, "CS")
    assert ec.read_oauth(data, "acc_1") == {"client_secret": "CS"}
    eo.save_token(data, "acc_1", "", "")
    assert ec.secret_path(data, "acc_1", "oauth").read_text() == "{}"


@posix_only
def test_save_token_writes_a_0600_file(data):
    eo.save_token(data, "acc_1", "RT", None)
    assert (ec.secret_path(data, "acc_1", "oauth").stat().st_mode & 0o777) == 0o600


def test_the_cache_lives_until_a_minute_before_expiry(clock):
    cache = eo._TokenCache()
    cache.put("a", "T", 120)
    clock.value = 159.9
    assert cache.get("a") == "T"
    clock.value = 160.0
    assert cache.get("a") is None


@pytest.mark.parametrize("expires_in", [None, 0, ""])
def test_a_missing_lifetime_is_an_hour(clock, expires_in):
    cache = eo._TokenCache()
    cache.put("a", "T", expires_in)
    clock.value = 100.0 + 3540 - 0.1
    assert cache.get("a") == "T"
    clock.value = 100.0 + 3540
    assert cache.get("a") is None


def test_a_lifetime_may_arrive_as_text(clock):
    cache = eo._TokenCache()
    cache.put("a", "T", "300")
    clock.value = 100.0 + 239.9
    assert cache.get("a") == "T"


@pytest.mark.parametrize("token", [None, ""])
def test_an_empty_token_is_not_cached(token):
    cache = eo._TokenCache()
    cache.put("a", token, 3600)
    assert cache.get("a") is None and cache._tokens == {}


def test_the_cache_is_per_account_and_drop_forgets_only_that_one(clock):
    cache = eo._TokenCache()
    cache.put("a", "TA", 3600)
    cache.put("b", "TB", 3600)
    assert cache.get("c") is None
    cache.drop("a")
    cache.drop("never-there")
    assert cache.get("a") is None and cache.get("b") == "TB"


# --- email_oauth.access_token -------------------------------------------------------

def connected(data, **doc):
    ec.write_secret(data, "acc_1", "oauth", json.dumps(doc or {"refresh_token": "RT"}))


def test_a_cached_token_is_returned_without_asking(data, fresh_token_cache, clock):
    fresh_token_cache.put("acc_1", "CACHED", 3600)
    http = Http()
    assert eo.access_token(ms_account(), data, http=http) == "CACHED"
    assert http.calls == []


def test_an_unconnected_account_is_refused_without_asking(data):
    http = Http()
    with pytest.raises(eo.OAuthError, match="אינו מחובר"):
        eo.access_token(ms_account(), data, http=http)
    connected(data, client_secret="CS")
    with pytest.raises(eo.OAuthError, match="אינו מחובר"):
        eo.access_token(ms_account(), data, http=http)
    assert http.calls == []


def test_a_refresh_asks_with_the_refresh_token_and_scope(data, fresh_token_cache, clock):
    connected(data)
    http = Http((200, {"access_token": "AT", "expires_in": 120}))
    assert eo.access_token(ms_account(), data, http=http) == "AT"
    assert http.calls == [("https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
                           {"client_id": "app-1", "grant_type": "refresh_token",
                            "refresh_token": "RT", "scope": MS_SCOPE})]
    assert fresh_token_cache.get("acc_1") == "AT"
    clock.value = 100.0 + 59.9
    assert fresh_token_cache.get("acc_1") == "AT"
    clock.value = 100.0 + 60.0
    assert fresh_token_cache.get("acc_1") is None


def test_a_refresh_sends_the_client_secret_when_there_is_one(data):
    connected(data, refresh_token="RT", client_secret="CS")
    http = Http((200, {"access_token": "AT"}))
    eo.access_token(ms_account(), data, http=http)
    assert http.calls[0][1]["client_secret"] == "CS"


@pytest.mark.parametrize("answer", [(400, {"error": "invalid_grant", "error_description": "gone"}),
                                    (200, {}), (200, {"access_token": ""})])
def test_a_failed_refresh_is_visible(data, fresh_token_cache, answer):
    connected(data)
    with pytest.raises(eo.OAuthError, match="חידוש האסימון נכשל") as exc:
        eo.access_token(ms_account(), data, http=Http(answer))
    assert f"(HTTP {answer[0]})" in str(exc.value) and "להתחבר מחדש" in str(exc.value)
    assert fresh_token_cache.get("acc_1") is None


def test_a_rotated_refresh_token_is_saved_with_the_client_secret(data):
    connected(data, refresh_token="RT", client_secret="CS")
    eo.access_token(ms_account(), data, http=Http((200, {"access_token": "AT", "refresh_token": "RT2"})))
    assert ec.read_oauth(data, "acc_1") == {"refresh_token": "RT2", "client_secret": "CS"}


def test_an_unchanged_or_absent_refresh_token_is_not_rewritten(data, monkeypatch):
    connected(data)
    saved = []
    monkeypatch.setattr(eo, "save_token", lambda *args: saved.append(args))
    eo.access_token(ms_account(), data, http=Http((200, {"access_token": "AT", "refresh_token": "RT"})))
    eo.TOKENS.drop("acc_1")
    eo.access_token(ms_account(), data, http=Http((200, {"access_token": "AT"})))
    assert saved == []


# --- email_config: public_text ------------------------------------------------------

def test_public_text_cleans_control_characters_and_whitespace():
    assert ec.public_text("a\x00b\x1fc\x7fd\te\n f   g") == "a b c d e f g"


def test_public_text_turns_anything_into_text():
    assert ec.public_text(None) == "None" and ec.public_text(5) == "5"


def test_public_text_hides_each_secret_and_skips_empty_ones():
    assert ec.public_text("pw=hunter2 tok=abc", hidden=("hunter2", "", None, "abc")) == "pw=*** tok=***"


def test_public_text_hides_a_secret_before_it_cuts():
    text = "x" * 295 + "SECRETVALUE" + "y" * 20
    out = ec.public_text(text, hidden=("SECRETVALUE",))
    assert "SECRET" not in out and out.endswith("…") and len(out) == 300


def test_public_text_limit_boundary():
    assert ec.PUBLIC_TEXT_LIMIT == 300
    assert ec.public_text("z" * 300) == "z" * 300
    assert ec.public_text("z" * 301) == "z" * 299 + "…"
    assert ec.public_text("z" * 20, limit=10) == "z" * 9 + "…"
    assert ec.public_text("z" * 10, limit=10) == "z" * 10


# --- email_config: load and save ----------------------------------------------------

@pytest.fixture()
def conn(tmp_path):
    (tmp_path / "data").mkdir()
    return connect(tmp_path / "data" / "imagesrv.db")


def test_load_of_nothing_is_empty_without_an_error(conn):
    assert ec.load(conn) == ({"accounts": [], "rules": []}, None)
    assert ec.empty() == {"accounts": [], "rules": []}


def test_load_returns_what_was_saved_and_drops_other_keys(conn):
    set_setting(conn, ec.SETTING, json.dumps({"accounts": [{"id": "a"}], "rules": [{"id": "r"}], "junk": 1}))
    assert ec.load(conn) == ({"accounts": [{"id": "a"}], "rules": [{"id": "r"}]}, None)


def test_load_defaults_a_missing_list(conn):
    set_setting(conn, ec.SETTING, json.dumps({"accounts": [{"id": "a"}]}))
    assert ec.load(conn) == ({"accounts": [{"id": "a"}], "rules": []}, None)
    set_setting(conn, ec.SETTING, json.dumps({"rules": [{"id": "r"}]}))
    assert ec.load(conn) == ({"accounts": [], "rules": [{"id": "r"}]}, None)


@pytest.mark.parametrize("raw", ["{not json", "[]", "5", '{"accounts": {}}', '{"rules": "x"}',
                                 '{"accounts": null}'])
def test_load_of_a_broken_document_is_empty_and_says_so(conn, raw, caplog):
    set_setting(conn, ec.SETTING, raw)
    with caplog.at_level(logging.WARNING, logger="imagesrv.email_alerts"):
        doc, error = ec.load(conn)
    assert doc == {"accounts": [], "rules": []}
    assert error == ("הגדרות ההתראות השמורות פגומות — שום מייל לא יוצא עד שמירה מחדש"
                     " (הפרטים ביומן השרת)")
    assert "stored settings unreadable" in caplog.text


def test_save_keeps_hebrew_readable_and_round_trips(conn):
    doc = {"accounts": [], "rules": [{"id": "r", "name": "ברירת מחדל"}]}
    ec.save(conn, doc)
    raw = get_setting(conn, ec.SETTING)
    assert "ברירת מחדל" in raw and "\\u" not in raw
    assert ec.load(conn) == (doc, None)


def test_the_lookups():
    doc = {"accounts": [{"id": "a1"}, {"id": "a2"}], "rules": [{"id": "r1"}, {"id": "r2"}]}
    assert ec.account(doc, "a2") == {"id": "a2"} and ec.account(doc, "zz") is None
    assert ec.rule(doc, "r1") == {"id": "r1"} and ec.rule(doc, "zz") is None
    assert ec.default_account(doc) == {"id": "a1"}
    assert ec.default_account({"accounts": [], "rules": []}) is None


# --- email_config: secrets ----------------------------------------------------------

def test_secret_path_is_inside_the_secret_directory(data):
    assert ec.secret_path(data, "acc_1", "password") == data / "email-accounts" / "acc_1.password"
    assert ec.secret_path(data, "A.b-c_9", "oauth") == data / "email-accounts" / "A.b-c_9.oauth"
    assert ec.secret_path(data, "x" * 128, "oauth").name == "x" * 128 + ".oauth"


@pytest.mark.parametrize("account_id", ["", "a/b", "a\\b", "../x", "a b", "acc\n", "x" * 129, None, 5, "é"])
def test_secret_path_refuses_a_bad_id(data, account_id):
    with pytest.raises(ValueError, match="מזהה חשבון לא תקין"):
        ec.secret_path(data, account_id, "password")


@pytest.mark.parametrize("what", ["", "token", "Password", None])
def test_secret_path_refuses_a_bad_kind(data, what):
    with pytest.raises(ValueError, match="מזהה חשבון לא תקין"):
        ec.secret_path(data, "acc_1", what)


def test_secret_path_has_a_second_guard_if_the_pattern_is_ever_widened(data, monkeypatch):
    monkeypatch.setattr(ec, "_TOKEN", re.compile(r"^.+$"))
    with pytest.raises(ValueError, match="יוצא מתיקיית הסודות"):
        ec.secret_path(data, "../x", "password")


def test_write_then_read_a_secret_creates_the_directory(data):
    assert not data.exists()
    ec.write_secret(data, "acc_1", "password", "pw")
    assert ec.read_secret(data, "acc_1", "password") == "pw"
    assert ec.read_secret(data, "acc_1", "oauth") is None
    assert ec.read_secret(data, "acc_2", "password") is None


@posix_only
def test_a_secret_file_is_0600(data):
    ec.write_secret(data, "acc_1", "password", "pw")
    assert (ec.secret_path(data, "acc_1", "password").stat().st_mode & 0o777) == 0o600


@posix_only
def test_an_unsafe_secret_file_is_an_error_not_an_absence(data):
    ec.write_secret(data, "acc_1", "password", "pw")
    ec.secret_path(data, "acc_1", "password").chmod(0o644)
    with pytest.raises(interserver_auth.CredentialFileError):
        ec.read_secret(data, "acc_1", "password")


def test_clear_secrets_removes_both_kinds_of_that_account_only(data):
    for acc_id in ("acc_1", "acc_2"):
        ec.write_secret(data, acc_id, "password", "pw")
        ec.write_secret(data, acc_id, "oauth", "{}")
    ec.clear_secrets(data, "acc_1")
    assert ec.read_secret(data, "acc_1", "password") is None and ec.read_secret(data, "acc_1", "oauth") is None
    assert ec.read_secret(data, "acc_2", "password") == "pw" and ec.read_secret(data, "acc_2", "oauth") == "{}"
    ec.clear_secrets(data, "acc_1")           # nothing left: not an error


def test_read_oauth_is_a_dict_or_nothing(data):
    assert ec.read_oauth(data, "acc_1") == {}
    ec.write_secret(data, "acc_1", "oauth", '{"refresh_token": "RT"}')
    assert ec.read_oauth(data, "acc_1") == {"refresh_token": "RT"}
    ec.write_secret(data, "acc_1", "oauth", '["not", "a", "dict"]')
    assert ec.read_oauth(data, "acc_1") == {}


@posix_only
def test_secret_error_text_has_two_fixed_wordings_and_logs_the_details(data, caplog):
    ec.write_secret(data, "acc_1", "password", "pw")
    ec.secret_path(data, "acc_1", "password").chmod(0o644)
    try:
        ec.read_secret(data, "acc_1", "password")
    except interserver_auth.CredentialFileError as exc:
        unsafe = exc
    with caplog.at_level(logging.WARNING, logger="imagesrv.email_alerts"):
        assert ec.secret_error_text(unsafe) == ("קובץ הסוד של החשבון אינו בטוח (קישור סימבולי, בעלות או "
                                                "הרשאות שאינן 0600) — הפרטים ביומן השרת")
        other = ec.secret_error_text(ValueError("/very/secret/path"))
    assert other == "קובץ הסוד של החשבון לא נקרא — הפרטים ביומן השרת"
    assert "/very/secret/path" not in other
    assert "secret file unreadable: ValueError: /very/secret/path" in caplog.text


# --- email_config: blocked_reason and account_public --------------------------------

def test_a_password_account_without_a_password_is_blocked(data):
    acc = ms_account(auth="password")
    assert "אין סיסמה שמורה" in ec.blocked_reason(acc, data)
    ec.write_secret(data, "acc_1", "password", "pw")
    assert ec.blocked_reason(acc, data) is None


def test_an_oauth_account_without_a_refresh_token_is_blocked(data):
    assert ec.blocked_reason(ms_account(), data) == "החשבון אינו מחובר — לחצו \"התחבר\" ואשרו בדפדפן"
    ec.write_secret(data, "acc_1", "oauth", '{"client_secret": "CS"}')
    assert "אינו מחובר" in ec.blocked_reason(ms_account(), data)
    ec.write_secret(data, "acc_1", "oauth", '{"refresh_token": "RT"}')
    assert ec.blocked_reason(ms_account(), data) is None


def test_an_account_without_authentication_is_never_blocked(data):
    assert ec.blocked_reason(ms_account(auth="none"), data) is None
    assert ec.blocked_reason({"id": "acc_1"}, data) is None


@posix_only
def test_an_unreadable_secret_blocks_with_the_fixed_text(data):
    ec.write_secret(data, "acc_1", "password", "pw")
    ec.secret_path(data, "acc_1", "password").chmod(0o644)
    assert "אינו בטוח" in ec.blocked_reason(ms_account(auth="password"), data)


def test_account_public_has_no_secret_and_does_not_touch_the_input(data):
    ec.write_secret(data, "acc_1", "password", "TOP-SECRET-PW")
    ec.write_secret(data, "acc_1", "oauth", '{"refresh_token": "TOP-SECRET-RT", "client_secret": "TOP-SECRET-CS"}')
    acc = ms_account()
    before = dict(acc)
    out = ec.account_public(acc, data)
    assert acc == before
    assert out["password_set"] is True and out["oauth_connected"] is True
    assert out["oauth_client_secret_set"] is True and out["secret_error"] is None and out["blocked"] is None
    assert "TOP-SECRET" not in json.dumps(out)
    assert out["id"] == "acc_1" and out["host"] == "smtp.office365.com"


def test_account_public_of_an_account_with_nothing_stored(data):
    out = ec.account_public(ms_account(), data)
    assert out["password_set"] is False and out["oauth_connected"] is False
    assert out["oauth_client_secret_set"] is False and out["secret_error"] is None
    assert "אינו מחובר" in out["blocked"]


def test_account_public_without_a_data_dir_asks_nothing():
    out = ec.account_public(ms_account(), None)
    assert out["password_set"] is False and out["oauth_connected"] is False
    assert out["oauth_client_secret_set"] is False and out["secret_error"] is None and out["blocked"] is None
    assert ec.account_public(ms_account(), "")["blocked"] is None


def test_account_public_tells_a_client_secret_from_a_token(data):
    ec.write_secret(data, "acc_1", "oauth", '{"client_secret": "CS"}')
    out = ec.account_public(ms_account(), data)
    assert out["oauth_connected"] is False and out["oauth_client_secret_set"] is True


@posix_only
def test_account_public_reports_an_unreadable_secret_without_secrets(data):
    ec.write_secret(data, "acc_1", "password", "pw")
    ec.secret_path(data, "acc_1", "password").chmod(0o644)
    out = ec.account_public(ms_account(), data)
    assert out["password_set"] is False and out["oauth_connected"] is False
    assert "אינו בטוח" in out["secret_error"]


# --- email_config: clean_addr, direct_send_host, valid_tenant, new_id ---------------

@pytest.mark.parametrize("addr", ["a@b.c", "nadav@college.ac.il", "a.b+c@x-y.example.org", "a!#$%&*/=?^_`{|}~-@x.yy",
                                  "  spaced@x.yy  "])
def test_clean_addr_takes_a_good_address_and_strips(addr):
    assert ec.clean_addr(addr, "x") == addr.strip()


@pytest.mark.parametrize("addr", ["", "a", "a@b", "@b.c", "a@.c", "a@b..c", "a b@c.d", "a@b c.d", "a@@b.c",
                                  "a@b.c.", "a(b)@c.d", "a@b_c.d", "é@b.c"])
def test_clean_addr_refuses_a_bad_address_and_names_it(addr):
    with pytest.raises(ec.ConfigError, match="כתובת מייל לא תקינה") as exc:
        ec.clean_addr(addr, "נמען")
    assert str(exc.value).startswith("נמען: ") and repr(addr.strip()) in str(exc.value)


def test_clean_addr_length_boundary():
    ok = "a" * 240 + "@b.cc"
    assert len(ok) == 245
    ok = "a" * 249 + "@b.cc"
    assert len(ok) == 254 and ec.clean_addr(ok, "x") == ok
    with pytest.raises(ec.ConfigError, match="ארוך מדי"):
        ec.clean_addr("a" + ok, "x")


@pytest.mark.parametrize("value", [None, 5, ["a@b.c"], b"a@b.c"])
def test_clean_addr_wants_text(value):
    with pytest.raises(ec.ConfigError, match="נדרש טקסט"):
        ec.clean_addr(value, "x")


@pytest.mark.parametrize("ch", ["\x00", "\x09", "\x0a", "\x1f", "\x7f"])
def test_a_control_character_inside_is_refused(ch):
    with pytest.raises(ec.ConfigError, match="תווי בקרה"):
        ec.clean_addr(f"a{ch}b@c.dd", "x")


def test_direct_send_host():
    assert ec.direct_send_host("a@college.ac.il") == "college-ac-il.mail.protection.outlook.com"
    assert ec.direct_send_host("a@College.AC.il") == "college-ac-il.mail.protection.outlook.com"
    assert ec.direct_send_host("a@b@x.y") == "x-y.mail.protection.outlook.com"
    assert ec.direct_send_host("no-at-sign") == ""
    assert ec.direct_send_host("") == ""
    assert ec.direct_send_host("a@") == ""


@pytest.mark.parametrize("tenant", ["organizations", "common", "consumers", "college.ac.il", "a-b.c",
                                    "0123abcd-4567-89ab-cdef-0123456789AB"])
def test_a_good_tenant(tenant):
    assert ec.valid_tenant(tenant) is True


@pytest.mark.parametrize("tenant", ["", "college", "Organizations", "a b.c", "a/b.c", "a.b/c", "x..y",
                                    "0123abcd-4567-89ab-cdef-0123456789a", "0123abcd-4567-89ab-cdef-0123456789abc",
                                    "0123abcg-4567-89ab-cdef-0123456789ab", None, 5, b"common"])
def test_a_bad_tenant(tenant):
    assert ec.valid_tenant(tenant) is False


def test_the_tenant_aliases():
    assert ec.TENANT_ALIASES == ("organizations", "common", "consumers")


def test_new_id_is_the_prefix_and_eight_hex_digits():
    ids = {ec.new_id("acc") for _ in range(20)}
    assert len(ids) == 20
    assert all(re.fullmatch(r"acc_[0-9a-f]{8}", i) for i in ids)
    assert re.fullmatch(r"rule_[0-9a-f]{8}", ec.new_id("rule"))


# --- email_config.merge_account -----------------------------------------------------

def merge(current=None, body=None, present=False):
    return ec.merge_account(current, {} if body is None else body, present)


CUSTOM = {"id": "acc_x", "name": "n", "provider": "custom", "host": "smtp.x.test", "port": 587,
          "security": "starttls", "auth": "password", "username": "u", "from_addr": "a@x.test",
          "oauth_client_id": "", "oauth_tenant": "organizations"}
OAUTH = {"id": "acc_o", "name": "o", "provider": "office365", "host": "smtp.office365.com", "port": 587,
         "security": "starttls", "auth": "oauth", "username": "u@x.test", "from_addr": "a@x.test",
         "oauth_client_id": "cid", "oauth_tenant": "organizations"}


def test_a_new_account_starts_from_the_documented_defaults():
    acc, password, secret, clear = merge()
    assert re.fullmatch(r"acc_[0-9a-f]{8}", acc.pop("id"))
    assert acc == {"name": "", "provider": "custom", "host": "", "port": 587, "security": "starttls",
                   "auth": "none", "username": "", "from_addr": "", "oauth_client_id": "",
                   "oauth_tenant": "organizations"}
    assert (password, secret, clear) == (None, None, False)


def test_merge_never_edits_the_current_account():
    before = json.loads(json.dumps(CUSTOM))
    acc, *_ = merge(CUSTOM, {"name": "changed", "host": "other.test"})
    assert CUSTOM == before and acc is not CUSTOM and acc["name"] == "changed"


@pytest.mark.parametrize("body", [None, [], "x", 5])
def test_the_body_must_be_an_object(body):
    with pytest.raises(ec.ConfigError, match="אובייקט"):
        ec.merge_account(None, body, False)


PRESETS = [
    ("office365", {"host": "smtp.office365.com", "port": 587, "security": "starttls", "auth": "oauth"}),
    ("o365_direct", {"host": "", "port": 25, "security": "starttls", "auth": "none"}),
    ("relay", {"host": "", "port": 25, "security": "none", "auth": "none"}),
    ("gmail", {"host": "smtp.gmail.com", "port": 587, "security": "starttls", "auth": "oauth"}),
    ("custom", {"host": "", "port": 587, "security": "starttls", "auth": "none"}),
]


@pytest.mark.parametrize("provider,expected", PRESETS)
def test_a_provider_fills_host_port_security_and_the_first_auth(provider, expected):
    acc, *_ = merge(None, {"provider": provider})
    assert {k: acc[k] for k in expected} == expected and acc["provider"] == provider


def test_the_provider_table_is_exactly_this():
    assert ec.PROVIDERS == {
        "office365": {"host": "smtp.office365.com", "port": 587, "security": "starttls",
                      "auth": ("oauth", "password"), "oauth": "microsoft"},
        "o365_direct": {"host": None, "port": 25, "security": "starttls", "auth": ("none",)},
        "relay": {"host": None, "port": 25, "security": "none", "auth": ("none",)},
        "gmail": {"host": "smtp.gmail.com", "port": 587, "security": "starttls",
                  "auth": ("oauth", "password"), "oauth": "google"},
        "custom": {"host": None, "port": 587, "security": "starttls", "auth": ("none", "password")}}
    assert ec.RETARGET == ("provider", "host", "port", "security", "auth", "username",
                           "oauth_client_id", "oauth_tenant")


def test_an_unknown_provider_is_refused():
    with pytest.raises(ec.ConfigError, match="ספק לא מוכר") as exc:
        merge(None, {"provider": "yahoo"})
    assert "'yahoo'" in str(exc.value)


def test_a_provider_without_a_host_keeps_the_host_only_when_the_provider_did_not_change():
    same, *_ = merge(CUSTOM, {"provider": "custom"})
    assert same["host"] == "smtp.x.test"
    changed, *_ = merge(CUSTOM, {"provider": "relay"})
    assert changed["host"] == ""
    fixed, *_ = merge(CUSTOM, {"provider": "gmail"})
    assert fixed["host"] == "smtp.gmail.com"


def test_naming_the_same_provider_resets_port_and_security_to_the_preset():
    acc, *_ = merge(dict(CUSTOM, port=2525, security="tls"), {"provider": "custom", "auth": "password"})
    assert (acc["port"], acc["security"]) == (587, "starttls")


def test_a_provider_without_authentication_forgets_the_username():
    acc, *_ = merge(dict(CUSTOM, username="u"), {"provider": "relay"})
    assert acc["username"] == ""
    keeps, *_ = merge(dict(CUSTOM, username="u"), {"provider": "gmail"})
    assert keeps["username"] == "u"


def test_the_fields_are_applied_in_order_so_a_later_one_wins():
    acc, *_ = merge(None, {"provider": "relay", "port": 2525, "security": "starttls", "host": "mx.x.test"})
    assert (acc["port"], acc["security"], acc["host"]) == (2525, "starttls", "mx.x.test")


def test_name_is_stripped_and_capped_at_80():
    acc, *_ = merge(None, {"name": "  office  "})
    assert acc["name"] == "office"
    assert merge(None, {"name": "n" * 80})[0]["name"] == "n" * 80
    with pytest.raises(ec.ConfigError, match="שם: ארוך מדי"):
        merge(None, {"name": "n" * 81})
    with pytest.raises(ec.ConfigError, match="נדרש טקסט"):
        merge(None, {"name": 5})


def test_host_rules():
    assert merge(None, {"host": " mx.x.test "})[0]["host"] == "mx.x.test"
    assert merge(CUSTOM, {"host": ""})[0]["host"] == ""
    assert merge(None, {"host": "h" * 253})[0]["host"] == "h" * 253
    for bad in ("h" * 254, "a b", "a_b.test", "a/b", "é.test"):
        with pytest.raises(ec.ConfigError, match="מארח"):
            merge(None, {"host": bad})


@pytest.mark.parametrize("port", [1, 25, 65535])
def test_a_good_port(port):
    assert merge(None, {"port": port})[0]["port"] == port


@pytest.mark.parametrize("port", [0, -1, 65536, True, False, "587", 587.0, None])
def test_a_bad_port(port):
    with pytest.raises(ec.ConfigError, match="פורט"):
        merge(None, {"port": port})


def test_security_and_auth_are_closed_lists():
    assert ec.SECURITY == ("starttls", "tls", "none") and ec.AUTH == ("none", "password", "oauth")
    for value in ec.SECURITY:
        assert merge(None, {"security": value})[0]["security"] == value
    with pytest.raises(ec.ConfigError, match="הצפנה"):
        merge(None, {"security": "ssl"})
    with pytest.raises(ec.ConfigError, match="אימות: אחד מ-none, password, oauth"):
        merge(None, {"auth": "basic"})


def test_username_and_client_id_are_stripped_and_capped_at_256():
    acc, *_ = merge(OAUTH, {"username": "  v@x.test ", "oauth_client_id": " c2 "})
    assert (acc["username"], acc["oauth_client_id"]) == ("v@x.test", "c2")
    assert merge(OAUTH, {"username": "u" * 256})[0]["username"] == "u" * 256
    with pytest.raises(ec.ConfigError, match="שם משתמש"):
        merge(OAUTH, {"username": "u" * 257})
    with pytest.raises(ec.ConfigError, match="מזהה אפליקציה"):
        merge(OAUTH, {"oauth_client_id": "c" * 257})


def test_tenant_rules():
    assert merge(OAUTH, {"oauth_tenant": ""})[0]["oauth_tenant"] == "organizations"
    assert merge(OAUTH, {"oauth_tenant": "  common "})[0]["oauth_tenant"] == "common"
    assert merge(OAUTH, {"oauth_tenant": "college.ac.il"})[0]["oauth_tenant"] == "college.ac.il"
    with pytest.raises(ec.ConfigError, match="tenant"):
        merge(OAUTH, {"oauth_tenant": "college"})
    with pytest.raises(ec.ConfigError, match="tenant"):
        merge(OAUTH, {"oauth_tenant": 5})


def test_from_addr_rules():
    assert merge(None, {"from_addr": " a@x.yy "})[0]["from_addr"] == "a@x.yy"
    assert merge(CUSTOM, {"from_addr": ""})[0]["from_addr"] == ""
    assert merge(CUSTOM, {"from_addr": None})[0]["from_addr"] == ""
    with pytest.raises(ec.ConfigError, match="כתובת השולח"):
        merge(None, {"from_addr": "nope"})


def test_direct_send_derives_the_host_from_the_sender():
    acc, *_ = merge(None, {"provider": "o365_direct", "from_addr": "alerts@college.ac.il"})
    assert acc["host"] == "college-ac-il.mail.protection.outlook.com"
    acc, *_ = merge(None, {"provider": "o365_direct"})
    assert acc["host"] == ""
    by_provider, *_ = merge(dict(CUSTOM, from_addr="a@x.ac.il"), {"provider": "o365_direct"})
    assert by_provider["host"] == "x-ac-il.mail.protection.outlook.com"


def test_direct_send_does_not_override_an_explicit_host_or_run_on_unrelated_edits():
    keep, *_ = merge(None, {"provider": "o365_direct", "from_addr": "a@x.ac.il", "host": "mx.x.test"})
    assert keep["host"] == "mx.x.test"
    direct = {"id": "acc_d", "name": "", "provider": "o365_direct", "host": "custom-host.test", "port": 25,
              "security": "starttls", "auth": "none", "username": "", "from_addr": "a@x.ac.il",
              "oauth_client_id": "", "oauth_tenant": "organizations"}
    assert merge(direct, {"name": "renamed"})[0]["host"] == "custom-host.test"
    assert merge(direct, {"from_addr": "b@y.ac.il"})[0]["host"] == "y-ac-il.mail.protection.outlook.com"
    other, *_ = merge(dict(CUSTOM), {"from_addr": "b@y.ac.il"})
    assert other["host"] == "smtp.x.test"


def test_a_password_is_returned_and_checked():
    acc, password, secret, clear = merge(CUSTOM, {"password": "pw"})
    assert (password, secret) == ("pw", None) and "password" not in acc
    assert merge(CUSTOM, {"password": ""})[1] is None
    assert merge(CUSTOM, {"password": "p" * 1024})[1] == "p" * 1024
    for bad in ("p" * 1025, 5, ["x"], "a\x00b", "a\nb", "a\x7fb"):
        with pytest.raises(ec.ConfigError, match="סיסמה: עד 1024"):
            merge(CUSTOM, {"password": bad})


def test_a_client_secret_is_returned_and_checked():
    acc, password, secret, clear = merge(OAUTH, {"oauth_client_secret": "cs"})
    assert (password, secret) == (None, "cs") and "oauth_client_secret" not in acc
    assert merge(OAUTH, {"oauth_client_secret": ""})[2] is None
    assert merge(OAUTH, {"oauth_client_secret": "s" * 512})[2] == "s" * 512
    for bad in ("s" * 513, 5, "a\x00b", "a\tb"):
        with pytest.raises(ec.ConfigError, match="client secret: עד 512"):
            merge(OAUTH, {"oauth_client_secret": bad})


def test_the_provider_decides_which_authentication_is_allowed():
    with pytest.raises(ec.ConfigError, match="אינו תומך באימות 'password'") as exc:
        merge(None, {"provider": "relay", "auth": "password", "security": "starttls"})
    assert "מותר: none" in str(exc.value)
    with pytest.raises(ec.ConfigError, match="אינו תומך באימות 'none'") as exc:
        merge(None, {"provider": "gmail", "auth": "none"})
    assert "מותר: oauth, password" in str(exc.value)


def test_no_authentication_means_no_username():
    with pytest.raises(ec.ConfigError, match="בלי שם משתמש"):
        merge(None, {"provider": "relay", "username": "u"})
    assert merge(None, {"provider": "relay"})[0]["username"] == ""


def test_authentication_over_a_clear_connection_is_refused():
    with pytest.raises(ec.ConfigError, match="בלי הצפנה אין אימות"):
        merge(CUSTOM, {"security": "none"})
    with pytest.raises(ec.ConfigError, match="בלי הצפנה אין אימות"):
        merge(OAUTH, {"security": "none"})
    assert merge(None, {"provider": "relay"})[0]["security"] == "none"      # no auth: allowed


def test_a_password_is_only_for_a_password_account_and_a_client_secret_only_for_oauth():
    with pytest.raises(ec.ConfigError, match="סיסמה נשמרת רק בחשבון עם אימות בסיסמה"):
        merge(OAUTH, {"password": "pw"})
    with pytest.raises(ec.ConfigError, match="client secret נשמר רק"):
        merge(CUSTOM, {"oauth_client_secret": "cs"})
    with pytest.raises(ec.ConfigError, match="סיסמה נשמרת רק"):
        merge(None, {"password": "pw"})


RETARGETS = [
    (CUSTOM, {"provider": "gmail"}), (CUSTOM, {"host": "other.test"}), (CUSTOM, {"port": 2525}),
    (CUSTOM, {"security": "tls"}), (CUSTOM, {"username": "v"}),
    (OAUTH, {"auth": "password"}), (OAUTH, {"oauth_client_id": "c2"}), (OAUTH, {"oauth_tenant": "common"}),
]


@pytest.mark.parametrize("current,body", RETARGETS)
def test_a_new_target_clears_the_secrets_only_when_there_are_some(current, body):
    assert merge(current, body, True)[3] is True
    assert merge(current, body, False)[3] is False


@pytest.mark.parametrize("current,body", [(CUSTOM, {"name": "z"}), (CUSTOM, {"from_addr": "b@x.test"}),
                                          (CUSTOM, {}), (CUSTOM, {"host": "smtp.x.test", "port": 587})])
def test_an_edit_that_keeps_the_target_keeps_the_secrets(current, body):
    assert merge(current, body, True)[3] is False


def test_a_new_account_has_nothing_to_clear():
    assert merge(None, {"provider": "gmail"}, True)[3] is False


@pytest.mark.parametrize("flag,expected", [(True, True), (False, False), ("true", False), (1, False), (None, False)])
def test_clear_secrets_must_be_exactly_true(flag, expected):
    assert merge(CUSTOM, {"clear_secrets": flag}, False)[3] is expected


# --- email_config: recipients and rules ---------------------------------------------

DOC = {"accounts": [{"id": "acc_1"}, {"id": "acc_2"}], "rules": []}


def rule_of(body, current=None, doc=None):
    return ec.merge_rule(current, body, doc or DOC)


def test_a_new_rule_starts_from_the_defaults():
    r = rule_of({})
    assert re.fullmatch(r"rule_[0-9a-f]{8}", r.pop("id"))
    assert r == {"name": "", "enabled": True, "account_id": "acc_1", "categories": list(ec.CATEGORIES),
                 "min_severity": "warn", "recipients": []}


def test_a_rule_needs_a_sending_account():
    with pytest.raises(ec.ConfigError, match="חייב להיות חשבון שליחה"):
        rule_of({}, doc={"accounts": [], "rules": []})


@pytest.mark.parametrize("body", [None, [], "x"])
def test_a_rule_body_must_be_an_object(body):
    with pytest.raises(ec.ConfigError, match="אובייקט"):
        rule_of(body)


def test_merge_rule_never_edits_the_current_rule():
    current = {"id": "r1", "name": "n", "enabled": True, "account_id": "acc_1", "categories": ["disks"],
               "min_severity": "info", "recipients": [{"address": "a@x.yy", "lang": "he"}]}
    before = json.loads(json.dumps(current))
    out = rule_of({"name": "z", "recipients": []}, current)
    assert current == before and out["name"] == "z" and out["recipients"] == [] and out["id"] == "r1"


def test_rule_fields():
    assert rule_of({"name": " x "})["name"] == "x"
    assert rule_of({"name": "n" * 80})["name"] == "n" * 80
    with pytest.raises(ec.ConfigError, match="שם הכלל"):
        rule_of({"name": "n" * 81})
    assert rule_of({"enabled": False})["enabled"] is False
    for bad in (1, 0, "true", None):
        with pytest.raises(ec.ConfigError, match="enabled"):
            rule_of({"enabled": bad})
    assert rule_of({"account_id": "acc_2"})["account_id"] == "acc_2"
    with pytest.raises(ec.ConfigError, match="חשבון שליחה לא קיים") as exc:
        rule_of({"account_id": "acc_9"})
    assert "'acc_9'" in str(exc.value)


def test_rule_categories_are_validated_deduped_and_put_in_screen_order():
    assert rule_of({"categories": ["peers", "cloning", "peers"]})["categories"] == ["cloning", "peers"]
    for bad in ([], "disks", ["nope"], ["disks", "nope"], None, {"disks": 1}):
        with pytest.raises(ec.ConfigError, match="קטגוריות"):
            rule_of({"categories": bad})


def test_rule_severity():
    for level in ec.SEVERITIES:
        assert rule_of({"min_severity": level})["min_severity"] == level
    with pytest.raises(ec.ConfigError, match="רמת חומרה: אחת מ-info, warn, err"):
        rule_of({"min_severity": "debug"})


def test_a_rule_whose_account_vanished_is_refused():
    current = {"id": "r1", "name": "", "enabled": True, "account_id": "acc_gone", "categories": ["disks"],
               "min_severity": "warn", "recipients": []}
    with pytest.raises(ec.ConfigError, match="חייב להיות חשבון שליחה"):
        rule_of({}, current)


def test_recipients_accept_strings_and_objects_and_default_the_language():
    out = rule_of({"recipients": ["a@x.yy", {"address": "b@x.yy"}, {"address": "c@x.yy", "lang": "en"},
                                  {"address": "d@x.yy", "lang": ""}]})["recipients"]
    default = email_text.DEFAULT_LANGUAGE
    assert out == [{"address": "a@x.yy", "lang": default}, {"address": "b@x.yy", "lang": default},
                   {"address": "c@x.yy", "lang": "en"}, {"address": "d@x.yy", "lang": default}]


def test_recipients_are_deduped_case_insensitively_and_the_first_one_wins():
    out = rule_of({"recipients": [{"address": "A@X.yy", "lang": "en"}, {"address": "a@x.yy", "lang": "he"},
                                  "b@x.yy"]})["recipients"]
    assert out == [{"address": "A@X.yy", "lang": "en"}, {"address": "b@x.yy", "lang": email_text.DEFAULT_LANGUAGE}]


def test_recipients_limit_is_twenty():
    twenty = [f"u{i}@x.yy" for i in range(20)]
    assert len(rule_of({"recipients": twenty})["recipients"]) == 20
    with pytest.raises(ec.ConfigError, match="עד 20"):
        rule_of({"recipients": twenty + ["u20@x.yy"]})
    assert ec.MAX_RECIPIENTS == 20


@pytest.mark.parametrize("bad", ["a@x.yy", None, {"address": "a@x.yy"}, 5])
def test_recipients_must_be_a_list(bad):
    with pytest.raises(ec.ConfigError, match="נמענים: רשימה"):
        rule_of({"recipients": bad})


def test_a_recipient_must_be_text_or_an_object_with_a_good_address_and_language():
    with pytest.raises(ec.ConfigError, match="נמען: \\{address, lang\\}"):
        rule_of({"recipients": [5]})
    with pytest.raises(ec.ConfigError, match="נמען: "):
        rule_of({"recipients": [{"lang": "he"}]})
    with pytest.raises(ec.ConfigError, match="נמען: כתובת מייל לא תקינה"):
        rule_of({"recipients": ["nope"]})
    with pytest.raises(ec.ConfigError, match="שפה: אחת מ-") as exc:
        rule_of({"recipients": [{"address": "a@x.yy", "lang": "xx"}]})
    for lang in email_text.LANGUAGES:
        assert lang in str(exc.value)


# --- email_config.add_recipient -----------------------------------------------------

def test_the_first_recipient_creates_the_default_rule():
    doc = {"accounts": [{"id": "acc_1"}], "rules": []}
    created, was_created = ec.add_recipient(doc, "a@x.yy", "en")
    assert was_created is True and doc["rules"] == [created]
    assert created["name"] == "ברירת מחדל" and created["enabled"] is True
    assert created["account_id"] == "acc_1" and created["categories"] == list(ec.CATEGORIES)
    assert created["min_severity"] == "warn"
    assert created["recipients"] == [{"address": "a@x.yy", "lang": "en"}]


def test_the_next_recipient_joins_the_first_rule():
    doc = {"accounts": [{"id": "acc_1"}], "rules": []}
    ec.add_recipient(doc, "a@x.yy", "en")
    second_rule = {"id": "r2", "name": "", "enabled": True, "account_id": "acc_1", "categories": ["disks"],
                   "min_severity": "err", "recipients": []}
    doc["rules"].append(second_rule)
    updated, was_created = ec.add_recipient(doc, "b@x.yy", "en")
    assert was_created is False and doc["rules"][0] is updated and doc["rules"][1] is second_rule
    assert updated["recipients"] == [{"address": "a@x.yy", "lang": "en"}, {"address": "b@x.yy", "lang": "en"}]
    again, _ = ec.add_recipient(doc, "B@X.yy", "en")
    assert len(again["recipients"]) == 2


def test_a_bad_address_changes_nothing():
    doc = {"accounts": [{"id": "acc_1"}], "rules": []}
    with pytest.raises(ec.ConfigError):
        ec.add_recipient(doc, "nope", "he")
    assert doc["rules"] == []


# --- email_config: severity, matching, warnings -------------------------------------

def test_the_kind_tables():
    assert ec.KINDS == ("update_available", "update_installed", "update_failed", "server_started",
                        "auto_reboot", "round_failed", "disk_red", "low_space", "peer")
    assert ec.KIND_SEVERITY == {"update_available": "info", "update_installed": "info",
                                "update_failed": "err", "server_started": "warn", "auto_reboot": "info",
                                "round_failed": "err", "disk_red": "err", "low_space": "warn", "peer": "err"}
    assert ec.CATEGORIES == {"cloning": ("round_failed",), "disks": ("disk_red",),
                             "updates": ("update_available", "update_installed", "update_failed"),
                             "system": ("server_started", "auto_reboot", "low_space"), "peers": ("peer",)}
    assert ec.KIND_CATEGORY["low_space"] == "system" and ec.KIND_CATEGORY["update_failed"] == "updates"
    assert ec.KIND_CATEGORY["peer"] == "peers" and len(ec.KIND_CATEGORY) == len(ec.KINDS)
    assert (ec.MAX_RULES, ec.MAX_ACCOUNTS) == (20, 5)


@pytest.mark.parametrize("kind,minimum,expected", [
    ("update_available", "info", True), ("update_available", "warn", False), ("update_available", "err", False),
    ("server_started", "info", True), ("server_started", "warn", True), ("server_started", "err", False),
    ("peer", "info", True), ("peer", "warn", True), ("peer", "err", True),
    ("never_heard_of_it", "err", True),             # unknown kind: treated as an error
    ("update_available", "never", True),            # unknown minimum: the lowest
])
def test_severity_passes(kind, minimum, expected):
    assert ec.severity_passes(kind, minimum) is expected


def rule_for(**over):
    r = {"id": "r1", "enabled": True, "account_id": "acc_1", "categories": ["disks"], "min_severity": "warn"}
    r.update(over)
    return r


MATCH_DOC = {"accounts": [{"id": "acc_1"}], "rules": []}


def matching(rules, kind="disk_red"):
    return ec.matching_rules(dict(MATCH_DOC, rules=rules), kind)


def test_a_rule_matches_when_enabled_in_category_severe_enough_and_with_an_account():
    r = rule_for()
    assert matching([r]) == [r]


@pytest.mark.parametrize("over", [{"enabled": False}, {"categories": ["cloning"]}, {"categories": []},
                                  {"account_id": "gone"}, {"account_id": ""}, {"min_severity": "err"}])
def test_a_rule_that_misses_one_condition_does_not_match(over):
    base = rule_for(categories=["system"])
    assert matching([base], "low_space") == [base]
    assert matching([dict(base, **over)], "low_space") == []


def test_matching_with_the_missing_keys_of_an_old_rule():
    assert matching([{"id": "r1", "account_id": "acc_1", "categories": ["disks"]}]) == []     # no "enabled"
    no_cat = {"id": "r1", "enabled": True, "account_id": "acc_1"}
    assert matching([no_cat]) == []
    default_warn = {"id": "r1", "enabled": True, "account_id": "acc_1", "categories": ["system"]}
    assert matching([default_warn], "low_space") == [default_warn]            # warn is the default minimum
    assert matching([default_warn], "update_available") == []
    no_account = {"id": "r1", "enabled": True, "categories": ["disks"]}
    assert matching([no_account]) == []


def test_matching_keeps_only_the_rules_of_the_event():
    a, b = rule_for(id="a"), rule_for(id="b", categories=["system"])
    assert matching([a, b], "disk_red") == [a]
    assert matching([a, b], "low_space") == [b]
    assert matching([a, b], "no_such_kind") == []


def test_warnings_for_direct_send_name_the_outside_recipients():
    doc = {"accounts": [{"id": "acc_1", "provider": "o365_direct", "from_addr": "alerts@College.AC.il"}],
           "rules": [{"account_id": "acc_1", "recipients": [{"address": "in@college.ac.il"},
                                                            {"address": "out@gmail.com"},
                                                            {"address": "other@x.yy"}]}]}
    assert ec.warnings(doc) == ["Direct Send מעביר רק לנמענים בדומיין college.ac.il — לא יגיע אל: "
                                "out@gmail.com, other@x.yy"]


def test_no_warning_when_everyone_is_inside_or_it_is_not_direct_send():
    inside = {"accounts": [{"id": "a", "provider": "o365_direct", "from_addr": "x@college.ac.il"}],
              "rules": [{"account_id": "a", "recipients": [{"address": "Y@COLLEGE.ac.il"}]}]}
    assert ec.warnings(inside) == []
    relay = {"accounts": [{"id": "a", "provider": "relay", "from_addr": "x@college.ac.il"}],
             "rules": [{"account_id": "a", "recipients": [{"address": "y@gmail.com"}]}]}
    assert ec.warnings(relay) == []
    no_sender = {"accounts": [{"id": "a", "provider": "o365_direct", "from_addr": ""}],
                 "rules": [{"account_id": "a", "recipients": [{"address": "y@gmail.com"}]}]}
    assert ec.warnings(no_sender) == []
    no_account = {"accounts": [], "rules": [{"account_id": "a", "recipients": [{"address": "y@gmail.com"}]}]}
    assert ec.warnings(no_account) == []
    assert ec.warnings({"accounts": [], "rules": []}) == []


def test_each_rule_gets_its_own_warning():
    acc = {"id": "a", "provider": "o365_direct", "from_addr": "x@c.il"}
    doc = {"accounts": [acc], "rules": [{"account_id": "a", "recipients": [{"address": "p@q.rr"}]},
                                        {"account_id": "a", "recipients": [{"address": "s@c.il"}]},
                                        {"account_id": "a", "recipients": [{"address": "t@u.vv"}]}]}
    out = ec.warnings(doc)
    assert len(out) == 2 and out[0].endswith("p@q.rr") and out[1].endswith("t@u.vv")


def test_the_domain_of_the_sender_is_what_follows_the_last_at_sign():
    doc = {"accounts": [{"id": "a", "provider": "o365_direct", "from_addr": "odd@x@College.ac.il"}],
           "rules": [{"account_id": "a", "recipients": [{"address": "in@college.ac.il"},
                                                        {"address": "o@gmail.com"}]}]}
    assert ec.warnings(doc) == ["Direct Send מעביר רק לנמענים בדומיין college.ac.il — לא יגיע אל: o@gmail.com"]
