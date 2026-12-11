"""#3561 / #1954 -- an NVMe or SAS/SCSI drawer chosen on a cloner that is OFF is bound to its serial, like a SATA one.

#1954 (Nadav 22/10): a cloner that is asleep is chosen from its last report, so the server binds each chosen disk to its serial
(`expect` in `target_slots_json`); the cloner's first hello decides once per bound slot -- the same disk is written, another disk or
an empty slot is skipped in the open (`wake_skipped`, `room_drawer_wake_mismatch`).

Until now `expect` was `{"<port>": serial}` for the SATA `ports` only: an NVMe/SAS drawer (`keys`, slice 2) chosen on a sleeping
cloner was not bound at the server. A different disk in that connection when the cloner woke was still never written -- the agent
compares what it bound with what the console drew (`drawer_shown`, #2448) and fails that drawer by name -- but the server did not decide
it at the wake, "like SATA" (Nadav 01/12): the drawer stayed in the round's target, and an empty NVMe slot was not noticed at all.
Now `expect` also carries `{"nvme:...": serial}` / `{"scsi:...": serial}`; the wake check, the hello answer (`target_keys`), the
console note and the finished-round view (`direct_result`) treat a key like a port. (The agent's comparison stays as the second guard.)

Negative control: server/rounds/{room,room_state,room_targets,direct_result}.py and server/disks/drawer_slots.py back to the base together
(#439) -- see the PR.
"""

from __future__ import annotations

import json
import re
import subprocess

import pytest

pytest.importorskip("fastapi")

from native import requires_native  # noqa: E402
from test_direct_result_2885 import _drawers, _round as _finished_round  # noqa: E402,F401
from test_direct_task_targets_2885 import _task  # noqa: E402,F401
from test_drawer_target_3561 import CLONER1, NVME, SCSI, SIZE, _disks, _drawn, _hello, _open, _server, _stored, room_server  # noqa: E402,F401

from console_src import console_js  # noqa: E402
from server.rounds import room  # noqa: E402

NODE = __import__("shutil").which("node")


def _asleep(srv) -> None:
    srv["ctx"].conn.execute("UPDATE net_devices SET last_seen = '2026-01-01T00:00:00+00:00' WHERE mac = ?", (CLONER1,))
    srv["ctx"].conn.commit()


def _open_asleep(srv, item: dict | None = None, target: int = 3) -> list[dict]:
    disks = _server(srv)
    _asleep(srv)
    item = item if item is not None else {"ports": [1], "keys": [NVME, SCSI]}
    chosen = {*item.get("ports", []), *item.get("keys", [])}
    shown = [x for x in _drawn(disks) if x.get("port", x.get("key")) in chosen]
    assert _open(srv, {**item, "displayed": shown}, target=target).status_code == 200
    return disks


def _swapped(disks: list[dict], dev: str, serial: str) -> list[dict]:
    return [{**d, "serial": serial} if d["dev"] == dev else d for d in disks]


def _mismatches(srv) -> list[str]:
    return [r["detail"] for r in srv["ctx"].conn.execute(
        "SELECT detail FROM journal WHERE event = 'room_drawer_wake_mismatch' ORDER BY id")]


def _target_drives(srv) -> int:
    return srv["ctx"].conn.execute("SELECT target_drives FROM room_rounds WHERE state = 'active'").fetchone()[0]


def test_a_sleeping_cloners_nvme_and_sas_drawers_are_bound_to_their_serials_like_a_sata_one(room_server):
    _open_asleep(room_server)
    assert _stored(room_server)["expect"] == {"1": "S1", NVME: "N1", SCSI: "Z1"}


def test_an_awake_cloner_is_not_bound_even_with_an_nvme_drawer(room_server):
    disks = _server(room_server)
    assert _open(room_server, {"ports": [1], "keys": [NVME], "displayed": _drawn(disks)[:2]}, target=2).status_code == 200
    assert "expect" not in _stored(room_server)


def test_waking_with_the_same_disks_writes_every_bound_drawer_and_drops_the_binding(room_server):
    disks = _open_asleep(room_server)
    session = _hello(room_server["anon"], CLONER1, disks=disks)["session"]
    assert session["target_ports"] == [1] and session["target_keys"] == [NVME, SCSI]
    item = _stored(room_server)
    assert "expect" not in item and item["keys"] == [NVME, SCSI] and "wake_skipped" not in item
    assert _target_drives(room_server) == 3 and _mismatches(room_server) == []


