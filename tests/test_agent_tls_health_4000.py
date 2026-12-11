"""#4000 item 2: the health row "ערוץ הסוכן (TLS)".

Before it, a server whose initrd was built against another CA (a restored data dir, a replaced server) showed
a green health screen while every machine refused the server and booted from its local disk. The row answers
the machines' own two questions: does the listener pass the agent's handshake (this server's CA and name),
and do the initrd and `ca.img` that GRUB hands out carry that same CA and name.

The handshake tests use a real TLS listener on 127.0.0.1 with real certificates (`ensure_identity` on a temp dir);
the only fake is the probe in the API test. Negative control: `server/agent/tls.py` and `server/system/health.py`
from origin/main (the row's code and its wiring).
"""
from __future__ import annotations

import contextlib
import socket
import ssl
import threading
from pathlib import Path

import pytest

pytest.importorskip("cryptography")
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from conftest import complete_console_login

from server.agent import ca_initrd, tls

LABEL = "ערוץ הסוכן (TLS)"


def _site(directory: Path):
    """This server's CA and leaf, and the leaf's name."""
    identity, _ = tls.ensure_identity(directory)
    return identity


@contextlib.contextmanager
def _listener(identity):
    """A TLS listener that completes the handshake and hangs up -- what the agent's probe needs."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(identity.cert_path, identity.key_path)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    sock.settimeout(0.1)
    stop = threading.Event()

    def accept_loop():
        while not stop.is_set():
            try:
                raw, _ = sock.accept()
            except (socket.timeout, OSError):
                continue
            try:
                with context.wrap_socket(raw, server_side=True):
                    pass
            except (OSError, ssl.SSLError):
                raw.close()

    thread = threading.Thread(target=accept_loop, daemon=True)
    thread.start()
    try:
        yield sock.getsockname()[1]
    finally:
        stop.set()
        thread.join(5)
        sock.close()


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _boot_dir(tmp_path: Path, data_dir: Path, *, initrd=("initrd.img",), baked=True, ca_img=False) -> Path:
    """What the server hands out: initrds with the build's sidecars, or a generic initrd plus `ca.img`."""
    boot = tmp_path / "boot"
    boot.mkdir(exist_ok=True)
    ca_pem = (data_dir / "agent-tls" / "ca" / "ca.crt").read_bytes()
    for name in initrd:
        (boot / name).write_bytes(b"\0" * 16)
        if baked:
            (boot / (name + tls.CA_SIDECAR)).write_bytes(ca_pem)
            (boot / (name + tls.NAME_SIDECAR)).write_text(tls.server_name(ca_pem) + "\n")
    if ca_img:
        ca_initrd.write(boot, ca_pem)
    return boot


def _status(data_dir, boot, *, port=7712, enabled=True, probe=lambda *args: None):
    return ca_initrd.health_status(data_dir, boot, host="127.0.0.1", port=port, enabled=enabled, probe_fn=probe)


@pytest.fixture
def site(tmp_path):
    data = tmp_path / "data"
    return data, _site(data)


# --- the handshake the agent makes ----------------------------------------------------------------


def test_a_listener_that_passes_the_agents_handshake_and_a_matching_initrd_is_green(tmp_path, site):
    data, identity = site
    boot = _boot_dir(tmp_path, data)
    with _listener(identity) as port:
        state, detail = ca_initrd.health_status(data, boot, host="127.0.0.1", port=port, enabled=True)
    assert state == "ok", detail
    assert identity.name in detail


def test_a_listener_serving_another_servers_certificate_is_bad_with_the_handshake_error(tmp_path, site):
    data, _ = site
    other = _site(tmp_path / "other-server")
    boot = _boot_dir(tmp_path, data)
    with _listener(other) as port:
        state, detail = ca_initrd.health_status(data, boot, host="127.0.0.1", port=port, enabled=True)
    assert state == "bad"
    assert "לחיצת-יד כמו של הסוכן" in detail and f"127.0.0.1:{port}" in detail


def test_no_listener_is_bad_not_green(tmp_path, site):
    data, _ = site
    state, detail = ca_initrd.health_status(data, _boot_dir(tmp_path, data), host="127.0.0.1",
                                      port=_closed_port(), enabled=True)
    assert state == "bad" and "לחיצת-יד כמו של הסוכן" in detail


def test_a_port_the_operator_turned_off_is_off_and_is_not_probed(tmp_path, site):
    data, _ = site

    def never(*args):
        raise AssertionError("a port the operator turned off must not be probed")

    state, detail = _status(data, _boot_dir(tmp_path, data), enabled=False, probe=never)
    assert state == "off" and "כבוי על ידי המפעיל" in detail


# --- the CA and name the machines are handed -------------------------------------------------------


def test_an_initrd_built_against_another_ca_is_bad_and_names_the_file(tmp_path, site):
    data, _ = site
    boot = _boot_dir(tmp_path, data)
    other_ca = (_site(tmp_path / "other-server").ca_path).read_bytes()
    (boot / ("initrd.img" + tls.CA_SIDECAR)).write_bytes(other_ca)
    state, detail = _status(data, boot)
    assert state == "bad" and "initrd.img נושא CA אחר" in detail


