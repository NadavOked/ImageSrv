"""#3561 slice 2 (Nadav 01/12: "NVMe and SAS/SCSI are a drawer, exactly like SATA") -- choosing them as a round's target.

Until now a round's target was a list of SATA `ports` (the ataN number) all the way down; an NVMe or a SAS/SCSI disk had no
`port`, so it could be mapped and numbered (slice 1) but never chosen. Now an item of `target_slots` carries, next to
`ports`, `keys`: the connection key of each NVMe/SAS drawer (`nvme:<PCI>`, `scsi:<PCI>:<C>:<T>`) -- a string, never a made-up
port number. The hello answer carries them as `session.target_keys` beside `target_ports`, and `session.target_disks` has
`{"key": ...}` entries beside `{"port": ...}`. A round chosen with `ports` only is stored and answered exactly as before.

Negative control: server/rounds/{room,room_state,room_precheck,prodline,direct,cloner_round}.py, server/agent/{hello,api}.py
and server/disks/drawer_slots.py back to the base together (#439) -- see the PR.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from test_drawer_slots import (  # noqa: F401 -- `room_server` is a fixture
    CLONER1,
    MACHINES,
    _hello,
    room_server,
)

from server.disks import drawer_slots
from server.rounds import room

NVME = "nvme:0000:03:00.0"
SCSI = "scsi:0000:04:00.0:0:5"
SIZE = 256060514304
SMALL = 128035676160


def _disks(*, nvme_smart: str | None = None, nvme_size: int = SIZE) -> list[dict]:
    base = {"removable": False, "scheme": "gpt", "has_data": False}
    return [
        {**base, "dev": "sda", "size_bytes": SIZE, "model": "SATA SSD", "serial": "S1", "port": 1},
        {**base, "dev": "nvme0n1", "size_bytes": nvme_size, "model": "NVMe SSD", "serial": "N1", "port": None,
         "pci": "0000:03:00.0", **({"smart": nvme_smart} if nvme_smart else {})},
        {**base, "dev": "sdb", "size_bytes": SIZE, "model": "SAS HDD", "serial": "Z1", "port": None, "pci": None,
         "scsi": "0000:04:00.0:0:5"},
    ]


def _drawn(disks: list[dict]) -> list[dict]:
    """What the console draws in each chosen slot (`displayed`, #3092): the `port`, or the `key`."""
    out = []
    for d in disks:
        slot = {"port": d["port"]} if d["port"] is not None else {"key": drawer_slots.key_of(d)}
        out.append({**slot, "serial": d["serial"], "size_bytes": d["size_bytes"]})
    return out


def _server(srv, *, mapping=("sata:1", NVME, SCSI), disks=None) -> list[dict]:
    disks = disks if disks is not None else _disks()
    assert srv["admin"].put(f"{MACHINES}/{CLONER1}", json={"drawer_slots": list(mapping)}).status_code == 200
    _hello(srv["anon"], CLONER1, disks=disks)
    return disks


def _open(srv, item: dict, target: int = 3, **extra):
    body = {"image_id": "img_7f3a91", "target_drives": target, "target_slots": [{"mac": CLONER1, **item}], **extra}
    return srv["deploy"].post("/api/console/room", json=body)


def _stored(srv) -> dict:
    row = srv["ctx"].conn.execute("SELECT target_slots_json FROM room_rounds WHERE state = 'active'").fetchone()
    return json.loads(row["target_slots_json"])[0]


def test_a_round_targets_an_nvme_and_a_scsi_drawer_next_to_a_sata_one(room_server):
    disks = _server(room_server)
    opened = _open(room_server, {"ports": [1], "keys": [NVME, SCSI], "displayed": _drawn(disks)})
    assert opened.status_code == 200, opened.text
    item = _stored(room_server)
    assert item["ports"] == [1] and item["keys"] == [NVME, SCSI]
    assert item["shown"] == [{"port": 1, "serial": "S1", "size_bytes": SIZE},
                             {"key": NVME, "serial": "N1", "size_bytes": SIZE},
                             {"key": SCSI, "serial": "Z1", "size_bytes": SIZE}], "what the console showed, per slot"
    session = _hello(room_server["anon"], CLONER1, disks=disks)["session"]
    assert session["target_ports"] == [1], "the old agent's field is unchanged"
    assert session["target_keys"] == [NVME, SCSI]
    assert session["target_disks"] == item["shown"]


def test_the_room_marks_the_chosen_nvme_and_scsi_drawers_as_selected(room_server):
    disks = _server(room_server)
    assert _open(room_server, {"ports": [], "keys": [SCSI], "displayed": _drawn(disks)[2:]}, target=1).status_code == 200
    machine = next(m for m in room_server["admin"].get("/api/console/room").json()["machines"] if m["mac"] == CLONER1)
    assert {d["dev"]: d["selected"] for d in machine["drawer_list"]} == {"sda": False, "nvme0n1": False, "sdb": True}


def test_a_round_of_only_an_nvme_drawer_has_no_ports_at_all(room_server):
    """`keys` without `ports`: `target_ports` is `[]` (a selection exists), and the drawer rides in `target_keys`."""
    disks = _server(room_server)
    assert _open(room_server, {"keys": [NVME]}, target=1).status_code == 200
    assert _stored(room_server)["ports"] == []
    session = _hello(room_server["anon"], CLONER1, disks=disks)["session"]
    assert session["target_ports"] == [] and session["target_keys"] == [NVME]
    assert session["target_disks"] == [{"key": NVME, "serial": "N1", "size_bytes": SIZE}]


def test_a_round_chosen_by_ports_alone_is_stored_and_answered_exactly_as_before(room_server):
    disks = _server(room_server)
    assert _open(room_server, {"ports": [1]}, target=1).status_code == 200
    item = _stored(room_server)
    assert set(item) == {"mac", "ports", "shown"} and item["ports"] == [1], "no `keys` field when there is none"
    session = _hello(room_server["anon"], CLONER1, disks=disks)["session"]
    assert "target_keys" not in session and session["target_ports"] == [1]
    assert session["target_disks"] == [{"port": 1, "serial": "S1", "size_bytes": SIZE}]


@pytest.mark.parametrize("item,why", [
    ({"keys": ["nvme:0000:09:00.0"]}, "a key that is not in the machine's mapping"),
    ({"keys": ["scsi:0000:09:00.0:0:1"]}, "a SAS key that is not in the mapping"),
    ({"keys": [NVME, NVME]}, "a key twice"),
    ({"keys": [7]}, "a key that is not a string"),
    ({"keys": NVME}, "keys that is not a list"),
    ({"keys": []}, "no drawer at all"),
    ({"ports": [], "keys": []}, "no drawer at all, both lists"),
    ({"keys": ["sata:1"]}, "a SATA key: SATA is chosen by port"),
    ({"keys": ["nvme#1"]}, "a drawer added by hand that no disk has shown yet"),
])
def test_a_bad_key_selection_is_refused_before_any_round_opens(room_server, item, why):
    _server(room_server)
    refused = _open(room_server, item, target=1)
    assert refused.status_code == 400, (why, refused.text)
    assert room_server["ctx"].conn.execute("SELECT COUNT(*) FROM room_rounds").fetchone()[0] == 0, why


def test_a_mapped_connection_with_no_disk_in_it_is_not_connected(room_server):
    _server(room_server, mapping=("sata:1", NVME, SCSI, "nvme:0000:07:00.0"))
    refused = _open(room_server, {"keys": ["nvme:0000:07:00.0"]}, target=1)
    assert refused.status_code == 400 and "אינה מחוברת" in refused.text, refused.text


def test_a_red_nvme_drive_is_never_a_target_and_is_named_by_its_connection(room_server):
    _server(room_server, disks=_disks(nvme_smart="fail"))
    refused = _open(room_server, {"keys": [NVME]}, target=1)
    assert refused.status_code == 400 and "NVMe 03:00.0" in refused.text, refused.text


def test_a_disk_that_changed_since_the_console_drew_it_is_refused_by_key(room_server):
    disks = _server(room_server)
    drawn = _drawn(disks)[1:2]
    drawn[0]["serial"] = "N-OTHER"
    refused = _open(room_server, {"keys": [NVME], "displayed": drawn}, target=1)
    assert refused.status_code == 400 and "NVMe 03:00.0" in refused.text, refused.text
    assert _open(room_server, {"keys": [NVME], "displayed": [{"port": 1, "serial": "S1", "size_bytes": SIZE}]},
                 target=1).status_code == 400, "the slot the console drew is not the slot that was chosen"


def _asleep(srv) -> None:
    srv["ctx"].conn.execute("UPDATE net_devices SET last_seen = '2026-01-01T00:00:00+00:00' WHERE mac = ?", (CLONER1,))
    srv["ctx"].conn.commit()


def test_a_sleeping_cloner_binds_its_sata_and_nvme_slots_and_the_agent_still_compares_by_what_was_shown(room_server):
    # #3561 (#1954 for a key): the NVMe drawer is bound to its serial like the SATA one, decided when the cloner wakes
    # (tests/test_room_sleeping_keys_3561.py); the agent's own comparison with `shown` (`drawer_shown`) stays as the second guard
    disks = _server(room_server)
    _asleep(room_server)
    assert _open(room_server, {"ports": [1], "keys": [NVME], "displayed": _drawn(disks)[:2]}, target=2).status_code == 200
    assert _stored(room_server)["expect"] == {"1": "S1", NVME: "N1"}


def test_a_sleeping_cloner_of_only_an_nvme_drawer_is_bound_by_its_key(room_server):
    _server(room_server)
    _asleep(room_server)
    assert _open(room_server, {"keys": [NVME]}, target=1).status_code == 200
    assert _stored(room_server)["expect"] == {NVME: "N1"}


def test_a_drawer_written_in_this_round_is_not_sent_again_by_key_either(room_server):
    disks = _server(room_server)
    assert _open(room_server, {"ports": [1], "keys": [NVME, SCSI], "displayed": _drawn(disks)}).status_code == 200
    conn = room_server["ctx"].conn
    conn.execute("UPDATE room_rounds SET written_serials = ?", (json.dumps(["N1", "S1"]),))
    conn.commit()
    row = conn.execute("SELECT * FROM room_rounds WHERE state = 'active'").fetchone()
    assert room.target_keys(row, CLONER1, disks) == [SCSI]
    assert room.target_ports(row, CLONER1, disks) == []
    swapped = [{**d, "serial": "N-NEW"} if d["serial"] == "N1" else d for d in disks]
    assert room.target_keys(row, CLONER1, swapped) == [NVME, SCSI], "another disk in that connection is not the one written"
    assert room.target_keys(row, CLONER1, None) == [NVME, SCSI], "no inventory: nothing is decided"


def test_the_smallest_drive_the_image_must_fit_includes_the_chosen_nvme_drive(room_server):
    _server(room_server, disks=_disks(nvme_size=SMALL))
    only_sata = [{"mac": CLONER1, "ports": [1]}]
    with_nvme = [{"mac": CLONER1, "ports": [1], "keys": [NVME]}]
    assert room.disk_floor(room_server["ctx"].conn, only_sata)["size_bytes"] == SIZE
    floor = room.disk_floor(room_server["ctx"].conn, with_nvme)
    assert floor["size_bytes"] == SMALL and floor["dev"] == "nvme0n1" and floor["port"] is None


# --- the helpers --------------------------------------------------------------------------------------------


def test_a_disk_is_chosen_by_its_port_else_by_its_connection_key():
    assert drawer_slots.slot_of({"port": 3, "pci": "0000:03:00.0"}) == 3
    assert drawer_slots.slot_of({"port": None, "pci": "0000:03:00.0"}) == NVME
    assert drawer_slots.slot_of({"scsi": "0000:04:00.0:0:5"}) == SCSI
    assert drawer_slots.slot_of({"key": SCSI}) == SCSI, "an entry of target_disks"
    for junk in ({}, {"port": True}, {"port": "3"}, {"pci": "bad"}, {"scsi": 4}, {"key": "sata:2"}, {"key": "nvme#1"}):
        assert drawer_slots.slot_of(junk) is None, junk


def test_target_slots_items_count_ports_and_keys_and_old_items_are_ports_only():
    assert drawer_slots.item_slots({"mac": "m", "ports": [1, 2], "keys": [NVME]}) == [1, 2, NVME]
    assert drawer_slots.item_slots({"mac": "m", "ports": [2]}) == [2]
    assert drawer_slots.target_keys(["sata:1", NVME, "nvme#1", SCSI]) == [NVME, SCSI], "a hand-added nvme#n is no drawer to write to"
    assert sorted([SCSI, 2, NVME, 1], key=drawer_slots.slot_order) == [1, 2, NVME, SCSI]
    assert [drawer_slots.slot_text(s) for s in (4, NVME, SCSI)] == ["4", "NVMe 03:00.0", "SAS 04:00.0:0:5"]


def test_target_disks_has_an_entry_per_key_by_the_same_rule_as_per_port():
    inv = _disks()
    assert room.target_disks([1], inv, keys=[NVME, SCSI]) == [
        {"port": 1, "serial": "S1", "size_bytes": SIZE}, {"key": NVME, "serial": "N1", "size_bytes": SIZE},
        {"key": SCSI, "serial": "Z1", "size_bytes": SIZE}]
    twin = inv + [{**inv[1], "dev": "nvme1n1"}]
    assert room.target_disks([], twin, keys=[NVME]) == [{"key": NVME, "serial": None, "size_bytes": None}], "two claim it"
    assert room.target_disks([], inv, keys=["nvme:0000:09:00.0"]) == [
        {"key": "nvme:0000:09:00.0", "serial": None, "size_bytes": None}], "empty"
    assert room.target_disks([], inv, shown=[{"key": NVME, "serial": "N0", "size_bytes": 5}], keys=[NVME]) == [
        {"key": NVME, "serial": "N0", "size_bytes": 5}], "what the console showed, not this inventory"
    assert room.target_disks(None, inv, keys=[NVME]) is None
