"""#2594: זיהוי הכרטיס עבר מ-server/main.py ל-server/net/iface_detect.py, בלי שינוי התנהגות."""
import pytest

import server.main
from server.net import iface_detect

NICS = [{"ifname": "eth1", "addr_info": [{"local": "10.44.12.10"}]},
        {"ifname": "eth2", "addr_info": [{"local": "fe80::1"}]}]


def test_main_keeps_the_names_its_callers_and_tests_replace():
    assert server.main.InterfaceDetectionError is iface_detect.InterfaceDetectionError
    assert server.main._interface_for is iface_detect.interface_for
    assert server.main._address_for_interface is iface_detect.address_for_interface


def test_the_card_that_carries_the_address_is_found(monkeypatch):
    monkeypatch.setattr(iface_detect, "ip_nics", lambda: NICS)
    assert iface_detect.interface_for("https://10.44.12.10:7712") == "eth1"
    assert iface_detect.address_for_interface("eth1") == "10.44.12.10"


def test_a_real_server_with_no_matching_card_fails_in_the_open(monkeypatch):
    monkeypatch.setattr(iface_detect, "ip_nics", lambda: NICS)
    with pytest.raises(iface_detect.InterfaceDetectionError):
        iface_detect.interface_for("https://10.99.99.99:7712")
    with pytest.raises(iface_detect.InterfaceDetectionError):
        iface_detect.address_for_interface("eth2")      # no IPv4
    with pytest.raises(iface_detect.InterfaceDetectionError):
        iface_detect.address_for_interface("nope")


def test_no_ip_command_at_all_is_a_dev_station_and_says_none(monkeypatch):
    monkeypatch.setattr(iface_detect, "ip_nics", lambda: None)
    assert iface_detect.interface_for("https://10.44.12.10:7712") is None
    assert iface_detect.address_for_interface("eth1") is None
