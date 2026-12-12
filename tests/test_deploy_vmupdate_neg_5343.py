"""#5343 -- negative control for `deploy/vmupdate-host.sh` (#1334, #1371, #1411, #1459).

The script is run for real; apt-get, dpkg-query, id, useradd and python are replaced through the script's own environment
hooks by small stubs that log what they were called with. The existing `test_vmupdate_host.py` pins the flow; these pin the
details a mutant can still change: every exit code with its last line, the list parser (comments, several names per line, a last
line without a newline), the exact apt and useradd command lines, the "only a full `install ok installed` is installed" rule,
the note about a failed `apt-get update`, and the ISO branch (local repository check, removal of the live Debian source, and
the proof that it is gone).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

BASH = shutil.which("bash")
SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "vmupdate-host.sh"
pytestmark = pytest.mark.skipif(os.name == "nt" or BASH is None, reason="the script is bash on a POSIX host")

APT_STUB = """#!/usr/bin/env bash
echo "apt|${DEBIAN_FRONTEND:-}|$*" >> "$STATE/calls"
case "$1" in
  update)
    if [ -e "$STATE/update.fail" ]; then cat "$STATE/update.fail"; exit 100; fi
    exit 0 ;;
  install)
    if [ -e "$STATE/install.fail" ]; then cat "$STATE/install.fail"; exit 100; fi
    if [ ! -e "$STATE/install.noop" ]; then
      for a in "$@"; do case "$a" in -*|install) ;; *) touch "$STATE/installed.$a" ;; esac; done
    fi
    exit 0 ;;
