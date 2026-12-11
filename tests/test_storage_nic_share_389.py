"""#389: אחסון מרוחק על אותו כרטיס כמו רשת ההפצה מתריע בבריאות, לפני סבב.

במולטיקאסט אין בקרת זרימה (#412, #420): תחרות על הכרטיס היא כיתה שנופלת.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from server.net import nic_share

DEPLOY = "ens224"


@pytest.fixture()
def conn():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE storage_locations (name TEXT, type TEXT, params_json TEXT)")
    yield db
    db.close()


def add(conn, name, kind, params):
    conn.execute("INSERT INTO storage_locations VALUES (?, ?, ?)", (name, kind, json.dumps(params)))


def test_no_remote_storage_means_no_row(conn):
    add(conn, "local", "local", {"path": "/srv/x"})
    assert nic_share.health_row(conn, DEPLOY, lambda host: DEPLOY) is None


def test_storage_leaving_through_the_deploy_nic_warns_and_names_both(conn):
    add(conn, "nas", "iscsi", {"portal": "10.1.1.5:3260"})
    seen = []
    row = nic_share.health_row(conn, DEPLOY, lambda host: seen.append(host) or DEPLOY)
    assert seen == ["10.1.1.5"]
    assert row["state"] == "warn" and row["id"] == "storage_nic"
    assert "nas" in row["detail"] and DEPLOY in row["detail"]


def test_storage_on_its_own_nic_is_ok(conn):
    add(conn, "nas", "nfs", {"server": "10.1.1.5"})
    assert nic_share.health_row(conn, DEPLOY, lambda host: "ens192")["state"] == "ok"


def test_an_unreadable_route_is_unknown_never_ok(conn):
    add(conn, "nas", "smb", {"server": "nas.local"})
    assert nic_share.health_row(conn, DEPLOY, lambda host: None)["state"] == "unknown"


def test_a_warning_wins_over_an_unreadable_one(conn):
    add(conn, "a", "nfs", {"server": "10.1.1.5"})
    add(conn, "b", "nfs", {"server": "10.1.1.6"})
    row = nic_share.health_row(conn, DEPLOY, lambda host: DEPLOY if host.endswith("5") else None)
    assert row["state"] == "warn"


def test_an_unknown_deploy_nic_is_unknown(conn):
    add(conn, "nas", "nfs", {"server": "10.1.1.5"})
    assert nic_share.health_row(conn, None, lambda host: "ens192")["state"] == "unknown"


@pytest.mark.parametrize("value,host", [("10.1.1.5:3260", "10.1.1.5"), ("[fd00::75]:3260", "fd00::75"),
                                        ("nas.local", "nas.local"), ("fd00::75", "fd00::75")])
def test_the_host_is_read_out_of_a_portal(value, host):
    assert nic_share._host_of(value) == host
