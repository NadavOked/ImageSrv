"""#5428 -- negative control for `server/net/dhcp_configs.py`.

The saved DHCP configs are read from `settings` (key `dhcp:<interface>`, #1013), and the proxy instance sees them only
while classrooms are on.  `test_cycles_2531b.py` pins the import cycle and one `proxy_configs` answer; a mutation
run showed what was still free: the `LIKE` prefix and what is cut from the key, that the value is passed on, and that
the filter works both ways.
"""

from __future__ import annotations

import sqlite3

import pytest

from server.core import capabilities
from server.net import dhcp, dhcp_configs
from server.net.dhcp_configs import load_configs, proxy_configs


@pytest.fixture()
def conn():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    return db


def save(db, name, **fields):
    db.execute("INSERT INTO settings (key, value) VALUES (?, ?)",
               (dhcp.SETTING_PREFIX + name, dhcp.InterfaceConfig(name=name, **fields).to_json()))


def test_the_prefix_is_the_one_the_console_writes():
    assert dhcp.SETTING_PREFIX == "dhcp:"


def test_nothing_saved_is_an_empty_list(conn):
    assert load_configs(conn) == []


def test_each_saved_row_is_a_config_named_by_what_follows_the_prefix(conn):
    save(conn, "eth1", enabled=True, range_start="10.0.0.10", range_end="10.0.0.99", server_ip="10.0.0.1")
    save(conn, "eth2", proxy=True, trunk=True, gateway="10.1.0.1", dns=["10.1.0.1", "8.8.8.8"], lease="2h")
    got = {c.name: c for c in load_configs(conn)}
    assert set(got) == {"eth1", "eth2"}
    assert got["eth1"].enabled is True and got["eth1"].range_start == "10.0.0.10" and got["eth1"].server_ip == "10.0.0.1"
    assert got["eth2"].proxy is True and got["eth2"].trunk is True and got["eth2"].enabled is False
    assert got["eth2"].dns == ["10.1.0.1", "8.8.8.8"] and got["eth2"].lease == "2h" and got["eth2"].gateway == "10.1.0.1"


def test_the_value_of_each_row_is_what_builds_its_config_and_not_another_rows(conn):
    save(conn, "eth1", gateway="1.1.1.1")
    save(conn, "eth2", gateway="2.2.2.2")
    by_name = {c.name: c.gateway for c in load_configs(conn)}
    assert by_name == {"eth1": "1.1.1.1", "eth2": "2.2.2.2"}


def test_only_keys_that_start_with_the_prefix_are_configs(conn):
    save(conn, "eth1", enabled=True)
    for key in ("dhcp_range", "other:dhcp:eth9", "xdhcp:eth8", "dhcp", "image_default:img_aaaaaa"):
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (key, "{}"))
    assert [c.name for c in load_configs(conn)] == ["eth1"]


def test_the_prefix_is_a_prefix_and_not_a_pattern(conn):
    # `%` and `_` in a name must not widen the match: only the prefix is a LIKE pattern, and it has neither
    save(conn, "eth_1")
    save(conn, "eth%")
    assert sorted(c.name for c in load_configs(conn)) == ["eth%", "eth_1"]


def test_the_name_is_cut_at_exactly_the_prefix_length(conn):
    save(conn, "d")
    save(conn, "dhcp:inner")
    assert sorted(c.name for c in load_configs(conn)) == ["d", "dhcp:inner"]


@pytest.fixture()
def classrooms(monkeypatch):
    def set_to(value):
        monkeypatch.setattr(capabilities, "CLASSROOMS", value)
    return set_to


def test_with_classrooms_on_the_proxy_instance_sees_the_configs_as_they_are(classrooms):
    classrooms(True)
    configs = [dhcp.InterfaceConfig(name="eth1", proxy=True), dhcp.InterfaceConfig(name="eth2")]
    got = proxy_configs(configs)
    assert got is configs and [c.name for c in got] == ["eth1", "eth2"]


def test_with_classrooms_off_even_a_proxy_record_saved_earlier_is_not_applied(classrooms):
    classrooms(False)
    assert proxy_configs([dhcp.InterfaceConfig(name="eth1", proxy=True)]) == []
    assert proxy_configs([]) == []


def test_the_answer_follows_the_switch_each_time_it_is_asked(classrooms):
    configs = [dhcp.InterfaceConfig(name="eth1", proxy=True)]
    classrooms(False)
    assert proxy_configs(configs) == []
    classrooms(True)
    assert proxy_configs(configs) == configs
    classrooms(False)
    assert proxy_configs(configs) == []


def test_the_console_module_re_exports_the_same_functions():
    from server.console import dhcp as console_dhcp
    assert console_dhcp.load_configs is dhcp_configs.load_configs
    assert console_dhcp.proxy_configs is dhcp_configs.proxy_configs
