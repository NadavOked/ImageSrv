"""#5437 -- negative control for `agent/lib/hw/disksense.sh`, `hostsense.sh` and `linksense.sh`: the mutants that
survived `test_brain_agent_senses_3064.py`, each killed here.

The senses are read inside `$( )` by `sensecore.sh`, so nobody looked at their return code or at the paths that
return early; every such path is pinned here: a sense never fails its caller (rc 0) and says `null` or nothing when
it could not read. The rest are paths the first file never reached:

* disksense: a tick that is not due (the interval is a DIFFERENCE of times), no writing drawer, one writing drawer,
  an idle drawer next to a writing one, a probe that timed out or printed no temperature; the cached `ss.ready`
  (empty = not cached), a first stage mark that is not a number, a kernel log that failed but printed something;
  `ss_post_mark` already made / no senses dir / no uptime; a post.disks record with no serial, a disk with none.
* hostsense: no NIC, a counter that fell, a pressure file with `some` but no `full`, no cpu line, a PCI `class`
  that cannot be read (the previous device's class must not be reused), no PCI bus.
* linksense: a stray `0x..` line outside the phy table (before it, and after its blank line), the `-d sat` retry,
  a smartctl that says "answered with the bit for a failed command" and prints a table anyway, nothing logged on
  success, a resets log that is not due yet / that failed but printed something.

Equivalent or not reachable, and not tested (5 of 135), each with its reason:
* `ss_psi_json`, `[ -r memory ] && [ -r io ]` -> `||` (hostse007), and `-r memory` -> `-e memory` (hostse010): a pressure
  file that is missing or unreadable makes the awk below find no value, and that prints the same `null`.
* `ss_psi_json`, `for (i != 1; ...)` in the first awk loop (hostse024): the loop variable starts empty, which awk
  treats as 0; the first pass sets `m[""]`, which nothing reads, and `i` is then 1.
* `_ss_ctrls`, `[ -r class ]` -> `[ -e class ]` (hostse038): a class file that exists and cannot be read passes the
  guard, then `read` fails and the next line has the same `continue`.
* `ss_psi_json`, `mv ... || { printf null; return 0; }` -> `return 1` (hostse036): needs a `mv` that fails after a good
  write, and nothing in the shell makes one fail here, so the rc of that one path is not tested.
"""

from __future__ import annotations

import json
from pathlib import Path

from test_brain_agent_senses_3064 import (  # noqa: F401 -- _dmesg, ATTRS, TEMP, RESET1, PHY: the first file's fixtures
    ATTRS,
    PHY,
    RESET1,
    TEMP,
    _dmesg,
    lines,
    pytestmark,
    sata_disk,
    sh,
    stub,
)


def _run(tmp_path: Path, script: str) -> dict:
    return lines(sh(tmp_path, script))


def _targets(tmp_path: Path, **states: str) -> Path:
    run = tmp_path / "run"
    for d, state in states.items():
        (run / f"targets/{d}").mkdir(parents=True, exist_ok=True)
        (run / f"targets/{d}/state").write_text(state + "\n")
    (run / "smart").mkdir(parents=True, exist_ok=True)
    (run / "senses").mkdir(parents=True, exist_ok=True)
    return run


def _smartctl(tmp_path: Path, temp: int = 44) -> tuple[str, Path]:
    calls = tmp_path / "smartctl.calls"
    return stub(tmp_path / "smartctl", f"echo x >> {calls}; printf '%s' '{ATTRS}{TEMP.format(c=temp)}'; exit 0"), calls


def _n(calls: Path) -> int:
    return len(calls.read_text().split()) if calls.exists() else 0


# --- disksense.sh: ds_temp_tick ---------------------------------------------------------------------------------------


