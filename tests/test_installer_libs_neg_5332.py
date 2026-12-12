"""#5332 -- negative control for `installer/lib/progress.sh`, `diskslots.sh` and `fielderrors.sh`: each library is sourced into
a real `sh` and called, so a change in the script changes an answer here.

* progress: the state file is written whole (a `.next` file renamed over it), only for a known state and a percent of 0..100,
  line breaks in title/log/error become spaces, `log=` / `error=` are written only when non-empty, the one-line echo on stderr,
  `progress` exits 2 when the write fails, `fail` runs `cleanup_mounts` and writes the failed state once (a failure inside the
  cleanup does not write it again) and exits 2.
* diskslots: a slot only from a mapping file whose first line is `ok` and a key that is in it, never guessed; the slot name only
  for a SATA key, from a `slot_names` file that says `ok`; `|` and line breaks in a name or a serial become spaces.
  (A name keeps a trailing space and an empty name is written as `slotname= `: filed as #5335, not pinned here.)
* fielderrors: every failure code goes to the GUI field that owns it (the table is the contract with the GUI), an unknown code
  to `disk`; every known code has its own Hebrew line, an unknown one the generic line.

Equivalent, and not tested (each mutant ran and survived):
* progress: dropping `''|` from the percent check -- `[ "" -le 100 ]` is an error and the next line returns 1 anyway; dropping
  `|| return 1` after `mkdir -p` -- the redirect into the missing directory fails and has its own guard.
* diskslots: dropping `[ -r file ] &&` before `head -n 1 file = ok` (twice, for the mapping and for the names) -- a missing
  file reads as an empty first line, which is not `ok`; dropping `NR > 1` in the slot lookup -- the header is `ok`, whose second
  field is empty, and an empty key is refused one line above.
* fielderrors: dropping `raid-virtual` from the disk case -- it falls to the default, which is `disk`.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent.parent / "installer" / "lib"
PROGRESS = f"{LIB}/progress.sh"   # the installer's own library, not the agent's progress.sh: not a room for agent_sources (test_agent_lib_order_2272)
pytestmark = pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh")


def sh(script: str, *, cwd: Path | None = None, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", script], capture_output=True, text=True, encoding="utf-8", cwd=cwd,
                          env={"PATH": "/usr/bin:/bin", **(env or {})}, stdin=subprocess.DEVNULL, timeout=60, check=False)


# --- progress.sh ------------------------------------------------------------------------------------------------------


def progress_script(tmp_path: Path, body: str) -> str:
    return f'STATE_FILE={tmp_path}/run/state; . {PROGRESS}; {body}'


def test_clean_turns_cr_and_lf_into_spaces_and_nothing_else(tmp_path):
    got = sh(progress_script(tmp_path, r"""progress_clean "$(printf 'a\r\nb\nc\rd e|f')" """))
    assert got.stdout == "a  b c d e|f"


@pytest.mark.parametrize("state", ["partitioning", "bootstrap", "packages", "bootloader", "finishing", "done", "failed"])
def test_a_known_state_is_written_whole_and_echoed(tmp_path, state):
    got = sh(progress_script(tmp_path, f'progress_write {state} 42 "Title one" "log text" "an error"; echo "rc=$?"; echo "$PROGRESS_PCT|$PROGRESS_LOG"'))
    assert got.stdout.splitlines() == ["rc=0", "42|log text"]
    assert (tmp_path / "run" / "state").read_text() == f"state={state}\npct=42\ntitle=Title one\nlog=log text\nerror=an error\n"
    assert not (tmp_path / "run" / "state.next").exists()
    assert got.stderr == f"state={state} pct=42 title=Title one log=log text error=an error\n"


def test_an_empty_log_and_error_are_not_written_and_the_write_still_succeeds(tmp_path):
    got = sh(progress_script(tmp_path, 'progress_write packages 7 "T" "" ""; echo "rc=$?"'))
    assert got.stdout == "rc=0\n"
    assert (tmp_path / "run" / "state").read_text() == "state=packages\npct=7\ntitle=T\n"
    assert got.stderr == "state=packages pct=7 title=T\n"


def test_line_breaks_in_title_log_and_error_become_spaces(tmp_path):
    got = sh(progress_script(tmp_path, r"""progress_write done 100 "$(printf 'a\nb')" "$(printf 'c\r\nd')" "$(printf 'e\nf')" """))
    assert got.returncode == 0
    assert (tmp_path / "run" / "state").read_text() == "state=done\npct=100\ntitle=a b\nlog=c  d\nerror=e f\n"
    assert len(got.stderr.splitlines()) == 1


def test_an_unknown_state_is_refused_by_name_and_writes_nothing(tmp_path):
    got = sh(progress_script(tmp_path, 'progress_write nonsense 5 T; echo "rc=$?"'))
    assert got.stdout == "rc=1\n" and "installer: invalid progress state: nonsense\n" in got.stderr
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize("state", ["x", "", "Done", "done ", "partition", "fail", "failed2", "running"])
def test_the_set_of_states_is_closed(tmp_path, state):
    got = sh(progress_script(tmp_path, f'progress_write "{state}" 5 T; echo "rc=$?"'))
    assert got.stdout == "rc=1\n" and not (tmp_path / "run").exists()


def test_a_state_file_that_cannot_be_moved_into_place_fails_the_write(tmp_path):
    got = sh(progress_script(tmp_path, 'mv() { return 1; }; progress_write done 1 T; echo "rc=$?"'))
    assert got.stdout.endswith("rc=1\n") and not (tmp_path / "run" / "state").exists()


def test_a_temporary_state_file_that_cannot_be_written_fails_the_write(tmp_path):
    (tmp_path / "run" / "state.next").mkdir(parents=True)
    got = sh(progress_script(tmp_path, 'progress_write done 1 T; echo "rc=$?"'))
    assert got.stdout.endswith("rc=1\n") and not (tmp_path / "run" / "state").exists()


@pytest.mark.parametrize("pct", ["", "-1", "101", "1000", "5x", "x", "1.5", " 5"])
def test_a_percent_that_is_not_a_number_from_0_to_100_is_refused(tmp_path, pct):
    got = sh(progress_script(tmp_path, f'progress_write done "{pct}" T; echo "rc=$?"'))
    assert got.stdout == "rc=1\n" and not (tmp_path / "run").exists()


@pytest.mark.parametrize("pct", ["0", "100", "007"])
def test_the_edges_of_the_percent_are_accepted(tmp_path, pct):
    got = sh(progress_script(tmp_path, f'progress_write done {pct} T; echo "rc=$?"'))
    assert got.stdout == "rc=0\n"


def test_a_state_file_with_no_directory_part_is_written_in_the_current_directory(tmp_path):
    got = sh(f'STATE_FILE=state.txt; . {PROGRESS}; progress_write done 1 T; echo "rc=$?"', cwd=tmp_path)
    assert got.stdout == "rc=0\n" and (tmp_path / "state.txt").read_text() == "state=done\npct=1\ntitle=T\n"


def test_a_directory_that_cannot_be_made_fails_the_write(tmp_path):
    (tmp_path / "run").write_text("a file where the directory should be")
    got = sh(progress_script(tmp_path, 'progress_write done 1 T; echo "rc=$?"'))
    assert got.stdout.endswith("rc=1\n")


def test_progress_exits_2_and_says_so_when_it_cannot_write(tmp_path):
    (tmp_path / "run").write_text("blocker")
    got = sh(progress_script(tmp_path, 'progress done 1 T; echo "not reached"'))
    assert got.returncode == 2 and "not reached" not in got.stdout
    assert f"installer: progress-write-failed: {tmp_path}/run/state\n" in got.stderr


def test_progress_passes_the_log_line_and_an_empty_error(tmp_path):
    got = sh(progress_script(tmp_path, 'progress bootstrap 20 "Step" "doing it"'))
    assert got.returncode == 0
    assert (tmp_path / "run" / "state").read_text() == "state=bootstrap\npct=20\ntitle=Step\nlog=doing it\n"


def test_fail_cleans_up_writes_the_failed_state_with_the_last_percent_and_exits_2(tmp_path):
    body = 'cleanup_mounts() { echo cleaned >&2; }; progress packages 55 "Installing" "apt step"; fail disk-full "no space left"; echo "not reached"'
    got = sh(progress_script(tmp_path, body))
    assert got.returncode == 2 and "not reached" not in got.stdout
    assert (tmp_path / "run" / "state").read_text() == ("state=failed\npct=55\ntitle=Installation failed\n"
                                                         "log=apt step\nerror=disk-full: no space left\n")
    assert "cleaned\n" in got.stderr and got.stderr.endswith("installer: [disk-full] no space left\n")
    assert got.stderr.index("cleaned") < got.stderr.index("state=failed")


def test_fail_works_without_a_cleanup_function_and_joins_the_message_words(tmp_path):
    got = sh(progress_script(tmp_path, "fail some-code several words here"))
    assert got.returncode == 2
    assert "error=some-code: several words here\n" in (tmp_path / "run" / "state").read_text()


def test_a_failure_inside_the_cleanup_writes_the_failed_state_only_once(tmp_path):
    body = 'cleanup_mounts() { ( fail inner "from cleanup" ) || true; }; fail outer "first"'
    got = sh(progress_script(tmp_path, body))
    assert got.returncode == 2
    state = (tmp_path / "run" / "state").read_text()
    assert state.count("state=failed") == 1 and "outer: first" in state and "inner" not in state
    assert got.stderr.count("state=failed") == 1                       # the inner one printed its line but wrote no state
    assert "installer: [inner] from cleanup\n" in got.stderr


def test_fail_says_so_when_it_cannot_write_the_failed_state(tmp_path):
    (tmp_path / "run").write_text("blocker")
    got = sh(progress_script(tmp_path, "fail broken thing"))
    assert got.returncode == 2
    assert "installer: progress-write-failed while reporting broken\n" in got.stderr
    assert got.stderr.endswith("installer: [broken] thing\n")


# --- fielderrors.sh ---------------------------------------------------------------------------------------------------

FIELDS = {
    "invalid-disk": "disk", "iso-target": "disk", "missing-key": "disk", "invalid-raid": "disk", "raid-virtual": "disk",
    "invalid-role": "role", "invalid-primary-url": "primary_url", "primary-unverified": "primary_url",
    "invalid-interface": "interface", "invalid-mac": "interface", "mac-mismatch": "interface", "interface-check": "interface",
    "invalid-network-mode": "mode", "invalid-address": "address", "invalid-netmask": "netmask", "invalid-gateway": "gateway",
    "invalid-dns": "dns", "invalid-network": "address", "invalid-hostname": "hostname", "invalid-timezone": "timezone",
    "zones-list-missing": "timezone", "invalid-ntp-servers": "ntp_servers", "invalid-clock-manual": "clock_manual",
    "invalid-backup-time": "backup_time", "invalid-backup-reserve": "backup_reserve_gb", "backup-disk-size": "backup_reserve_gb",
    "invalid-backup-enabled": "backup_reserve_gb", "invalid-admin-user": "admin_user", "invalid-admin-password": "password",
    "invalid-root-password": "root_password", "root-password-missing": "root_password",
}


@pytest.mark.parametrize("code, field", sorted(FIELDS.items()))
def test_a_failure_code_goes_to_the_field_that_owns_it(code, field):
    got = sh(f". {LIB}/fielderrors.sh; field_for_code {code}")
    assert got.stdout == field and got.returncode == 0


@pytest.mark.parametrize("code", ["", "something-new", "INVALID-DISK"])
def test_an_unknown_code_goes_to_the_disk_field(code):
    assert sh(f'. {LIB}/fielderrors.sh; field_for_code "{code}"').stdout == "disk"


def test_every_known_code_has_its_own_hebrew_line_and_an_unknown_one_the_generic_line():
    generic = sh(f". {LIB}/fielderrors.sh; he_for_code something-new").stdout
    assert generic and any("\u0590" <= ch <= "\u05ff" for ch in generic)
    lines = {}
    for code in FIELDS:
        text = sh(f". {LIB}/fielderrors.sh; he_for_code {code}").stdout
        assert text and text != generic, code
        assert any("\u0590" <= ch <= "\u05ff" for ch in text), code
        lines[code] = text
    shared = {"invalid-root-password", "root-password-missing"}
    texts = [t for c, t in lines.items() if c not in shared]
    assert len(set(texts)) == len(texts)                                  # two different failures never share a sentence
    assert lines["invalid-root-password"] == lines["root-password-missing"]


# --- diskslots.sh -----------------------------------------------------------------------------------------------------


def slots_script(slots_dir: Path, body: str, *, key: str = "sata:2", port: str = "2", serial: str = "SER1",
                 key_from_port: bool = False) -> str:
    key_body = "printf 'sata:%s' \"$2\"" if key_from_port else f"printf '%s' '{key}'"
    stubs = (f"disk_port() {{ printf '%s' '{port}'; }}; disk_key() {{ {key_body}; }}; "
             f"disk_serial() {{ printf '%s' '{serial}'; }}; trim() {{ printf '%s' \"$1\" | sed 's/^ *//;s/ *$//'; }}; ")
    return f"SLOTS_DIR={slots_dir}; {stubs}. {LIB}/diskslots.sh; {body}"


def mapping(tmp_path: Path, drawer: str | None = None, names: str | None = None) -> Path:
    if drawer is not None:
        (tmp_path / "drawer_slots").write_text(drawer)
    if names is not None:
        (tmp_path / "slot_names").write_text(names)
    return tmp_path


def fields(tmp_path: Path, **kw) -> str:
    """The `|slot=N|slotname=NAME` text. The name keeps a trailing space today (the awk newline goes through `tr`); that is
    filed as its own Issue and not pinned here, so a name is compared with the trailing blanks cut."""
    return sh(slots_script(tmp_path, "disk_slot_fields sda", **kw)).stdout.rstrip()


def test_no_mapping_file_is_no_slot(tmp_path):
    assert fields(tmp_path) == ""


def test_a_mapping_that_does_not_say_ok_is_no_slot(tmp_path):
    assert fields(mapping(tmp_path, "pending\n3|sata:2\n")) == ""
    assert fields(mapping(tmp_path, "OK\n3|sata:2\n")) == ""


def test_a_key_that_is_not_in_the_mapping_is_no_slot(tmp_path):
    assert fields(mapping(tmp_path, "ok\n3|sata:9\n")) == ""


def test_the_first_line_is_the_header_and_never_a_row(tmp_path):
    assert fields(mapping(tmp_path, "ok\n"), key="ok") == ""
    assert fields(mapping(tmp_path, "7|sata:2\n3|sata:2\n")) == ""                     # no "ok" header: nothing


def test_a_known_connection_gives_its_slot(tmp_path):
    assert fields(mapping(tmp_path, "ok\n1|sata:1\n3|sata:2\n"), key="sata:2") == "|slot=3"


def test_a_slot_that_is_not_a_number_is_no_slot(tmp_path):
    assert fields(mapping(tmp_path, "ok\nx|sata:2\n")) == ""
    assert fields(mapping(tmp_path, "ok\n|sata:2\n")) == ""


def test_a_disk_without_a_key_is_no_slot(tmp_path):
    assert fields(mapping(tmp_path, "ok\n3|sata:2\n"), key="") == ""


@pytest.mark.parametrize("port", ["", "zz", "1x", "-1"])
def test_a_port_that_is_not_a_number_is_read_as_zero(tmp_path, port):
    drawer = mapping(tmp_path, "ok\n4|sata:0\n")
    got = sh(slots_script(drawer, "disk_slot_fields sda", port=port, key_from_port=True))
    assert got.stdout.rstrip() == "|slot=4"
    assert fields(mapping(tmp_path, "ok\n4|sata:7\n"), key="sata:7", port="7") == "|slot=4"          # a real port is asked as it is


def test_an_empty_key_never_matches_a_row_with_an_empty_key(tmp_path):
    assert fields(mapping(tmp_path, "ok\n5|\n"), key="") == ""


def test_two_rows_for_one_connection_give_the_first_slot(tmp_path):
    assert fields(mapping(tmp_path, "ok\n3|sata:2\n4|sata:2\n")) == "|slot=3"


def test_only_a_sata_key_is_looked_up_by_its_port_in_the_names(tmp_path):
    names = "ok\nnvme:2|Wrong\nusb:2|Wrong\n2|Right\n"
    assert fields(mapping(tmp_path, "ok\n3|nvme:2\n", names), key="nvme:2") == "|slot=3"
    assert fields(mapping(tmp_path, "ok\n3|usb:2\n", names), key="usb:2") == "|slot=3"
    assert fields(mapping(tmp_path, "ok\n3|sata:2\n", names)) == "|slot=3|slotname=Right"


def test_the_names_header_is_never_a_row(tmp_path):
    assert fields(mapping(tmp_path, "ok\n3|sata:ok\n", "ok\n2|Name\n"), key="sata:ok") == "|slot=3"


def test_a_carriage_return_inside_a_name_becomes_a_space(tmp_path):
    assert fields(mapping(tmp_path, "ok\n3|sata:2\n", "ok\n2|A" + chr(13) + "B\n")) == "|slot=3|slotname=A B"


def test_a_sata_slot_has_its_connection_name(tmp_path):
    drawer = mapping(tmp_path, "ok\n3|sata:2\n", "ok\n1|First\n2|Rear left drawer\n")
    assert fields(drawer) == "|slot=3|slotname=Rear left drawer"


def test_a_name_has_its_line_breaks_and_bars_turned_into_spaces(tmp_path):
    drawer = mapping(tmp_path, "ok\n3|sata:2\n", "ok\n2|Left|drawer\r\n")
    assert fields(drawer) == "|slot=3|slotname=Left drawer"


def test_no_name_when_the_names_file_does_not_say_ok_or_lacks_the_port(tmp_path):
    assert fields(mapping(tmp_path, "ok\n3|sata:2\n", "pending\n2|Name\n")) == "|slot=3"
    assert fields(mapping(tmp_path, "ok\n3|sata:2\n", "ok\n5|Other\n")) == "|slot=3"


def test_a_connection_that_is_not_sata_has_no_name_even_when_the_port_matches(tmp_path):
    drawer = mapping(tmp_path, "ok\n3|nvme:2\n", "ok\n2|Named\n")
    assert fields(drawer, key="nvme:2") == "|slot=3"


def test_a_name_is_looked_up_by_the_port_exactly(tmp_path):
    drawer = mapping(tmp_path, "ok\n3|sata:2\n", "ok\n12|Twelve\n2x|Wrong\n2|Right\n")
    assert fields(drawer) == "|slot=3|slotname=Right"


def test_the_serial_field_is_trimmed_and_has_no_bars_or_line_breaks(tmp_path):
    assert sh(slots_script(tmp_path, "disk_serial_field sda", serial="  WD-123  ")).stdout == "|serial=WD-123"
    assert sh(slots_script(tmp_path, "disk_serial_field sda", serial="A|B")).stdout == "|serial=A B"
    assert sh(slots_script(tmp_path, "disk_serial_field sda", serial="A" + chr(10) + "B")).stdout == "|serial=A B"
    assert sh(slots_script(tmp_path, "disk_serial_field sda", serial="A" + chr(13) + "B")).stdout == "|serial=A B"


def test_a_disk_that_reports_no_serial_has_no_serial_field(tmp_path):
    assert sh(slots_script(tmp_path, "disk_serial_field sda", serial="")).stdout == ""
    assert sh(slots_script(tmp_path, "disk_serial_field sda", serial="   ")).stdout == ""
