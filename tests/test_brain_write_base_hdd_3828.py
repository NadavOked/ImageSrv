"""#3828 (LabRoot 19/11, K-WRITE rows 12245..12538): with `hdd_support` on, the base of `--write-kbps` applied the global SSD floor (74MB/s) to a
`rotational=1` drive, while the agent judged the same drive by its learned expectation (half the median of its waves, ~7MB/s).

The fix: the base uses each drive's own floor (`hdd_policy.disk_floors`, the same `floorrule.judge_floor` the agent and the repair use). The server
already knows `rotational`: it is in `net_devices.disks_json` (the hello inventory), which `hdd_policy` reads -- no new agent field.
An SSD keeps the global floor, unchanged. The evidence of the K-WRITE row carries both: `floor=` (global) and `floor[serial]=` (the drive's).

The numbers are the rig's: global floor 50MB/s (LabRoot: 74), an HDD with waves of 15MB/s -> expectation 7MB/s, a write check of 15MB/s.

**Negative control:** with every production file back at the base (`writerate.py`, `hdd_policy.py`, `chunksend.py`, `app.py`) the tests marked (neg) fail
on behaviour: the HDD's `--write-kbps` is 400000 (50MB/s), not 104000.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import floorrule, writerate
from server.disks import hdd_policy
from server.rounds import chunk_rate, chunksend

from test_chunksend_2533 import SID, rig, wait_for   # noqa: F401 -- rig is a fixture

GLOBAL = 50                                             # the rig's `write_floor`
HDD_WAVE_MBPS = 15                                      # what the HDD wrote in its past waves
HDD_FLOOR = HDD_WAVE_MBPS // 2                          # K-FLOOR: half the median = 7MB/s


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _drive(conn, mac: str, rotational, waves=()) -> None:
    serial = mac.upper() + "1"                          # the rig's serials
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)",
                 (mac, json.dumps([{"serial": serial, "model": "M", "rotational": rotational}])))
    for i, mbps in enumerate(waves):
        conn.execute("INSERT INTO drive_rates (serial, model, session_id, rate_bps, cap_bps, bytes, seconds, at)"
                     " VALUES (?, 'M', ?, 0, 0, ?, 10, '2026-11-15T00:00:00Z')", (serial, f"s{serial}{i}", mbps * 10_000_000))
    conn.commit()


def _wave(rig, conn, mac: str, check: int, *, wired: bool = True) -> tuple[int, list]:
    """One wave of one drive; returns (`--write-kbps` of the command, the K-WRITE rows)."""
    rig.members = [mac]
    engine = rig.make()
    engine.brain_conn = conn
    if wired:
        engine.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)
    assert rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, mbps=check)["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    cmd = rig.runner.commands[0]
    engine.stop()
    rows = [json.loads(r["evidence_json"]) for r in conn.execute("SELECT evidence_json FROM brain_decisions WHERE rule = 'K-WRITE'")]
    return int(cmd[cmd.index("--write-kbps") + 1]), rows


def test_an_hdd_with_history_gets_a_base_by_its_own_expectation(rig, conn):
    """(neg) HDD, hdd_support on, ~15MB/s waves: check 15 x 0.9 = 13MB/s > its floor 7 -> 13MB/s; not the global 50."""
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1, [HDD_WAVE_MBPS] * 3)
    kbps, rows = _wave(rig, conn, "a", HDD_WAVE_MBPS)
    assert kbps == 13 * writerate.KBPS_PER_MBS
    ev = rows[-1]
    assert f"floor={GLOBAL}MB/s" in ev and f"floor[A1]={HDD_FLOOR}MB/s" in ev       # both values, shadow-recorded


def test_an_ssd_keeps_the_global_floor(rig, conn):
    """(guard) rotational=0, check 30 x 0.9 = 27 < 50: the global floor, exactly as before, and no per-drive line in the evidence."""
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 0)
    kbps, rows = _wave(rig, conn, "a", 30)
    assert kbps == GLOBAL * writerate.KBPS_PER_MBS
    assert not any(e.startswith("floor[") for e in rows[-1])


def test_an_hdd_with_no_wave_uses_the_estimate_and_hdd_support_off_keeps_the_global_floor(rig, conn):
    """(neg) no wave: the K-FLOOR estimate (20MB/s), still not 50. (guard) switch off: the agent refuses the drive anyway; the base stays global."""
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1)
    kbps, _rows = _wave(rig, conn, "a", 15)
    assert kbps == max(floorrule.INITIAL_MBPS, 13) * writerate.KBPS_PER_MBS
    assert hdd_policy.disk_floors(conn, [("a", "A1")]) == {"A1": floorrule.INITIAL_MBPS}
    db.set_setting(conn, hdd_policy.SETTING, "false")
    assert hdd_policy.disk_floors(conn, [("a", "A1")]) == {}


def test_the_slowest_drive_sets_the_pace_with_per_drive_floors():
    """(neg) pure: HDD (floor 7, check 15) and an SSD (floor 50, check 209): the HDD sets 13; with the global floor it was 50."""
    call = writerate.judge_base([("H", 15), ("S", 209)], {}, GLOBAL, floors={"H": HDD_FLOOR, "S": GLOBAL})
    assert call.kbps == 13 * writerate.KBPS_PER_MBS and call.clamped is False
    assert f"floor[H]={HDD_FLOOR}MB/s" in call.evidence and "floor=50MB/s" in call.evidence
    old = writerate.judge_base([("H", 15), ("S", 209)], {}, GLOBAL)
    assert old.kbps == GLOBAL * writerate.KBPS_PER_MBS and old.clamped is True       # no floors given: as before (#3822)


def test_a_failing_floor_lookup_is_the_global_floor(rig, conn):
    """(guard) the learning never stops a wave: an exception in `write_floors` = the global floor."""
    rig.members = ["a"]
    engine = rig.make()
    engine.write_floors = lambda pairs: 1 / 0
    assert engine._floors([("a", "A1")]) == {}
    engine.stop()


def test_the_command_keeps_the_hdd_pace_with_k8_wired(rig, conn):
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1, [HDD_WAVE_MBPS])
    rig.members = ["a"]
    engine = rig.make()
    engine.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)
    engine.write_rate = lambda sid, part, base, serials: chunk_rate.write_rate(conn, sid, part, base, serials)
    assert rig.tell("a", 1, "listening", {"A1": []}, mbps=15)["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    cmd = rig.runner.commands[0]
    kbps = int(cmd[cmd.index("--write-kbps") + 1])
    assert kbps == 104000, kbps


def test_both_start_and_write_rate_leave_out_the_hdd_that_fell_behind(rig, conn):
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1, [HDD_WAVE_MBPS])
    _drive(conn, "b", 0)
    rig.members = ["a", "b"]
    engine = rig.make()
    engine.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)
    engine.write_history = lambda serial: (20 if serial == "A1" else 200, "ses_old")
    seen = []
    engine.wave_start = lambda sid, bits, probes: seen.append(probes) or bits
    for mac, check in [("a", 15), ("b", 120)]:
        assert rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, mbps=check)["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    assert seen == [{("b", "B1"): 120}]
    cmd = rig.runner.commands[0]
    kbps = int(cmd[cmd.index("--write-kbps") + 1])
    assert kbps == 864000, kbps


@pytest.mark.parametrize(("checks", "mbps", "verdict", "clamped"), [
    ([("H", 15), ("S", None)], 13, writerate.PACE, False),
    ([("H", 5), ("S", None)], 7, writerate.PACE, True),
    ([("H", None), ("S", 120)], 7, writerate.FLOOR, False),
])
def test_a_missing_check_contributes_only_its_own_floor(checks, mbps, verdict, clamped):
    floors = {"H": HDD_FLOOR, "S": GLOBAL}
    assert writerate.pace_kbps(checks, GLOBAL, floors) == (mbps * writerate.KBPS_PER_MBS, HDD_FLOOR)
    call = writerate.judge_base(checks, {}, GLOBAL, floors=floors)
    assert (call.kbps, call.verdict, call.clamped) == (mbps * writerate.KBPS_PER_MBS, verdict, clamped)


def test_clamp_compares_the_pace_setting_drives_own_check_and_floor():
    call = writerate.judge_base([("S", 5), ("H", 15)], {}, GLOBAL, floors={"H": HDD_FLOOR})
    assert call.kbps == 104000
    assert call.clamped is False and call.measured_mbs is None
    assert "clamped=floor" not in call.evidence


def test_a_failing_disk_floor_lookup_keeps_other_disks_floors(rig, conn):
    db.set_setting(conn, hdd_policy.SETTING, "true")
    _drive(conn, "a", 1)
    _drive(conn, "b", 1, [HDD_WAVE_MBPS])
    conn.execute("UPDATE net_devices SET disks_json = ? WHERE mac = 'a'",
                 (json.dumps([{"serial": "A1", "rotational": 1, "model": ["M"]}]),))
    conn.commit()
    engine = rig.make()
    engine.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)
    assert engine._floors([("a", "A1"), ("b", "B1")]) == {"B1": HDD_FLOOR}
