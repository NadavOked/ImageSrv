"""#3991: the management NIC is on record from the moment first boot resolves it.

A secondary installed from the ISO (v0.97.0, ESXi, 21/11) came up with no
address on ``ens33`` and the console answered ``management_interface: null``.
The console takes that name from ``firstboot.status`` (``servers_if=``,
``netcfg.installed_management``) -- and first boot wrote it only at
``state=done``. A first boot that stopped in a later stage (or had not got there)
left the console with "unknown" for a NIC that first boot had already found.

Not the root cause of the missing DISCOVER (that is open, #3991); what is
measured here is that the NIC first boot resolved by MAC -- under the installed
kernel's name, not the live one's -- is in the status file from the start, and
stays there when ``setup-boot-server.sh`` fails.

``lo`` stands for the NIC: its MAC (00:00:00:00:00:00) is the one the answers
name, and ``eth0`` (the live installer's name for it) does not exist here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from server.console import netcfg

REPO = Path(__file__).resolve().parent.parent
ANSWERS_SH = REPO / "tools" / "iso" / "firstboot-answers.sh"
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None or os.name == "nt", reason="bash and executable shims (Linux)")


def _first_boot(tmp_path: Path, *, setup_rc: int) -> tuple[subprocess.CompletedProcess, Path]:
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in {"hostnamectl": "exit 0", "hostname": "echo fb-3991", "systemctl": "exit 0", "sleep": "exit 0",
                       "ip": 'echo "2: lo    inet 10.68.0.61/24 brd 10.68.0.255 scope global lo"'}.items():
        (bindir / name).write_text(f"#!/bin/sh\n{body}\n", newline="\n")
        (bindir / name).chmod(0o755)
    src, app = tmp_path / "src", tmp_path / "app"
    for d in (src / "deploy", app / "deploy"):
        d.mkdir(parents=True)
    (src / "deploy" / "setup-boot-server.sh").write_text(f"#!/bin/sh\nexit {setup_rc}\n", newline="\n")
    (app / "deploy" / "verify-boot-payload.sh").write_text("#!/bin/sh\nexit 0\n", newline="\n")
    answers, secret, status = tmp_path / "answers", tmp_path / "answers.secret", tmp_path / "firstboot.status"
    answers.write_text("role=secondary\nservers_mode=dhcp\nservers_if=eth0\nservers_mac=00:00:00:00:00:00\n"
                       "hostname=fb-3991\nadmin_user=admin\nprimary_url=https://10.0.0.1\n", encoding="utf-8")
    secret.write_text("admin_pass=Aa123456!\n", encoding="utf-8")
    harness = tmp_path / "harness.sh"
    harness.write_text(f"""set -euo pipefail
log() {{ :; }}
fail() {{ printf 'FAIL [%s] %s\\n' "$1" "$2"; exit 1; }}
ANSWERS={answers} ANSWERS_SECRET={secret} APP_DIR={app} SRC={src}
BUILD_LOG={tmp_path}/build.log STATUS={status} STAMP={tmp_path}/stamp HTTP_ROOT={tmp_path}/http
FIRSTBOOT_ADDR_WAIT_S=1
. {ANSWERS_SH.as_posix()}
firstboot_from_answers
""", encoding="utf-8", newline="\n")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    got = subprocess.run([BASH, str(harness)], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=60)
    return got, status


def test_the_nic_found_by_mac_is_on_record_when_setup_fails(tmp_path):
    got, status = _first_boot(tmp_path, setup_rc=3)
    assert got.returncode == 1 and "installer-failed" in got.stdout, got.stdout + got.stderr   # the stage after the record failed
    assert "servers_if=lo" in status.read_text(encoding="utf-8").splitlines()     # the installed name, found by MAC -- not eth0
    assert netcfg.installed_management(status) == "lo"                            # what the console reads


def test_the_nic_is_the_same_one_when_first_boot_completes(tmp_path):
    got, status = _first_boot(tmp_path, setup_rc=0)
    assert got.returncode == 0, got.stdout + got.stderr
    lines = status.read_text(encoding="utf-8").splitlines()
    assert "state=done" in lines and "servers_if=lo" in lines
    assert netcfg.installed_management(status) == "lo"
