"""#2901 (mockup 01/12, item 16): a model name with "None" in it.

VMware reports the literal string "None" in an empty DMI field, and the drivers page builds the model name
("VMware, Inc. None") from what the server sends. The server must clean it on the way in -- before the
inventory is stored -- so the page never receives it. This is the missing server test: the JS has its own
guard for old rows, but a row written after the fix must not carry "None" at all.
"""
from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from conftest import setup_classroom                              # noqa: E402
from test_inventory import GOOD, MAC                              # noqa: E402

VMWARE = {**GOOD, "dmi": {"sys_vendor": "VMware, Inc.", "product_name": "VMware Virtual Platform",
                          "product_version": "None", "board_name": "None"}}


def _hello(server, inv):
    return server["anon"].post("/api/v1/agent/hello", json={
        "schema": 2, "mac": MAC, "all_macs": [MAC], "ip": "10.44.12.187", "disks": [], "inventory": inv})


def _machine(server):
    rows = server["admin"].get("/api/console/machines").json()
    rows = rows.get("machines", rows) if isinstance(rows, dict) else rows
    return next(r for r in rows if r["mac"].lower() == MAC.lower())


def test_a_none_dmi_field_never_reaches_the_machines_list(server):
    setup_classroom(server)
    assert _hello(server, VMWARE).status_code == 200
    dmi = _machine(server)["inventory"]["dmi"]
    assert dmi["product_version"] is None and dmi["board_name"] is None, dmi
    assert dmi["sys_vendor"] == "VMware, Inc." and dmi["product_name"] == "VMware Virtual Platform"


def test_the_stored_inventory_has_no_none_string(server):
    setup_classroom(server)
    assert _hello(server, VMWARE).status_code == 200
    row = server["ctx"].conn.execute("SELECT inventory_json FROM machine_inventory WHERE mac = ?", (MAC,)).fetchone()
    stored = json.loads(row["inventory_json"])["dmi"]
    assert "None" not in stored.values() and stored["product_version"] is None


def test_a_real_value_with_none_inside_survives_the_whole_way(server):
    setup_classroom(server)
    inv = {**GOOD, "dmi": {**GOOD["dmi"], "sys_vendor": "None of Us Ltd"}}
    assert _hello(server, inv).status_code == 200
    assert _machine(server)["inventory"]["dmi"]["sys_vendor"] == "None of Us Ltd"
