"""#5455 (child of #5173) -- satalpm.sh: a cloner's SATA links stay at max_performance (#1827).

The real functions run on a fake sysfs in a temp directory (SYSROOT points at it -- every test sets it, so the real /sys is never reached), once under bash and once
under POSIX sh. `log` and `json_escape` are stubs (`json_escape` wraps its argument in ESC<...> so the test sees that the value went through it).

The contract: only a cloner, once per boot, writes `max_performance` to every `host*/link_power_management_policy` and records what it READ BACK -- never the write's exit
code (a host with no LPM refuses the write and reads max_performance already). The record is `max_performance` (every host read it back), `none` (no host has the knob)
or `host<N>=<value> ...` for the hosts that did not (`unreadable` = no read back). A host refusing the write is simulated for real: a bind mount made read-only inside
`unshare -Urm` over the knob file -- the kernel answers EROFS to the write and the old value to the read, as sysfs does.
"""

from __future__ import annotations

import os
import shlex
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "sh")

CORE = Path(__file__).resolve().parent.parent / "agent" / "lib" / "core"
POLICY = "link_power_management_policy"
UNSHARE = requires_native("unshare")
PRE = """
SYSROOT={root}; RUN_DIR={run}; LOG_FILE={log}; export SYSROOT RUN_DIR LOG_FILE
{role}
. {core}/satalpm.sh
log() {{ printf '%s\\n' "$*" >> "$LOG_FILE"; }}
json_escape() {{ printf 'ESC<%s>' "$1"; }}
"""


@pytest.fixture(params=["bash", "sh"])
def shell(request) -> str:
    return BASH if request.param == "bash" else "sh"


class Lab:
    def __init__(self, tmp_path: Path, shell: str):
        self.t, self.shell = tmp_path, shell
        self.run = tmp_path / "run"
        self.run.mkdir()
        self.logf = tmp_path / "agent.log"
        self.hosts = tmp_path / "root/sys/class/scsi_host"

    def knob(self, n: int, policy: str | None = "med_power_with_dipm") -> Path:
        host = self.hosts / f"host{n}"
        host.mkdir(parents=True)
        if policy is not None:
            (host / POLICY).write_text(policy + "\n", encoding="utf-8", newline="\n")
        return host / POLICY

    def go(self, body: str = "sata_lpm_cloner", role: str | None = "cloner", wrap: str = "", **sub: str) -> subprocess.CompletedProcess[str]:
        setrole = "" if role is None else f"D_ROLE={shlex.quote(role)}; export D_ROLE"
        script = PRE.format(root=shlex.quote(posix(self.t / "root")), run=shlex.quote(posix(self.run)), log=shlex.quote(posix(self.logf)), role=setrole, core=posix(CORE))
        script += body + '\necho "RC=$?"\n'
        cmd = [self.shell, "-c", script] if not wrap else [wrap.split()[0], *wrap.split()[1:], self.shell, "-c", script]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})

    def result(self) -> str | None:
        p = self.run / "sata_lpm"
        return p.read_text(encoding="utf-8") if p.exists() else None

    def log(self) -> list[str]:
        return self.logf.read_text(encoding="utf-8").splitlines() if self.logf.exists() else []


def _ok(done: subprocess.CompletedProcess[str]) -> None:
    assert done.returncode == 0 and done.stdout.rstrip().endswith("RC=0"), done.stdout + done.stderr


# --- who, and how often ----------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["classroom", "build", "student", "Cloner", "cloner ", "", None])
def test_no_role_but_a_cloner_touches_a_link_or_leaves_a_record(tmp_path, shell, role):
    lab = Lab(tmp_path, shell)
    knob = lab.knob(0)
    _ok(lab.go(role=role))
    assert knob.read_text(encoding="utf-8") == "med_power_with_dipm\n"
    assert lab.result() is None and lab.log() == []


