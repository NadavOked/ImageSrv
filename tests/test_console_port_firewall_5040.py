"""#5040 (#2445): the firewall and the address shown follow the console port, in both swap modes.

What is proved, on the real generator and the real hook chain (nothing here opens a listener):

* The generator: `--console-port NEW` alone is the "only the new" mode; `--console-port OLD --console-port-also NEW` is "both".
  The second port is on exactly the NICs the console port is on (the servers NIC; per NIC only the NICs that offer `console`),
  never on the deploy NIC and never on a NIC the old rule did not cover. A port that is not a number, or equal to the first,
  is a refusal and prints no ruleset. Without the flag the output is what it was.
* `regenerate_firewall` and the console's own firewall step (`nic_services` hook) pass the port the server runs on, and the
  second one while a swap waits; nothing is passed by a context that does not know (tests).
* The DCUI address reads the port the server wrote (`console_port_state`); no file is the default; a file that is not a port
  is `?`, not 443.

Negative control (#439): `deploy/nftables-rules.sh`, `server/net/deploy_net.py`, `server/app_net.py`, `server/dcui/data.py`
and `server/main.py` returned to main, and `server/net/console_port_state.py` removed.
"""

from __future__ import annotations

import pytest

import server.app
from server.dcui import data as dcui_data
from server.net import console_port_state, deploy_net

from test_firewall_ntp_udpcast_3487 import REPO, _fake_run
from test_nftables_per_nic import SHELLS, rules, run
from test_nftables_rules import needs_bash

PRIMARY = ("--deploy-if", "eth-deploy", "--servers-if", "eth-srv")


def _console_rules(out: str) -> list[str]:
    return [r for r in rules(out) if "tcp dport 443 " in r or "tcp dport 18443 " in r]


# --- the generator ---------------------------------------------------------------------------


@needs_bash
@pytest.mark.parametrize("shell", SHELLS)
def test_both_ports_are_open_on_the_servers_nic_only(shell) -> None:
    proc = run(shell, *PRIMARY, "--console-port", "443", "--console-port-also", "18443")
    assert proc.returncode == 0, proc.stderr
    assert _console_rules(proc.stdout) == ['iifname "eth-srv" tcp dport 443 accept', 'iifname "eth-srv" tcp dport 18443 accept']
    assert not [r for r in rules(proc.stdout) if '"eth-deploy"' in r and ("dport 443 " in r or "dport 18443 " in r)]


@needs_bash
@pytest.mark.parametrize("shell", SHELLS)
def test_only_the_new_port_after_confirmation(shell) -> None:
    proc = run(shell, *PRIMARY, "--console-port", "18443")
    assert proc.returncode == 0, proc.stderr
    assert _console_rules(proc.stdout) == ['iifname "eth-srv" tcp dport 18443 accept']


@needs_bash
@pytest.mark.parametrize("shell", SHELLS)
def test_per_nic_the_second_port_follows_the_console_nics_only(shell) -> None:
    proc = run(shell, "--per-nic", "--service", "ens33:monitor,interserver", "--service", "ens35:console,monitor",
               "--service", "ens36:console", "--service", "ens34:netboot", "--console-port", "443", "--console-port-also", "18443")
    assert proc.returncode == 0, proc.stderr
    got = _console_rules(proc.stdout)
    assert got == ['iifname "ens35" tcp dport 443 accept', 'iifname "ens35" tcp dport 18443 accept',
                   'iifname "ens36" tcp dport 443 accept', 'iifname "ens36" tcp dport 18443 accept']
    assert not [r for r in rules(proc.stdout) if ('"ens33"' in r or '"ens34"' in r) and "dport 18443" in r]


@needs_bash
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("bad, why", [("abc", "must be a number"), ("443", "must differ"), ("18443 accept", "must be a number")])
def test_a_second_port_that_is_not_a_distinct_number_is_refused_and_prints_nothing(shell, bad, why) -> None:
    proc = run(shell, *PRIMARY, "--console-port", "443", "--console-port-also", bad)
    assert proc.returncode == 2 and why in proc.stderr and proc.stdout == "", (proc.returncode, proc.stderr)


# --- regenerate_firewall and the console's own firewall step -----------------------------------


def _generator_args(tmp_path, monkeypatch, **kw) -> list[str]:
    conf = tmp_path / "nftables.conf"
    conf.write_text("# ImageSrv old\n", encoding="utf-8")
    calls: list[list[str]] = []
    monkeypatch.setattr(deploy_net, "_run", _fake_run(calls))
    assert deploy_net.regenerate_firewall(REPO, deploy_if="eth1", servers_if="eth0", conf=conf, **kw) is None
    return next(c for c in calls if c[0] == "sh")


