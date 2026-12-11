"""#3222 -- a server that is upgraded rebuilds the Legacy BIOS core (#3208) when it is stale.

`deploy/setup-boot-server.sh` builds `grub/i386-pc/core.0` with grub-mkimage on a fresh
install; before this an upgrade never touched it, so the #1734/#2977 fix would have reached
new installs only. `deploy/rebuild-bios-core.sh` rebuilds it when the module list (read from
the setup script itself) or the grub-pc-bin version changed, reads size and sha256 back, and
keeps the old core on any failure. `tools/server-upgrade.sh` runs it after the GRUB lock and
a failure is a warning plus a journal event, never a failed upgrade.

Leaves are stood in: grub-mkimage (writes a core of known content), dpkg-query (the
version), python3 (the journal call). The scripts themselves are the real ones. Runs on
the testrunner (bash, coreutils); skipped on Windows.

Negative control: deploy/rebuild-bios-core.sh and tools/server-upgrade.sh back to the base
(and journal_he.py) -- the script tests fail on the missing file, the wiring tests on the
missing function.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from server.console import journal_he

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "deploy" / "rebuild-bios-core.sh"
SETUP = REPO / "deploy" / "setup-boot-server.sh"
UPGRADE = REPO / "tools" / "server-upgrade.sh"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(os.name == "nt" or BASH is None, reason="bash and coreutils; runs on the testrunner")

FAKE_SETUP = """#!/bin/bash
GRUB_BIOS_MODULES=(
    pxe tftp http
    sleep echo
)
echo "this line is not part of the list"
"""


def _exe(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8", newline="\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class Box:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.tftp = tmp / "tftp"
        self.setup = _exe(tmp / "setup.sh", FAKE_SETUP)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.calls = tmp / "mkimage.calls"
        self.version = tmp / "version"
        self.version.write_text("2.12-9", encoding="utf-8")
        self.mode = tmp / "mkimage.mode"
        self.mode.write_text("ok", encoding="utf-8")
        _exe(self.bin / "dpkg-query", f'#!/bin/sh\n[ -f "{self.version}" ] || exit 1\ncat "{self.version}"\n')
        _exe(self.bin / "grub-mkimage", f"""#!/bin/sh
echo "$*" >> "{self.calls}"
out=""; while [ "$#" -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done
case "$(cat "{self.mode}")" in
  ok) echo "core built $(cat "{self.calls}" | wc -l)" > "$out" ;;
  empty) : > "$out" ;;
  fail) exit 1 ;;