def test_a_tick_that_is_not_due_samples_nothing_and_says_rc_0(tmp_path):
    run = _targets(tmp_path, sda="writing")
    smartctl, calls = _smartctl(tmp_path)
    got = _run(tmp_path, f'SMARTCTL={smartctl}; SENSE_TEMP_EVERY_S=1000; date +%s > "$RUN_DIR/senses/temp.at"; '
                         'ds_temp_tick; echo "rc=$?"')
    assert got["rc"] == "0" and _n(calls) == 0, "the interval is now MINUS the last sample, not their sum"
    assert not (run / "targets/sda/ss.temp.n").exists()


def test_no_writing_drawer_means_no_sample_and_rc_0(tmp_path):
    run = _targets(tmp_path, sda="done", sdb="idle")
    smartctl, calls = _smartctl(tmp_path)
    got = _run(tmp_path, f'SMARTCTL={smartctl}; SENSE_TEMP_EVERY_S=0; ds_temp_tick; echo "rc=$?"')
    assert got["rc"] == "0" and _n(calls) == 0
    assert not (run / "senses/temp.at").exists()


def test_one_writing_drawer_is_sampled_and_an_idle_one_never(tmp_path):
    run = _targets(tmp_path, sda="writing", sdb="done")
    smartctl, calls = _smartctl(tmp_path)
    _run(tmp_path, f'SMARTCTL={smartctl}; SENSE_TEMP_EVERY_S=0; ds_temp_tick; ds_temp_tick')
    assert (run / "targets/sda/ss.temp.n").read_text().strip() == "2", "the only drawer that writes takes every sample"
    assert not (run / "targets/sdb/ss.temp.n").exists() and _n(calls) == 2


def test_a_probe_that_timed_out_is_no_sample_even_if_it_printed_a_temperature(tmp_path):
    run = _targets(tmp_path, sda="writing")
    smartctl = stub(tmp_path / "smartctl", f"printf '%s' '{ATTRS}{TEMP.format(c=44)}'; sleep 3; exit 0")
    got = _run(tmp_path, f'SMARTCTL={smartctl}; SENSE_TEMP_EVERY_S=0; SENSE_TEMP_MAX_S=1; ds_temp_tick; echo "rc=$?"')
    assert got["rc"] == "0"
    assert not (run / "targets/sda/ss.temp.n").exists() and not (run / "targets/sda/ss.temp.peak").exists()


def test_a_probe_that_printed_no_temperature_is_no_sample_and_rc_0(tmp_path):
    run = _targets(tmp_path, sda="writing")
    smartctl = stub(tmp_path / "smartctl", "echo 'smartctl: no attributes'; exit 0")
    got = _run(tmp_path, f'SMARTCTL={smartctl}; SENSE_TEMP_EVERY_S=0; ds_temp_tick; echo "rc=$?"')
    assert got["rc"] == "0" and not (run / "targets/sda/ss.temp.n").exists()


def test_a_probe_that_answered_with_the_failed_command_bit_is_no_sample_and_rc_0(tmp_path):
    run = _targets(tmp_path, sda="writing")
    smartctl = stub(tmp_path / "smartctl", f"printf '%s' '{ATTRS}{TEMP.format(c=44)}'; exit 2")
    got = _run(tmp_path, f'SMARTCTL={smartctl}; SENSE_TEMP_EVERY_S=0; ds_temp_tick; echo "rc=$?"')
    assert got["rc"] == "0" and not (run / "targets/sda/ss.temp.n").exists()


def test_a_temperature_of_nothing_is_null_and_rc_0(tmp_path):
    _targets(tmp_path, sda="writing")
    got = _run(tmp_path, 'echo "j=$(ds_temp_json sda)"; ds_temp_json sda > /dev/null; echo "rc=$?"')
    assert got["j"] == "null" and got["rc"] == "0"


# --- disksense.sh: ds_ready_json --------------------------------------------------------------------------------------


def _ready_dmesg(tmp_path: Path, at: str = "12.5") -> str:
    return _dmesg(tmp_path, [f"[    {at}] sd 1:0:0:0: [sda] Attached SCSI disk"])


