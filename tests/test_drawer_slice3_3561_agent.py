"""#3561 slice 3 (Nadav 01/12: "NVMe and SAS/SCSI are a drawer, exactly like SATA") -- the agent's half of what slice 2 refused.

The server now names a drawer by its *slot*: the `port` for SATA, the connection key (`nvme:...`, `scsi:...`) for NVMe/SAS.
The agent follows:

  disk_slot / target_slot_key  (slotnames.sh)   the slot of a drive: its port, else the key it sits on / the round chose it by
  name_drawers                 (drawernames.sh) `session.hostnames` is read by that slot
  stage_drawer_drivers         (postdeploy.sh)  `session.driver_ports` and `session.driver_keys`; the server is asked `key=`
  prodline_seen / _pl_port     (prodline.sh)    a disk pushed into an NVMe/SAS drawer of a production line has a slot too
  drawer_back_json             (drawerplug.sh)  a pulled target reports `"key"` when it has no port
  lc_pull_ports / lc_pull_open (lcpull.sh)      the cloner's own screen may name a drawer by key; the round is opened with `keys`
  usb_map_conns / _um_view     (usbmap*.sh)     the clone stick's connections window lists `scsi:` rows

Negative control: agent/lib/{hw/slotnames,postdeploy/drawernames,postdeploy/postdeploy,restore/prodline,restore/drawerplug,
localclone/lcpull,usb/usbmap,usb/usbmapwin}.sh back to the base together (#439) -- see the PR.
"""

from __future__ import annotations

import json
import subprocess

import pytest
from native import requires_native
from test_agent import AGENT, BASH, REPO, posix

pytestmark = requires_native(("bash", BASH), "jq")

NVME = "nvme:0000:03:00.0"
SCSI = "scsi:0000:04:00.0:0:5"
LIB = posix(AGENT) + "/lib"


