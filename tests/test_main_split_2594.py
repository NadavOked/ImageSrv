"""#2594 (slice 3): the start-up steps that were the first 200 lines of `main()` are functions of `server/main.py`, and say what they said."""
import argparse

import pytest

from server import cli_args, main as server_main
from server.net import deploy_net


def _args(*flags):
    return cli_args.build_parser().parse_args(list(flags))


def test_a_server_url_with_a_host_name_is_refused_before_the_server_starts():
    parser = cli_args.build_parser()
    args = _args("--server-url", "https://imagesrv.local:7712")
    with pytest.raises(SystemExit):
        server_main._check_start_urls(parser, args, deploy_net.DeployState("cli", "https://imagesrv.local:7712", None))
    server_main._check_start_urls(parser, _args("--server-url", "https://10.44.12.10:7712"),
                                  deploy_net.DeployState("cli", "https://10.44.12.10:7712", None))


def test_an_unconfigured_deploy_network_falls_back_to_the_unconfigured_host(capsys):
    parser = cli_args.build_parser()
    deploy, url, interface = server_main._deploy_interface(parser, _args(), deploy_net.DeployState("none", None, None))
    assert interface is None and deploy_net.UNCONFIGURED_HOST in url
    assert "deploy network: not configured" in capsys.readouterr().out


def test_the_agent_host_is_the_nic_address_or_the_deploy_host_and_zero_is_said(capsys):
    parser = cli_args.build_parser()
    args = _args()
    server_main._bind_agent_host(parser, args, None, "10.44.12.10")
    assert args.host == "10.44.12.10" and "0.0.0.0" not in capsys.readouterr().out
    args = _args("--host", "0.0.0.0")
    server_main._bind_agent_host(parser, args, None, "10.44.12.10")
    assert "--host 0.0.0.0" in capsys.readouterr().out


def test_the_console_tls_is_off_for_a_loopback_console():
    parser = cli_args.build_parser()
    assert server_main._console_tls(parser, _args("--console-tls", "off"), None, "box") is None


def test_a_blocked_firewall_stops_the_start(monkeypatch, capsys):
    monkeypatch.setattr(deploy_net, "firewall_gate", lambda **kw: "nftables is not loaded")
    with pytest.raises(SystemExit) as stop:
        server_main._firewall_gate(_args())
    assert stop.value.code == 1 and "nftables is not loaded" in capsys.readouterr().err