def test_waking_with_another_nvme_disk_skips_that_drawer_and_never_writes_it(room_server):
    disks = _open_asleep(room_server)
    session = _hello(room_server["anon"], CLONER1, disks=_swapped(disks, "nvme0n1", "N2"))["session"]
    assert session["target_ports"] == [1]
    assert session["target_keys"] == [SCSI], "the NVMe disk that is not the one chosen is not a target"
    item = _stored(room_server)
    assert item["keys"] == [SCSI] and "expect" not in item
    assert item["wake_skipped"] == [{"key": NVME, "serial": "N1", "found": "N2"}]
    assert _target_drives(room_server) == 2, "the round does not wait for it"
    assert len(_mismatches(room_server)) == 1 and _mismatches(room_server)[0].endswith(f"key={NVME} chosen=N1 found=N2")
    # decided once: the next hello neither writes it nor journals again
    assert _hello(room_server["anon"], CLONER1, disks=_swapped(disks, "nvme0n1", "N2"))["session"]["target_keys"] == [SCSI]
    assert len(_mismatches(room_server)) == 1


def test_waking_with_the_sas_drawer_gone_skips_it_as_missing_and_the_sata_one_is_written(room_server):
    disks = _open_asleep(room_server)
    session = _hello(room_server["anon"], CLONER1, disks=[d for d in disks if d["dev"] != "sdb"])["session"]
    assert session["target_ports"] == [1] and session["target_keys"] == [NVME]
    assert _stored(room_server)["wake_skipped"] == [{"key": SCSI, "serial": "Z1", "found": None}]
    assert _mismatches(room_server)[0].endswith(f"key={SCSI} chosen=Z1 found=missing")


def test_a_sata_slot_is_decided_by_an_nvme_disk_that_is_present(room_server):
    """The NVMe disk has an identity, so it no longer counts as "a drive with no slot": a chosen SATA slot that is empty when the
    cloner wakes is decided (skipped as missing) instead of waiting forever."""
    disks = _server(room_server)
    _asleep(room_server)
    assert _open(room_server, {"ports": [1], "displayed": _drawn(disks)[:1]}, target=1).status_code == 200
    assert _stored(room_server)["expect"] == {"1": "S1"}
    assert _hello(room_server["anon"], CLONER1, disks=[d for d in disks if d["dev"] != "sda"])["session"] is None
    assert _stored(room_server)["wake_skipped"] == [{"port": 1, "serial": "S1", "found": None}]


def test_a_round_of_only_an_nvme_drawer_chosen_asleep_writes_nothing_until_the_wake_check_decides(room_server):
    disks = _open_asleep(room_server, {"keys": [NVME]}, target=1)
    assert _stored(room_server)["expect"] == {NVME: "N1"}
    conn = room_server["ctx"].conn
    round_row = conn.execute("SELECT * FROM room_rounds WHERE state = 'active'").fetchone()
    room.wake_check(conn, CLONER1, None)                      # a hello without an inventory decides nothing
    assert _stored(room_server)["expect"] == {NVME: "N1"} and _mismatches(room_server) == []
    assert room.target_keys(round_row, CLONER1, None) == [], "'not checked' is not 'the same disk'"
    assert _hello(room_server["anon"], CLONER1, disks=disks)["session"]["target_keys"] == [NVME]


def test_a_finished_round_lists_an_nvme_drawer_with_its_result(server):
    slots = [{"mac": "aa:bb:cc:00:09:01", "ports": [1], "keys": [NVME], "expect": {"1": "W1", NVME: "N1"}}]
    _finished_round(server, written=("W1",), skipped=(), cancelled=(), slots=slots)
    drawers = _drawers(server)["drawers"]
    assert [(d["drawer"], d["state"]) for d in drawers] == [(1, "written"), (NVME, "silent")], \
        "the NVMe drawer is in the result (it was chosen) and 'nobody reported it' is silent, never written"


@requires_native(("node", NODE))
def test_the_console_names_a_skipped_nvme_drawer_by_its_connection(tmp_path):
    js = console_js()
    fn = re.search(r"^function roomWakeSkipped\(.*?^\}", js, re.M | re.S)
    assert fn, "roomWakeSkipped is gone from console.js"
    probe = tmp_path / "probe.cjs"
    probe.write_text("""
const esc = (x) => String(x), ltr = (x) => String(x), machineName = (m) => m.name || m.mac;
const seen = [];
const diskLabel = (m, d) => { seen.push(d); return "x"; };
const UI = { note: (kind, html) => `<note ${kind}>${html}</note>` };
""" + fn.group(0) + """
const r = { target_slots: [{ mac: "m1", ports: [], wake_skipped: [
  { key: "nvme:0000:03:00.0", serial: "N1", found: "N2" }, { key: "scsi:0000:04:00.0:0:5", serial: "Z1", found: null }, { port: 2, serial: "S2", found: null }] }] };
roomWakeSkipped([{ mac: "m1", name: "1" }], r);
console.log(JSON.stringify(seen));
""", encoding="utf-8", newline="\n")
    out = subprocess.run([NODE, str(probe)], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [{"pci": "0000:03:00.0"}, {"scsi": "0000:04:00.0:0:5"}, {"port": 2}]