def test_it_runs_once_per_boot_whatever_the_record_says(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knob = lab.knob(0)
    (lab.run / "sata_lpm").write_text("none\n", encoding="utf-8", newline="\n")
    _ok(lab.go())
    assert knob.read_text(encoding="utf-8") == "med_power_with_dipm\n"
    assert lab.result() == "none\n" and lab.log() == []


def test_a_record_that_is_a_directory_still_means_it_ran(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knob = lab.knob(0)
    (lab.run / "sata_lpm").mkdir()
    _ok(lab.go())
    assert knob.read_text(encoding="utf-8") == "med_power_with_dipm\n" and lab.log() == []


def test_an_empty_record_file_still_means_it_ran(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knob = lab.knob(0)
    (lab.run / "sata_lpm").write_text("", encoding="utf-8")
    _ok(lab.go())
    assert knob.read_text(encoding="utf-8") == "med_power_with_dipm\n" and lab.result() == ""


# --- the policy and the record ----------------------------------------------------------------------------------------------------------------------------------------------


def test_every_host_is_set_and_the_record_and_the_journal_say_so(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knobs = [lab.knob(0), lab.knob(1, "min_power"), lab.knob(2, "max_performance")]
    done = lab.go()
    _ok(done)
    assert [k.read_text(encoding="utf-8") for k in knobs] == ["max_performance\n"] * 3
    assert lab.result() == "max_performance\n"
    assert lab.log() == ["sata lpm: max_performance (3 hosts)"]
    assert done.stderr == ""


def test_hosts_numbered_past_nine_are_set_too(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knobs = [lab.knob(2), lab.knob(10), lab.knob(123, "min_power")]
    _ok(lab.go())
    assert [k.read_text(encoding="utf-8") for k in knobs] == ["max_performance\n"] * 3
    assert lab.log() == ["sata lpm: max_performance (3 hosts)"]


def test_a_host_with_no_knob_is_not_counted_and_does_not_spoil_the_rest(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(0, None)                       # e.g. a USB storage host
    knob = lab.knob(1)
    _ok(lab.go())
    assert knob.read_text(encoding="utf-8") == "max_performance\n"
    assert lab.result() == "max_performance\n"
    assert lab.log() == ["sata lpm: max_performance (1 hosts)"]


def test_no_host_with_the_knob_is_none_and_never_max_performance(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(0, None)
    _ok(lab.go())
    assert lab.result() == "none\n"
    assert lab.log() == ["sata lpm: none (0 hosts)"]


def test_no_scsi_host_directory_at_all_is_none(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    (tmp_path / "root").mkdir()
    _ok(lab.go())
    assert lab.result() == "none\n" and lab.log() == ["sata lpm: none (0 hosts)"]


def test_a_knob_that_cannot_be_read_back_is_named_unreadable_and_makes_no_noise(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(0)
    lab.knob(3, None)
    (lab.hosts / "host3" / POLICY).mkdir()          # neither writable nor readable
    done = lab.go()
    _ok(done)
    assert lab.result() == "host3=unreadable\n"
    assert lab.log() == ["sata lpm: host3=unreadable (2 hosts)"]
    assert done.stderr == "", "the write's and the read's errors are not the evidence and are not printed"


def test_an_empty_read_back_is_unreadable_too(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knob = lab.knob(5, None)
    knob.symlink_to("/dev/null")                    # writes vanish, reads give nothing
    _ok(lab.go())
    assert lab.result() == "host5=unreadable\n"


def test_every_host_that_did_not_read_back_is_named_one_space_apart_and_the_others_are_not(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(1, None)
    (lab.hosts / "host1" / POLICY).mkdir()
    lab.knob(2)
    lab.knob(4, None)
    (lab.hosts / "host4" / POLICY).mkdir()
    _ok(lab.go())
    assert lab.result() == "host1=unreadable host4=unreadable\n", "one space between hosts, none before the first, none after the last"
    assert lab.log() == ["sata lpm: host1=unreadable host4=unreadable (3 hosts)"]


# --- a host that refuses the write: the read back decides ------------------------------------------------------------------------------------------------------------------


REFUSE = (
    "mkdir -p \"$RUN_DIR/ro\"; for _h in {hosts}; do cp \"$SYSROOT/sys/class/scsi_host/host$_h/{knob}\" \"$RUN_DIR/ro/$_h\"; "
    "mount --bind \"$RUN_DIR/ro/$_h\" \"$SYSROOT/sys/class/scsi_host/host$_h/{knob}\" && mount -o remount,bind,ro \"$SYSROOT/sys/class/scsi_host/host$_h/{knob}\" || exit 99; done\n"
)


def _refusing(lab: Lab, hosts: str) -> str:
    return REFUSE.format(hosts=hosts, knob=POLICY)


@UNSHARE
def test_a_host_that_refuses_the_write_but_already_reads_max_performance_is_fine(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(0, "max_performance")
    lab.knob(1)
    done = lab.go(_refusing(lab, "0") + "sata_lpm_cloner", wrap="unshare -Urm")
    _ok(done)
    assert lab.result() == "max_performance\n", done.stderr
    assert lab.log() == ["sata lpm: max_performance (2 hosts)"]
    assert (lab.hosts / "host1" / POLICY).read_text(encoding="utf-8") == "max_performance\n"
    assert done.stderr == "", "the refused write says nothing"


@UNSHARE
def test_a_host_that_refuses_the_write_and_reads_something_else_is_named_with_that_value(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(0, "med_power_with_dipm")
    lab.knob(1, "min_power")
    done = lab.go(_refusing(lab, "1") + "sata_lpm_cloner", wrap="unshare -Urm")
    _ok(done)
    assert lab.result() == "host1=min_power\n", done.stderr
    assert lab.log() == ["sata lpm: host1=min_power (2 hosts)"]


# --- the record that could not be kept -------------------------------------------------------------------------------------------------------------------------------------


def test_a_record_that_cannot_be_written_is_said_aloud_and_the_run_goes_on(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    knob = lab.knob(0)
    lab.run.rmdir()                                  # RUN_DIR is gone: the record has nowhere to go
    done = lab.go()
    _ok(done)
    assert knob.read_text(encoding="utf-8") == "max_performance\n"
    assert lab.log() == ["WARNING: sata lpm: could not record the result (max_performance)", "sata lpm: max_performance (1 hosts)"]


# --- the hello fragment ----------------------------------------------------------------------------------------------------------------------------------------------------


def test_the_hello_fragment_is_nothing_until_the_record_exists(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    done = lab.go("sata_lpm_json")
    assert done.returncode == 0 and done.stdout == "RC=0\n", done.stdout + done.stderr


@pytest.mark.parametrize("record,want", [("max_performance\n", "max_performance"), ("none\n", "none"), ("host2=min_power host3=unreadable\n", "host2=min_power host3=unreadable"),
                                         ("", ""), ("a\n\n\n", "a")])
def test_the_hello_fragment_is_a_json_member_with_a_leading_comma_and_the_escaped_record(tmp_path, shell, record, want):
    lab = Lab(tmp_path, shell)
    (lab.run / "sata_lpm").write_text(record, encoding="utf-8", newline="\n")
    done = lab.go("sata_lpm_json")
    assert done.returncode == 0 and done.stdout == f',"sata_lpm":"ESC<{want}>"RC=0\n', done.stdout + done.stderr


def test_a_record_that_exists_but_cannot_be_read_is_no_fragment_not_a_wrong_one(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    (lab.run / "sata_lpm").mkdir()
    done = lab.go("sata_lpm_json")
    assert done.stdout == "RC=0\n" and done.returncode == 0


def test_the_fragment_of_a_cloner_run_in_the_same_shell_is_what_it_recorded(tmp_path, shell):
    lab = Lab(tmp_path, shell)
    lab.knob(0)
    done = lab.go("sata_lpm_cloner; sata_lpm_json")
    assert done.stdout == ',"sata_lpm":"ESC<max_performance>"RC=0\n', done.stdout + done.stderr
    assert os.path.exists(lab.run / "sata_lpm")
