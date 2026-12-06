"""#3830 (on #3828/#3829): `ChunkEngine._ruled` applied the GLOBAL write floor after K8 (`max(write_floor() * 8000, got)`), which put an HDD's
`--write-kbps` back at the SSD floor even though `_write_base` had given it its own. Same pattern in `_start_rate` (`left_out`) and K3's
`probe_write_kbps`. The fix: the lowest floor among the wave's own drives (`hdd_policy.disk_floors`), no new number.

The numbers are the rig's: global floor 50MB/s, an HDD with 15MB/s waves (floor 7MB/s) and an SSD, K8's answer 60,000 kbps (7.5MB/s).

**Negative control:** with `chunksend.py` (and `waveeta.py`) back at the base (#3829) the (neg) tests fail on behaviour: `--write-kbps` is 400000 (50MB/s),
not 60000; `probe_write_kbps` takes no floors.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import writerate
from server.disks import hdd_policy
from server.rounds import chunksend

from test_chunksend_2533 import rig, wait_for   # noqa: F401 -- rig is a fixture

GLOBAL = 50
K8_KBPS = 60_000                                        # 7.5MB/s: under the global floor (400000), over the HDD's (56000)


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _drive(conn, mac: str, rotational, waves=()) -> None:
    serial = mac.upper() + "1"
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)",
                 (mac, json.dumps([{"serial": serial, "model": "M", "rotational": rotational}])))
    for i, mbps in enumerate(waves):
        conn.execute("INSERT INTO drive_rates (serial, model, session_id, rate_bps, cap_bps, bytes, seconds, at)"
                     " VALUES (?, 'M', ?, 0, 0, ?, 10, '2026-11-15T00:00:00Z')", (serial, f"s{serial}{i}", mbps * 10_000_000))
    conn.commit()


def _wave(rig, conn, macs: list[str], k8: int = K8_KBPS) -> int:
    """One wave; `--write-kbps` of the command, with K8 (`write_rate`) wired to answer `k8`."""
    rig.members = macs
    engine = rig.make()
    engine.brain_conn = conn
    engine.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)
    engine.write_rate = lambda sid, part, base, serials: (k8, "k8")
    for mac in macs:
        assert rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, mbps=15)["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    cmd = rig.runner.commands[0]
    engine.stop()
    return int(cmd[cmd.index("--write-kbps") + 1])


def test_a_wave_with_an_hdd_is_not_pushed_up_to_the_global_floor_by_k8(rig, conn):
    """(neg) an HDD (floor 7) and an SSD in one wave: K8 says 7.5MB/s -> 60000, not the global 400000."""
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1, [15] * 3)
    _drive(conn, "b", 0)
    assert _wave(rig, conn, ["a", "b"]) == K8_KBPS


def test_an_ssd_only_wave_keeps_the_global_floor_after_k8(rig, conn):
    """(guard) rotational=0 only: K8's 60000 is raised to the global floor, as before."""
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 0)
    _drive(conn, "b", 0)
    assert _wave(rig, conn, ["a", "b"]) == GLOBAL * writerate.KBPS_PER_MBS


def test_the_hdd_never_goes_under_its_own_floor_after_k8(rig, conn):
    """(guard) K8 may not take the HDD under its own floor (7MB/s = 56000), only off the SSD's."""
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1, [15] * 3)
    assert _wave(rig, conn, ["a"], k8=1000) == 7 * writerate.KBPS_PER_MBS


def test_k3_probe_write_kbps_uses_the_per_drive_floors():
    """(neg) pure: an HDD (check 15, floor 7) and an SSD (check 209, floor 50): 13MB/s, not 50. No floors = as before."""
    assert chunksend.probe_write_kbps([15, 209], GLOBAL, [7, 50]) == 13 * writerate.KBPS_PER_MBS
    assert chunksend.probe_write_kbps([15, 209], GLOBAL) == GLOBAL * writerate.KBPS_PER_MBS
    assert chunksend.probe_write_kbps([30, 209], GLOBAL, [50, 50]) == GLOBAL * writerate.KBPS_PER_MBS