esac
"""
DPKG_STUB = """#!/usr/bin/env bash
echo "dpkg|$*" >> "$STATE/calls"
pkg="${@: -1}"
if [ -e "$STATE/installed.$pkg" ]; then printf 'install ok installed'; exit 0; fi
if [ -e "$STATE/half.$pkg" ]; then printf 'install ok half-installed'; exit 0; fi
exit 1
"""
ID_STUB = """#!/usr/bin/env bash
echo "id|$*" >> "$STATE/calls"
[ -e "$STATE/user.made" ]
"""
USERADD_STUB = """#!/usr/bin/env bash
echo "useradd|$*" >> "$STATE/calls"
[ -e "$STATE/useradd.fail" ] && exit 9
[ -e "$STATE/useradd.noop" ] || touch "$STATE/user.made"
exit 0
"""
PYTHON_STUB = """#!/usr/bin/env bash
echo "python|$*" >> "$STATE/calls"
cat "$STATE/repo.out" 2>/dev/null
if [ -e "$STATE/repo.err" ]; then cat "$STATE/repo.err" >&2; fi
[ -e "$STATE/repo.fail" ] && exit 1
exit 0
"""


class Host:
    def __init__(self, tmp_path: Path, packages: str | None = "alpha\nbeta\n"):
        self.state = tmp_path / "state"
        self.state.mkdir()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.etc = tmp_path / "etc-apt"
        (self.etc / "sources.list.d").mkdir(parents=True)
        (self.etc / "preferences.d").mkdir()
        self.repo = tmp_path / "apt-repo"
        self.list = tmp_path / "packages.txt"
        if packages is not None:
            self.list.write_text(packages, encoding="utf-8")
        for name, body in (("fakeapt", APT_STUB), ("fakedpkg", DPKG_STUB), ("fakeid", ID_STUB), ("fakeuseradd", USERADD_STUB),
                           ("fakepython", PYTHON_STUB)):
            path = self.bin / name
            path.write_text(body, encoding="utf-8")
            path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def flag(self, name: str, text: str = "") -> None:
        (self.state / name).write_text(text, encoding="utf-8")

    def make_iso(self) -> None:
        (self.etc / "sources.list.d" / "imagesrv-iso.list").write_text("deb [trusted=yes] file:///x ./\n", encoding="utf-8")

    def run(self) -> subprocess.CompletedProcess:
        env = {**os.environ, "STATE": str(self.state), "IMAGESRV_VMUPDATE_PACKAGES": str(self.list),
               "IMAGESRV_APT": str(self.bin / "fakeapt"), "IMAGESRV_DPKG_QUERY": str(self.bin / "fakedpkg"),
               "IMAGESRV_ID": str(self.bin / "fakeid"), "IMAGESRV_USERADD": str(self.bin / "fakeuseradd"),
               "IMAGESRV_PYTHON": str(self.bin / "fakepython"), "IMAGESRV_APT_ETC": str(self.etc),
               "IMAGESRV_APT_REPO": str(self.repo)}
        env.pop("DEBIAN_FRONTEND", None)
        return subprocess.run([BASH, str(SCRIPT)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=60, stdin=subprocess.DEVNULL, check=False, env=env)

    def calls(self, kind: str | None = None) -> list[str]:
        path = self.state / "calls"
        rows = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [r for r in rows if kind is None or r.startswith(kind + "|")]


def last(proc: subprocess.CompletedProcess) -> str:
    return proc.stdout.rstrip("\n").splitlines()[-1]


@pytest.fixture()
def host(tmp_path):
    return Host(tmp_path)


# --- the list --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [None, "", "# only a comment\n", "   \n\t\n", "  # indented comment x y\n"])
def test_no_package_in_the_list_is_exit_2_naming_the_list_and_nothing_is_touched(tmp_path, text):
    box = Host(tmp_path, text)
    got = box.run()
    assert got.returncode == 2 and last(got) == f"רשימת החבילות של עדכון ה-VM לא נקראה ({box.list})"
    assert box.calls() == []


def test_comments_words_per_line_and_a_last_line_without_a_newline(tmp_path):
    box = Host(tmp_path, "# header one two\nalpha beta # tail gamma\n\n   delta\t epsilon  \nzeta")
    got = box.run()
    assert got.returncode == 0, got.stdout
    install = box.calls("apt")[1]
    assert install.endswith("alpha beta delta epsilon zeta"), install
    assert last(got) == "עדכון ב-VM: 5 חבילות מותקנות, המשתמש imagesrv-vm קיים"


# --- the apt command lines ---------------------------------------------------------------------------------------------

def test_apt_is_called_as_the_script_says_with_a_non_interactive_frontend(host):
    got = host.run()
    assert got.returncode == 0, got.stdout
    assert host.calls("apt") == ["apt|noninteractive|update -qq -o Acquire::Retries=0",
                                 "apt|noninteractive|install -y -qq --no-install-recommends alpha beta"]
    assert "מתקין (מהמאגר המקומי): alpha beta" in got.stdout.splitlines()


def test_dpkg_query_is_asked_for_the_status_of_every_package_twice(host):
    host.run()
    asked = host.calls("dpkg")
    assert asked == ["dpkg|-W -f=${Status} alpha", "dpkg|-W -f=${Status} beta"] * 2


def test_the_success_line_counts_the_whole_list_not_only_what_was_installed(tmp_path):
    box = Host(tmp_path, "alpha beta gamma\n")
    box.flag("installed.beta")
    got = box.run()
    assert got.returncode == 0 and last(got) == "עדכון ב-VM: 3 חבילות מותקנות, המשתמש imagesrv-vm קיים"
    assert box.calls("apt")[1].endswith("install -y -qq --no-install-recommends alpha gamma")


def test_everything_installed_does_not_say_it_is_installing_and_does_not_touch_apt(host):
    host.flag("installed.alpha")
    host.flag("installed.beta")
    got = host.run()
    assert got.returncode == 0 and "מתקין" not in got.stdout and host.calls("apt") == []


# --- a failed update, a failed install, a lying install ---------------------------------------------------------------

def test_a_failed_update_is_named_and_the_install_still_runs(host):
    host.flag("update.fail", "W: something\n\nE: Failed to fetch the index\n\n")
    got = host.run()
    assert got.returncode == 0
    lines = got.stdout.splitlines()
    assert lines.index("apt-get update נכשל: E: Failed to fetch the index") < lines.index("מתקין (מהמאגר המקומי): alpha beta")
    assert len(host.calls("apt")) == 2


def test_a_failed_install_is_exit_3_with_its_last_line_and_the_update_note(host):
    host.flag("update.fail", "E: no network\n")
    host.flag("install.fail", "line1\nline2\nline3\nline4\nline5\nline6\nE: Unable to locate package alpha\n\n")
    got = host.run()
    assert got.returncode == 3
    assert last(got) == "apt-get install נכשל: E: Unable to locate package alpha · apt-get update נכשל: E: no network"
    assert host.calls("useradd") == [], "nothing after a failed install"


def test_a_failed_install_without_a_failed_update_has_no_note(host):
    host.flag("install.fail", "E: broken\n")
    got = host.run()
    assert got.returncode == 3 and last(got) == "apt-get install נכשל: E: broken"
    assert "apt-get update נכשל" not in got.stdout


def test_the_last_five_lines_of_a_failed_install_are_shown(host):
    host.flag("install.fail", "".join(f"row{i}\n" for i in range(1, 9)))
    got = host.run()
    shown = [line for line in got.stdout.splitlines() if line.startswith("row")]
    assert got.returncode == 3 and shown == ["row4", "row5", "row6", "row7", "row8"]


def test_apt_that_exits_0_without_installing_is_exit_4_naming_the_missing(tmp_path):
    box = Host(tmp_path, "alpha beta gamma\n")
    box.flag("install.noop")
    box.flag("installed.beta")
    got = box.run()
    assert got.returncode == 4 and last(got) == "apt-get יצא 0, אבל לא מותקנות: alpha gamma"
    assert box.calls("useradd") == []


def test_one_missing_package_is_enough_for_exit_4(tmp_path):
    box = Host(tmp_path, "alpha" + chr(10))
    box.flag("install.noop")
    got = box.run()
    assert got.returncode == 4 and last(got) == "apt-get יצא 0, אבל לא מותקנות: alpha"


def test_only_the_exact_installed_state_counts_as_installed(host):
    host.flag("half.alpha")
    host.flag("installed.beta")
    got = host.run()
    assert got.returncode == 0
    assert host.calls("apt")[1].endswith("--no-install-recommends alpha"), "half-installed is missing, not installed"
    host.state.joinpath("install.noop").write_text("")
    for f in host.state.glob("installed.*"):
        f.unlink()
    host.flag("half.alpha")
    host.flag("half.beta")
    again = host.run()
    assert again.returncode == 4 and last(again) == "apt-get יצא 0, אבל לא מותקנות: alpha beta"


# --- the user ---------------------------------------------------------------------------------------------------------

def test_the_user_is_created_with_a_system_account_that_cannot_log_in(host):
    got = host.run()
    assert got.returncode == 0
    assert host.calls("id") == ["id|-u imagesrv-vm", "id|-u imagesrv-vm"]
    assert host.calls("useradd") == ["useradd|--system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin imagesrv-vm"]


def test_an_existing_user_is_not_created_again(host):
    host.flag("user.made")
    got = host.run()
    assert got.returncode == 0 and host.calls("useradd") == [] and host.calls("id") == ["id|-u imagesrv-vm"] * 2


def test_a_failing_useradd_is_exit_5_by_name(host):
    host.flag("useradd.fail")
    got = host.run()
    assert got.returncode == 5 and last(got) == "יצירת משתמש המערכת imagesrv-vm נכשלה"
    assert len(host.calls("id")) == 1


def test_useradd_that_exits_0_without_a_user_is_exit_5_by_name(host):
    host.flag("useradd.noop")
    got = host.run()
    assert got.returncode == 5 and last(got) == "משתמש המערכת imagesrv-vm אינו קיים אחרי useradd"
    assert len(host.calls("id")) == 2


# --- a server from the ISO --------------------------------------------------------------------------------------------

def test_a_server_that_is_not_from_the_iso_never_runs_the_repository_check_nor_removes_anything(host):
    live = host.etc / "sources.list.d" / "imagesrv-debian.list"
    live.write_text("deb http://deb.debian.org/debian trixie main\n", encoding="utf-8")
    other = host.etc / "sources.list.d" / "imagesrv-iso.lst"
    other.write_text("not the marker\n", encoding="utf-8")
    got = host.run()
    assert got.returncode == 0 and live.exists() and host.calls("python") == []
    assert "מקורות: המאגר המקומי בלבד" not in got.stdout


def test_the_local_repository_is_checked_with_the_scripts_own_checker_and_its_output_is_shown(host):
    host.make_iso()
    host.flag("repo.out", "checked 3 packages\n")
    host.flag("repo.err", "note on stderr\n")
    got = host.run()
    assert got.returncode == 0, got.stdout
    checker = str(SCRIPT.parent / "apt-repo-consistent.py")
    assert host.calls("python") == [f"python|{checker} {host.repo}"]
    lines = got.stdout.splitlines()
    assert "checked 3 packages" in lines and "note on stderr" in lines, "stderr is part of what is shown"
    assert lines.index("checked 3 packages") < lines.index("מקורות: המאגר המקומי בלבד (אין מקור apt חי)")


def test_a_repository_that_does_not_check_out_is_exit_6_with_its_last_line_and_installs_nothing(host):
    host.make_iso()
    host.flag("repo.out", "first problem\n")
    host.flag("repo.err", "the repository lists a file it does not have\n")
    host.flag("repo.fail")
    got = host.run()
    assert got.returncode == 6
    assert last(got) == f"המאגר המקומי {host.repo} לא נבדק: the repository lists a file it does not have"
    assert "first problem" in got.stdout.splitlines()
    assert host.calls("apt") == [] and host.calls("useradd") == []


@pytest.mark.parametrize("names", [["sources.list.d/imagesrv-debian.list"], ["preferences.d/imagesrv-debian.pref"],
                                   ["sources.list.d/imagesrv-debian.list", "preferences.d/imagesrv-debian.pref"]])
def test_the_live_debian_source_and_its_pin_are_removed_each_on_its_own(host, names):
    host.make_iso()
    for name in names:
        (host.etc / name).write_text("x\n", encoding="utf-8")
    got = host.run()
    assert got.returncode == 0, got.stdout
    for name in names:
        assert not (host.etc / name).exists(), name


@pytest.mark.parametrize("name", ["sources.list.d/imagesrv-debian.list", "preferences.d/imagesrv-debian.pref"])
def test_a_live_source_that_cannot_be_removed_is_exit_6_by_name(host, name):
    host.make_iso()
    stuck = host.etc / name
    stuck.mkdir()
    (stuck / "keep").write_text("x\n", encoding="utf-8")
    got = host.run()
    assert got.returncode == 6 and last(got) == f"מקור Debian חי לא הוסר מ-{host.etc}"
    assert host.calls("apt") == []
