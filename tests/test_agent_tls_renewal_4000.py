"""#4000: חידוש תעודת ערוץ הסוכן נרשם ביומן, ותוקף ה-CA מופיע בבריאות.

עד כה חידוש שנכשל נכתב רק ל-logging: המפעיל ראה אותו כשהעלה פג והמחשבים הפסיקו להתחבר.
כאן אין רשת ואין שרת: ה-CA והעלה אמיתיים (`ensure_identity` על תיקייה זמנית), ההקשר של ה-TLS
(`ssl.SSLContext`) מזויף בגבול המערכת, והזמן מוזרק.
"""

from __future__ import annotations

import datetime as dt
import ssl

import pytest

pytest.importorskip("cryptography")

from server.agent import tls
from server.console.journal_he import EVENTS_HE, severity

T0 = dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc)


def days(n: int) -> dt.datetime:
    return T0 + dt.timedelta(days=n)


class FakeContext:
    """מה ש-`renew_and_reload` מבקש מההקשר של uvicorn: לטעון עלה ומפתח."""

    def __init__(self, error: Exception | None = None):
        self.loaded: list[tuple[str, str]] = []
        self.error = error

    def load_cert_chain(self, cert, key):
        if self.error is not None:
            raise self.error
        self.loaded.append((str(cert), str(key)))


@pytest.fixture
def site(tmp_path):
    tls.ensure_identity(tmp_path, now=T0)
    return tmp_path


def run(site, contexts, last_error=None, *, at):
    rows: list[tuple[str, str]] = []
    result = tls.renew_and_reload(site, contexts, lambda event, detail: rows.append((event, detail)),
                                  last_error, now=at)
    return result, rows


# --- חידוש ---------------------------------------------------------------------------------


def test_a_leaf_that_is_not_due_is_loaded_and_nothing_is_recorded(site):
    ctx = FakeContext()
    error, rows = run(site, [ctx], at=days(10))
    assert error is None and rows == []
    assert len(ctx.loaded) == 1


def test_a_renewed_leaf_is_loaded_and_recorded_with_its_name_and_new_end(site):
    ctx = FakeContext()
    name = tls.ensure_identity(site, now=T0)[0].name
    error, rows = run(site, [ctx], at=days(70))
    assert error is None and len(ctx.loaded) == 1
    [(event, detail)] = rows
    assert event == "agent_tls_renewed"
    assert f"name={name}" in detail and f"not_after={days(70 + tls.LEAF_DAYS):%Y-%m-%d}" in detail


def test_an_expired_ca_is_recorded_as_a_failed_renewal_and_nothing_is_loaded(site):
    ctx = FakeContext()
    error, rows = run(site, [ctx], at=days(tls.CA_DAYS + 5))
    assert error and "AgentTLSError" in error
    assert [event for event, _ in rows] == ["agent_tls_renew_failed"]
    assert "CA" in rows[0][1] and ctx.loaded == []


def test_a_context_that_cannot_load_the_new_leaf_is_a_failed_renewal(site):
    bad = FakeContext(ssl.SSLError("key values mismatch"))
    error, rows = run(site, [bad], at=days(70))
    assert error and "key values mismatch" in error
    assert [event for event, _ in rows] == ["agent_tls_renew_failed"]
    assert "key values mismatch" in rows[0][1]


def test_the_same_failure_every_hour_is_recorded_once(site):
    first, rows1 = run(site, [], at=days(tls.CA_DAYS + 5))
    again, rows2 = run(site, [], first, at=days(tls.CA_DAYS + 5))
    assert len(rows1) == 1 and rows2 == [] and again == first


def test_a_different_failure_is_recorded_again(site):
    first, _ = run(site, [FakeContext(ssl.SSLError("one"))], at=days(70))
    second, rows = run(site, [FakeContext(ssl.SSLError("two"))], first, at=days(70))
    assert second != first and len(rows) == 1 and "two" in rows[0][1]


def test_a_journal_that_raises_does_not_stop_the_renewal_loop(site):
    def broken(event, detail):
        raise RuntimeError("journal down")

    error = tls.renew_and_reload(site, [], broken, None, now=days(tls.CA_DAYS + 5))
    assert error and "AgentTLSError" in error


def test_the_two_events_have_a_label_and_a_severity():
    assert EVENTS_HE.get("agent_tls_renewed") and severity("agent_tls_renewed") == "ok"
    assert EVENTS_HE.get("agent_tls_renew_failed") and severity("agent_tls_renew_failed") == "warn"


# --- תוקף ה-CA בבריאות -------------------------------------------------------------------------


def test_a_ca_with_years_left_is_green_and_names_its_end(site):
    state, detail = tls.ca_expiry_status(site, now=days(30))
    assert state == "ok" and f"{days(tls.CA_DAYS):%Y-%m-%d}" in detail


def test_a_ca_in_its_last_year_is_orange_and_says_how_many_days(site):
    state, detail = tls.ca_expiry_status(site, now=days(tls.CA_DAYS - 100))
    assert state == "warn" and "100" in detail


def test_the_warning_starts_exactly_one_year_before_the_end(site):
    assert tls.ca_expiry_status(site, now=days(tls.CA_DAYS - 366))[0] == "ok"
    assert tls.ca_expiry_status(site, now=days(tls.CA_DAYS - 364))[0] == "warn"


def test_an_expired_ca_is_red(site):
    state, detail = tls.ca_expiry_status(site, now=days(tls.CA_DAYS + 1))
    assert state == "bad" and "פגה" in detail


def test_a_ca_that_cannot_be_read_is_not_checked_and_not_green(tmp_path):
    state, detail = tls.ca_expiry_status(tmp_path, now=T0)
    assert state == "unknown" and "לא נבדק" in detail


def test_a_ca_file_that_is_not_a_certificate_is_not_checked_and_not_green(site):
    tls._ca_path(site).write_bytes(b"not a certificate")
    assert tls.ca_expiry_status(site, now=T0)[0] == "unknown"


def test_the_health_screen_carries_the_ca_row(tmp_path, images_root, clock):
    pytest.importorskip("fastapi")
    from conftest import TestClient, complete_console_login
    from server.app import create_app
    from server.console import users

    tls.ensure_identity(tmp_path / "data")
    app = create_app(tmp_path / "data", images_root, "http://10.44.12.10:7712", now_fn=clock,
                     health_hooks={"interfaces": lambda: [],
                                   "agent_tls_ca": lambda: tls.ca_expiry_status(
                                       tmp_path / "data", now=days(tls.CA_DAYS - 10))})
    users.create(app.state.ctx.conn, "noc", "admin-pass-123", "admin", by="test", check_policy=False)
    admin = TestClient(app)
    complete_console_login(admin, app.state.ctx.conn, "noc", "admin-pass-123")
    row = {r["id"]: r for r in admin.get("/api/console/health").json()}["agent_tls_ca"]
    assert row["state"] == "warn" and row["label"] == "תעודת ה-CA של ערוץ הסוכן"


def test_server_main_has_no_unused_top_level_import():
    """The renewal loop no longer logs by itself (the journal does): `import logging` left behind is a ruff F401."""
    import ast
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent / "server" / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported = {(a.asname or a.name).split(".")[0] for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert imported - used == set()
