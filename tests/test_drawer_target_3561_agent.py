"""#3561 slice 2 (Nadav 01/12: "NVMe and SAS/SCSI are a drawer, exactly like SATA") -- the agent's half of choosing them as a round's target.

The server sends the chosen NVMe/SAS drawers as ``session.target_keys`` (``nvme:<PCI>``, ``scsi:<PCI>:<C>:<T>``) next to
``session.target_ports`` (SATA, the ataN number), and in ``session.target_disks`` an entry ``{"key": ..., serial, size}``
beside ``{"port": ..., serial, size}``. The agent matches a drawer to a key by the connection the disk sits on
(``disk_key``), and ``drawers_bound`` compares what ``target_init`` bound with that slot -- by key where there is no port.
A round that carries only ``target_ports`` is exactly what it was.

Negative control: ``agent/lib/restore/drawerselect.sh`` back to the base (#439) -- the key list is not read, a key
slot never matches, and ``DRAWER_MAP`` is cut at its last colon.
"""

from __future__ import annotations

import json
import subprocess

import pytest
from native import requires_native
from test_agent import AGENT, BASH, REPO, posix
from test_target_identity_2448 import SECTORS, SWAPPED_HE, run, state

pytestmark = requires_native(("bash", BASH), "jq")

NVME = "nvme:0000:03:00.0"
SCSI = "scsi:0000:04:00.0:0:5"
SIZE = SECTORS * 512
KEY_STUB = 'disk_key() { cat "$SYSROOT/key.$1" 2>/dev/null; }; '


def with_keys(tmp_path, keys: dict[str, str]) -> None:
    """The connection each dev sits on (disk_key stub: slotnames.sh reads sysfs a Windows tree cannot hold)."""
    box = tmp_path / "box"
    box.mkdir(parents=True, exist_ok=True)
    for dev, key in keys.items():
        (box / f"key.{dev}").write_text(key, newline="\n")


def bound(tmp_path, disks, bind, map_, shown, keys, *, drawers=None):
    with_keys(tmp_path, keys)
    out, _calls, run_dir = run(tmp_path, disks, bind, KEY_STUB + f'DRAWER_MAP="{map_}"; echo "out=$(drawers_bound {drawers or " ".join(bind)} | tr "\\n" " ")"',
                               shown=shown)
    return out, run_dir


NVME_DISK = {"sdb": ("N1", "", SECTORS)}


def test_an_nvme_drawer_chosen_by_its_key_is_written_when_it_is_the_disk_the_console_showed(tmp_path):
    out, run_dir = bound(tmp_path, NVME_DISK, ["sdb"], f" sdb:{NVME}", [f"{NVME}|{SIZE}|N1"], {"sdb": NVME})
    assert "out=sdb" in out, out
    assert state(run_dir, "sdb")[0] == "waiting"


def test_a_scsi_drawer_chosen_by_its_key_is_written_too(tmp_path):
    out, _ = bound(tmp_path, {"sdb": ("Z1", "", SECTORS)}, ["sdb"], f" sdb:{SCSI}", [f"{SCSI}|{SIZE}|Z1"], {"sdb": SCSI})
    assert "out=sdb" in out, out


def test_sata_and_nvme_drawers_in_one_round_are_each_matched_to_their_own_slot(tmp_path):
    """DRAWER_MAP holds `dev:slot` for both: a port (2) and a key with colons -- neither is cut at the wrong colon."""
    disks = {"sdb": ("S2", 2, SECTORS), "sdc": ("N1", "", SECTORS)}
    out, _ = bound(tmp_path, disks, ["sdb", "sdc"], f" sdb:2 sdc:{NVME}", [f"2|{SIZE}|S2", f"{NVME}|{SIZE}|N1"],
                   {"sdb": "sata:2", "sdc": NVME})
    assert "out=sdb sdc" in out, out


def test_a_disk_that_sits_on_another_connection_than_the_chosen_key_is_not_written(tmp_path):
    """The drawer chosen was the NVMe at 03:00.0; the disk named sdb now sits on 04:00.0 (swapped after the choice)."""
    out, run_dir = bound(tmp_path, NVME_DISK, ["sdb"], f" sdb:{NVME}", [f"{NVME}|{SIZE}|N1"], {"sdb": "nvme:0000:04:00.0"})
    assert out.strip().endswith("out="), out
    st, err = state(run_dir, "sdb")
    assert st == "failed" and "nvme:0000:04:00.0" in err and NVME in err, (st, err)


def test_a_disk_with_no_connection_we_can_name_is_not_written_for_a_key(tmp_path):
    out, run_dir = bound(tmp_path, NVME_DISK, ["sdb"], f" sdb:{NVME}", [f"{NVME}|{SIZE}|N1"], {"sdb": ""})
    assert out.strip().endswith("out="), out
    assert "לא ידוע" in state(run_dir, "sdb")[1], state(run_dir, "sdb")


