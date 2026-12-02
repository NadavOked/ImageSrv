"""#3126 (B-NET-02, B-NET-03): the real DHCP loop of `agent/init` says a NIC that has carrier and no lease, and a lease that would not bind."""
from test_agent import BASH
from test_init_network import SERVER_IP, _make_net, _run
from native import requires_native

bash = requires_native(("bash", BASH))


@bash
def test_a_nic_with_carrier_and_no_lease_is_said_once_not_every_round(tmp_path):
    net = tmp_path / "net"
    _make_net(net, {"lo": 1, "eth0": 1})
    proc, _, _ = _run(net, "", short_deadline=True)
    assert proc.returncode == 3
    said = [line for line in proc.stdout.splitlines() if "eth0 has carrier but no DHCP lease" in line]
    assert len(said) == 1 and "probe rc=1" in said[0], proc.stdout


@bash
def test_a_lease_that_answered_the_probe_and_would_not_bind_is_said(tmp_path):
    net = tmp_path / "net"
    _make_net(net, {"lo": 1, "eth0": 1})
    probe_ok_bind_fails = f"""
udhcpc() {{ case " $* " in *" -q "*) echo serverid={SERVER_IP} > "$RUN/dhcp-probe.$2";; *) return 1;; esac; }}
"""
    proc, _, _ = _run(net, "", extra=probe_ok_bind_fails, short_deadline=True)
    assert proc.returncode == 3
    assert "eth0 answered the probe but would not bind a lease" in proc.stdout, proc.stdout


@bash
def test_a_good_lease_says_neither(tmp_path):
    net = tmp_path / "net"
    _make_net(net, {"lo": 1, "eth0": 1})
    proc, _, _ = _run(net, "eth0")
    assert proc.returncode == 0 and "IFACE=eth0" in proc.stdout
    assert "no DHCP lease (probe" not in proc.stdout and "would not bind" not in proc.stdout
