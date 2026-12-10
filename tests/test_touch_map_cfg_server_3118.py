"""#3118 -- the server's configuration touch points that were judged by an exit code alone or written in place
(touch map A-CFG-01, A-CFG-02, A-CFG-05, A-CFG-07, A-CFG-08, A-CFG-09, A-CFG-12, A-CFG-13).

* **A-CFG-01 / A-CFG-02** (`dhcp_host._apply_checked`): the dnsmasq write, `--test`, restart/reload and roll-back said
  nothing when they succeeded and nothing about how long they took. One `touch dnsmasq apply` line now carries the
  milliseconds and `ok=yes|no` -- the unit's own answer, not the absence of an error.
* **A-CFG-05** (`deploy_net.write_grub_cfg`): the read-back (#3130) proved the file; the line now says its size and time.
* **A-CFG-07** (`netcfg_rollback.run_once`): an unreadable boot id (`""`) with an armed marker is said.
* **A-CFG-08** (`timesync`): the chrony files are written atomically (a cut `chrony.conf` is no time at all) and every
  `chronyc`/`systemctl`/`date` call goes through `run_timed`.
* **A-CFG-09** (`ups.default_hooks()["write"]`): the NUT files are written atomically, and the write says bytes and ms.
* **A-CFG-12 / A-CFG-13** (`hostcfg._hostnamectl`, `timezone._timedatectl_*`): the call says rc and seconds.

**Negative control:** `dhcp_host.py`, `deploy_net.py`, `netcfg_rollback.py`, `timesync.py`, `ups.py`, `hostcfg.py` and
`timezone.py` back to the base -- every test here fails (no line, or a half-written file after an injected failure).
"""

from __future__ import annotations

import logging
import subprocess

import pytest

from server.console import hostcfg
from server.net import deploy_net, dhcp_host, netcfg_rollback
from server.system import timesync, timezone, ups


