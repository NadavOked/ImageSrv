"""#3126 (A-NET-19, A-NET-30): a command that could not run is said, not folded into "no addresses" / "not signed"."""
import logging
import subprocess

from server import update
from server.net import dhcp_host


def _boom(*_a, **_k):
    raise OSError("no such binary")


def test_addresses_that_could_not_be_read_say_so_and_stay_empty(monkeypatch, caplog):
    monkeypatch.setattr(dhcp_host.subprocess, "run", _boom)
    with caplog.at_level(logging.WARNING, logger=dhcp_host.log.name):
        assert dhcp_host._addresses("eth9") == []
    assert any("eth9" in r.getMessage() and "no such binary" in r.getMessage() for r in caplog.records)


def test_ip_that_ran_and_failed_says_its_rc(monkeypatch, caplog):
    done = subprocess.CompletedProcess([], 1, stdout="", stderr="Device does not exist")
    monkeypatch.setattr(dhcp_host.subprocess, "run", lambda *a, **k: done)
    with caplog.at_level(logging.WARNING, logger=dhcp_host.log.name):
        assert dhcp_host._addresses("eth9") == []
    assert any("rc=1" in r.getMessage() and "Device does not exist" in r.getMessage() for r in caplog.records)


def test_a_good_read_says_nothing(monkeypatch, caplog):
    out = "2: eth0    inet 10.0.0.5/24 brd 10.0.0.255 scope global eth0\n"
    done = subprocess.CompletedProcess([], 0, stdout=out, stderr="")
    monkeypatch.setattr(dhcp_host.subprocess, "run", lambda *a, **k: done)
    with caplog.at_level(logging.WARNING, logger=dhcp_host.log.name):
        assert dhcp_host._addresses("eth0") == ["10.0.0.5/24"]
    assert not caplog.records


def test_a_verifier_that_could_not_run_is_false_and_said(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(update.subprocess, "run", _boom)
    with caplog.at_level(logging.WARNING, logger=update.log.name):
        assert update._verify_installed_tag(tmp_path, "v1.2.3") is False
    assert any("v1.2.3" in r.getMessage() and "no such binary" in r.getMessage() for r in caplog.records)