def test_a_key_drawer_swapped_for_another_disk_after_the_choice_is_not_written(tmp_path):
    """Same connection, another disk (serial N9 bound, the console showed N1): the #2448 comparison, by key."""
    out, run_dir = bound(tmp_path, {"sdb": ("N9", "", SECTORS)}, ["sdb"], f" sdb:{NVME}", [f"{NVME}|{SIZE}|N1"], {"sdb": NVME})
    assert out.strip().endswith("out="), out
    st, err = state(run_dir, "sdb")
    assert st == "failed" and SWAPPED_HE in err and NVME in err, (st, err)


# --- resolve_target_drawers: the jq half ---------------------------------------------------------------------


def resolve(tmp_path, session: dict, disks: dict[str, tuple[str, str]]) -> str:
    """``disks``: dev -> (port or "", key or ""): what disk_port and disk_key answer."""
    resp = tmp_path / "response.json"
    resp.write_text(json.dumps({"schema": 1, "known": True, "session": session}), encoding="utf-8")
    ports = " ".join(f"{dev}) echo {port};;" for dev, (port, _k) in disks.items())
    keys = " ".join(f"{dev}) echo {key};;" for dev, (_p, key) in disks.items())
    script = (
        f'export RUN_DIR={posix(tmp_path)!r} RESP={posix(resp)!r}; '
        f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/restore/drawerselect.sh; '
        'die_local() { echo "DIE: $*"; exit 0; }; '
        f'list_drawers() {{ printf "%s\\n" {" ".join(disks)}; }}; '
        f'disk_port() {{ case "$1" in {ports} esac; }}; '
        f'disk_key() {{ case "$1" in {keys} esac; }}; '
        'resolve_target_drawers; echo "DISKS:$(echo $_disks)"; echo "MAP:$DRAWER_MAP"; '
        'echo "SHOWN:$(cat "$RUN_DIR/drawer_shown" 2>/dev/null | tr "\\n" " ")"'
    )
    out = subprocess.run([BASH, "-c", script], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, cwd=str(REPO), check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


DISKS = {"sdb": ("1", "sata:1"), "sdc": ("", NVME), "sdd": ("", SCSI)}


def test_keys_next_to_ports_choose_the_drawer_each_sits_on(tmp_path):
    out = resolve(tmp_path, {"id": "ses_1", "target_ports": [1], "target_keys": [NVME, SCSI]}, DISKS)
    assert "DISKS:sdb sdc sdd" in out and f"MAP: sdb:1 sdc:{NVME} sdd:{SCSI}" in out, out


def test_a_round_of_keys_only_has_empty_target_ports_and_still_writes(tmp_path):
    """`target_ports: []` was "no selection" and died; with keys it is a round of NVMe/SAS drawers only."""
    out = resolve(tmp_path, {"id": "ses_1", "target_ports": [], "target_keys": [NVME]}, DISKS)
    assert "DIE" not in out and "DISKS:sdc" in out and f"MAP: sdc:{NVME}" in out, out


def test_target_disks_of_a_key_drawer_are_kept_for_the_comparison(tmp_path):
    session = {"id": "ses_1", "target_ports": [1], "target_keys": [NVME],
               "target_disks": [{"port": 1, "serial": "S1", "size_bytes": SIZE}, {"key": NVME, "serial": "N1", "size_bytes": SIZE}]}
    out = resolve(tmp_path, session, DISKS)
    assert f"SHOWN:1|{SIZE}|S1 {NVME}|{SIZE}|N1 " in out, out


@pytest.mark.parametrize("session", [
    {"id": "ses_1", "target_ports": [], "target_keys": []},
    {"id": "ses_1", "target_ports": None, "target_keys": [NVME]},         # no selection stays "no selection"
    {"id": "ses_1", "target_ports": [], "target_keys": ["../etc", 7, "nvme:XYZ"]},   # nothing valid to choose
    {"id": "ses_1", "target_ports": [], "target_keys": "nvme:0000:03:00.0"},
])
def test_no_valid_selection_still_stops_and_chooses_no_drawer(tmp_path, session):
    out = resolve(tmp_path, session, DISKS)
    assert "DIE:" in out and "DISKS:" not in out, out


def test_a_key_with_no_disk_on_this_machine_is_not_written_and_the_others_are(tmp_path):
    """#2201's rule, for a key: the missing drawer is said in the log; the rest of the round goes on."""
    out = resolve(tmp_path, {"id": "ses_1", "target_ports": [1], "target_keys": ["nvme:0000:09:00.0"]}, DISKS)
    assert "DIE" not in out and "DISKS:sdb" in out, out


def test_two_disks_on_one_key_do_not_map_to_exactly_one_disk(tmp_path):
    out = resolve(tmp_path, {"id": "ses_1", "target_ports": [], "target_keys": [NVME]}, {"sdc": ("", NVME), "sde": ("", NVME)})
    assert "DIE: selected drawer nvme:0000:03:00.0 does not map to exactly one disk" in out, out


def test_a_round_with_only_ports_is_what_it_was(tmp_path):
    out = resolve(tmp_path, {"id": "ses_1", "target_ports": [1]}, DISKS)
    assert "DISKS:sdb" in out and "MAP: sdb:1" in out, out