def test_an_initrd_with_the_right_ca_and_another_name_is_bad(tmp_path, site):
    data, _ = site
    boot = _boot_dir(tmp_path, data)
    (boot / ("initrd.img" + tls.NAME_SIDECAR)).write_text("imagesrv-agent-0123456789abcdef\n")
    state, detail = _status(data, boot)
    assert state == "bad" and "imagesrv-agent-0123456789abcdef" in detail


def test_a_generic_initrd_without_ca_img_is_bad(tmp_path, site):
    data, _ = site
    state, detail = _status(data, _boot_dir(tmp_path, data, baked=False))
    assert state == "bad" and "initrd.img נבנה בלי ה-CA" in detail


def test_a_generic_initrd_with_a_current_ca_img_is_green(tmp_path, site):
    data, _ = site
    assert _status(data, _boot_dir(tmp_path, data, baked=False, ca_img=True))[0] == "ok"


def test_a_stale_ca_img_is_bad_even_when_the_initrd_was_built_right(tmp_path, site):
    data, _ = site
    boot = _boot_dir(tmp_path, data)
    ca_initrd.write(boot, (_site(tmp_path / "other-server").ca_path).read_bytes())
    state, detail = _status(data, boot)
    assert state == "bad" and "ca.img נושא CA אחר" in detail


def test_the_gui_initrd_is_judged_too(tmp_path, site):
    data, _ = site
    boot = _boot_dir(tmp_path, data, initrd=("initrd.img", "initrd.img.gui"))
    (boot / ("initrd.img.gui" + tls.CA_SIDECAR)).unlink()
    state, detail = _status(data, boot)
    assert state == "bad" and "initrd.img.gui" in detail and "initrd.img נבנה" not in detail


def test_no_initrd_in_the_boot_dir_is_unknown_not_green(tmp_path, site):
    data, _ = site
    boot = tmp_path / "boot"
    boot.mkdir()
    state, _ = _status(data, boot)
    assert state == "unknown"


def test_an_unreadable_ca_is_unknown_not_green(tmp_path):
    state, detail = _status(tmp_path / "no-such-site", tmp_path)
    assert state == "unknown" and "לא נבדק" in detail


def test_the_worst_finding_decides_and_all_of_them_are_said(tmp_path, site):
    data, _ = site
    boot = _boot_dir(tmp_path, data, baked=False)
    state, detail = _status(data, boot, enabled=False)
    assert state == "bad"
    assert "כבוי על ידי המפעיל" in detail and "נבנה בלי ה-CA" in detail


# --- the row on the health screen -------------------------------------------------------------------


@pytest.fixture
def admin(tmp_path, images_root, clock):
    from server.app import create_app
    from server.console import users

    data = tmp_path / "data"
    _site(data)
    boot = _boot_dir(tmp_path, data)
    calls = []

    def probe(host, port, ca_path, name):
        calls.append((host, port, Path(ca_path).name, name))
        return None

    def build(hooks):
        app = create_app(data, images_root, "http://10.44.12.10:7712", now_fn=clock, boot_dir=boot,
                         health_hooks={"interfaces": lambda: [], "agent_tls_probe": probe, **hooks})
        ctx = app.state.ctx
        users.create(ctx.conn, "noc", "admin-pass-123", "admin", by="test", check_policy=False)
        client = TestClient(app)
        complete_console_login(client, ctx.conn, "noc", "admin-pass-123")
        return client, ctx

    started = []

    def make(**hooks):
        if hooks.get("agent_tls") is True:
            hooks["agent_tls"] = lambda: boot          # what main injects: the directory GRUB's files are served from
        client, ctx = build(hooks)
        started.append(ctx)
        return client, boot, calls

    yield make
    for ctx in started:
        ctx.chunk.stop()


def _rows(client) -> dict:
    return {r["id"]: r for r in client.get("/api/console/health").json()}


def test_the_row_is_on_the_health_screen_and_probes_the_address_the_machines_use(admin):
    client, _, calls = admin(agent_tls=True)
    row = _rows(client)["agent_tls"]
    assert row["label"] == LABEL and row["state"] == "ok", row
    assert calls == [("10.44.12.10", 7712, "ca.crt", calls[0][3])]
    assert calls[0][3].startswith("imagesrv-agent-")


def test_a_stale_ca_img_turns_the_row_red_on_the_health_screen(admin):
    client, boot, _ = admin(agent_tls=True)
    ca_initrd.write(boot, (_site(boot.parent / "other-server").ca_path).read_bytes())
    row = _rows(client)["agent_tls"]
    assert row["state"] == "bad" and "ca.img נושא CA אחר" in row["detail"], row


def test_a_probe_that_raises_is_unknown_and_does_not_take_the_screen_down(admin):
    def broken(*args):
        raise RuntimeError("boom")

    client, _, _ = admin(agent_tls=True, agent_tls_probe=broken)
    assert _rows(client)["agent_tls"]["state"] == "unknown"


def test_without_the_hook_there_is_no_row(admin):
    client, _, calls = admin()
    assert "agent_tls" not in _rows(client) and calls == []