def sh(tmp_path, script: str, *, resp: dict | None = None) -> str:
    """Runs `script` with RUN_DIR (and RESP, when given) set up and the log/json helpers loaded. Returns stdout."""
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "log").touch()
    if resp is not None:
        (run / "response.json").write_text(json.dumps(resp), encoding="utf-8")
    head = (f'export RUN_DIR={posix(run)!r} RESP={posix(run)}/response.json LOG_FILE={posix(run)}/log SYSROOT={posix(tmp_path)!r}; '
            f'. {LIB}/core/common.sh; . {LIB}/core/jsonq.sh; ')
    out = subprocess.run([BASH, "-c", head + script], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                         cwd=str(REPO), check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


# --- the slot of a drive ------------------------------------------------------------------------------------

# disk_port / disk_pci_json / disk_scsi_json are what diskinfo.sh and disklink.sh answer from sysfs; here a table
SLOT_STUBS = (
    f'. {LIB}/hw/slotnames.sh; '
    'disk_port() { case "$1" in sda) echo 3;; *) :;; esac; }; '
    'disk_pci_json() { case "$1" in nvme0n1) printf \',"pci":"0000:03:00.0"\';; *) printf \',"pci":null\';; esac; }; '
    'disk_scsi_json() { case "$1" in sdb) printf \',"scsi":"0000:04:00.0:0:5"\';; *) printf \',"scsi":null\';; esac; }; '
)


def test_a_drive_is_chosen_by_its_port_else_by_the_connection_it_sits_on(tmp_path):
    out = sh(tmp_path, SLOT_STUBS + 'for d in sda nvme0n1 sdb sdz; do echo "$d=[$(disk_slot $d)]"; done')
    assert out.split() == ["sda=[3]", f"nvme0n1=[{NVME}]", f"sdb=[{SCSI}]", "sdz=[]"], out


def test_the_key_of_a_drawer_is_the_one_the_round_chose_even_when_its_disk_is_gone(tmp_path):
    out = sh(tmp_path, SLOT_STUBS + f'DRAWER_MAP=" sdc:{NVME} sda:3"; '
             'echo "gone=[$(target_slot_key sdc)] sata=[$(target_slot_key sda)] live=[$(target_slot_key sdb)] none=[$(target_slot_key sdz)]"')
    assert out.strip() == f"gone=[{NVME}] sata=[] live=[{SCSI}] none=[]", out


# --- the computer name of a drawer --------------------------------------------------------------------------

NAME_STUBS = (
    f'. {LIB}/postdeploy/drawernames.sh; '
    'log() { :; }; assert_target() { return 0; }; target_set() { echo "SET $1 $2 $3"; }; '
    'disk_slot() { case "$1" in sdb) echo 1;; sdc) echo "' + NVME + '";; sdd) echo "' + SCSI + '";; esac; }; '
    'write_hostname() { echo "NAME $1 $3" >> "$RUN_DIR/trace"; printf \'{"ok":true}\\n\'; }; '
)


def _targets(tmp_path, states: dict[str, str]) -> None:
    for dev, state in states.items():
        d = tmp_path / "run" / "targets" / dev
        d.mkdir(parents=True, exist_ok=True)
        (d / "state").write_text(state, encoding="utf-8")


def test_every_drawer_is_named_by_its_slot_a_port_or_a_connection_key(tmp_path):
    _targets(tmp_path, {"sdb": "done", "sdc": "done", "sdd": "done"})
    hostnames = {"1": "LAB-01", NVME: "LAB-02", SCSI: "LAB-03"}
    out = sh(tmp_path, NAME_STUBS + 'name_drawers sdb sdc sdd; cat "$RUN_DIR/trace"', resp={"session": {"hostnames": hostnames, "hostname_os": None}})
    assert out.splitlines() == ["NAME sdb LAB-01", "NAME sdc LAB-02", "NAME sdd LAB-03"], out


def test_a_drawer_with_no_name_for_its_slot_is_said_not_written_under_another_name(tmp_path):
    _targets(tmp_path, {"sdb": "done", "sdc": "done"})
    out = sh(tmp_path, NAME_STUBS + 'name_drawers sdb sdc; cat "$RUN_DIR/trace"', resp={"session": {"hostnames": {"1": "LAB-01"}, "hostname_os": None}})
    assert "NAME sdb LAB-01" in out and "NAME sdc" not in out
    assert f"SET sdc done שם המחשב לא נכתב: השרת לא שלח שם לחריץ {NVME}" in out, out


# --- the drivers of a drawer --------------------------------------------------------------------------------


def _stage_script(extra: str = "") -> str:
    return (f'. {LIB}/postdeploy/postdeploy.sh; '
            'log() { :; }; disk_slot() { case "$1" in sdb) echo 1;; sdc) echo "' + NVME + '";; sdd) echo "' + SCSI + '";; esac; }; '
            '_stage_drivers() { echo "STAGE $1 slot=$DR_PORT session=$DR_SESSION"; }; ' + extra)


def test_the_drivers_are_staged_for_the_ports_and_the_keys_the_server_listed_and_no_other(tmp_path):
    _targets(tmp_path, {"sdb": "done", "sdc": "done", "sdd": "done"})
    session = {"driver_ports": [1], "driver_keys": [NVME]}
    out = sh(tmp_path, _stage_script('stage_drawer_drivers ses_1 /m.json sdb sdc sdd'), resp={"session": session})
    assert out.splitlines() == ["STAGE sdb slot=1 session=ses_1", f"STAGE sdc slot={NVME} session=ses_1"], out


def test_a_round_with_no_driver_list_asks_nothing(tmp_path):
    _targets(tmp_path, {"sdb": "done", "sdc": "done"})
    for session in ({"driver_ports": None}, {"driver_ports": []}, {}):
        assert sh(tmp_path, _stage_script('stage_drawer_drivers ses_1 /m.json sdb sdc'), resp={"session": session}) == "", session


def test_only_a_drawer_written_in_full_is_staged_even_by_key(tmp_path):
    _targets(tmp_path, {"sdb": "done", "sdc": "failed"})
    out = sh(tmp_path, _stage_script('stage_drawer_drivers ses_1 /m.json sdb sdc'),
             resp={"session": {"driver_ports": [1], "driver_keys": [NVME]}})
    assert out.splitlines() == ["STAGE sdb slot=1 session=ses_1"], out


def _asked(tmp_path, slot: str) -> str:
    """The URL `_stage_drivers` asks the server for a drawer: everything before it is stubbed to let it through."""
    script = (f'. {LIB}/postdeploy/postdeploy.sh; log() {{ :; }}; assert_target() {{ return 0; }}; MAC=aa:bb; SERVER=http://srv; '
              'manifest_plan() { echo "1|0|windows|x"; }; manifest_plan_all() { manifest_plan "$1"; }; '   # #3627: restore.sh's, not loaded here
              'http_get() { echo "$1" > "$RUN_DIR/asked"; return 1; }; _drivers_result() { :; }; '
              f'DR_PORT="{slot}"; DR_SESSION=ses_1; DR_OUT={posix(tmp_path)}/d.json; _stage_drivers sdb /m.json; cat "$RUN_DIR/asked"')
    return sh(tmp_path, script).strip()


def test_the_server_is_asked_for_a_sata_drawer_by_port_and_for_an_nvme_one_by_key(tmp_path):
    assert _asked(tmp_path, "2") == "http://srv/api/v1/agent/drivers?mac=aa:bb&session=ses_1&port=2"
    assert _asked(tmp_path, NVME) == f"http://srv/api/v1/agent/drivers?mac=aa:bb&session=ses_1&key={NVME}"


# --- a production line: a disk pushed into an NVMe/SAS drawer --------------------------------------------------

LINE_STUBS = (
    f'. {LIB}/restore/prodline.sh; '
    'log() { :; }; disk_slot() { case "$1" in nvme1n1) echo "' + NVME + '";; sdb) echo 2;; esac; }; '
    'target_slot_key() { case "$1" in nvme0n1) echo "' + NVME + '";; esac; }; '
    'prodline_on() { return 0; }; _pl_heard() { return 0; }; _pl_out() { echo "OUT $1 $3"; }; '
)


def test_a_disk_pushed_into_an_nvme_drawer_has_a_slot_and_is_listed_for_the_round(tmp_path):
    run = tmp_path / "run"
    (run / "targets" / "nvme0n1").mkdir(parents=True)
    (run / "targets" / "nvme0n1" / "state").write_text("done", encoding="utf-8")
    (run / "targets" / "nvme0n1" / "seen").write_text("N1||", encoding="utf-8")        # serial|port|ata -- an NVMe has no port
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    out = sh(tmp_path, LINE_STUBS + f'CHUNK_DIR={posix(chunk)}; _pl_port nvme0n1; echo; '
             'prodline_seen nvme1n1 N2; echo "rc=$?"; cat "$CHUNK_DIR/new.nvme1n1"')
    lines = out.splitlines()
    assert lines[0] == NVME, "the old target is known by the key the round chose it by, though its seen file has no port"
    assert "OUT" not in out and "rc=0" in out
    assert lines[-3:] == ["N2", NVME, "nvme0n1"], f"serial, slot, the target it replaces: {lines}"


def test_a_disk_with_no_slot_we_can_name_does_not_join_and_is_said(tmp_path):
    out = sh(tmp_path, LINE_STUBS + 'prodline_seen nvme9n1 N3; echo "rc=$?"')
    assert "OUT nvme9n1" in out and "rc=0" in out, out


def test_a_pulled_target_reports_its_key_when_it_has_no_port(tmp_path):
    run = tmp_path / "run"
    (run / "targets" / "nvme0n1").mkdir(parents=True)
    (run / "targets" / "nvme0n1" / "seen").write_text("N1||", encoding="utf-8")
    (run / "targets" / "sdb").mkdir(parents=True)
    (run / "targets" / "sdb" / "seen").write_text("S2|2|2", encoding="utf-8")
    out = sh(tmp_path, f'. {LIB}/restore/drawerplug.sh; target_same() {{ return 1; }}; drawer_waits() {{ return 1; }}; '
             'target_slot_key() { case "$1" in nvme0n1) echo "' + NVME + '";; esac; }; json_escape() { printf "%s" "$1"; }; '
             'drawer_back_json nvme0n1; echo; drawer_back_json sdb')
    first, second = out.splitlines()[:2]
    assert first == f',"serial":"N1","port":null,"key":"{NVME}"', first
    assert second == ',"serial":"S2","port":2', "a SATA target reports exactly what it did"


# --- the cloner's own screen --------------------------------------------------------------------------------

PULL_STUBS = (
    f'. {LIB}/localclone/lcpull.sh; '
    'list_drawers() { echo "sda nvme0n1 sdb"; }; '
    'disk_port() { case "$1" in sda) echo 3;; *) :;; esac; }; '
    'disk_key() { case "$1" in sda) echo sata:3;; nvme0n1) echo "' + NVME + '";; sdb) echo "' + SCSI + '";; esac; }; '
)


@pytest.mark.parametrize("asked,expect", [
    ("3", "3"),
    (f"3,{NVME}", f"3 {NVME}"),
    (f"{SCSI}", SCSI),
])
def test_the_screen_may_name_a_drawer_by_port_or_by_key_and_each_must_be_exactly_one_drawer(tmp_path, asked, expect):
    out = sh(tmp_path, PULL_STUBS + f'lc_pull_ports "{asked}"; echo "rc=$?"')
    assert out.split("\n")[0] == expect and out.strip().endswith("rc=0"), out


@pytest.mark.parametrize("asked", [
    "", ",", "3,,4", "nvme:0000:09:00.0", "scsi:", f"{NVME},{NVME}", "0", "03", "3,x", "../etc", "nvme:0000:03:00.0;rm", "1"])
def test_a_choice_that_is_not_what_is_attached_now_is_refused_never_all_the_drawers(tmp_path, asked):
    out = sh(tmp_path, PULL_STUBS + f'lc_pull_ports "{asked}"; echo "rc=$?"')
    assert out.strip().endswith("rc=1") and out.count("\n") == 1, (asked, out)


def test_the_round_is_opened_with_the_ports_and_the_keys_and_a_sata_only_round_is_what_it_was(tmp_path):
    lc = tmp_path / "lc"
    lc.mkdir()
    script = (PULL_STUBS + f'LC={posix(lc)}; MAC=aa:bb:cc:00:00:21; SERVER=http://srv; HTTP_TIMEOUT=5; '
              'lc_pull_post() { return 0; }; lc_pull_open img_1 "$ASKED" >/dev/null 2>&1; cat "$LC/pull.json"')
    mixed = sh(tmp_path, f'ASKED="3 {NVME} {SCSI}"; ' + script)
    assert json.loads(mixed) == {"mac": "aa:bb:cc:00:00:21", "nonce": "", "image_id": "img_1", "ports": [3], "keys": [NVME, SCSI]}
    plain = sh(tmp_path, 'ASKED="1 3"; ' + script)
    assert json.loads(plain) == {"mac": "aa:bb:cc:00:00:21", "nonce": "", "image_id": "img_1", "ports": [1, 3]}, "no `keys` at all"


# --- the clone stick's connections window -------------------------------------------------------------------


def test_the_sticks_window_lists_a_sas_row_after_the_nvme_ones(tmp_path):
    conns = f'[{{"k":"sata:1","kind":"disk","m":"A","s":"500GB"}},{{"k":"{SCSI}","kind":"disk","m":"Z","s":"1TB"}},{{"k":"{NVME}","kind":"disk","m":"N","s":"250GB"}}]'
    script = (f'. {LIB}/usb/usbmap.sh; . {LIB}/usb/usbmapwin.sh; USBSET={posix(tmp_path)}/set; mkdir -p "$USBSET"; USBMAP_ROWS=16; '
              f'usb_conns_json() {{ echo \'{conns}\'; }}; usb_map_json() {{ return 1; }}; usb_names_json() {{ echo "{{}}"; }}; '
              '_um_build default > "$USBSET/r.json"; '
              'jq -r ".[].k" "$USBSET/r.json"; echo ---; _um_view "$(cat "$USBSET/r.json")" "$(usb_conns_json)" 0 0')
    out = sh(tmp_path, script)
    keys, _, view = out.partition("---\n")
    assert keys.split() == ["sata:1", NVME, SCSI], "SATA, then NVMe, then SAS/SCSI last (drawer_slots.order)"
    rows = [line.split("|") for line in view.strip().splitlines()]
    assert [r[0] for r in rows] == ["SATA 0", "NVMe 1", "SAS 1"], rows
    assert rows[2][1] == "04:00.0:0:5" and rows[2][2] == "Z" and rows[2][3] == "1TB" and rows[2][8] == "1", "the address, the disk, its size, active"


def test_the_stick_sees_a_sas_disk_as_a_connection_and_the_default_list_includes_it(tmp_path):
    script = (f'. {LIB}/usb/usbmap.sh; usb_conns_json() {{ echo \'[{{"k":"sata:1","kind":"disk"}},{{"k":"{NVME}","kind":"disk"}},'
              f'{{"k":"{SCSI}","kind":"disk"}}]\'; }}; usb_map_json() {{ return 1; }}; usb_map_live')
    assert json.loads(sh(tmp_path, script)) == ["sata:1", NVME, SCSI]


def test_the_stick_lists_a_sas_disk_among_the_connections_it_shows(tmp_path):
    for dev in ("nvme0n1", "sdb"):
        (tmp_path / "sys" / "block" / dev / "device").mkdir(parents=True)
        (tmp_path / "sys" / "block" / dev / "size").write_text("976773168\n", encoding="utf-8")   # 500GB
        (tmp_path / "sys" / "block" / dev / "device" / "model").write_text("M-" + dev + "\n", encoding="utf-8")
    script = (f'. {LIB}/usb/usbmap.sh; list_disks() {{ echo "nvme0n1 sdb"; }}; lc_is_boot_media() {{ return 1; }}; disk_port() {{ :; }}; '
              'trim() { printf "%s" "$1"; }; '
              f'disk_key() {{ case "$1" in nvme0n1) echo {NVME};; sdb) echo {SCSI};; esac; }}; usb_map_conns')
    lines = sh(tmp_path, script).splitlines()
    assert lines == [f"{NVME}|disk|M-nvme0n1|500GB", f"{SCSI}|disk|M-sdb|500GB"], lines