def test_regenerate_firewall_passes_the_port_and_the_second_one(tmp_path, monkeypatch) -> None:
    args = _generator_args(tmp_path, monkeypatch, console_port=18443, console_port_also=443)
    assert args[args.index("--console-port") + 1] == "18443"
    assert args[args.index("--console-port-also") + 1] == "443"


def test_regenerate_firewall_without_a_port_leaves_the_generators_default(tmp_path, monkeypatch) -> None:
    args = _generator_args(tmp_path, monkeypatch)
    assert "--console-port" not in args and "--console-port-also" not in args


def test_a_second_port_without_the_first_is_not_sent(tmp_path, monkeypatch) -> None:
    assert "--console-port-also" not in _generator_args(tmp_path, monkeypatch, console_port_also=18443)


def _step_kwargs(tmp_path, **ports) -> dict:
    seen: list = []
    deploy = deploy_net.DeployContext(
        state=deploy_net.DeployState("cli", "eth1", "http://10.44.9.10:7712"),
        agent_port=7712, tftp_root=tmp_path / "tftp", repo_dir=REPO, servers_interface="eth0",
        hooks={"firewall": lambda repo, **kw: seen.append(kw)}, **ports)
    app = server.app.create_app(tmp_path / "data", tmp_path / "images", "http://10.44.9.10:7712", deploy=deploy,
                                health_hooks={"interfaces": lambda: [{"name": "eth0"}, {"name": "eth1"}]})
    nic = app.state.ctx.nic_services
    assert nic.hooks["firewall"](nic) is None
    return seen[-1]


def test_the_console_step_hands_the_running_port_and_the_pending_one_to_the_firewall(tmp_path) -> None:
    got = _step_kwargs(tmp_path, console_port=18443, console_port_also=443)
    assert (got["console_port"], got["console_port_also"]) == (18443, 443)
    only_new = _step_kwargs(tmp_path, console_port=18443)
    assert only_new["console_port"] == 18443 and "console_port_also" not in only_new


def test_a_context_that_does_not_know_the_port_calls_the_firewall_as_before(tmp_path) -> None:
    got = _step_kwargs(tmp_path)
    assert "console_port" not in got and "console_port_also" not in got


# --- the address the DCUI shows -----------------------------------------------------------------


def test_the_dcui_address_follows_the_port_the_server_wrote(tmp_path) -> None:
    console_port_state.write(tmp_path, 18443)
    assert dcui_data._console_address("10.0.0.5", tmp_path) == ("https://10.0.0.5:18443", ("127.0.0.1", 18443))


def test_the_dcui_address_without_a_file_is_the_default_port(tmp_path) -> None:
    assert dcui_data._console_address("10.0.0.5", tmp_path) == ("https://10.0.0.5", None)


@pytest.mark.parametrize("text", ["", "abc\n", "0\n", "70000\n", "443 18443\n"])
def test_a_port_file_that_is_not_a_port_is_shown_as_unknown_not_443(tmp_path, text) -> None:
    (tmp_path / console_port_state.FILE).write_text(text, encoding="ascii")
    assert dcui_data._console_address("10.0.0.5", tmp_path) == ("https://10.0.0.5:?", None)
    with pytest.raises(ValueError):
        console_port_state.read(tmp_path)


def test_the_snapshot_shows_the_current_port_and_reads_the_certificate_from_it(tmp_path, monkeypatch) -> None:
    """The whole path of the screen: `collect_snapshot` reads the file the server wrote (no NIC here: the loopback address)."""
    from server.db import connect
    read_from: list = []
    monkeypatch.setattr(dcui_data, "_interface_rows", lambda *a, **k: [])
    monkeypatch.setattr(dcui_data, "_console_certificate", lambda status, local=None: read_from.append(local) or ("fp", (), "never"))
    monkeypatch.setattr(dcui_data, "_version", lambda *a, **k: ("v0", True))
    monkeypatch.setattr(dcui_data, "clock_state", lambda *a, **k: ("synced", ""))
    monkeypatch.setattr(dcui_data, "service_state", lambda *a, **k: dcui_data.ServiceState("active", "enabled"))

    def snapshot():
        return dcui_data.collect_snapshot(tmp_path, conn=connect(tmp_path / "imagesrv.db"), status_file=tmp_path / "none",
                                          override_file=tmp_path / "none", manifest_file=tmp_path / "none")
    assert snapshot().console_url == "https://127.0.0.1"
    console_port_state.write(tmp_path, 18443)
    assert snapshot().console_url == "https://127.0.0.1:18443"
    assert read_from == [None, ("127.0.0.1", 18443)]