def test_a_cached_ready_is_used_and_an_empty_cache_is_not_a_cache(tmp_path):
    run = _targets(tmp_path, sda="writing", sdb="writing")
    for d in ("sda", "sdb"):
        (run / f"targets/{d}/stages").write_text("gpt 40.5\n")
    (run / "targets/sda/ss.ready").write_text("7")      # said once: kept, even if the log would say otherwise
    (run / "targets/sdb/ss.ready").write_text("")       # an empty file is not an answer
    dm = _dmesg(tmp_path, ["[   12.5] sd 1:0:0:0: [sda] Attached SCSI disk", "[   12.5] sd 1:0:0:0: [sdb] Attached SCSI disk"])
    got = _run(tmp_path, f'DMESG={dm}; echo "a=$(ds_ready_json sda)"; echo "b=$(ds_ready_json sdb)"')
    assert (got["a"], got["b"]) == ("7", "28")


def test_a_first_stage_mark_that_is_not_a_number_is_not_the_start_of_the_write(tmp_path):
    run = _targets(tmp_path, sda="writing")
    (run / "targets/sda/stages").write_text("gpt abc\np1 50.0\n")
    got = _run(tmp_path, f'DMESG={_ready_dmesg(tmp_path, "0.0")}; echo "a=$(ds_ready_json sda)"')
    assert got["a"] == "null"


def test_ready_says_null_and_rc_0_when_the_write_has_not_begun_or_the_log_did_not_read(tmp_path):
    run = _targets(tmp_path, sda="writing", sdb="writing", sdc="writing")
    for d in ("sdb", "sdc"):
        (run / f"targets/{d}/stages").write_text("gpt 40.5\n")
    printing_but_failing = stub(tmp_path / "dmesg_bad", "echo '[   12.5] sd 1:0:0:0: [sdc] Attached SCSI disk'; exit 1")
    got = _run(tmp_path, f'DMESG={_ready_dmesg(tmp_path)}; ds_ready_json sda > /dev/null; echo "rc1=$?"\n'
                         f'DMESG={printing_but_failing}; echo "c=$(ds_ready_json sdc)"; ds_ready_json sdb > /dev/null; echo "rc2=$?"')
    assert got["rc1"] == "0" and got["rc2"] == "0"
    assert got["c"] == "null" and not (run / "targets/sdc/ss.ready").exists(), "a log that did not read is tried again next tick"


# --- disksense.sh: ss_post_mark, ds_boot_json -------------------------------------------------------------------------


def test_the_post_mark_that_is_made_or_cannot_be_made_says_rc_0(tmp_path):
    run = _targets(tmp_path)
    (run / "senses/post.disks").write_text("t0 1.0\n")
    (tmp_path / "root/proc").mkdir(parents=True, exist_ok=True)
    got = _run(tmp_path, 'ss_post_mark; echo "made=$?"')
    assert got["made"] == "0" and (run / "senses/post.disks").read_text() == "t0 1.0\n", "already made: left as it is"

    (run / "senses/post.disks").unlink()
    (run / "senses").rmdir()
    (run / "senses").write_text("a file where the directory should be")
    assert _run(tmp_path, 'ss_post_mark; echo "nodir=$?"')["nodir"] == "0"
    (run / "senses").unlink()
    (run / "senses").mkdir()

    (tmp_path / "root/proc/uptime").write_text("abc def\n")
    assert _run(tmp_path, 'ss_post_mark; echo "nouptime=$?"')["nouptime"] == "0"
    assert not (run / "senses/post.disks").exists(), "an uptime that is not a number is no mark"


def test_boot_json_without_a_mark_is_null_and_rc_0(tmp_path):
    _targets(tmp_path)
    got = _run(tmp_path, 'echo "a=$(ds_boot_json sda)"; ds_boot_json sda > /dev/null; echo "rc=$?"')
    assert got["a"] == "null" and got["rc"] == "0"


