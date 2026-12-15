"""#5333 -- negative control for `grublock.sh` of the installer: the library is sourced into a real `sh` with `fail` and
`write_target` as recording stubs. `IMAGESRV_TEST_SH="busybox ash"` runs the same tests under busybox (the shell the installer
really runs under).

The password's shape, what is written and where, the generated `01_imagesrv_lock` script (run for real, with a stub
`grub-mkpasswd-pbkdf2` in front of PATH and the password file redirected into the test's temp dir), and every line of the verdict
`grub_menu_locked` reads back from a grub.cfg.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent.parent / "installer" / "lib" / "grublock.sh"
SHELL = shlex.split(os.environ.get("IMAGESRV_TEST_SH", "sh"))
pytestmark = pytest.mark.skipif(shutil.which(SHELL[0]) is None, reason="needs a POSIX sh")

STUBS = r"""
fail() { printf 'FAIL %s: %s\n' "$1" "$2" >&2; exit 2; }
write_target() { printf 'WRITE %s %s\n%s' "$1" "$2" "$3"; }
"""


def sh(body: str, *, env: dict[str, str] | None = None, path: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([*SHELL, "-c", f"{STUBS}\n. {LIB}\n{body}"], capture_output=True, text=True, encoding="utf-8",
                          env={"PATH": path or os.environ.get("PATH", "/usr/bin:/bin"), **(env or {})},
                          stdin=subprocess.DEVNULL, timeout=60, check=False)


def failed(got: subprocess.CompletedProcess) -> str:
    match = re.search(r"^FAIL ([a-z0-9-]+): ", got.stderr, re.MULTILINE)
    return match.group(1) if match else ""


# --- the constants and the password -----------------------------------------------------------------------------------

def test_the_names_the_server_side_reads_are_these():
    got = sh('echo "$GRUB_LOCK_USER|$GRUB_PASSWORD_FILE|$GRUB_PASSWORD_ALPHABET"')
    assert got.stdout == "imagesrv|/etc/imagesrv/grub-password|abcdefghjkmnpqrstuvwxyz23456789\n"


def test_the_password_is_four_groups_of_five_from_the_alphabet_and_differs_each_time():
    shape = re.compile(r"^[abcdefghjkmnpqrstuvwxyz23456789]{5}(-[abcdefghjkmnpqrstuvwxyz23456789]{5}){3}\n$")
    first = sh("new_grub_password").stdout
    assert shape.match(first), first
    assert len(first) == 24
    assert first != sh("new_grub_password").stdout


def test_twenty_characters_are_cut_into_the_groups_in_order():
    got = sh("head() { printf abcdefghijklmnpqrstu; }; new_grub_password; echo \" rc=$?\"")
    assert got.stdout == "abcde-fghij-klmnp-qrstu\n rc=0\n"


@pytest.mark.parametrize("fake", ["abcde", "abcdefghijklmnpqrstuv", ""])
def test_a_password_that_did_not_come_out_twenty_long_is_not_used(fake):
    got = sh(f'head() {{ printf "{fake}"; }}; new_grub_password; echo " rc=$?"')
    assert got.stdout == " rc=1\n"


def test_the_password_file_is_written_root_only_with_a_newline_after_it():
    got = sh('DRY_RUN=0; new_grub_password() { printf "ab-cd"; }; write_grub_password')
    assert got.stdout == "WRITE 0600 /etc/imagesrv/grub-password\nab-cd\n"


def test_a_dry_run_writes_a_placeholder_and_makes_no_password():
    got = sh('DRY_RUN=1; new_grub_password() { echo called; }; write_grub_password')
    assert got.stdout == "WRITE 0600 /etc/imagesrv/grub-password\n<generated>\n"


def test_a_password_that_could_not_be_made_stops_the_install_by_name():
    got = sh("DRY_RUN=0; new_grub_password() { return 1; }; write_grub_password")
    assert failed(got) == "grub-password" and "could not make the GRUB password from /dev/urandom" in got.stderr
    assert "WRITE" not in got.stdout


# --- the generated 01_imagesrv_lock script, run ----------------------------------------------------------------------

STUB_PBKDF2 = """#!/bin/sh
cat > "$STUB_STDIN"
printf '%s\\n' "$*" > "$STUB_ARGS"
printf '%s\\n' "$STUB_OUT"
"""


def run_lock_script(tmp_path: Path, password: str | None, out: str = "PBKDF2 hash of your password is grub.pbkdf2.sha512.100000.AB12.CD34"):
    pw = tmp_path / "grub-password"
    if password is not None:
        pw.write_bytes(password.encode() + b"\n")
    script = tmp_path / "01_imagesrv_lock"
    text = sh('printf "%s" "$GRUB_LOCK_SCRIPT"').stdout
    redirected = text.replace("file=/etc/imagesrv/grub-password", f"file={pw}")
    assert redirected != text, "the script no longer names the password file on a `file=` line"
    script.write_text(redirected, newline="\n")
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stub = bindir / "grub-mkpasswd-pbkdf2"
    stub.write_text(STUB_PBKDF2, newline="\n")
    stub.chmod(0o755)
    env = {"PATH": f"{bindir}:/usr/bin:/bin", "STUB_OUT": out, "STUB_STDIN": str(tmp_path / "stdin"), "STUB_ARGS": str(tmp_path / "args")}
    got = subprocess.run([*SHELL, str(script)], capture_output=True, text=True, encoding="utf-8", env=env,
                         stdin=subprocess.DEVNULL, timeout=60, check=False)
    return got


TAIL = ['menuentry_id_option="--unrestricted $menuentry_id_option"', "export menuentry_id_option"]
HEAD = 'set superusers="imagesrv"'


def test_the_script_is_a_shell_script_and_the_installer_adds_it_as_it_is():
    text = sh('printf "%s" "$GRUB_LOCK_SCRIPT"').stdout
    assert text.startswith("#!/bin/sh\n") and text.endswith("exit 0\n")


def test_a_readable_password_gives_its_hash_after_the_superuser_and_before_the_unrestricted_lines(tmp_path):
    got = run_lock_script(tmp_path, "pw-123")
    assert got.returncode == 0 and got.stderr == ""
    assert got.stdout.splitlines() == [HEAD, "password_pbkdf2 imagesrv grub.pbkdf2.sha512.100000.AB12.CD34", *TAIL]
    assert (tmp_path / "stdin").read_text() == "pw-123\npw-123\n"
    assert (tmp_path / "args").read_text() == "--iteration-count=100000\n"


def test_a_password_with_percent_and_backslash_reaches_grub_as_typed(tmp_path):
    got = run_lock_script(tmp_path, "p%s\\n~x")
    assert got.returncode == 0 and "password_pbkdf2 imagesrv" in got.stdout
    assert (tmp_path / "stdin").read_text() == "p%s\\n~x\np%s\\n~x\n"


def test_an_unreadable_password_file_keeps_the_menu_locked_with_no_password_and_exits_zero(tmp_path):
    got = run_lock_script(tmp_path, None)
    assert got.returncode == 0
    assert got.stdout.splitlines() == [HEAD, *TAIL]
    assert "cannot read" in got.stderr and "e and c stay locked, with no password (#2450)" in got.stderr
    assert not (tmp_path / "stdin").exists()


@pytest.mark.parametrize("password", ["", "two words", "tab\there", "café", "x\x01y"])
def test_a_password_grub_cannot_take_is_not_hashed(tmp_path, password):
    got = run_lock_script(tmp_path, password)
    assert got.returncode == 0 and got.stdout.splitlines() == [HEAD, *TAIL]
    assert "does not hold a password GRUB can take" in got.stderr
    assert not (tmp_path / "stdin").exists()


@pytest.mark.parametrize("password", ["!", "~", "a", "AZ09-_.:,;=+/@#$%^&*()[]{}<>?|`'\""])
def test_every_printable_ascii_character_is_taken(tmp_path, password):
    got = run_lock_script(tmp_path, password)
    assert got.stderr == "" and "password_pbkdf2" in got.stdout, password


@pytest.mark.parametrize("out", [
    "nothing", "", "PBKDF2 hash is grub.pbkdf2.sha512.0.AB.CD", "PBKDF2 hash is grub.pbkdf2.sha512.100000.ab.CD",
    "PBKDF2 hash is grub.pbkdf2.sha512.100000..CD", "PBKDF2 hash is grub.pbkdf2.sha512.100000.AB.", "PBKDF2 hash is grub.pbkdf2.sha256.100000.AB.CD"])
def test_output_without_a_well_formed_hash_gives_no_password_line_and_says_so(tmp_path, out):
    got = run_lock_script(tmp_path, "pw", out)
    assert got.returncode == 0 and got.stdout.splitlines() == [HEAD, *TAIL]
    assert "grub-mkpasswd-pbkdf2 gave no hash" in got.stderr


def test_only_the_hash_is_taken_from_the_line_around_it(tmp_path):
    got = run_lock_script(tmp_path, "pw", "PBKDF2 hash of your password is grub.pbkdf2.sha512.65536.0A.FF0e trailing")
    assert got.stdout.splitlines()[1] == "password_pbkdf2 imagesrv grub.pbkdf2.sha512.65536.0A.FF0"


# --- grub_menu_locked -------------------------------------------------------------------------------------------------

GOOD = """\
set superusers="imagesrv"
password_pbkdf2 imagesrv grub.pbkdf2.sha512.100000.AB.CD
menuentry_id_option="--id"
menuentry_id_option="--unrestricted $menuentry_id_option"
export menuentry_id_option
menuentry 'Debian GNU/Linux' --class debian $menuentry_id_option 'gnulinux-simple-x' {
}
submenu 'Advanced options' $menuentry_id_option 'gnulinux-advanced-x' {
	menuentry 'Debian (kernel 6.12)' --class debian $menuentry_id_option 'gnulinux-6.12-advanced-x' {
	}
}
menuentry 'ImageSrv recovery' --class debian {
}
"""


def verdict(tmp_path: Path, cfg: str | None, *, setup: str = "", env: dict[str, str] | None = None, dry: int = 0,
            use_target: bool = False):
    f = tmp_path / "grub.cfg"
    if cfg is not None:
        f.write_text(cfg, newline="\n")
    if use_target:
        (tmp_path / "boot" / "grub").mkdir(parents=True, exist_ok=True)
        f.replace(tmp_path / "boot" / "grub" / "grub.cfg") if cfg is not None else None
        pre = f"TARGET={tmp_path}; unset GRUB_LOCK_CFG; "
    else:
        pre = f"TARGET=/nonexistent; GRUB_LOCK_CFG={f}; "
    return sh(f'{pre}DRY_RUN={dry}; {setup} grub_menu_locked; echo "rc=$?"', env=env)


def reasons(got: subprocess.CompletedProcess) -> list[str]:
    assert failed(got) == "grub-menu-unlocked", got.stderr
    text = got.stderr.split("FAIL grub-menu-unlocked: ", 1)[1].strip()
    return text.split("grub.cfg: ", 1)[1].split(";")


def test_a_menu_with_the_lock_before_every_entry_and_one_recovery_entry_passes(tmp_path):
    got = verdict(tmp_path, GOOD)
    assert got.stdout == "rc=0\n" and got.stderr == ""


def test_a_dry_run_does_not_read_a_file_that_is_not_there(tmp_path):
    assert verdict(tmp_path, None, dry=1).stdout == "rc=0\n"


def test_the_default_file_is_the_targets_own_grub_cfg(tmp_path):
    assert verdict(tmp_path, GOOD, use_target=True).stdout == "rc=0\n"
    got = verdict(tmp_path / "empty", None, use_target=True)
    assert failed(got) == "grub-lock-unchecked" and "/boot/grub/grub.cfg after update-grub" in got.stderr


def test_a_missing_file_is_unchecked_not_unlocked(tmp_path):
    got = verdict(tmp_path, None)
    assert failed(got) == "grub-lock-unchecked" and f"cannot read {tmp_path}/grub.cfg after update-grub" in got.stderr


def test_an_awk_that_cannot_read_it_is_unchecked_too(tmp_path):
    got = verdict(tmp_path, GOOD, setup="awk() { return 2; };")
    assert failed(got) == "grub-lock-unchecked" and "cannot read the entries of" in got.stderr


def test_an_empty_menu_lists_every_missing_piece_in_order_joined_by_semicolons(tmp_path):
    assert reasons(verdict(tmp_path, "")) == [
        "no set superusers before the first entry", "no password_pbkdf2 before the first entry",
        "no --unrestricted for the generated entries after 00_header", "no entry that boots without a password",
        "not one recovery entry (0)"]


def replace(old: str, new: str) -> str:
    assert old in GOOD, old
    return GOOD.replace(old, new)


SUPERUSER = 'set superusers="imagesrv"\n'
PASSWORD = "password_pbkdf2 imagesrv grub.pbkdf2.sha512.100000.AB.CD\n"
OVERRIDE = 'menuentry_id_option="--unrestricted $menuentry_id_option"\n'
FIRST_ENTRY = "menuentry 'Debian GNU/Linux' --class debian $menuentry_id_option 'gnulinux-simple-x' {\n}\n"


def test_each_piece_of_the_lock_is_checked_on_its_own(tmp_path):
    assert reasons(verdict(tmp_path, replace(SUPERUSER, ""))) == ["no set superusers before the first entry"]
    assert reasons(verdict(tmp_path, replace(SUPERUSER, 'set superusers="other"\n'))) == ["no set superusers before the first entry"]
    assert reasons(verdict(tmp_path, replace(PASSWORD, ""))) == ["no password_pbkdf2 before the first entry"]
    assert reasons(verdict(tmp_path, replace(PASSWORD, "password_pbkdf2 other grub.pbkdf2.sha512.1.AB.CD\n"))) == [
        "no password_pbkdf2 before the first entry"]
    assert reasons(verdict(tmp_path, replace(PASSWORD, "password_pbkdf2 imagesrv plain-text\n"))) == [
        "no password_pbkdf2 before the first entry"]
    assert reasons(verdict(tmp_path, replace(PASSWORD, " " + PASSWORD))) == ["no password_pbkdf2 before the first entry"]
    assert reasons(verdict(tmp_path, replace(OVERRIDE, ""))) == ["no --unrestricted for the generated entries after 00_header"]


def test_a_lock_that_comes_after_the_first_entry_does_not_count(tmp_path):
    for piece, text in ((SUPERUSER, "no set superusers before the first entry"), (PASSWORD, "no password_pbkdf2 before the first entry"),
                        (OVERRIDE, "no --unrestricted for the generated entries after 00_header")):
        late = replace(piece, "").replace(FIRST_ENTRY, FIRST_ENTRY + piece)
        assert reasons(verdict(tmp_path, late)) == [text], piece


def test_the_override_must_come_after_00_headers_own_line(tmp_path):
    before = replace('menuentry_id_option="--id"\n' + OVERRIDE, OVERRIDE + 'menuentry_id_option="--id"\n')
    assert reasons(verdict(tmp_path, before)) == ["no --unrestricted for the generated entries after 00_header"]
    assert verdict(tmp_path, replace('menuentry_id_option="--id"\n', "")).stdout == "rc=0\n"


def test_the_first_entry_and_every_linux_entry_must_boot_without_the_password(tmp_path):
    locked_first = replace(FIRST_ENTRY, "menuentry 'Debian GNU/Linux' --class debian 'gnulinux-simple-x' {\n}\n")
    assert reasons(verdict(tmp_path, locked_first)) == [
        "an entry asks for the password to boot: menuentry 'Debian GNU/Linux' --class debian 'gnulinux-simple-x' {"]
    locked_kernel = replace("$menuentry_id_option 'gnulinux-6.12-advanced-x'", "'gnulinux-6.12-advanced-x'")
    assert reasons(verdict(tmp_path, locked_kernel)) == [
        "an entry asks for the password to boot: \tmenuentry 'Debian (kernel 6.12)' --class debian 'gnulinux-6.12-advanced-x' {"]


def test_the_first_entry_is_the_default_and_must_boot_even_without_a_linux_id(tmp_path):
    cfg = replace(FIRST_ENTRY, "menuentry 'Custom first' --class os {\n}\n")
    assert reasons(verdict(tmp_path, cfg)) == ["an entry asks for the password to boot: menuentry 'Custom first' --class os {"]


def test_an_entry_marked_unrestricted_boots_without_the_password_too(tmp_path):
    cfg = replace("--class debian $menuentry_id_option 'gnulinux-simple-x'", "--class debian --unrestricted 'gnulinux-simple-x'")
    assert verdict(tmp_path, cfg).stdout == "rc=0\n"


def test_an_entry_that_is_not_ours_may_ask_for_the_password_and_the_lock_stays(tmp_path):
    cfg = GOOD + "menuentry 'Multiboot' --class os {\n}\nmenuentry 'Memtest' {\n}\n"
    assert verdict(tmp_path, cfg).stdout == "rc=0\n"


def test_a_menu_where_nothing_but_the_recovery_entry_can_boot_is_refused(tmp_path):
    cfg = "".join(line + "\n" for line in GOOD.splitlines()[:5]) + "menuentry 'ImageSrv recovery' {\n}\nmenuentry 'Other' {\n}\n"
    assert reasons(verdict(tmp_path, cfg)) == ["no entry that boots without a password"]


def test_the_recovery_entry_must_ask_for_the_password(tmp_path):
    for name in ("ImageSrv recovery", "ImageCtl recovery"):
        for free in ("--unrestricted", "$menuentry_id_option"):
            cfg = replace("menuentry 'ImageSrv recovery' --class debian {", f"menuentry '{name}' {free} {{")
            assert reasons(verdict(tmp_path, cfg)) == ["the recovery entry boots without the password"], (name, free)
    old_name = replace("'ImageSrv recovery'", "'ImageCtl recovery'")
    assert verdict(tmp_path, old_name).stdout == "rc=0\n"


def test_a_debian_recovery_mode_entry_is_refused_even_when_it_passes_the_option(tmp_path):
    line = "menuentry 'Debian GNU/Linux, with Linux 6.12 (recovery mode)' $menuentry_id_option 'gnulinux-6.12-recovery-x' {"
    got = reasons(verdict(tmp_path, GOOD + line + "\n}\n"))
    assert got == [f"a Debian recovery-mode entry is in the menu: {line}"]


def test_exactly_one_recovery_entry_is_wanted_unless_the_caller_says_any(tmp_path):
    none = GOOD.replace("menuentry 'ImageSrv recovery' --class debian {\n}\n", "")
    two = GOOD + "menuentry 'ImageCtl recovery' --class debian {\n}\n"
    assert reasons(verdict(tmp_path, none)) == ["not one recovery entry (0)"]
    assert reasons(verdict(tmp_path, two)) == ["not one recovery entry (2)"]
    assert reasons(verdict(tmp_path, none, env={"GRUB_LOCK_RECOVERY_ENTRIES": "1"})) == ["not one recovery entry (0)"]
    for cfg in (none, two):
        assert verdict(tmp_path, cfg, env={"GRUB_LOCK_RECOVERY_ENTRIES": "any"}).stdout == "rc=0\n"


def test_the_lock_user_is_the_one_the_library_names(tmp_path):
    cfg = GOOD.replace("imagesrv", "bob")
    assert reasons(verdict(tmp_path, cfg)) == ["no set superusers before the first entry", "no password_pbkdf2 before the first entry"]
    assert verdict(tmp_path, cfg, setup="GRUB_LOCK_USER=bob;").stdout == "rc=0\n"


def test_several_problems_are_reported_together(tmp_path):
    cfg = replace(SUPERUSER, "").replace(OVERRIDE, "")
    assert reasons(verdict(tmp_path, cfg)) == [
        "no set superusers before the first entry", "no --unrestricted for the generated entries after 00_header"]
