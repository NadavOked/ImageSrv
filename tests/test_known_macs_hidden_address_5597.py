"""#5597 -- a fixed address (`dhcp-host=<mac>,<ip>`) for a REGISTERED machine is hidden by the known-macs hostsfile, in silence.

The console writes every registered MAC as `<mac>,set:known` (no address) into the hostsfile; dnsmasq answers a request from that
line and never offers the address of a `dhcp-host=` line of the same MAC (measured 16/12, dnsmasq 2.91, a netns client with the same
MAC: `.143` with the hostsfile, `.20` without it). The build machine asked for `.20` and got `.143`, and nothing said why.

Decision 16/12 (agent, option (c) of the Issue): the file is not changed (a fixed address kept with the machine would be a new field
on a screen that has no mockup); what changes is that the hiding is SAID -- a journal row, once per address and process, by the two
places that write the file (the start-up write and the console's sync). The fix of the cause is an Issue of its own.

Not done here: dnsmasq itself was not run (the measurement above is the evidence for the hiding, not this file).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from server.app import create_app
from server.console import users
from server.net import dhcp, known_shadow

pytestmark = pytest.mark.usefixtures("classrooms_on")

MAC = "5c:60:ba:3e:b3:22"
OTHER = "aa:bb:cc:dd:ee:01"
LAB_LINE = f"dhcp-host={MAC},set:imagesrv-boot,10.55.0.20,infinite\n"


# ---- the pure reading ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "want"), [
    (LAB_LINE, [(MAC, "10.55.0.20")]),                                            # the line of the lab, as it was written
    (f"dhcp-host={MAC.upper()},10.55.0.20\n", [(MAC, "10.55.0.20")]),             # dnsmasq reads a MAC in any case
    (f"  dhcp-host = {MAC} , 10.55.0.20  # tr2\n", [(MAC, "10.55.0.20")]),        # spaces and a trailing comment
    (f"dhcp-host=id:01:{MAC},10.55.0.20\n", []),                                  # a client id is not the MAC
    (f"dhcp-host={MAC},hp-build-2\n", []),                                        # a name, no address: nothing hidden
    (f"dhcp-host={MAC},set:x,infinite\n", []),                                    # a lease time is not an address
    (f"# dhcp-host={MAC},10.55.0.20\n", []),                                      # commented out
    (f"dhcp-host={OTHER},10.55.0.21\n", []),                                      # not a registered machine
    (f"dhcp-range=tag:X,10.55.0.20,10.55.0.20,infinite\ndhcp-mac=set:X,{MAC}\n", []),   # the form that works is not flagged
    (f"dhcp-host={MAC},10.55.0.20\ndhcp-host={OTHER},10.55.0.21\n", [(MAC, "10.55.0.20")]),
])
def test_what_is_read_as_a_hidden_fixed_address(text, want):
    assert dhcp.hidden_fixed_addresses([MAC], text) == want


# ---- the conf directory -------------------------------------------------------------------------------------------------

@pytest.fixture()
def conf_dir(tmp_path):
    known_shadow.forget()
    d = tmp_path / "dnsmasq.d"
    d.mkdir()
    yield d
    known_shadow.forget()


def test_a_hidden_address_is_said_once_with_the_mac_the_address_and_the_file(conf_dir):
    (conf_dir / "zz-lab-tr2.conf").write_text(LAB_LINE, encoding="utf-8")
    (conf_dir / "imagesrv-dhcp.conf").write_text("interface=ens34\n", encoding="utf-8")
    (conf_dir / "notes.txt").write_text(f"dhcp-host={MAC},10.55.0.99\n", encoding="utf-8")   # dnsmasq reads *.conf only here
    said = known_shadow.check([MAC], conf_dir)
    assert len(said) == 1 and MAC in said[0] and "10.55.0.20" in said[0] and "zz-lab-tr2.conf" in said[0], said
    assert known_shadow.check([MAC], conf_dir) == [], "the same hiding is said once, not at every rewrite of the file"
    known_shadow.forget()
    assert len(known_shadow.check([MAC], conf_dir)) == 1, "a restart says it again"


def test_a_changed_address_is_a_new_sentence(conf_dir):
    f = conf_dir / "zz.conf"
    f.write_text(LAB_LINE, encoding="utf-8")
    assert len(known_shadow.check([MAC], conf_dir)) == 1
    f.write_text(LAB_LINE.replace("10.55.0.20", "10.55.0.30"), encoding="utf-8")
    again = known_shadow.check([MAC], conf_dir)
    assert len(again) == 1 and "10.55.0.30" in again[0]


def test_no_registered_mac_in_any_conf_says_nothing(conf_dir):
    (conf_dir / "a.conf").write_text(LAB_LINE, encoding="utf-8")
    assert known_shadow.check([OTHER], conf_dir) == []
    assert known_shadow.check([], conf_dir) == []


def test_a_directory_that_does_not_exist_hides_nothing(tmp_path):
    assert known_shadow.check([MAC], tmp_path / "absent") == []


def test_a_conf_that_could_not_be_read_is_not_checked_not_clean(conf_dir, monkeypatch):
    """Principle 5: 'I could not look' must not read as 'nothing is hidden'."""
    (conf_dir / "a.conf").write_text(LAB_LINE, encoding="utf-8")
    real = Path.read_text

    def refuse(self, *a, **k):
        if self.name == "a.conf":
            raise PermissionError("denied")
        return real(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", refuse)
    said = known_shadow.check([MAC], conf_dir)
    assert len(said) == 1 and "לא ניתן היה לבדוק" in said[0] and "a.conf" in said[0], said


def test_a_directory_that_could_not_be_listed_is_said_once_and_no_empty_row_after(conf_dir, monkeypatch):
    """Principle 5 for the directory itself; and the next rewrite adds nothing -- not even an empty sentence, which the
    two writers would journal as a row with no text."""
    real = Path.iterdir

    def refuse(self):
        if self == conf_dir:
            raise PermissionError("denied")
        return real(self)

    # undone before the test ends: the cleanup of tmp_path lists directories too, and it runs before monkeypatch's undo
    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", refuse)
        said = known_shadow.check([MAC], conf_dir)
        assert len(said) == 1 and "לא ניתן היה לבדוק" in said[0] and str(conf_dir) in said[0], said
        assert known_shadow.check([MAC], conf_dir) == []


# ---- the two writers of the file say it ---------------------------------------------------------------------------------

def _app(tmp_path, images_root, clock, conf_dir, data="data"):
    applied = []
    hooks = {"apply": lambda text: applied.append(text),
             "shadowed": lambda macs: known_shadow.check(macs, conf_dir)}
    app = create_app(tmp_path / data, images_root, "http://10.44.12.10:7712", now_fn=clock, known_macs_hooks=hooks)
    return app, applied


def _admin(app):
    users.create(app.state.ctx.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    client = TestClient(app)
    client.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"})
    return client


def _hidden(client):
    return [r for r in client.get("/api/console/journal").json() if r["event"] == "known_macs_address_hidden"]


def _register(client, mac):
    client.post("/api/console/groups", json={"id": "grp_LAB1", "label": "כיתה LAB1", "role": "classroom"})
    return client.post("/api/console/machines", json={"mac": mac, "name": "05", "group_id": "grp_LAB1"})


def test_registering_the_machine_journals_that_its_address_is_hidden_and_the_file_is_still_applied(tmp_path, images_root, clock, conf_dir):
    (conf_dir / "zz-lab-tr2.conf").write_text(LAB_LINE, encoding="utf-8")
    app, applied = _app(tmp_path, images_root, clock, conf_dir)
    client = _admin(app)
    assert _hidden(client) == [], "nothing is registered yet: nothing is hidden yet"
    r = _register(client, MAC)
    assert r.status_code == 200 and r.json()["network"] == {"applied": True, "error": None}, r.text   # said, not a failure
    assert f"{MAC},set:known" in applied[-1]
    rows = _hidden(client)
    # the journal shows a registered MAC as the machine's name ("05 · כיתה LAB1"), as it does for every row
    assert len(rows) == 1 and "10.55.0.20" in rows[0]["text"] and "05" in rows[0]["text"], rows
    _register(client, OTHER)
    assert len(_hidden(client)) == 1, "the next rewrite of the file does not say it again"


def test_a_server_that_starts_with_the_machine_already_registered_says_it_too(tmp_path, images_root, clock, conf_dir):
    first, _ = _app(tmp_path, images_root, clock, conf_dir)
    _register(_admin(first), MAC)
    (conf_dir / "zz-lab-tr2.conf").write_text(LAB_LINE, encoding="utf-8")   # added after: the case of 16/12
    known_shadow.forget()
    second, _ = _app(tmp_path, images_root, clock, conf_dir)   # the same data dir: the machine is in the DB
    rows = _hidden(_admin_again(second))
    assert len(rows) == 1 and "10.55.0.20" in rows[0]["text"], rows


def _admin_again(app):
    client = TestClient(app)
    client.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"})
    return client


@pytest.mark.skipif(not sys.platform.startswith("linux") or os.name == "nt", reason="the production hooks are built on Linux only (#2267)")
def test_the_production_hooks_carry_the_check():
    from server.main import _host_config_writes
    assert _host_config_writes()["known_macs_hooks"]["shadowed"] is known_shadow.check
