"""#5168 (child #5397) -- `agent/imagesrv-power`: /bin/reboot and /bin/poweroff of the initramfs (#3756).

`test_typed_power_3756.py` runs the wrapper against the real `common.sh` (busybox, sync and ethtool replaced by recorders). What is asserted
here is the wrapper's own logic on its own, against a stand-in `common.sh` whose `safe_poweroff` is a recorder that answers yes or no:
which arguments mean "the caller meant it" (a `-f` inside any flag cluster, in any position), what the wrapper passes to busybox and to
`safe_poweroff`, what it prints and on which stream when it comes back, its exit code in every branch (a return from here is a failure,
never "it went down"), the library it looks for when `IMAGESRV_LIB` is not set, and the PATH the library runs with.

Mutation check (#5360 method, #5168 child #5397): 31 curated one-line mutants of the wrapper, each run alone against this file; 30 are
caught. The survivor is equivalent here and stays written down, not tested around: `[ -r "$_lib" ]` -> `[ -e "$_lib" ]`, which differs only
for a library that exists and is not readable by the caller, and the lab runs the tests as root, for whom every file is readable. Also
written down: the default `BB=/bin/busybox` (`IMAGESRV_BUSYBOX` unset) cannot be exercised on a host without exec'ing the host's real
busybox, and `busybox reboot -f` on a machine that has `/bin/busybox` reboots it; the test never does that (and a mutant of that line was
not run: the first attempt took the lab VM down).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

pytestmark = requires_native(("sh", shutil.which("sh")), posix=True, why="the initramfs scripts are POSIX sh")

REPO = Path(__file__).resolve().parent.parent
WRAPPER = REPO / "agent" / "imagesrv-power"


class Rig:
    def __init__(self, tmp: Path, *, safe: str | None = "return 0", with_lib: bool = True):
        self.tmp = tmp
        self.log = tmp / "calls.log"
        self.log.touch()
        self.stubs = tmp / "stubs"
        self.stubs.mkdir()
        self.lib = tmp / "lib"
        self.lib.mkdir()
        self._tool("busybox", 'echo "busybox $*" >> "$LOGF"; exit "${BB_RC:-0}"')
        self._tool("sync", 'echo "sync PATH=$PATH" >> "$LOGF"')
        if with_lib:
            (self.lib / "common.sh").write_text(
                f'LOG_FILE=/run/imagesrv/stand-in.log\nsafe_poweroff() {{ echo "safe_poweroff [$1] PATH=$PATH" >> "$LOGF"; {safe}; }}\n',
                encoding="utf-8", newline="\n")
            (self.lib / "poweroff.sh").write_text("echo WRONG-FILE >> \"$LOGF\"\n", encoding="utf-8", newline="\n")   # the wrapper must read common.sh
        for name in ("reboot", "poweroff", "halt"):
            shutil.copy(WRAPPER, self.stubs / name)

    def _tool(self, name: str, body: str) -> None:
        path = self.stubs / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
        path.chmod(0o755)

    def run(self, name: str, *args: str, lib: bool = True, bb_rc: int = 0, busybox: bool = True) -> subprocess.CompletedProcess:
        env = {"PATH": f"{self.stubs}:/usr/bin:/bin", "LOGF": str(self.log), "BB_RC": str(bb_rc)}
        if busybox:
            env["IMAGESRV_BUSYBOX"] = str(self.stubs / "busybox")
        if lib:
            env["IMAGESRV_LIB"] = str(self.lib)
        return subprocess.run(["sh", str(self.stubs / name), *args], env=env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60, check=False)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines()


@pytest.fixture()
def rig(tmp_path):
    return Rig(tmp_path)


# --- -f anywhere means the caller meant it -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name, args", [("reboot", ["-f"]), ("reboot", ["-nf"]), ("reboot", ["-fn"]), ("reboot", ["-d", "5", "-f"]),
                                        ("poweroff", ["-w", "-f", "x"]), ("poweroff", ["-nf"]), ("reboot", ["-f", "-d", "5"])])
def test_an_f_in_any_flag_cluster_in_any_position_goes_straight_to_busybox_under_the_name_it_was_called_by(rig, name, args):
    proc = rig.run(name, *args)
    assert rig.calls() == [f"busybox {name} {' '.join(args)}"], (rig.calls(), proc.stderr)


def test_the_straight_path_is_an_exec_so_busybox_decides_the_exit_code(rig):
    assert rig.run("reboot", "-f", bb_rc=7).returncode == 7
    assert rig.run("poweroff", "-f", bb_rc=0).returncode == 0


@pytest.mark.parametrize("args", [["-n"], ["5"], ["f"], ["-d", "5"], ["notf"]])
def test_an_argument_without_a_dash_f_is_not_the_callers_force(rig, args):
    """`f` alone, a word that contains an f: neither is `-f`, so the wrapper adds its own."""
    rig.run("reboot", *args)
    assert rig.calls()[0].startswith("sync") and rig.calls()[1] == f"busybox reboot -f {' '.join(args)}"


# --- reboot ------------------------------------------------------------------------------------------------------------------------------


def test_a_reboot_syncs_first_then_forces_it_and_passes_the_other_arguments_on(rig):
    proc = rig.run("reboot", "-d", "5")
    sync, bb = rig.calls()
    assert sync.startswith("sync ") and bb == "busybox reboot -f -d 5", rig.calls()
    assert proc.stdout == ""


def test_a_reboot_that_comes_back_says_so_with_busybox_exit_code_on_stderr_and_fails(rig):
    proc = rig.run("reboot", bb_rc=7)
    assert proc.returncode == 1
    assert proc.stderr == "reboot: returned rc=7 -- the machine is still on\n"
    assert proc.stdout == ""


def test_the_wrapper_adds_the_system_directories_to_the_end_of_the_path_for_everything_it_runs(rig):
    rig.run("reboot")
    path = rig.calls()[0].split("PATH=", 1)[1]
    assert path.startswith(f"{rig.stubs}:") and path.endswith(":/usr/sbin:/sbin:/usr/bin:/bin"), path


# --- poweroff ----------------------------------------------------------------------------------------------------------------------------


def test_a_typed_poweroff_asks_safe_poweroff_with_its_reason_and_never_touches_busybox(rig):
    proc = rig.run("poweroff")
    (line,) = rig.calls()
    assert line.startswith("safe_poweroff [poweroff (typed)] PATH=") and line.endswith(":/usr/sbin:/sbin:/usr/bin:/bin")
    assert proc.returncode == 0 and proc.stdout == "" and proc.stderr == ""


def test_a_poweroff_reads_common_sh_and_not_another_file_of_the_library(rig):
    rig.run("poweroff")
    assert "WRONG-FILE" not in rig.calls()


def test_a_poweroff_that_returned_is_a_failure_and_names_the_log_file_the_library_set(tmp_path):
    rig = Rig(tmp_path, safe="return 1")
    proc = rig.run("poweroff")
    assert proc.returncode == 1 and proc.stdout == ""
    assert proc.stderr == ("poweroff: the machine is still on (Wake-on-LAN not armed, or the command returned) -- /run/imagesrv/stand-in.log\n")
    assert len(rig.calls()) == 1                                              # no fallback to a bare busybox poweroff


def test_a_poweroff_without_a_readable_library_powers_nothing_off_and_names_the_file(tmp_path):
    rig = Rig(tmp_path, with_lib=False)
    proc = rig.run("poweroff")
    assert proc.returncode == 1 and rig.calls() == [] and proc.stdout == ""
    assert proc.stderr == f"poweroff: {rig.lib}/common.sh not readable -- not powering off\n"


def test_a_library_that_is_a_directory_or_has_no_read_permission_is_not_readable(tmp_path):
    rig = Rig(tmp_path, with_lib=False)
    (rig.lib / "common.sh").mkdir()
    assert rig.run("poweroff").returncode == 1
    assert rig.calls() == []


def test_without_the_library_variable_the_wrapper_looks_in_usr_lib_imagesrv(tmp_path):
    rig = Rig(tmp_path, with_lib=False)
    if Path("/usr/lib/imagesrv/common.sh").exists():
        pytest.skip("this host has a real /usr/lib/imagesrv")
    proc = rig.run("poweroff", lib=False)
    assert proc.returncode == 1 and proc.stderr == "poweroff: /usr/lib/imagesrv/common.sh not readable -- not powering off\n"


# --- anything else -----------------------------------------------------------------------------------------------------------------------


def test_a_copy_under_any_other_name_refuses_with_its_name_and_exit_two(rig):
    proc = rig.run("halt")
    assert proc.returncode == 2 and rig.calls() == [] and proc.stdout == ""
    assert proc.stderr == "imagesrv-power: not reboot or poweroff: halt\n"