def test_a_record_with_no_serial_or_a_disk_with_none_is_at_boot(tmp_path):
    run = _targets(tmp_path)
    (run / "senses/post.disks").write_text("t0 1.0\ndisk sda\ndisk sdb SERB\ndisk sdc SERC\n")
    got = _run(tmp_path, 'disk_serial() { case "$1" in sda) printf SERX;; sdb) ;; sdc) printf OTHER;; esac; }\n'
                         'echo "a=$(ds_boot_json sda)"; echo "b=$(ds_boot_json sdb)"; echo "c=$(ds_boot_json sdc)"')
    assert (got["a"], got["b"], got["c"]) == ("true", "true", "false"), \
        "no serial recorded or none now: the name decides; two different serials: another disk"


# --- hostsense.sh -----------------------------------------------------------------------------------------------------


def test_carrier_that_cannot_be_read_or_that_fell_says_null_or_no_delta_and_rc_0(tmp_path):
    nic = tmp_path / "root/sys/class/net/eth0"
    nic.mkdir(parents=True)
    (nic / "carrier").write_text("1\n")
    (nic / "carrier_changes").write_text("5\n")
    got = _run(tmp_path, r'''
D=$(ss_dir s1)
IFACE=; SYSFS_ROOT="$SYSROOT/nonexistent"; echo "a=$(ss_carrier_json "$D")"; ss_carrier_json "$D" > /dev/null; echo "rc1=$?"
IFACE=eth0; SYSFS_ROOT="$SYSROOT/sys"; ss_carrier_json "$D" > /dev/null
echo 3 > "$SYSROOT/sys/class/net/eth0/carrier_changes"; echo "b=$(ss_carrier_json "$D")"; ss_carrier_json "$D" > /dev/null; echo "rc2=$?"
echo x > "$SYSROOT/sys/class/net/eth0/carrier_changes"; ss_carrier_json "$D" > /dev/null; echo "rc3=$?"
''')
    assert got["a"] == "null" and (got["rc1"], got["rc2"], got["rc3"]) == ("0", "0", "0")
    assert json.loads(got["b"]) == {"iface": "eth0", "changes": 3, "delta": None}, "a counter that fell is another NIC"


def _pressure(root: Path, *, io: str, cpu: str | None = "some avg10=1.50 avg60=0.00 avg300=0.00 total=1\n") -> None:
    d = root / "proc/pressure"
    d.mkdir(parents=True, exist_ok=True)
    (d / "memory").write_text("some avg10=3.00 avg60=0 avg300=0 total=1\nfull avg10=1.00 avg60=0 avg300=0 total=1\n")
    (d / "io").write_text(io)
    if cpu is not None:
        (d / "cpu").write_text(cpu)


def test_a_pressure_file_with_some_but_no_full_is_null_and_rc_0(tmp_path):
    _pressure(tmp_path / "root", io="some avg10=2.00 avg60=0 avg300=0 total=1\n")
    got = _run(tmp_path, 'D=$(ss_dir s1); echo "a=$(ss_psi_json "$D")"; ss_psi_json "$D" > /dev/null; echo "rc=$?"')
    assert got["a"] == "null" and got["rc"] == "0", "a line the kernel did not give is not 0"


def test_no_pressure_files_is_null_and_rc_0(tmp_path):
    out = sh(tmp_path, 'D=$(ss_dir s1); ss_psi_json "$D"; echo " rc=$?"')
    assert out.strip().splitlines()[-1] == "null rc=0"


def test_a_cpu_pressure_that_has_no_line_is_null_in_the_peak_not_an_empty_value(tmp_path):
    _pressure(tmp_path / "root", io="some avg10=2.00 avg60=0 avg300=0 total=1\nfull avg10=0.50 avg60=0 avg300=0 total=1\n", cpu="")
    got = _run(tmp_path, 'D=$(ss_dir s1); echo "a=$(ss_psi_json "$D")"')
    assert json.loads(got["a"])["peak"] == {"cpu_some": None, "io_some": 2.0, "io_full": 0.5, "mem_some": 3.0, "mem_full": 1.0}