class _Done:
    def __init__(self, rc: int = 0, out: str = "", err: str = ""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def _lines(caplog, logger: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == logger]


# --- A-CFG-01 / A-CFG-02 --------------------------------------------------------------------------------------------------


def _fake(monkeypatch, restart_rc: int = 0):
    def run(cmd, *a, **k):
        return _Done(restart_rc if cmd[0] == "systemctl" else 0)
    monkeypatch.setattr(dhcp_host.subprocess, "run", run)


def test_a_dnsmasq_apply_says_how_long_and_that_the_unit_answered(tmp_path, monkeypatch, caplog):
    _fake(monkeypatch)
    conf = tmp_path / "imagesrv-dhcp.conf"
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        assert dhcp_host.apply("interface=eth1\n", conf) is None
    line = next(m for m in _lines(caplog, "imagesrv.touch") if m.startswith("touch dnsmasq apply:"))
    assert " ms=" in line and "ms=unknown" not in line, line
    assert "action=restart" in line and "unit=dnsmasq" in line and "ok=yes" in line, line


def test_a_restart_that_failed_is_said_as_ok_no(tmp_path, monkeypatch, caplog):
    _fake(monkeypatch, restart_rc=1)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        assert dhcp_host.apply("interface=eth1\n", tmp_path / "imagesrv-dhcp.conf") is not None
    line = next(m for m in _lines(caplog, "imagesrv.touch") if m.startswith("touch dnsmasq apply:"))
    assert "ok=no" in line, line


def test_the_known_macs_reload_is_measured_too(tmp_path, monkeypatch, caplog):
    _fake(monkeypatch)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        assert dhcp_host.apply_known_macs("aa:bb:cc:dd:ee:ff\n", tmp_path / "known-macs.conf") is None
    line = next(m for m in _lines(caplog, "imagesrv.touch") if m.startswith("touch dnsmasq apply:"))
    assert "action=reload" in line and "file=known-macs.conf" in line and "ok=yes" in line, line


# --- A-CFG-05 -------------------------------------------------------------------------------------------------------------


def test_the_grub_cfg_that_was_read_back_says_its_size(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        assert deploy_net.write_grub_cfg("http://10.44.12.10:7711", tmp_path) is None
    size = len((tmp_path / "grub" / "grub.cfg").read_bytes())
    line = next(m for m in _lines(caplog, "imagesrv.touch") if m.startswith("touch grub.cfg write:"))
    assert f"bytes={size}" in line and "readback=same" in line and "ms=unknown" not in line, line


# --- A-CFG-07 -------------------------------------------------------------------------------------------------------------


def _marker(boot: str):
    return netcfg_rollback.Pending(interface="eth1", deadline=10_000.0, armed_at="t", boot=boot, files=[], resolv=None)


def test_an_unreadable_boot_id_with_an_armed_marker_is_said(tmp_path, capsys):
    assert netcfg_rollback.write_pending(tmp_path, _marker("")) is None
    netcfg_rollback.run_once(tmp_path, {}, now=1.0, boot="", mono=None)
    assert "could not read the boot id" in capsys.readouterr().out


def test_a_readable_boot_id_and_an_idle_tick_say_nothing(tmp_path, capsys):
    netcfg_rollback.run_once(tmp_path, {}, now=1.0, boot="", mono=None)          # nothing armed: nothing to say
    assert netcfg_rollback.write_pending(tmp_path, _marker("b1")) is None
    netcfg_rollback.run_once(tmp_path, {}, now=1.0, boot="b1", mono=None)
    assert "boot id" not in capsys.readouterr().out


# --- A-CFG-08 -------------------------------------------------------------------------------------------------------------


def _replace_fails(monkeypatch):
    import server.core.atomicfile as atomicfile

    def boom(*_a, **_k):
        raise OSError(28, "No space left on device (injected)")
    monkeypatch.setattr(atomicfile.os, "replace", boom)


def test_a_chrony_conf_that_could_not_be_replaced_is_still_the_old_one(tmp_path, monkeypatch):
    old = "# the old, good chrony config\nserver 10.0.0.1 iburst\n"
    for name in ("CLIENT_CONF", "SERVER_CONF"):
        target = tmp_path / f"{name}.conf"
        target.write_text(old, encoding="utf-8")
        monkeypatch.setattr(timesync, name, target)
    monkeypatch.setattr(timesync, "CONF_DIR", tmp_path)
    _replace_fails(monkeypatch)
    with pytest.raises(OSError):
        timesync._write_client("10.0.0.2")
    with pytest.raises(OSError):
        timesync._write_server(["10.0.0.0/24"])
    assert (tmp_path / "CLIENT_CONF.conf").read_text(encoding="utf-8") == old
    assert (tmp_path / "SERVER_CONF.conf").read_text(encoding="utf-8") == old


def test_main_chrony_conf_is_replaced_atomically(tmp_path, monkeypatch):
    main = tmp_path / "chrony.conf"
    main.write_text("pool 2.debian.pool.ntp.org iburst\n", encoding="utf-8")
    monkeypatch.setattr(timesync, "MAIN_CONF", main)
    _replace_fails(monkeypatch)
    with pytest.raises(OSError):
        timesync._ensure_confdir()
    assert main.read_text(encoding="utf-8") == "pool 2.debian.pool.ntp.org iburst\n"


def test_a_chronyc_call_says_rc_and_seconds(monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: _Done(0, "Reference ID : x\n"))
    with caplog.at_level(logging.INFO, logger="imagesrv.proc"):
        assert timesync._read(["chronyc", "-n", "tracking"]).startswith("Reference")
    assert any(m.startswith("timesync chronyc: rc=0 in ") for m in _lines(caplog, "imagesrv.proc"))


# --- A-CFG-09 -------------------------------------------------------------------------------------------------------------


def test_the_nut_files_are_replaced_atomically_and_say_bytes(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(ups, "NUT_DIR", tmp_path)
    files = ups.render_usb()
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        ups.default_hooks()["write"](files)
    total = sum(len(t.encode("utf-8")) for t in files.values())
    line = next(m for m in _lines(caplog, "imagesrv.touch") if m.startswith("touch nut files write:"))
    assert f"bytes={total}" in line and "files=3" in line and "failed=" not in line, line
    # an injected failure of the replace leaves the previous file whole
    (tmp_path / "nut.conf").write_text("MODE=net\n", encoding="utf-8")
    _replace_fails(monkeypatch)
    with pytest.raises(OSError):
        ups.default_hooks()["write"](files)
    assert (tmp_path / "nut.conf").read_text(encoding="utf-8") == "MODE=net\n"


# --- A-CFG-12 / A-CFG-13 --------------------------------------------------------------------------------------------------


def test_hostnamectl_says_rc_and_seconds(monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: _Done(0))
    with caplog.at_level(logging.INFO, logger="imagesrv.proc"):
        assert hostcfg._hostnamectl("imagesrv1") is None
    assert any(m.startswith("hostnamectl set-hostname: rc=0 in ") for m in _lines(caplog, "imagesrv.proc"))


def test_a_timedatectl_that_cannot_start_is_said_not_folded_into_none(monkeypatch, caplog):
    def absent(*_a, **_k):
        raise FileNotFoundError("timedatectl")
    monkeypatch.setattr(subprocess, "run", absent)
    with caplog.at_level(logging.INFO, logger="imagesrv.proc"):
        assert timezone._timedatectl_zone() is None
    assert any(m.startswith("timedatectl show: could not start") for m in _lines(caplog, "imagesrv.proc"))


def test_timedatectl_set_timezone_says_rc_and_seconds(monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: _Done(0))
    with caplog.at_level(logging.INFO, logger="imagesrv.proc"):
        assert timezone._timedatectl_set("Asia/Jerusalem") is None
    assert any(m.startswith("timedatectl set-timezone: rc=0 in ") for m in _lines(caplog, "imagesrv.proc"))
