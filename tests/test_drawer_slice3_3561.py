"""#3561 slice 3 (Nadav 01/12: "NVMe and SAS/SCSI are a drawer, exactly like SATA") -- what slice 2 left behind a refusal.

Slice 2 let an NVMe or a SAS drawer be chosen as a round's target (`target_slots[].keys`), and refused three things by name
because they were tied to `port`: a model of drivers per disk, a computer name per disk, and a production line. Those refusals
are gone. A drawer is now named by its *slot* -- the `port` for SATA, the connection key for NVMe/SAS -- everywhere:

  drivers      `driver_models[]` carry `key` instead of `port`; the hello gives `session.driver_keys` beside `driver_ports`;
               `GET /agent/drivers` is asked with `key=`
  names        `hostnames.names[]` carry `key`; `session.hostnames` is `{"<port or key>": name}`
  line         `prodline_disks.port` holds the key; `insert`, `removable` and the reports carry it
  ledger       `write_ledger` follows an NVMe/SAS disk, so a drawer that was cut is asked about (and followed when it moves)
  suggest      `GET /room/suggest` proposes an NVMe/SAS drawer: `keys` in the item, `key` in the drawer

Negative control: server/rounds/{room,room_drivers,room_names,prodline,ledger,interrupt,suggest}.py, server/console/drivers.py
and server/agent/hello.py back to the base together (#439) -- see the PR.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from conftest import hello_body
from test_drawer_slots import CLONER1, MACHINES, room_server  # noqa: F401 -- `room_server` is a fixture
from test_drawer_target_3561 import NVME, SCSI, SIZE, _disks, _drawn, _open, _server
from test_room_drivers import M70Q, _install, _pkg

from server.disks import drawer_slots
from server.rounds import interrupt, ledger, prodline, room_drivers, room_names

BOOT_A = "11111111-1111-4111-8111-111111111111"
BOOT_B = "22222222-2222-4222-8222-222222222222"
AGENT = "/api/v1/agent"


def _wave(srv, item, target, **extra) -> str:
    disks = _server(srv)
    chosen = set(drawer_slots.item_slots(item))
    shown = [x for x in _drawn(disks) if drawer_slots.slot_of(x) in chosen]       # what the console drew in the chosen slots
    assert _open(srv, {**item, "displayed": shown}, target=target, **extra).status_code == 200
    return srv["ctx"].conn.execute("SELECT wave_session_id FROM room_rounds").fetchone()[0]


def _round(srv):
    return srv["ctx"].conn.execute("SELECT * FROM room_rounds WHERE state = 'active'").fetchone()


# --- drivers ------------------------------------------------------------------------------------------------


def test_a_model_of_drivers_is_chosen_for_an_nvme_and_a_sas_drawer_by_key(room_server):
    _install(room_server, _pkg("m70q-nic", [M70Q]))
    models = [{"mac": CLONER1, "port": 1, **M70Q}, {"mac": CLONER1, "key": NVME, **M70Q}, {"mac": CLONER1, "key": SCSI, **M70Q}]
    wave = _wave(room_server, {"ports": [1], "keys": [NVME, SCSI]}, 3, driver_models=models)
    stored = json.loads(_round(room_server)["driver_models_json"])
    assert [(m.get("port"), m.get("key")) for m in stored] == [(1, None), (None, NVME), (None, SCSI)]
    session = room_server["anon"].post(f"{AGENT}/hello", json={**hello_body(CLONER1), "disks": _disks()}).json()["session"]
    assert session["driver_ports"] == [1] and session["driver_keys"] == [NVME, SCSI]
    asked = room_server["anon"].get(f"{AGENT}/drivers?mac={CLONER1}&session={wave}&key={NVME}").json()
    assert asked["chosen"] == M70Q and [p["name"] for p in asked["packages"]] == ["m70q-nic"]


def test_a_drawer_without_a_model_is_not_chosen_and_a_round_with_no_nvme_model_sends_no_driver_keys(room_server):
    _install(room_server, _pkg("m70q-nic", [M70Q]))
    wave = _wave(room_server, {"ports": [1], "keys": [NVME]}, 2, driver_models=[{"mac": CLONER1, "port": 1, **M70Q}])
    anon = room_server["anon"]
    assert anon.get(f"{AGENT}/drivers?mac={CLONER1}&session={wave}&key={NVME}").json() == {"ok": True, "chosen": None, "packages": []}
    session = anon.post(f"{AGENT}/hello", json={**hello_body(CLONER1), "disks": _disks()}).json()["session"]
    assert session["driver_ports"] == [1] and "driver_keys" not in session, "an old agent sees the round it always saw"


@pytest.mark.parametrize("item,why", [
    ({"mac": CLONER1, "key": SCSI}, "a drawer that is not a target of the round"),
    ({"mac": CLONER1, "key": "sata:1"}, "a SATA key: SATA is chosen by port"),
    ({"mac": CLONER1, "key": "nvme#1"}, "a drawer no disk has shown yet"),
    ({"mac": CLONER1, "key": 7}, "a key that is not a string"),
    ({"mac": CLONER1}, "no slot at all"),
])
def test_a_driver_choice_for_a_key_that_is_not_a_target_is_refused_by_name(room_server, item, why):
    _install(room_server, _pkg("m70q-nic", [M70Q]))
    disks = _server(room_server)
    refused = _open(room_server, {"ports": [1], "keys": [NVME], "displayed": _drawn(disks)[:2]}, target=2,
                    driver_models=[{**item, **M70Q}])
    assert refused.status_code == 400, (why, refused.text)
    assert room_server["ctx"].conn.execute("SELECT COUNT(*) FROM room_rounds").fetchone()[0] == 0


def test_the_same_nvme_drawer_twice_for_drivers_is_refused_and_named(room_server):
    _install(room_server, _pkg("m70q-nic", [M70Q]))
    disks = _server(room_server)
    twice = [{"mac": CLONER1, "key": NVME, **M70Q}] * 2
    refused = _open(room_server, {"keys": [NVME], "displayed": _drawn(disks)[1:2]}, target=1, driver_models=twice)
    assert refused.status_code == 400 and "NVMe 03:00.0" in refused.text and "פעמיים" in refused.text, refused.text


def test_the_agent_is_asked_for_a_drawer_by_port_or_by_key_never_both_and_never_neither(room_server):
    wave = _wave(room_server, {"keys": [NVME]}, 1)
    anon = room_server["anon"]
    for query in (f"&port=1&key={NVME}", "", "&key=sata:1", "&key=garbage"):
        answer = anon.get(f"{AGENT}/drivers?mac={CLONER1}&session={wave}{query}")
        assert answer.status_code == 400 and answer.json()["code"] == "bad_query", query
    assert anon.get(f"{AGENT}/drivers?mac={CLONER1}&key={NVME}").status_code == 400, "a key without a session"


def test_the_driver_helpers_name_a_slot_by_port_or_by_key(room_server):
    chosen = room_drivers.validate(
        [{"mac": CLONER1, "key": SCSI, **M70Q}, {"mac": CLONER1, "port": 2, **M70Q}],
        [{"mac": CLONER1, "ports": [2], "keys": [SCSI]}],
        [_pkg("m70q-nic", [M70Q])])
    assert chosen == [{"mac": CLONER1, "port": 2, **M70Q}, {"mac": CLONER1, "key": SCSI, **M70Q}], "ports first, then keys"


# --- names --------------------------------------------------------------------------------------------------


def test_a_computer_name_is_chosen_for_an_nvme_and_a_sas_drawer_by_key(room_server):
    names = {"names": [{"mac": CLONER1, "port": 1, "name": "LAB-01"}, {"mac": CLONER1, "key": NVME, "name": "LAB-02"},
                       {"mac": CLONER1, "key": SCSI, "name": "LAB-03"}]}
    _wave(room_server, {"ports": [1], "keys": [NVME, SCSI]}, 3, hostnames=names)
    assert json.loads(_round(room_server)["hostnames_json"])["names"] == names["names"]
    session = room_server["anon"].post(f"{AGENT}/hello", json={**hello_body(CLONER1), "disks": _disks()}).json()["session"]
    assert session["hostnames"] == {"1": "LAB-01", NVME: "LAB-02", SCSI: "LAB-03"}


@pytest.mark.parametrize("names,fragment", [
    ([{"mac": CLONER1, "key": NVME, "name": "LAB-02"}], "חסר שם מחשב ל-1 דיסקים (הראשון: SATA 0"),
    ([{"mac": CLONER1, "port": 1, "name": "LAB-01"}], "חסר שם מחשב ל-1 דיסקים (הראשון: NVMe 03:00.0"),
    ([{"mac": CLONER1, "port": 1, "name": "LAB-01"}, {"mac": CLONER1, "key": NVME, "name": "LAB-02"},
      {"mac": CLONER1, "key": SCSI, "name": "LAB-03"}], "שאינו בין דיסקי היעד"),
    ([{"mac": CLONER1, "port": 1, "name": "LAB-01"}, {"mac": CLONER1, "key": NVME, "name": "LAB-02"},
      {"mac": CLONER1, "key": NVME, "name": "LAB-03"}], "נשלחו שני שמות"),
])
def test_a_missing_or_foreign_name_for_a_key_is_refused_by_the_connection_it_names(room_server, names, fragment):
    disks = _server(room_server)
    refused = _open(room_server, {"ports": [1], "keys": [NVME], "displayed": _drawn(disks)[:2]}, target=2, hostnames={"names": names})
    assert refused.status_code == 400 and fragment in refused.text, refused.text
    assert room_server["ctx"].conn.execute("SELECT COUNT(*) FROM room_rounds").fetchone()[0] == 0


def test_the_names_of_a_machine_are_keyed_by_the_slot_in_the_order_ports_then_keys():
    row = {"hostnames_json": json.dumps({"names": [
        {"mac": CLONER1, "key": SCSI, "name": "C"}, {"mac": CLONER1, "port": 2, "name": "A"},
        {"mac": "aa:bb:cc:00:00:99", "port": 2, "name": "Z"}], "os": None})}
    assert room_names.for_mac(row, CLONER1) == {"2": "A", SCSI: "C"}
    assert room_names.for_mac(None, CLONER1) is None


# --- a production line --------------------------------------------------------------------------------------


def _line(srv, target=5):
    names = {"names": [{"mac": CLONER1, "port": 1, "name": "L-01"}, {"mac": CLONER1, "key": NVME, "name": "L-02"}],
             "queue": ["L-03", "L-04", "L-05"]}
    _wave(srv, {"ports": [1], "keys": [NVME]}, target, hostnames=names)
    return srv["ctx"].conn


def test_a_machine_counts_its_nvme_and_sas_drawers_among_its_drawers(room_server):
    _server(room_server)
    assert prodline.machine_drawers(room_server["ctx"].conn, CLONER1) == 3, "sata:1, the NVMe and the SAS"


def test_more_disks_than_drawers_with_an_nvme_drawer_is_a_production_line_with_a_row_per_disk(room_server):
    conn = _line(room_server)
    rows = [dict(r) for r in conn.execute("SELECT seq, name, mac, port, state FROM prodline_disks ORDER BY seq")]
    assert [(r["name"], r["port"], r["state"]) for r in rows] == [
        ("L-01", 1, "writing"), ("L-02", NVME, "writing"), ("L-03", None, "queued"), ("L-04", None, "queued"), ("L-05", None, "queued")]
    view = room_server["admin"].get("/api/console/room").json()["round"]["production_line"]
    assert [d["port"] for d in view["disks"][:2]] == [1, NVME] and view["target"] == 5


def test_a_production_line_takes_the_disk_that_replaces_an_nvme_one_and_hands_it_the_next_name(room_server):
    conn = _line(room_server)
    rnd = _round(room_server)
    gone = [{"dev": "nvme0n1", "serial": "N1", "state": "done", "detached": True}]
    assert prodline.note_report(conn, rnd, CLONER1, gone)["removable"] == [NVME], "ready to pull: by the connection"
    answer = prodline.note_report(conn, rnd, CLONER1, [{**gone[0], "removed": True}])
    assert answer["insert"] == {NVME: "L-03"} and answer["removable"] == [], "the slot keeps the next name for the disk that goes in"
    fresh = [{"dev": "nvme0n1", "serial": "N2", "state": "writing", "key": NVME}]
    answer = prodline.note_report(conn, rnd, CLONER1, fresh)
    assert answer["names"]["N2"] == "L-03" and answer["insert"] == {}, "it took the name kept for its drawer"
    row = conn.execute("SELECT port, serial FROM prodline_disks WHERE name = 'L-03'").fetchone()
    assert (row["port"], row["serial"]) == (NVME, "N2")


def test_a_target_is_known_by_its_port_else_by_the_key_it_reports_else_by_the_inventory(room_server):
    conn = _line(room_server)
    got = prodline.identities(conn, CLONER1, [
        {"dev": "sda", "serial": "S1", "port": 1},                       # SATA: as always
        {"dev": "zzz", "serial": "N9", "key": NVME},                     # NVMe/SAS: the key it reports
        {"dev": "sdb", "serial": "Z1"},                                  # nothing reported: the inventory's SAS connection
        {"dev": "nope", "serial": "X"}])                                 # no slot anywhere: not a disk of the line
    assert [(s, slot) for _t, s, slot in got] == [("S1", 1), ("N9", NVME), ("Z1", SCSI)]


# --- the write ledger and "the drawer moved" -----------------------------------------------------------------


def test_the_ledger_follows_an_nvme_and_a_sas_disk_by_its_connection():
    got = ledger.identities([1, NVME, SCSI], _disks())
    assert [(d["port"], d["serial"]) for d in got] == [(1, "S1"), (NVME, "N1"), (SCSI, "Z1")]
    twice = _disks() + [{**_disks()[1], "dev": "nvme1n1"}]
    assert [d["serial"] for d in ledger.identities([NVME], twice)] == [], "two disks claim the connection: none is known"


def _cloner_hello(srv, disks, boot):
    body = {**hello_body(CLONER1), "disks": disks, "boot_id": boot, "joining": True}
    return srv["anon"].post(f"{AGENT}/hello", json=body).json()


def _running(srv) -> str:
    disks = _server(srv)
    assert _open(srv, {"keys": [NVME, SCSI], "displayed": _drawn(disks)[1:]}, target=2).status_code == 200
    for _ in range(3):
        session = _cloner_hello(srv, disks, BOOT_A)["session"]
        if session is not None and session["state"] == "running":
            body = {"session_id": session["id"], "mac": CLONER1, "state": "writing", "targets": [
                {"dev": dev, "bytes_written": 40, "bytes_total": 100, "state": "writing"} for dev in ("nvme0n1", "sdb")]}
            assert srv["anon"].post(f"{AGENT}/progress", json=body).status_code == 200
            return session["id"]
    raise AssertionError(session)


def test_a_cloner_that_was_cut_with_only_nvme_and_sas_drawers_is_asked_about(room_server):
    """Before: a round of only NVMe/SAS drawers had `target_ports == []`, so nothing was logged and nothing was asked --
    the disk that was cut was written again by the next wave on its own."""
    _running(room_server)
    conn = room_server["ctx"].conn
    assert [(r["port"], r["serial"]) for r in conn.execute("SELECT port, serial FROM write_ledger ORDER BY port")] == [
        (NVME, "N1"), (SCSI, "Z1")]
    assert _cloner_hello(room_server, _disks(), BOOT_B)["session"] is None, "the wave is not handed again: it asks first"
    answer = _cloner_hello(room_server, _disks(), BOOT_B)
    assert answer["interrupt"] == {"round_id": _round(room_server)["id"], "disks": [
        {"port": NVME, "was_port": NVME}, {"port": SCSI, "was_port": SCSI}]}
    ask = room_server["admin"].get("/api/console/room").json()["round"]["interrupt"]
    assert ask["disks"] == 2 and ask["machines"][0]["disks"][0] == {
        "serial": "N1", "size_bytes": SIZE, "model": "NVMe SSD", "was_port": NVME, "port": NVME}


def test_a_disk_that_moved_to_another_nvme_drawer_is_followed_by_its_key(room_server):
    _running(room_server)
    other = "nvme:0000:05:00.0"
    moved = [{**d, "pci": "0000:05:00.0"} if d["serial"] == "N1" else d for d in _disks()]
    _cloner_hello(room_server, moved, BOOT_B)
    conn = room_server["ctx"].conn
    rnd = _round(room_server)
    interrupt._follow_moved(conn, rnd, interrupt.asks(conn, rnd["id"]))
    item = json.loads(_round(room_server)["target_slots_json"])[0]
    assert item["keys"] == sorted([other, SCSI]) and item["ports"] == [], "the choice went with the disk; the other drawer stayed"


def test_a_disk_that_moved_from_an_nvme_drawer_to_a_sata_one_leaves_the_keys(room_server):
    """The two lists are kept apart: a SATA slot goes to `ports`, and the NVMe key it left is dropped (and `keys` with it)."""
    _running(room_server)
    moved = [{**d, "pci": None, "port": 2} if d["serial"] == "N1" else d for d in _disks()]
    _cloner_hello(room_server, moved, BOOT_B)
    conn = room_server["ctx"].conn
    rnd = _round(room_server)
    interrupt._follow_moved(conn, rnd, interrupt.asks(conn, rnd["id"]))
    item = json.loads(_round(room_server)["target_slots_json"])[0]
    assert item["ports"] == [2] and item["keys"] == [SCSI], "the NVMe key it left is dropped, the SAS one stays"


# --- the server's suggestion ---------------------------------------------------------------------------------


def _numbered(srv, mapping, disks):
    admin = srv["admin"]
    mac = "aa:bb:cc:00:03:01"
    assert admin.post("/api/console/machines", json={"mac": mac, "name": "1", "group_id": "grp_CLONERS"}).status_code == 200
    assert admin.put(f"{MACHINES}/{mac}", json={"drawer_slots": mapping}).status_code == 200
    assert srv["anon"].post(f"{AGENT}/hello", json={**hello_body(mac), "disks": disks}).status_code == 200
    return mac


def _suggest(srv, n):
    out = srv["deploy"].get(f"/api/console/room/suggest?target_drives={n}").json()
    return out, [m for m in out["machines"] if m["number"] is not None]


def test_the_suggestion_includes_the_nvme_and_the_sas_drawer_of_a_numbered_cloner(room_server):
    mac = _numbered(room_server, ["sata:1", NVME, SCSI], _disks())
    out, machines = _suggest(room_server, 3)
    assert out["selected"] == [{"mac": mac, "ports": [1], "keys": [NVME, SCSI]}] and out["selected_count"] == 3
    drawers = machines[0]["drawers"]
    assert [(d["port"], d["key"], d["state"]) for d in drawers] == [(1, None, "selected"), (None, NVME, "selected"), (None, SCSI, "selected")]
    assert _open(room_server, out["selected"][0], target=3).status_code == 200, "the proposal is the shape POST /room takes"


def test_the_suggestion_stops_at_the_requested_count_and_skips_a_red_nvme_drive(room_server):
    _numbered(room_server, ["sata:1", NVME, SCSI], _disks(nvme_smart="fail"))
    out, machines = _suggest(room_server, 3)
    assert out["selected"][0]["ports"] == [1] and out["selected"][0]["keys"] == [SCSI]
    nvme = next(d for d in machines[0]["drawers"] if d["key"] == NVME)
    assert nvme["state"] == "red" and nvme["reason_he"]
    assert out["shortfall"] == 1


def test_a_suggestion_of_sata_drawers_only_has_no_keys_field(room_server):
    mac = _numbered(room_server, ["sata:1", NVME, SCSI], _disks()[:1])
    out, _machines = _suggest(room_server, 1)
    assert out["selected"] == [{"mac": mac, "ports": [1]}], "exactly the old shape"


def test_a_connection_that_is_not_in_the_mapping_is_not_proposed(room_server):
    _numbered(room_server, ["sata:1"], _disks())
    out, machines = _suggest(room_server, 3)
    assert out["selected"][0]["ports"] == [1] and "keys" not in out["selected"][0]
    assert {d["state"] for d in machines[0]["drawers"] if d["key"] is not None} == {"absent"}

