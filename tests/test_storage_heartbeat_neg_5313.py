"""#5313 -- negative control for `server/interserver/storage_heartbeat.py`.

`test_storage_heartbeat.py` runs two real servers over mTLS and is skipped without pyOpenSSL. These tests run
`beat` as a function: a real database with real `storage_nodes` rows, and only the client replaced. What each pins:

* only a primary (`standalone`) beats; a secondary, and a role that is garbled (fail-closed to `secondary`), do not
  touch a node;
* only enabled nodes, in id order, each with the short timeout; a failing node does not stop the next one;
* the node's answer is a clear `ok: true` or an error on the row -- a missing, non-object or `ok: false` answer is
  "unexpected", not contact; a version is recorded only from a good answer;
* an error text never carries a secret, and an exception with no message is still named by its type.

Equivalent, and not tested: `answer, error = None, None` -> `answer = {"ok": True}`: `answer` is assigned inside the `try`
before it is read, and it is read only when `error` is `None`.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from server import db
from server.interserver import storage_heartbeat, storage_nodes

NODES = {"a": "Haifa", "b": "Eilat", "c": "Acre"}


class Client:
    def __init__(self, answer=None, raises: Exception | None = None):
        self.answer, self.raises, self.entered, self.exited, self.pinged = answer, raises, 0, 0, []

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, *exc):
        self.exited += 1
        return False

    def ping(self, token):
        self.pinged.append(token)
        if self.raises:
            raise self.raises
        return self.answer


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "x.db")
    for nid, label in NODES.items():
        c.execute("INSERT INTO storage_nodes (id, label, base_url, credential_ref, enrolled_at) VALUES (?,?,?,?,?)",
                  (nid, label, f"https://{nid}:7700", "ref", db.now_iso()))
    c.commit()
    return c


@pytest.fixture()
def wire(monkeypatch):
    """node id -> Client (or an Exception raised by `node_client` itself); the calls are recorded."""
    state = SimpleNamespace(clients={}, calls=[])

    def node_client(conn, data_dir, node, *, timeout=None):
        state.calls.append({"id": node["id"], "data_dir": data_dir, "timeout": timeout})
        client = state.clients.get(node["id"], Client({"ok": True}))
        if isinstance(client, Exception):
            raise client
        return client, f"token-{node['id']}"

    monkeypatch.setattr(storage_nodes, "node_client", node_client)
    return state


def row(conn, nid: str):
    return conn.execute("SELECT * FROM storage_nodes WHERE id = ?", (nid,)).fetchone()


def test_every_enabled_node_is_pinged_in_id_order_with_the_short_timeout_and_stamped(conn, wire):
    conn.execute("UPDATE storage_nodes SET disabled_at = ? WHERE id = 'b'", (db.now_iso(),))
    conn.commit()
    wire.clients = {"a": Client({"ok": True, "server_version": "1.2.3"}), "c": Client({"ok": True})}
    assert storage_heartbeat.beat(conn, "/data") == {"a": None, "c": None}
    assert [c["id"] for c in wire.calls] == ["a", "c"]
    assert all(c["timeout"] == storage_heartbeat.TIMEOUT_SECONDS and c["data_dir"] == "/data" for c in wire.calls)
    assert wire.clients["a"].pinged == ["token-a"] and wire.clients["a"].entered == wire.clients["a"].exited == 1
    assert row(conn, "a")["last_seen_at"] and row(conn, "a")["last_error"] is None
    assert row(conn, "a")["server_version"] == "1.2.3"
    assert row(conn, "c")["last_seen_at"] and row(conn, "b")["last_seen_at"] is None


def test_the_timeout_asked_for_reaches_the_client(conn, wire):
    storage_heartbeat.beat(conn, "/data", timeout=1.5)
    assert {c["timeout"] for c in wire.calls} == {1.5}


@pytest.mark.parametrize("role", ["secondary", "primary", "garbage"])
def test_a_server_that_is_not_a_standalone_primary_beats_nobody(conn, wire, role):
    db.set_setting(conn, storage_nodes.ROLE_KEY, role)
    assert storage_heartbeat.beat(conn, "/data") == {}
    assert wire.calls == [] and row(conn, "a")["last_seen_at"] is None


@pytest.mark.parametrize("answer", [None, "ok", ["ok"], {}, {"ok": False}, {"ok": "true"}, {"ok": 1}])
def test_an_answer_that_is_not_a_clear_ok_is_an_error_on_the_row_and_not_contact(conn, wire, answer, caplog):
    wire.clients = {"a": Client(answer)}
    with caplog.at_level(logging.WARNING, logger="imagesrv.storage_heartbeat"):
        result = storage_heartbeat.beat(conn, "/data")
    assert result["a"] == "תשובה לא צפויה משרת המשנה"
    assert row(conn, "a")["last_error"] == result["a"] and row(conn, "a")["last_seen_at"] is None
    assert row(conn, "a")["server_version"] is None
    assert "Haifa" in caplog.text and result["a"] in caplog.text


def test_a_node_that_fails_does_not_stop_the_others_and_the_next_beat_clears_the_error(conn, wire):
    wire.clients = {"a": OSError("connection refused"), "b": Client({"ok": True})}
    first = storage_heartbeat.beat(conn, "/data")
    assert first == {"a": "connection refused", "b": None, "c": None}
    assert row(conn, "a")["last_error"] == "connection refused" and row(conn, "a")["last_error_at"]
    wire.clients = {}
    assert storage_heartbeat.beat(conn, "/data")["a"] is None
    assert row(conn, "a")["last_error"] is None and row(conn, "a")["last_seen_at"]


def test_a_ping_that_raises_is_an_error_too_and_the_client_is_closed(conn, wire):
    client = Client(raises=TimeoutError("timed out"))
    wire.clients = {"a": client}
    assert storage_heartbeat.beat(conn, "/data")["a"] == "timed out"
    assert client.entered == client.exited == 1


def test_an_exception_without_a_message_is_named_by_its_type(conn, wire):
    wire.clients = {"a": ValueError()}
    assert storage_heartbeat.beat(conn, "/data")["a"] == "ValueError"


def test_a_secret_in_an_error_never_reaches_the_row(conn, wire):
    wire.clients = {"a": OSError("Authorization: Bearer topsecret1234 failed")}
    error = storage_heartbeat.beat(conn, "/data")["a"]
    assert "topsecret1234" not in error and "[redacted]" in error
    assert "topsecret1234" not in row(conn, "a")["last_error"]
