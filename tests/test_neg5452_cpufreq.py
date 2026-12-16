"""#5452 (child of #5173) -- cpufreq.sh: `cpufreq_performance`, the CPU governor of the initramfs, on a fake sysfs.

`SYSROOT` points at a temp tree (`sys/devices/system/cpu/cpuN/cpufreq/...`); `modprobe` is a shell function that records the call (and can make the driver "appear"). Nothing touches the
real /sys. The function always returns 0 and says one line: `cpufreq: no driver ...` or `cpufreq: driver=<d> governor=<result>`; the result is the LAST failure/unavailability among the
CPUs, `performance` when every CPU took it, and a CPU whose governor was written is read back.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), posix=True)

AGENT = Path(__file__).resolve().parent.parent / "agent"
NO_DRIVER = "cpufreq: no driver (CPU stays at firmware clock)"


class Sys:
    def __init__(self, tmp_path: Path):
        self.root = tmp_path / "root"
        self.cpu = self.root / "sys" / "devices" / "system" / "cpu"
        self.cpu.mkdir(parents=True)
        self.t = tmp_path

    def cpu_dir(self, n: str, *, governors: str | None = "performance powersave", governor: str = "powersave", driver: str | None = None) -> Path:
        d = self.cpu / f"cpu{n}" / "cpufreq"
        d.mkdir(parents=True)
        if governors is not None:
            (d / "scaling_available_governors").write_text(governors + "\n", encoding="utf-8")
        (d / "scaling_governor").write_text(governor + "\n", encoding="utf-8")
        if driver is not None:
            (d / "scaling_driver").write_text(driver + "\n", encoding="utf-8")
        return d

    def run(self, pre: str = "") -> tuple[str, int, str]:
        script = (f"SYSROOT={posix(self.root)!r}; modprobe() {{ echo \"$*\" >> {posix(self.t)}/modprobe; {pre} }}; "
                  f". {posix(AGENT)}/lib/core/cpufreq.sh; cpufreq_performance; echo \"|rc=$?\"")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        out, _, rc = proc.stdout.rpartition("|rc=")
        return out, int(rc), proc.stderr

    def modprobed(self) -> list[str]:
        f = self.t / "modprobe"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def governor(self, n: str) -> str:
        return (self.cpu / f"cpu{n}" / "cpufreq" / "scaling_governor").read_text(encoding="utf-8")


def test_a_cpu_that_offers_performance_gets_it_and_it_is_read_back(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0", driver="acpi-cpufreq")
    out, rc, err = s.run()
    assert (out, rc, err) == ("cpufreq: driver=acpi-cpufreq governor=performance\n", 0, "")
    assert s.governor("0") == "performance\n"
    assert s.modprobed() == [], "the driver was there: no modprobe"


def test_every_cpu_is_set_not_only_the_first(tmp_path):
    s = Sys(tmp_path)
    for n in ("0", "1", "2", "10"):
        s.cpu_dir(n, driver="intel_pstate")
    out, rc, _ = s.run()
    assert (out, rc) == ("cpufreq: driver=intel_pstate governor=performance\n", 0)
    assert [s.governor(n) for n in ("0", "1", "2", "10")] == ["performance\n"] * 4


def test_without_a_cpufreq_directory_the_driver_is_asked_for_once_and_then_nothing_more_is_done(tmp_path):
    s = Sys(tmp_path)
    (s.cpu / "cpu0").mkdir()
    out, rc, err = s.run()
    assert (out, rc, err) == (NO_DRIVER + "\n", 0, "")
    assert s.modprobed() == ["acpi-cpufreq"]


def test_a_modprobe_that_fails_does_not_stop_the_function(tmp_path):
    s = Sys(tmp_path)
    out, rc, _ = s.run(pre="return 1;")
    assert (out, rc) == (NO_DRIVER + "\n", 0)


def test_a_driver_that_appears_after_modprobe_is_used(tmp_path):
    s = Sys(tmp_path)
    d = s.cpu / "cpu0" / "cpufreq"
    pre = f"mkdir -p {posix(d)}; echo 'performance powersave' > {posix(d)}/scaling_available_governors; echo powersave > {posix(d)}/scaling_governor; echo mod > {posix(d)}/scaling_driver;"
    out, rc, _ = s.run(pre=pre)
    assert (out, rc) == ("cpufreq: driver=mod governor=performance\n", 0)
    assert s.governor("0") == "performance\n"


def test_a_missing_or_empty_driver_name_is_unknown(tmp_path):
    for i, drv in enumerate((None, "")):
        s = Sys(tmp_path / str(i))
        d = s.cpu_dir("0", driver=drv)
        out, _, _ = s.run()
        assert out == "cpufreq: driver=unknown governor=performance\n", drv


def test_a_cpu_that_does_not_offer_performance_keeps_its_governor_and_says_which(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0", governors="powersave schedutil", governor="schedutil", driver="amd-pstate")
    out, rc, _ = s.run()
    assert (out, rc) == ("cpufreq: driver=amd-pstate governor=performance unavailable; governor=schedutil\n", 0)
    assert s.governor("0") == "schedutil\n"


@pytest.mark.parametrize("governors", ["performance-x powersave", "xperformance", "", "perf"])
def test_only_the_whole_word_performance_counts_as_available(tmp_path, governors):
    s = Sys(tmp_path)
    s.cpu_dir("0", governors=governors, governor="powersave")
    out, _, _ = s.run()
    assert out == "cpufreq: driver=unknown governor=performance unavailable; governor=powersave\n"
    assert s.governor("0") == "powersave\n"


@pytest.mark.parametrize("governors", ["performance", "powersave performance", "performance powersave", "a performance b"])
def test_the_word_performance_anywhere_in_the_list_counts(tmp_path, governors):
    s = Sys(tmp_path)
    s.cpu_dir("0", governors=governors)
    assert s.run()[0] == "cpufreq: driver=unknown governor=performance\n"


def test_a_missing_governors_file_is_unavailable_and_an_unreadable_governor_is_unknown(tmp_path):
    s = Sys(tmp_path)
    d = s.cpu_dir("0", governors=None)
    (d / "scaling_governor").unlink()
    out, rc, _ = s.run()
    assert (out, rc) == ("cpufreq: driver=unknown governor=performance unavailable; governor=unknown\n", 0)


def test_the_last_cpu_that_has_a_problem_names_the_result_and_a_good_one_after_it_does_not_clear_it(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0", governors="powersave", governor="powersave")
    s.cpu_dir("1")
    out, _, _ = s.run()
    assert out == "cpufreq: driver=unknown governor=performance unavailable; governor=powersave\n"
    assert s.governor("1") == "performance\n"


def test_a_later_cpu_that_cannot_offer_performance_replaces_an_earlier_result(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    s.cpu_dir("1", governors="powersave", governor="ondemand")
    out, _, _ = s.run()
    assert out == "cpufreq: driver=unknown governor=performance unavailable; governor=ondemand\n"


def test_a_write_that_fails_names_the_cpu(tmp_path):
    s = Sys(tmp_path)
    d = s.cpu_dir("0")
    s.cpu_dir("3")
    gov = d / "scaling_governor"
    gov.unlink()
    gov.mkdir()                                  # a directory cannot be written as a file
    out, rc, err = s.run()
    assert (out, rc, err) == ("cpufreq: driver=unknown governor=write failed on cpu0\n", 0, "")
    assert s.governor("3") == "performance\n", "the other CPUs are still set"


def test_a_governor_that_does_not_read_back_as_performance_names_the_cpu(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    d = s.cpu_dir("2")
    gov = d / "scaling_governor"
    gov.unlink()
    gov.symlink_to("/dev/null")                  # takes the write, reads back empty
    out, rc, _ = s.run()
    assert (out, rc) == ("cpufreq: driver=unknown governor=read-back failed on cpu2\n", 0)


def test_only_cpu_directories_with_a_number_are_visited(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    other = s.cpu / "cpufreq" / "policy0"
    other.mkdir(parents=True)
    (s.cpu / "cpuidle").mkdir()
    assert s.run()[0] == "cpufreq: driver=unknown governor=performance\n"
    assert not (s.cpu / "cpuidle" / "cpufreq").exists()


def test_a_cpu_directory_without_cpufreq_is_skipped(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    (s.cpu / "cpu1").mkdir()
    assert s.run()[0] == "cpufreq: driver=unknown governor=performance\n"


def test_a_driver_read_from_the_first_cpu_only(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0", driver="first")
    s.cpu_dir("1", driver="second")
    assert s.run()[0].startswith("cpufreq: driver=first ")


def test_a_cpufreq_that_is_not_a_directory_is_skipped_not_read(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    (s.cpu / "cpu1").mkdir()
    (s.cpu / "cpu1" / "cpufreq").write_text("not a directory\n", encoding="utf-8")
    out, rc, err = s.run()
    assert (out, rc, err) == ("cpufreq: driver=unknown governor=performance\n", 0, "")


@pytest.mark.parametrize("n", ["9", "19", "99"])
def test_cpus_with_9_in_their_number_are_set_too(tmp_path, n):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    s.cpu_dir(n)
    assert s.run()[0] == "cpufreq: driver=unknown governor=performance\n"
    assert s.governor(n) == "performance\n"


def test_a_directory_that_only_starts_with_cpu_is_not_a_cpu(tmp_path):
    s = Sys(tmp_path)
    s.cpu_dir("0")
    s.cpu_dir("x", governor="powersave")          # cpux/cpufreq: not cpuN
    s.run()
    assert s.governor("x") == "powersave\n"


def test_a_failing_modprobe_does_not_end_a_caller_that_runs_with_set_e(tmp_path):
    s = Sys(tmp_path)
    script = (f"set -e; SYSROOT={posix(s.root)!r}; modprobe() {{ return 1; }}; . {posix(AGENT)}/lib/core/cpufreq.sh; cpufreq_performance; echo after")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout == NO_DRIVER + "\nafter\n"
