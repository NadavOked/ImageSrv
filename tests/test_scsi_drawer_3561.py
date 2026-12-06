"""#3561 (Nadav 01/12): "NVMe and SAS/SCSI drives are a drawer, exactly like SATA".

First slice -- the identity. NVMe already had a connection key (`nvme:<PCI>`, #1485/#2001); a SAS/SCSI disk had none,
because its `port` (the ataN slot) is empty off an ATA controller. Now the agent reports `scsi` (`<PCI of the HBA>:<C>:<T>`)
and the server's drawer mapping knows `scsi:<that>` as a connection, so such a disk has a drawer number like the others.
NOT in this slice (stays open on #3561): choosing such a drawer as a round's target -- the selection is still by `port`.
"""

from __future__ import annotations

import pytest

from native import requires_native
from server.disks import drawer_slots
from test_agent import AGENT, BASH, posix, sh  # noqa: F401
from test_drawer_slots import CLONER1, MACHINES, _hello, room_server  # noqa: F401

KEY = "scsi:0000:03:00.0:0:5"
requires_bash = requires_native(("bash", BASH))


def test_the_mapping_accepts_a_scsi_connection_and_orders_it_after_the_nvme_ones():
    assert drawer_slots.parse(["sata:1", KEY, "nvme:0000:04:00.0"]) == ["sata:1", KEY, "nvme:0000:04:00.0"]
    assert sorted([KEY, "nvme#1", "nvme:0000:04:00.0", "sata:2"], key=drawer_slots.order) == \
        ["sata:2", "nvme:0000:04:00.0", "nvme#1", KEY]


@pytest.mark.parametrize("bad", [
    "scsi:0000:03:00.8:0:5", "scsi:0000:03:00.0:0", "scsi:0000:03:00.0:a:5", "scsi:3:00.0:0:5", "scsi:0000:03:00.0:0:5:1",
    "scsi:0000:03:00.A:0:5",
])
def test_a_malformed_scsi_connection_is_refused(bad):
    with pytest.raises(ValueError):
        drawer_slots.parse([bad])


def test_a_scsi_disk_has_a_drawer_by_its_connection_and_a_sata_port_still_wins():
    slots = ["sata:1", KEY]
    assert drawer_slots.key_of({"port": None, "pci": None, "scsi": "0000:03:00.0:0:5"}) == KEY
    assert drawer_slots.drawer_of(slots, {"port": None, "scsi": "0000:03:00.0:0:5"}) == 2
    assert drawer_slots.drawer_of(slots, {"port": 1, "scsi": "0000:03:00.0:0:5"}) == 1
    assert drawer_slots.key_of({"scsi": 7}) is None and drawer_slots.key_of({"scsi": "junk"}) is None
    assert drawer_slots.drawer_of(slots, {"scsi": "0000:09:00.0:0:1"}) is None      # not mapped = no number, not a guess


def test_the_room_numbers_a_scsi_disk_by_the_mapping_and_carries_its_connection(room_server):
    admin, anon = room_server["admin"], room_server["anon"]
    assert admin.put(f"{MACHINES}/{CLONER1}", json={"drawer_slots": ["sata:1", KEY]}).status_code == 200
    scsi = {"dev": "sdb", "size_bytes": 1000, "model": "SAS", "serial": "Z1", "removable": False,
            "scheme": "gpt", "has_data": False, "port": None, "pci": None, "scsi": "0000:03:00.0:0:5"}
    _hello(anon, CLONER1, disks=[scsi])
    machine = next(m for m in admin.get("/api/console/room").json()["machines"] if m["mac"] == CLONER1)
    assert machine["drawer_slots"] == ["sata:1", KEY]
    assert [(d["dev"], d["scsi"], d["drawer"]) for d in machine["drawer_list"]] == [("sdb", "0000:03:00.0:0:5", 2)]


def _scsi(path: str, internal: bool = True) -> str:
    """disk_scsi_json with `readlink -f` answering `path`: the parse alone (a real sysfs path holds colons, which a
    Windows test tree cannot -- the link is stubbed, not the code under test)."""
    return sh(f'readlink() {{ printf "%s\n" "{path}"; }}; disk_internal() {{ {"true" if internal else "false"}; }}; '
              f'. {posix(AGENT)}/lib/hw/disklink.sh; disk_scsi_json sda')


@requires_bash
def test_the_agent_names_the_hba_and_the_target_of_a_sas_or_scsi_disk():
    assert _scsi("/sys/devices/pci0000:00/0000:00:01.0/0000:03:00.0/host6/port-6:0/end_device-6:0/target6:0:5/6:0:5:0") \
        == ',"scsi":"0000:03:00.0:0:5"', "the HBA behind the bridge, and C:T -- not the host number"
    assert _scsi("/sys/devices/pci0000:00/0000:00:10.0/host2/target2:0:1/2:0:1:0") == ',"scsi":"0000:00:10.0:0:1"', "pvscsi"
    assert _scsi("/sys/devices/pci0000:00/0000:00:03.0/virtio0/host2/target2:0:0/2:0:0:0") == ',"scsi":"0000:00:03.0:0:0"', \
        "virtio-scsi: the PCI function, not virtio0"


@requires_bash
def test_the_agent_leaves_ata_nvme_usb_and_unreadable_paths_without_a_scsi_connection():
    null = ',"scsi":null'
    assert _scsi("/sys/devices/pci0000:00/0000:00:17.0/ata2/host1/target1:0:0/1:0:0:0") == null, "ATA is a port"
    assert _scsi("/sys/devices/pci0000:00/0000:00:1d.0/0000:03:00.0/nvme/nvme0") == null, "NVMe has its own key"
    assert _scsi("/sys/devices/pci0000:00/0000:00:14.0/usb1/1-1/1-1:1.0/host3/target3:0:0/3:0:0:0", internal=False) == null
    assert _scsi("/sys/devices/LNXSYSTM:00/VMBUS:00/abc/host0/target0:0:0/0:0:0:0") == null, "no PCI controller to name"
    assert _scsi("/sys/devices/pci0000:00/0000:00:10.0/host2/target2:0/2:0:1:0") == null, "a target we cannot read"
    assert _scsi("") == null, "an unreadable link is not a connection"
