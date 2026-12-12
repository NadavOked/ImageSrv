"""#5333 -- negative control for `answers.sh` of the installer: the library is sourced into a real `sh` with the engine's `fail`
replaced by a stub that prints the failure code, so a change in the script changes an answer here. `IMAGESRV_TEST_SH="busybox ash"`
runs the same tests under busybox (the shell the installer really runs under); the default is `sh`.

The key table (every key lands in its own variable, an unknown or repeated key is refused), the strict line parser, the required
keys, the primary URL's one stored form, IPv4 / DNS list / MAC validation, and every refusal of `validate_answers` with its own
failure code, in order.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from server.core import ports

PORT = ports.INTERSERVER
LIB = Path(__file__).resolve().parent.parent / "installer" / "lib"
SHELL = shlex.split(os.environ.get("IMAGESRV_TEST_SH", "sh"))
pytestmark = pytest.mark.skipif(shutil.which(SHELL[0]) is None, reason="needs a POSIX sh")

STUBS = r"""
fail() { printf 'FAIL %s: %s\n' "$1" "$2" >&2; exit 2; }
"""


def sh(script: str, *, env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([*SHELL, "-c", script], capture_output=True, text=True, encoding="utf-8", cwd=cwd,
                          env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **(env or {})}, stdin=subprocess.DEVNULL,
                          timeout=60, check=False)


def lib(name: str, body: str, *, pre: str = "") -> str:
    return f"{STUBS}\n{pre}\n. {LIB}/{name}\n{body}"


def failed(got: subprocess.CompletedProcess) -> str:
    """`code` of the stub `fail` that stopped the script, or '' when it did not stop."""
    match = re.search(r"^FAIL ([a-z0-9-]+): ", got.stderr, re.MULTILINE)
    return match.group(1) if match else ""


# --- answers.sh -------------------------------------------------------------------------------------------------------

KEYS = {
    "disk": "ANSWER_DISK", "role": "ANSWER_ROLE", "primary_url": "ANSWER_PRIMARY_URL", "servers_if": "ANSWER_SERVERS_IF",
    "servers_mac": "ANSWER_SERVERS_MAC", "servers_mode": "ANSWER_SERVERS_MODE", "servers_addr": "ANSWER_SERVERS_ADDR",
    "servers_mask": "ANSWER_SERVERS_MASK", "servers_gw": "ANSWER_SERVERS_GW", "servers_dns": "ANSWER_SERVERS_DNS",
    "hostname": "ANSWER_HOSTNAME", "admin_pass": "ANSWER_ADMIN_PASS", "admin_user": "ANSWER_ADMIN_USER",
    "timezone": "ANSWER_TIMEZONE", "primary_fingerprint": "ANSWER_PRIMARY_FINGERPRINT", "raid_level": "ANSWER_RAID_LEVEL",
    "raid_disks": "ANSWER_RAID_DISKS", "raid_spares": "ANSWER_RAID_SPARES", "root_pass": "ANSWER_ROOT_PASS",
    "ntp_servers": "ANSWER_NTP_SERVERS", "clock_manual": "ANSWER_CLOCK_MANUAL", "backup_time": "ANSWER_BACKUP_TIME",
    "backup_reserve_gb": "ANSWER_BACKUP_RESERVE_GB", "backup_enabled": "ANSWER_BACKUP_ENABLED",
}


@pytest.mark.parametrize("key, var", sorted(KEYS.items()))
def test_every_answer_key_lands_in_its_own_variable_and_only_there(key, var):
    others = " ".join(f"echo {v}=${{{v}-unset}};" for v in KEYS.values() if v != var)
    got = sh(lib("answers.sh", f'ANSWER_KEYS=; answer_set {key} "the value"; echo "{var}=${var}"; {others}'))
    lines = got.stdout.splitlines()
    assert lines[0] == f"{var}=the value"
    assert all(line.endswith("=unset") for line in lines[1:]), lines


def test_an_unknown_key_and_a_repeated_key_are_refused_by_name():
    assert failed(sh(lib("answers.sh", "ANSWER_KEYS=; answer_set nonsense x"))) == "unknown-key"
    assert failed(sh(lib("answers.sh", "ANSWER_KEYS=; answer_set disk /dev/a; answer_set disk /dev/b"))) == "duplicate-key"
    assert failed(sh(lib("answers.sh", "ANSWER_KEYS=; answer_set disk /dev/a; answer_set role x"))) == ""


def parse(tmp_path: Path, text: str, body: str = "echo ok"):
    f = tmp_path / "answers"
    f.write_text(text, newline="\n")
    return sh(lib("answers.sh", f"parse_answers {f}; {body}"))


FULL = ("disk=/dev/sda\nrole=standalone\nprimary_url=\nprimary_fingerprint=\nservers_if=eth0\nservers_mac=aa:bb:cc:dd:ee:ff\n"
        "servers_mode=dhcp\nservers_addr=\nservers_mask=\nservers_gw=\nservers_dns=\nhostname=srv1\ntimezone=Asia/Jerusalem\n"
        "admin_user=admin\nadmin_pass=p=w\nroot_pass=r\n")


def test_a_complete_answer_file_is_parsed_with_the_defaults_for_the_optional_keys(tmp_path):
    got = parse(tmp_path, FULL, 'echo "$ANSWER_DISK|$ANSWER_ADMIN_PASS|$ANSWER_RAID_LEVEL|$ANSWER_RAID_SPARES|[$ANSWER_RAID_DISKS]"')
    assert got.stdout == "/dev/sda|p=w|none|0|[]\n"


def test_the_last_line_is_read_even_without_a_final_newline(tmp_path):
    got = parse(tmp_path, FULL.rstrip("\n"), 'echo "$ANSWER_ROOT_PASS"')
    assert got.stdout == "r\n"


@pytest.mark.parametrize("text, code", [
    ("disk\n", "invalid-line"), ("DISK=x\n", "invalid-key"), ("=x\n", "invalid-key"), ("dis-k=x\n", "invalid-key"),
    ("disk=a\ndisk=b\n", "duplicate-key"), ("bogus=1\n", "unknown-key")])
def test_a_bad_line_is_refused_with_its_own_code(tmp_path, text, code):
    assert failed(parse(tmp_path, text)) == code


@pytest.mark.parametrize("missing", ["disk", "role", "primary_url", "primary_fingerprint", "servers_if", "servers_mac", "servers_mode",
                                     "servers_addr", "servers_mask", "servers_gw", "servers_dns", "hostname", "timezone", "admin_user",
                                     "admin_pass", "root_pass"])
def test_each_required_key_is_named_when_missing(tmp_path, missing):
    text = "".join(line + "\n" for line in FULL.splitlines() if not line.startswith(missing + "="))
    got = parse(tmp_path, text)
    assert failed(got) == "missing-key" and f"missing answer: {missing}\n" in got.stderr


def test_a_missing_answers_file_is_named(tmp_path):
    got = sh(lib("answers.sh", f"parse_answers {tmp_path}/none"))
    assert failed(got) == "answers-unreadable"


@pytest.mark.parametrize("typed, stored", [
    ("host", f"https://host:{PORT}"), ("10.0.0.5", f"https://10.0.0.5:{PORT}"), (f"host:{PORT}", f"https://host:{PORT}"),
    (f"https://host:{PORT}/", f"https://host:{PORT}"), ("https://host", f"https://host:{PORT}"), ("  host  ", f"https://host:{PORT}"),
    ("a-b.c", f"https://a-b.c:{PORT}")])
def test_the_primary_url_has_one_stored_form(typed, stored):
    assert sh(lib("answers.sh", f'normalize_primary_url "{typed}"')).stdout == stored


@pytest.mark.parametrize("typed", ["", "   ", "http://host", f"host:{PORT + 1}", "host/path", "ho st", ".host", "-host", f"host:{PORT}:{PORT}", "h_st"])
def test_a_primary_url_that_is_not_an_address_is_refused(typed):
    got = sh(lib("answers.sh", f'normalize_primary_url "{typed}"; echo "rc=$?"'))
    assert got.stdout.endswith("rc=1\n") and "https://" not in got.stdout


@pytest.mark.parametrize("addr, ok", [
    ("1.2.3.4", True), ("0.0.0.0", True), ("255.255.255.255", True), ("256.1.1.1", False), ("1.2.3", False), ("1.2.3.4.5", False),
    ("1.2.3.", False), ("a.b.c.d", False), ("1.2.3.-4", False), ("", False), ("1..3.4", False), ("1.2.3.4 ", False)])
def test_an_ipv4_address(addr, ok):
    got = sh(lib("answers.sh", f'valid_ipv4 "{addr}"; echo "rc=$?"'))
    assert got.stdout == f"rc={0 if ok else 1}\n"


@pytest.mark.parametrize("value, ok", [
    ("8.8.8.8", True), ("8.8.8.8,1.1.1.1", True), ("8.8.8.8,1.1.1.1,9.9.9.9", True), ("8.8.8.8,", True), ("", False),
    ("8.8.8.8,x", False), ("x,8.8.8.8", False), (",8.8.8.8", False), ("8.8.8.8,,1.1.1.1", False), ("8.8.8.8 1.1.1.1", False)])
def test_a_dns_list(value, ok):
    got = sh(lib("answers.sh", f'valid_dns_list "{value}"; echo "rc=$?"'))
    assert got.stdout == f"rc={0 if ok else 1}\n"


@pytest.mark.parametrize("mac, ok", [
    ("aa:bb:cc:dd:ee:ff", True), ("00:11:22:33:44:55", True), ("AA:BB:CC:DD:EE:FF", False), ("aa:bb:cc:dd:ee", False),
    ("aa:bb:cc:dd:ee:ff:00", False), ("aa-bb-cc-dd-ee-ff", False), ("gg:bb:cc:dd:ee:ff", False), ("", False), ("aa:bb:cc:dd:ee:f", False)])
def test_a_mac_is_six_lowercase_hex_pairs(mac, ok):
    assert sh(lib("answers.sh", f'valid_mac "{mac}"; echo "rc=$?"')).stdout == f"rc={0 if ok else 1}\n"


def environment(tmp_path: Path, mac: str = "aa:bb:cc:dd:ee:ff") -> dict[str, str]:
    for iface in ("eth0", "br_0.5:1", "br-0"):
        net = tmp_path / "sys" / "class" / "net" / iface
        net.mkdir(parents=True, exist_ok=True)
        (net / "address").write_text(mac + "\n", newline="\n")
    (tmp_path / "zones.txt").write_text("Asia/Jerusalem\nUTC\nAmerica/New_York\nEtc/GMT+5\nAmerica/Argentina/Buenos_Aires\n",
                                        newline="\n")
    return {"SYSROOT": str(tmp_path), "ZONES_FILE": str(tmp_path / "zones.txt")}


VALID = {
    "ANSWER_DISK": "/dev/sda", "ANSWER_ROLE": "standalone", "ANSWER_PRIMARY_URL": "", "ANSWER_PRIMARY_FINGERPRINT": "",
    "ANSWER_HOSTNAME": "srv1", "ANSWER_SERVERS_IF": "eth0", "ANSWER_SERVERS_MAC": "aa:bb:cc:dd:ee:ff",
    "ANSWER_SERVERS_MODE": "dhcp", "ANSWER_SERVERS_ADDR": "", "ANSWER_SERVERS_MASK": "", "ANSWER_SERVERS_GW": "",
    "ANSWER_SERVERS_DNS": "", "ANSWER_TIMEZONE": "Asia/Jerusalem", "ANSWER_ADMIN_USER": "admin", "ANSWER_ADMIN_PASS": "pw",
    "ANSWER_ROOT_PASS": "root",
}
FINGERPRINT = "a" * 64


def validate(tmp_path: Path, **changes: str) -> subprocess.CompletedProcess:
    values = {**VALID, **changes}
    assigns = "".join(f"{k}={shlex.quote(v)}; " for k, v in values.items())
    pre = ("whole_disk_exists() { [ \"$1\" = sda ]; }; disk_is_iso() { [ \"$1\" = isodisk ]; }; "
           "validate_raid() { echo raid-checked; }; validate_ntp_servers() { echo ntp-checked; }; "
           "validate_clock_manual() { echo clock-checked; }; validate_backup() { echo backup-checked; }")
    return sh(lib("answers.sh", f'{assigns}validate_answers; echo "DISK_NAME=$DISK_NAME URL=$ANSWER_PRIMARY_URL"', pre=pre),
              env=environment(tmp_path))


def test_a_valid_standalone_answer_set_passes_and_runs_the_four_other_checks_in_order(tmp_path):
    got = validate(tmp_path)
    assert got.returncode == 0, got.stderr
    assert got.stdout.splitlines() == ["raid-checked", "ntp-checked", "clock-checked", "backup-checked", "DISK_NAME=sda URL="]


@pytest.mark.parametrize("changes, code", [
    ({"ANSWER_DISK": "sda"}, "invalid-disk"), ({"ANSWER_DISK": "/dev/"}, "invalid-disk"), ({"ANSWER_DISK": "/dev/a/b"}, "invalid-disk"),
    ({"ANSWER_DISK": "/dev/sdz"}, "invalid-disk"), ({"ANSWER_DISK": "/dev/isodisk"}, "invalid-disk"),
    ({"ANSWER_ROLE": "primary"}, "invalid-role"), ({"ANSWER_ROLE": ""}, "invalid-role"),
    ({"ANSWER_PRIMARY_URL": "host"}, "invalid-primary-url"), ({"ANSWER_PRIMARY_FINGERPRINT": "ab"}, "invalid-primary-url"),
    ({"ANSWER_HOSTNAME": ""}, "invalid-hostname"), ({"ANSWER_HOSTNAME": "-a"}, "invalid-hostname"), ({"ANSWER_HOSTNAME": "a-"}, "invalid-hostname"),
    ({"ANSWER_HOSTNAME": "a_b"}, "invalid-hostname"), ({"ANSWER_HOSTNAME": "a" * 16}, "invalid-hostname"),
    ({"ANSWER_SERVERS_IF": ""}, "invalid-interface"), ({"ANSWER_SERVERS_IF": "a/b"}, "invalid-interface"),
    ({"ANSWER_SERVERS_IF": "eth 0"}, "invalid-interface"), ({"ANSWER_SERVERS_IF": "eth9"}, "invalid-interface"),
    ({"ANSWER_SERVERS_MAC": "AA:BB:CC:DD:EE:FF"}, "invalid-mac"), ({"ANSWER_SERVERS_MAC": "aa:bb:cc:dd:ee:00"}, "mac-mismatch"),
    ({"ANSWER_SERVERS_MODE": "dhcp", "ANSWER_SERVERS_ADDR": "1.2.3.4"}, "invalid-network"),
    ({"ANSWER_SERVERS_MODE": "dhcp", "ANSWER_SERVERS_DNS": "8.8.8.8"}, "invalid-network"),
    ({"ANSWER_SERVERS_MODE": "dhcp", "ANSWER_SERVERS_GW": "1.2.3.4"}, "invalid-network"),
    ({"ANSWER_SERVERS_MODE": "dhcp", "ANSWER_SERVERS_MASK": "255.0.0.0"}, "invalid-network"),
    ({"ANSWER_SERVERS_MODE": "manual"}, "invalid-network-mode"),
    ({"ANSWER_TIMEZONE": ""}, "invalid-timezone"), ({"ANSWER_TIMEZONE": "Asia Jerusalem"}, "invalid-timezone"),
    ({"ANSWER_TIMEZONE": "Mars/Base"}, "invalid-timezone"), ({"ANSWER_TIMEZONE": "Asia"}, "invalid-timezone"),
    ({"ANSWER_ADMIN_USER": ""}, "invalid-admin-user"), ({"ANSWER_ADMIN_USER": "Admin"}, "invalid-admin-user"),
    ({"ANSWER_ADMIN_USER": "-a"}, "invalid-admin-user"), ({"ANSWER_ADMIN_USER": "a" * 33}, "invalid-admin-user"),
    ({"ANSWER_ADMIN_PASS": ""}, "invalid-admin-password"), ({"ANSWER_ROOT_PASS": ""}, "invalid-root-password")])
def test_each_bad_answer_is_refused_with_its_own_code(tmp_path, changes, code):
    assert failed(validate(tmp_path, **changes)) == code


@pytest.mark.parametrize("changes, text", [
    ({"ANSWER_DISK": "/dev/"}, "disk is not a whole-disk path: /dev/"),
    ({"ANSWER_DISK": "/dev/sdz"}, "disk does not exist or is not a whole disk: /dev/sdz"),
    ({"ANSWER_SERVERS_IF": ""}, "invalid management interface name"),
    ({"ANSWER_SERVERS_IF": "eth9"}, "management interface does not exist: eth9"),
    ({"ANSWER_TIMEZONE": ""}, "timezone must be a tzdata zone name (Asia/Jerusalem)"),
    ({"ANSWER_TIMEZONE": "Mars/Base"}, "unknown timezone: Mars/Base")])
def test_the_message_says_which_of_two_checks_with_one_code_refused(tmp_path, changes, text):
    assert f": {text}\n" in validate(tmp_path, **changes).stderr


def test_the_edges_of_the_valid_ranges_are_accepted(tmp_path):
    for changes in ({"ANSWER_HOSTNAME": "a" * 15}, {"ANSWER_ADMIN_USER": "a" * 32}, {"ANSWER_ADMIN_USER": "a.b_c-d9"},
                    {"ANSWER_SERVERS_IF": "br_0.5:1"}, {"ANSWER_SERVERS_IF": "br-0"}, {"ANSWER_TIMEZONE": "UTC"},
                    {"ANSWER_TIMEZONE": "Etc/GMT+5"}, {"ANSWER_TIMEZONE": "America/Argentina/Buenos_Aires"}):
        assert validate(tmp_path, **changes).returncode == 0, changes


def test_a_secondary_needs_a_verified_primary_and_stores_its_url_in_one_form(tmp_path):
    ok = validate(tmp_path, ANSWER_ROLE="secondary", ANSWER_PRIMARY_URL=f"10.0.0.9:{PORT}", ANSWER_PRIMARY_FINGERPRINT=FINGERPRINT)
    assert ok.returncode == 0 and ok.stdout.splitlines()[-1] == f"DISK_NAME=sda URL=https://10.0.0.9:{PORT}"
    for url, fp, code in (("", FINGERPRINT, "invalid-primary-url"), ("bad host", FINGERPRINT, "invalid-primary-url"),
                          ("10.0.0.9", "", "primary-unverified"), ("10.0.0.9", "a" * 63, "primary-unverified"),
                          ("10.0.0.9", "a" * 65, "primary-unverified"), ("10.0.0.9", "A" * 64, "primary-unverified"),
                          ("10.0.0.9", "g" * 64, "primary-unverified")):
        assert failed(validate(tmp_path, ANSWER_ROLE="secondary", ANSWER_PRIMARY_URL=url, ANSWER_PRIMARY_FINGERPRINT=fp)) == code, (url, fp)


STATIC = {"ANSWER_SERVERS_MODE": "static", "ANSWER_SERVERS_ADDR": "10.0.0.2", "ANSWER_SERVERS_MASK": "255.255.255.0"}


def test_a_static_network_checks_each_field_and_lets_the_gateway_and_dns_be_empty(tmp_path):
    assert validate(tmp_path, **STATIC).returncode == 0
    assert validate(tmp_path, **STATIC, ANSWER_SERVERS_GW="10.0.0.1", ANSWER_SERVERS_DNS="8.8.8.8,1.1.1.1").returncode == 0
    for changes, code in (({"ANSWER_SERVERS_ADDR": ""}, "invalid-address"), ({"ANSWER_SERVERS_ADDR": "300.0.0.1"}, "invalid-address"),
                          ({"ANSWER_SERVERS_MASK": ""}, "invalid-netmask"), ({"ANSWER_SERVERS_MASK": "255.255.255"}, "invalid-netmask"),
                          ({"ANSWER_SERVERS_GW": "x"}, "invalid-gateway"), ({"ANSWER_SERVERS_DNS": "8.8.8.8,x"}, "invalid-dns")):
        assert failed(validate(tmp_path, **{**STATIC, **changes})) == code, changes


def test_the_zone_list_that_cannot_be_read_is_not_an_unknown_zone(tmp_path):
    assigns = "".join(f"{k}={shlex.quote(v)}; " for k, v in VALID.items())
    pre = ("whole_disk_exists() { true; }; disk_is_iso() { false; }; validate_raid() { :; }; validate_ntp_servers() { :; }; "
           "validate_clock_manual() { :; }; validate_backup() { :; }")
    env = environment(tmp_path)
    env["ZONES_FILE"] = str(tmp_path / "missing.txt")
    got = sh(lib("answers.sh", f"{assigns}validate_answers", pre=pre), env=env)
    assert failed(got) == "zones-list-missing"


def test_without_a_zones_file_set_the_installers_own_list_is_read(tmp_path):
    assigns = "".join(f"{k}={shlex.quote(v)}; " for k, v in VALID.items())
    pre = ("whole_disk_exists() { true; }; disk_is_iso() { false; }; validate_raid() { :; }; validate_ntp_servers() { :; }; "
           "validate_clock_manual() { :; }; validate_backup() { :; }")
    env = environment(tmp_path)
    del env["ZONES_FILE"]
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "zones.txt").write_text("Asia/Jerusalem\n", newline="\n")
    env["INSTALLER_DIR"] = str(tmp_path)
    assert sh(lib("answers.sh", f"{assigns}validate_answers; echo ok", pre=pre), env=env).stdout == "ok\n"
    (tmp_path / "lib" / "zones.txt").write_text("UTC\n", newline="\n")
    assert failed(sh(lib("answers.sh", f"{assigns}validate_answers", pre=pre), env=env)) == "invalid-timezone"


def test_an_address_file_that_holds_nothing_is_an_interface_check_failure(tmp_path):
    env = environment(tmp_path)
    (tmp_path / "sys" / "class" / "net" / "eth0" / "address").write_bytes(b"")
    values = {**VALID}
    assigns = "".join(f"{k}={shlex.quote(v)}; " for k, v in values.items())
    pre = "whole_disk_exists() { true; }; disk_is_iso() { false; }"
    got = sh(lib("answers.sh", f"{assigns}validate_answers", pre=pre), env=env)
    assert failed(got) == "interface-check" and "cannot read MAC for eth0" in got.stderr


def test_what_is_exported_is_the_validated_answers_and_never_a_password(tmp_path):
    changes = {"ANSWER_RAID_LEVEL": "none", "ANSWER_RAID_DISKS": "", "ANSWER_RAID_SPARES": "0"}
    assigns = "".join(f"{k}={shlex.quote(v)}; " for k, v in {**VALID, **changes}.items())
    pre = ("whole_disk_exists() { true; }; disk_is_iso() { false; }; validate_raid() { :; }; validate_ntp_servers() { :; }; "
           "validate_clock_manual() { :; }; validate_backup() { :; }")
    got = sh(lib("answers.sh", f"{assigns}validate_answers; env | grep '^ANSWER_\\|^DISK_NAME=' | cut -d= -f1 | sort", pre=pre),
             env=environment(tmp_path))
    assert got.stdout.split() == sorted([
        "DISK_NAME", "ANSWER_DISK", "ANSWER_ROLE", "ANSWER_PRIMARY_URL", "ANSWER_PRIMARY_FINGERPRINT", "ANSWER_SERVERS_IF",
        "ANSWER_SERVERS_MAC", "ANSWER_SERVERS_MODE", "ANSWER_SERVERS_ADDR", "ANSWER_SERVERS_MASK", "ANSWER_SERVERS_GW",
        "ANSWER_SERVERS_DNS", "ANSWER_HOSTNAME", "ANSWER_TIMEZONE", "ANSWER_ADMIN_USER", "ANSWER_RAID_LEVEL", "ANSWER_RAID_DISKS",
        "ANSWER_RAID_SPARES"])
