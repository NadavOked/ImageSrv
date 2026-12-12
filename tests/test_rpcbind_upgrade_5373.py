"""#5373 -- a server installed before #5363 gets rpcbind's loopback-only socket in the update.

setup-boot-server.sh writes rpcbind.socket.d/imagesrv-loopback.conf (test_rpcbind_loopback_5363). A server that is
only ever updated by the button -- every server installed before #5363, the lab's among them -- runs server-upgrade.sh
and never setup-boot-server.sh, so port 111 stayed open on every address. As #1816 did for dnsmasq, the update
installs the one source file before systemd reloads, and restarts the socket after (a running socket does not read a
drop-in until then). The real script runs against tools faked on PATH, as in test_dnsmasq_upgrade_1816.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from native import requires_native
from test_installer_1131 import BASH, _fake_repo, _seed_db, _status, fake_tool, posix
from test_server_upgrade_1193 import _git_shim, _run

pytestmark = requires_native(("bash", BASH), why="server-upgrade.sh is bash")

REPO = Path(__file__).resolve().parent.parent
DROPIN = REPO / "deploy" / "rpcbind-socket-loopback.conf"


@pytest.fixture()
def bindir(tmp_path: Path) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    return path


def _tools(tmp_path: Path, bindir: Path, *, restart_rc: int = 0) -> Path:
    """systemctl notes, in order, each call that matters and whether the drop-in was there at the reload."""
    log = tmp_path / "rpcbind-calls"
    installed = tmp_path / "units" / "rpcbind.socket.d" / "imagesrv-loopback.conf"
    fake_tool(bindir, "git", _git_shim())
    fake_tool(bindir, "systemctl", f'''
case "$*" in
  daemon-reload) if [ -f "{posix(installed)}" ]; then echo "reload dropin=yes"; else echo "reload dropin=no"; fi >> "{posix(log)}" ;;
  "try-restart rpcbind.socket") echo "try-restart rpcbind.socket" >> "{posix(log)}"; exit {restart_rc} ;;
  show*) echo "IMAGESRV_URL=http://10.10.10.8:7712 X=y" ;;
esac
exit 0''')
    fake_tool(bindir, "curl", "exit 0")
    return log


def _repo_with_dropin(tmp_path: Path) -> Path:
    repo = _fake_repo(tmp_path, live_ok=True)
    shutil.copy(DROPIN, repo / "deploy" / DROPIN.name)
    return repo


def test_the_upgrade_installs_the_loopback_socket_before_the_reload_and_restarts_it_after(tmp_path, bindir):
    data = tmp_path / "data"
    _seed_db(data)
    log = _tools(tmp_path, bindir)

    proc = _run(tmp_path, bindir, _repo_with_dropin(tmp_path), data)

    assert proc.returncode == 0, (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    installed = tmp_path / "units" / "rpcbind.socket.d" / "imagesrv-loopback.conf"
    assert installed.read_bytes() == DROPIN.read_bytes(), "the update did not install the one source file"
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls[0] == "reload dropin=yes", calls            # the first reload already sees it
    assert "try-restart rpcbind.socket" in calls and calls.index("try-restart rpcbind.socket") > 0, calls
    status = _status(data)
    assert status["state"] == "done" and "rpcbind" not in status.get("warning", "")


def test_a_tag_without_the_file_skips_the_step_by_name_and_does_not_restart(tmp_path, bindir):
    data = tmp_path / "data"
    _seed_db(data)
    log = _tools(tmp_path, bindir)

    proc = _run(tmp_path, bindir, _fake_repo(tmp_path, live_ok=True), data)

    assert proc.returncode == 0
    assert not (tmp_path / "units" / "rpcbind.socket.d").exists()
    assert "try-restart rpcbind.socket" not in log.read_text(encoding="utf-8")
    assert "גרסה בלי הגבלת rpcbind ל-loopback" in (tmp_path / "upgrade.log").read_text(encoding="utf-8")


def test_a_drop_in_that_cannot_be_installed_is_a_warning_not_a_rollback_and_no_restart(tmp_path, bindir):
    data = tmp_path / "data"
    _seed_db(data)
    log = _tools(tmp_path, bindir)
    (tmp_path / "units").mkdir()
    (tmp_path / "units" / "rpcbind.socket.d").write_text("a file, not a directory\n", encoding="utf-8")

    proc = _run(tmp_path, bindir, _repo_with_dropin(tmp_path), data)

    assert proc.returncode == 0, (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    status = _status(data)
    assert status["state"] == "done"
    assert "הגבלת rpcbind ל-loopback (#5373) לא הותקנה: " in status["warning"]
    assert "try-restart rpcbind.socket" not in log.read_text(encoding="utf-8")


def test_a_restart_that_failed_is_said_in_the_status_and_does_not_roll_back(tmp_path, bindir):
    data = tmp_path / "data"
    _seed_db(data)
    _tools(tmp_path, bindir, restart_rc=1)

    proc = _run(tmp_path, bindir, _repo_with_dropin(tmp_path), data)

    assert proc.returncode == 0, (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    status = _status(data)
    assert status["state"] == "done"
    assert "try-restart rpcbind.socket נכשל" in status["warning"], status