def test_a_pci_class_that_cannot_be_read_does_not_reuse_the_one_before_it(tmp_path):
    base = tmp_path / "root/sys/bus/pci/devices"
    (base / "0000:00:1f.2").mkdir(parents=True)
    (base / "0000:00:1f.2/class").write_text("0x010601\n")
    (base / "0000:00:1f.3/class").mkdir(parents=True)          # readable as a path, and `read` on it fails
    got = _run(tmp_path, 'echo "a=$(ss_ctrl_json)"')
    assert json.loads(got["a"]) == [{"mode": "ahci", "driver": "none"}]


def test_controllers_and_the_sata_driver_with_nothing_to_read_say_so_and_rc_0(tmp_path):
    got = _run(tmp_path, 'ss_ctrl_json > /dev/null; echo "rc1=$?"; ss_sata_driver > /dev/null; echo "rc2=$?"; echo "b=$(ss_sata_driver)"')
    assert (got["rc1"], got["rc2"], got["b"]) == ("0", "0", "")


# --- linksense.sh -----------------------------------------------------------------------------------------------------

STRAY_BEFORE = "0x00aa  2             {n}  a line that is not in the table\n"
AFTER_TABLE = "\nSome other section\n0x00bb  2             {n}  nor is this one\n"


def _phy_files(tmp_path: Path, before: tuple, after: tuple, *, decorate: bool) -> Path:
    run = tmp_path / "run"
    (run / "smart").mkdir(parents=True, exist_ok=True)
    (run / "targets/sda").mkdir(parents=True, exist_ok=True)
    (run / "senses").mkdir(parents=True, exist_ok=True)

    def text(v: tuple, stray: int) -> str:
        t = PHY.format(icrc=v[0], rdy=v[1], rst=v[2])
        return (STRAY_BEFORE.format(n=stray) + t + AFTER_TABLE.format(n=stray)) if decorate else t
    (run / "smart/sda.out").write_text("smartctl\n\n" + text(before, 1))
    (tmp_path / "after.txt").write_text(text(after, 9))
    return run


def test_only_the_lines_of_the_phy_table_are_counters(tmp_path):
    _phy_files(tmp_path, (10, 4, 3), (10, 9, 5), decorate=True)
    smartctl = stub(tmp_path / "smartctl", f"cat {tmp_path / 'after.txt'}; exit 0")
    out = sh(tmp_path, f'SMARTCTL={smartctl}; ls_phy_after sda; echo "j=$(ls_phy_json sda)"')
    assert json.loads(lines(out)["j"]) == {"total": 7, "ids": {"0x0009": 5, "0x000a": 2}}, \
        "0x00aa before the table and 0x00bb after it are not counters"
    assert "not measured" not in out, "a measurement that worked logs no excuse"


def test_a_smartctl_that_wants_the_sat_type_is_asked_again_with_it(tmp_path):
    _phy_files(tmp_path, (10, 4, 3), (10, 9, 5), decorate=False)
    calls = tmp_path / "calls"
    smartctl = stub(tmp_path / "smartctl", f'echo "$*" >> {calls}; case "$*" in *"-d sat"*) cat {tmp_path / "after.txt"}; exit 0;; esac; exit 2')
    out = sh(tmp_path, f'SMARTCTL={smartctl}; ls_phy_after sda; echo "j=$(ls_phy_json sda)"; echo "rc=$?"')
    got = lines(out)
    assert json.loads(got["j"]) == {"total": 7, "ids": {"0x0009": 5, "0x000a": 2}}
    assert len(calls.read_text().splitlines()) == 2 and "-d sat" in calls.read_text().splitlines()[1]


def test_a_smartctl_that_does_not_need_the_sat_type_is_asked_once(tmp_path):
    _phy_files(tmp_path, (10, 4, 3), (10, 9, 5), decorate=False)
    calls = tmp_path / "calls"
    smartctl = stub(tmp_path / "smartctl", f"echo x >> {calls}; cat {tmp_path / 'after.txt'}; exit 0")
    sh(tmp_path, f"SMARTCTL={smartctl}; ls_phy_after sda")
    assert len(calls.read_text().split()) == 1


