"""#5510: the patterns of `email_config` take a value only when the WHOLE string is one.

`_GUID`, `_DOMAIN`, `_ADDR` and `_HOST` end in `$`, and with `.match` a `$` also matches before a trailing
newline, so `"college.ac.il\\n"` was a valid tenant and `_endpoints` built `.../college.ac.il%0A/oauth2/...`
from it. The console never sends one (`_clean_str` strips first); that strip was an accident of the callers, not a
guard of the patterns, so the tests of `_ADDR` and `_HOST` take it away to see what the patterns do alone.
"""

from __future__ import annotations

import pytest

from server.system import email_config as ec
from server.system import email_oauth as eo

GUID = "0123abcd-4567-89ab-cdef-0123456789ab"


@pytest.mark.parametrize("tenant", ["organizations", "common", "consumers", "college.ac.il", "a-b.c", GUID, GUID.upper()])
def test_a_good_tenant_is_still_taken(tenant):
    assert ec.valid_tenant(tenant) is True


@pytest.mark.parametrize("tail", ["\n", "\n\n", "\r\n", " ", "\t"])
@pytest.mark.parametrize("tenant", ["college.ac.il", GUID])
def test_a_tenant_with_anything_after_it_is_refused(tenant, tail):
    assert ec.valid_tenant(tenant + tail) is False


def test_the_oauth_endpoints_refuse_a_tenant_that_ends_in_a_newline():
    acc = {"provider": "office365", "oauth_client_id": "app-1", "oauth_tenant": "college.ac.il\n"}
    with pytest.raises(eo.OAuthError, match="tenant"):
        eo._endpoints(acc)
    assert "/college.ac.il/" in eo._endpoints(dict(acc, oauth_tenant="college.ac.il"))["token"]


def test_the_console_path_still_strips_before_it_checks():
    acc, *_ = ec.merge_account(None, {"oauth_tenant": " college.ac.il\n"}, False)
    assert acc["oauth_tenant"] == "college.ac.il"


@pytest.fixture
def unstripped(monkeypatch):
    """What the patterns do when the caller did not strip: `_clean_str` hands the value on as it came."""
    monkeypatch.setattr(ec, "_clean_str", lambda value, what, limit=256: value)


@pytest.mark.parametrize("addr", ["a@b.cc", "nadav@college.ac.il", "a.b+c@x-y.example.org"])
def test_a_good_address_is_still_taken(unstripped, addr):
    assert ec.clean_addr(addr, "x") == addr


@pytest.mark.parametrize("tail", ["\n", "\n\n", "\r\n", " "])
def test_an_address_with_anything_after_it_is_refused(unstripped, tail):
    with pytest.raises(ec.ConfigError, match="כתובת מייל לא תקינה"):
        ec.clean_addr("a@b.cc" + tail, "x")


@pytest.mark.parametrize("host", ["mx.x.test", "smtp.office365.com", "a-b.c", "10.0.0.5"])
def test_a_good_host_is_still_taken(unstripped, host):
    assert ec.merge_account(None, {"host": host}, False)[0]["host"] == host


@pytest.mark.parametrize("tail", ["\n", "\n\n", "\r\n", " "])
def test_a_host_with_anything_after_it_is_refused(unstripped, tail):
    with pytest.raises(ec.ConfigError, match="מארח לא תקין"):
        ec.merge_account(None, {"host": "mx.x.test" + tail}, False)


def test_the_console_path_still_strips_an_address_and_a_host():
    assert ec.clean_addr(" a@b.cc\n", "x") == "a@b.cc"
    assert ec.merge_account(None, {"host": " mx.x.test\n"}, False)[0]["host"] == "mx.x.test"