esac
""")

    def run(self, script: Path = SCRIPT) -> subprocess.CompletedProcess:
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", GRUB_PC_DIR=str(self.tmp / "grubdir"))
        return subprocess.run([BASH, str(script), str(self.tftp), str(self.setup)], env=env, text=True,
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=60)

    @property
    def core(self) -> Path:
        return self.tftp / "grub" / "i386-pc" / "core.0"

    def built(self) -> int:
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def test_a_missing_core_is_built_from_the_modules_of_the_setup_script(box):
    r = box.run()
    assert r.returncode == 0, r.stderr
    line = box.calls.read_text().strip()
    assert "-O i386-pc-pxe" in line and "-p /grub" in line and line.endswith("pxe tftp http sleep echo")
    assert box.core.read_text().startswith("core built") and (box.tftp / "grub/i386-pc/core.0.stamp").read_text().strip()
    assert not (box.tftp / "grub/i386-pc/core.0.new").exists()


def test_an_unchanged_core_is_not_rebuilt(box):
    box.run()
    r = box.run()
    assert r.returncode == 0 and "not rebuilt" in r.stdout and box.built() == 1


def test_a_changed_module_list_rebuilds(box):
    box.run()
    box.setup.write_text(FAKE_SETUP.replace("sleep echo", "sleep echo cat"), encoding="utf-8", newline="\n")
    assert box.run().returncode == 0 and box.built() == 2


def test_a_new_grub_version_rebuilds(box):
    box.run()
    box.version.write_text("2.12-10", encoding="utf-8")
    assert box.run().returncode == 0 and box.built() == 2


@pytest.mark.parametrize("mode", ["fail", "empty"])
def test_a_failed_build_keeps_the_old_core_and_says_so(box, mode):
    box.run()
    old = box.core.read_text()
    box.version.write_text("2.12-10", encoding="utf-8")
    box.mode.write_text(mode, encoding="utf-8")
    r = box.run()
    assert r.returncode == 1 and "rebuild-bios-core:" in r.stderr
    assert box.core.read_text() == old and not (box.tftp / "grub/i386-pc/core.0.new").exists()


def test_a_missing_grub_package_is_a_failure_not_a_skip(box):
    box.version.unlink()
    r = box.run()
    assert r.returncode == 1 and "grub-pc-bin" in r.stderr and not box.core.exists()


def test_a_setup_script_without_the_list_is_a_failure(box):
    box.setup.write_text("#!/bin/bash\necho nothing\n", encoding="utf-8", newline="\n")
    r = box.run()
    assert r.returncode == 1 and "GRUB_BIOS_MODULES" in r.stderr


def test_the_real_setup_script_gives_a_list_with_the_sleep_module(box):
    box.setup = SETUP
    r = box.run()
    assert r.returncode == 0, r.stderr
    modules = box.calls.read_text().split()
    assert "sleep" in modules and "linux" in modules and len(modules) > 20


# --- tools/server-upgrade.sh -------------------------------------------------------------------


def _upgrade_function(tmp: Path) -> str:
    text = UPGRADE.read_text(encoding="utf-8")
    start = text.index("rebuild_bios_core() {")
    return text[start:text.index("\n}\n", start) + 3]


def _run_upgrade_step(tmp: Path, *, with_script: bool, with_core: bool, build_ok: bool):
    repo = tmp / "repo"
    (repo / "deploy").mkdir(parents=True)
    if with_script:
        _exe(repo / "deploy" / "rebuild-bios-core.sh",
             "#!/bin/bash\necho built-it\n" if build_ok else "#!/bin/bash\necho 'boom: mkimage failed' >&2\nexit 1\n")
    tftp = tmp / "tftp"
    if with_core:
        (tftp / "grub" / "i386-pc").mkdir(parents=True)
        (tftp / "grub" / "i386-pc" / "core.0").write_text("old", encoding="utf-8")
    bin_ = tmp / "bin"
    bin_.mkdir()
    journal = tmp / "journal.args"
    # the journal call is a heredoc on python3's stdin: record the arguments and the heredoc
    _exe(bin_ / "python3", f'#!/bin/sh\necho "$@" >> "{journal}"\ncat >> "{journal}"\n')
    prog = (f'TAG=v9 TFTP_ROOT={tftp} REPO_DIR={repo} DB={tmp}/db UPGRADE_WARNING=""\n'
            f"{_upgrade_function(tmp)}\n"
            'rebuild_bios_core; echo "rc=$?"; echo "warning=[$UPGRADE_WARNING]"\n')
    r = subprocess.run([BASH, "-c", prog], cwd=repo, env=dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}"),
                       text=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    return r.stdout, journal


def test_upgrade_without_the_script_in_the_tag_is_not_a_failure(tmp_path):
    out, _ = _run_upgrade_step(tmp_path, with_script=False, with_core=True, build_ok=True)
    assert "rc=0" in out


def test_upgrade_with_no_core_to_rebuild_is_not_a_failure(tmp_path):
    out, journal = _run_upgrade_step(tmp_path, with_script=True, with_core=False, build_ok=False)
    assert "rc=0" in out and not journal.exists()


def test_upgrade_runs_the_script_and_a_success_is_silent_in_the_warning(tmp_path):
    out, journal = _run_upgrade_step(tmp_path, with_script=True, with_core=True, build_ok=True)
    assert "built-it" in out and "rc=0" in out and "warning=[]" in out and not journal.exists()


def test_upgrade_failure_is_a_warning_and_a_journal_event(tmp_path):
    out, journal = _run_upgrade_step(tmp_path, with_script=True, with_core=True, build_ok=False)
    assert "rc=1" in out and "#3222" in out and "mkimage failed" in out.split("warning=")[1]
    assert "bios_core_rebuild_failed" in journal.read_text(encoding="utf-8")


def test_the_step_is_called_after_the_grub_lock_and_the_event_has_a_hebrew_label():
    text = UPGRADE.read_text(encoding="utf-8")
    assert text.index("lock_server_grub ||") < text.index("rebuild_bios_core ||")
    assert journal_he.EVENTS_HE["bios_core_rebuild_failed"]