def test_a_smartctl_that_failed_its_command_is_no_measurement_even_with_a_table_and_rc_0(tmp_path):
    run = _phy_files(tmp_path, (10, 4, 3), (10, 9, 5), decorate=False)
    smartctl = stub(tmp_path / "smartctl", f"cat {tmp_path / 'after.txt'}; exit 2")      # both forms: bit 1 = the command failed
    out = sh(tmp_path, f'SMARTCTL={smartctl}; ls_phy_after sda; echo "rc=$?"')
    assert lines(out)["rc"] == "0" and not (run / "targets/sda/phy.json").exists()
    assert "smartctl did not answer" in out


def test_the_phy_measure_that_cannot_be_made_says_why_and_rc_0(tmp_path):
    run = _phy_files(tmp_path, (10, 4, 3), (10, 9, 5), decorate=False)
    nothing = stub(tmp_path / "nothing", "echo 'smartctl: no phy table'; exit 0")
    out = sh(tmp_path, f'SMARTCTL=/nonexistent/smartctl; ls_phy_after sda; echo "rc1=$?"\n'
                       f'SMARTCTL={nothing}; ls_phy_after sdz; echo "rc2=$?"; ls_phy_after sda; echo "rc3=$?"')
    got = lines(out)
    assert (got["rc1"], got["rc2"], got["rc3"]) == ("0", "0", "0")
    assert "no smartctl" in out and "the first SMART read has no phy table" in out and "the second read has no phy table" in out
    assert not (run / "targets/sda/phy.json").exists()


def test_the_resets_log_is_not_read_again_before_the_interval_and_rc_0(tmp_path):
    run = _targets(tmp_path)
    (run / "senses/resets.now").write_text("ok\nata1 1\n")
    calls = tmp_path / "dmesg.calls"
    dm = stub(tmp_path / "dmesg", f"echo x >> {calls}; echo '{RESET1}'")
    got = _run(tmp_path, f'DMESG={dm}; SENSE_RESETS_EVERY_S=1000; date +%s > "$RUN_DIR/senses/resets.at"; ls_resets_refresh; echo "rc=$?"')
    assert got["rc"] == "0" and _n(calls) == 0, "due = now MINUS the last time, not their sum"
    assert (run / "senses/resets.now").read_text() == "ok\nata1 1\n"


def test_a_kernel_log_that_printed_but_failed_is_not_a_reading_and_rc_0(tmp_path):
    run = _targets(tmp_path)
    dm = stub(tmp_path / "dmesg", f"echo '{RESET1}'; exit 1")
    got = _run(tmp_path, f'DMESG={dm}; SENSE_RESETS_EVERY_S=0; ls_resets_refresh; echo "rc=$?"')
    assert got["rc"] == "0" and not (run / "senses/resets.now").exists()


def test_the_resets_refresh_that_cannot_make_its_directory_says_rc_0(tmp_path):
    run = _targets(tmp_path)
    (run / "senses").rmdir()
    (run / "senses").write_text("a file where the directory should be")
    dm = stub(tmp_path / "dmesg", f"echo '{RESET1}'")
    got = _run(tmp_path, f'DMESG={dm}; SENSE_RESETS_EVERY_S=0; ls_resets_refresh; echo "rc=$?"')
    assert got["rc"] == "0"


def test_a_disk_with_no_ata_port_has_no_resets_and_no_connection_and_rc_0(tmp_path):
    (tmp_path / "root/sys/block/nvme0n1").mkdir(parents=True)
    got = _run(tmp_path, 'ls_resets_json nvme0n1 writing > /dev/null; echo "rc1=$?"; ls_conn_json nvme0n1 > /dev/null; echo "rc2=$?"')
    assert (got["rc1"], got["rc2"]) == ("0", "0")
    sata_disk(tmp_path / "root", "sda", 1)
    got = _run(tmp_path, 'echo "a=$(ls_resets_json sda writing)"; ls_resets_json sda writing > /dev/null; echo "rc=$?"')
    assert got["a"] == "null" and got["rc"] == "0", "no kernel log read yet: not 'no resets'"

