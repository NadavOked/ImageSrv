"""#5429 -- negative control for `server/net/ifaddr.py`.

The servers-VLAN card is a DHCP client and the console follows its address (#1088): `ipv4_of` / `read_ipv4` find it,
`AddressWatcher` reports a change, and the dhclient lease file feeds the health screen.  `test_servers_dhcp_1088.py`
covers the happy paths.  A mutation run showed what was still free: every branch of `ipv4_of` (family, deprecated,
scope, the first fallback), the exact arguments of `ip` and what each failure of it is called, the three outcomes of
`check_once`, the loop's own error handling, the lease parser (last block wins, quotes, `never`, bad dates), and each
sentence of the health row.  Nothing here runs `ip`, starts a real thread loop on a real clock, or reads a real lease dir.
"""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from server.net import ifaddr


def nic(name, *addrs):
    return {"ifname": name, "addr_info": list(addrs)}


def inet(local, **extra):
    return {"family": "inet", "local": local, **extra}


# ---- constants and the error class --------------------------------------------------------------------------------------

def test_the_constants_and_the_error_type():
    assert ifaddr.POLL_SECONDS == 10.0
    assert ifaddr.DHCLIENT_LEASES_DIR == "/var/lib/dhcp"
    assert issubclass(ifaddr.AddressLookupError, RuntimeError)
    assert inspect.signature(ifaddr.dhclient_lease).parameters["leases_dir"].default == ifaddr.DHCLIENT_LEASES_DIR
    assert inspect.signature(ifaddr.AddressWatcher).parameters["interval"].default == ifaddr.POLL_SECONDS


# ---- is_interface_name ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("eth0", True), ("ens18", True), ("eth1.700", True), ("br_lan", True), ("a", True),
    ("localhost", False), ("", False), (None, False),
    ("10.0.0.1", False), ("0.0.0.0", False), ("::1", False), ("fe80::1", False), ("2001:db8::7", False),
    ("eth 0", False), ("eth0\nx", False), ("eth0#", False), ("a" * 16, False), ("עברית", False),
])
def test_only_a_valid_card_name_that_is_not_an_address_is_an_interface_name(value, expected):
    assert ifaddr.is_interface_name(value) is expected


def test_a_name_that_would_be_valid_is_still_refused_when_it_reads_as_an_address(monkeypatch):
    seen = []
    monkeypatch.setattr(ifaddr, "validate_name", lambda value: seen.append(value))
    assert ifaddr.is_interface_name("10.1.2.3") is False and seen == []
    assert ifaddr.is_interface_name("eth9") is True and seen == ["eth9"]
    assert ifaddr.is_interface_name("localhost") is False and seen == ["eth9"]
    assert ifaddr.is_interface_name("") is False and ifaddr.is_interface_name(None) is False and seen == ["eth9"]


@pytest.mark.parametrize("value, expected", [("10.1.2.3", True), ("::1", True), ("eth0", False), ("300.1.1.1", False), ("", False),
                                             ("10.0.0.0/24", False), ("10.0.0.0/8", False)])
def test_looks_like_ip(value, expected):
    assert ifaddr._looks_like_ip(value) is expected


# ---- ipv4_of -----------------------------------------------------------------------------------------------------------

def test_no_cards_or_other_cards_is_none():
    assert ifaddr.ipv4_of("eth0", None) is None
    assert ifaddr.ipv4_of("eth0", []) is None
    assert ifaddr.ipv4_of("eth0", [nic("eth1", inet("10.0.0.1"))]) is None
    assert ifaddr.ipv4_of("eth0", [{"ifname": "eth0"}]) is None
    assert ifaddr.ipv4_of("eth0", [{"ifname": "eth0", "addr_info": None}]) is None
    assert ifaddr.ipv4_of("eth0", [{"addr_info": [inet("10.0.0.1")]}]) is None


def test_an_inet_entry_is_taken_by_its_family_even_when_its_address_has_no_dots():
    assert ifaddr.ipv4_of("eth0", [nic("eth0", {"family": "inet", "local": "ten"})]) == "ten"
    assert ifaddr.ipv4_of("eth0", [nic("eth0", {"family": "inet6", "local": "fe80::1"})]) is None
    assert ifaddr.ipv4_of("eth0", [nic("eth0", {"local": "10.0.0.9"})]) == "10.0.0.9"


def test_the_first_global_address_is_the_one_returned():
    assert ifaddr.ipv4_of("eth0", [nic("eth0", inet("10.0.0.1"), inet("10.0.0.2"))]) == "10.0.0.1"
    assert ifaddr.ipv4_of("eth0", [nic("eth0", inet("169.254.1.1", scope="link"), inet("10.0.0.1"), inet("10.0.0.2"))]) == "10.0.0.1"


def test_the_card_asked_for_is_the_one_whose_address_is_returned():
    nics = [nic("eth1", inet("10.1.1.1")), nic("eth0", inet("10.0.0.5")), nic("eth2", inet("10.2.2.2"))]
    assert ifaddr.ipv4_of("eth0", nics) == "10.0.0.5"
    assert ifaddr.ipv4_of("eth2", nics) == "10.2.2.2"


@pytest.mark.parametrize("addr", [
    {"family": "inet6", "local": "fe80::1"},
    {"family": "inet6", "local": "2001:db8::1"},
    {"local": "fe80::1"},
    {"local": "10.0.0"},
    {"local": "10.0.0.1.5"},
    {"family": "inet6", "local": "1.2.3"},
    {"local": None},
    {},
])
def test_an_address_that_is_not_ipv4_is_skipped(addr):
    assert ifaddr.ipv4_of("eth0", [nic("eth0", addr)]) is None


def test_an_address_without_a_family_counts_when_it_has_three_dots():
    assert ifaddr.ipv4_of("eth0", [nic("eth0", {"local": "10.5.5.5"})]) == "10.5.5.5"
    assert ifaddr.ipv4_of("eth0", [nic("eth0", {"family": "inet6", "local": "10.5.5.5"})]) == "10.5.5.5"


def test_a_deprecated_address_is_always_skipped_even_when_it_is_the_only_one():
    assert ifaddr.ipv4_of("eth0", [nic("eth0", inet("10.0.0.1", deprecated=True))]) is None
    assert ifaddr.ipv4_of("eth0", [nic("eth0", inet("10.0.0.1", deprecated=True, scope="link"))]) is None
    assert ifaddr.ipv4_of("eth0", [nic("eth0", inet("10.0.0.1", deprecated=False))]) == "10.0.0.1"


def test_a_global_address_wins_over_an_earlier_link_address_and_over_a_deprecated_one():
    link = inet("169.254.7.7", scope="link")
    old = inet("10.1.2.3", scope="global", deprecated=True)
    new = inet("10.1.2.9", scope="global")
    assert ifaddr.ipv4_of("eth0", [nic("eth0", link, old, new)]) == "10.1.2.9"
    assert ifaddr.ipv4_of("eth0", [nic("eth0", new, link)]) == "10.1.2.9"


def test_without_a_global_address_the_first_non_deprecated_one_is_returned():
    first, second = inet("169.254.1.1", scope="link"), inet("172.16.0.9", scope="host")
    assert ifaddr.ipv4_of("eth0", [nic("eth0", first, second)]) == "169.254.1.1"
    assert ifaddr.ipv4_of("eth0", [nic("eth0", second, first)]) == "172.16.0.9"


def test_a_missing_scope_means_global():
    assert ifaddr.ipv4_of("eth0", [nic("eth0", inet("169.254.1.1", scope="link"), inet("10.0.0.2"))]) == "10.0.0.2"


def test_the_fallback_is_kept_across_a_second_card_with_the_same_name():
    nics = [nic("eth0", inet("169.254.1.1", scope="link")), nic("eth0", inet("169.254.2.2", scope="link"))]
    assert ifaddr.ipv4_of("eth0", nics) == "169.254.1.1"
    nics = [nic("eth0", inet("169.254.1.1", scope="link")), nic("eth0", inet("10.9.9.9"))]
    assert ifaddr.ipv4_of("eth0", nics) == "10.9.9.9"


# ---- _run_ip ------------------------------------------------------------------------------------------------------------

class Done:
    stdout = '[{"ifname": "eth0"}]'


def test_ip_is_run_read_only_with_json_output_a_timeout_and_no_stdin(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        return Done()
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert ifaddr._run_ip(["-4", "addr"]) == '[{"ifname": "eth0"}]'
    assert seen["cmd"] == ["ip", "-json", "-4", "addr"]
    assert seen["kwargs"] == {"capture_output": True, "text": True, "check": True, "timeout": 5,
                              "stdin": subprocess.DEVNULL}


def test_a_missing_ip_binary_is_a_lookup_error_that_says_so_and_keeps_its_cause(monkeypatch):
    def missing(cmd, **kwargs):
        raise FileNotFoundError("ip")
    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(ifaddr.AddressLookupError) as caught:
        ifaddr._run_ip([])
    assert str(caught.value) == "אין `ip` במכונה הזו"
    assert isinstance(caught.value.__cause__, FileNotFoundError)


@pytest.mark.parametrize("error", [
    PermissionError("denied"),
    subprocess.CalledProcessError(1, ["ip"], stderr="Device does not exist"),
    subprocess.TimeoutExpired(["ip"], 5),
])
def test_any_other_failure_of_ip_is_a_lookup_error_with_the_reason_and_the_cause(monkeypatch, error):
    def failing(cmd, **kwargs):
        raise error
    monkeypatch.setattr(subprocess, "run", failing)
    with pytest.raises(ifaddr.AddressLookupError) as caught:
        ifaddr._run_ip([])
    assert str(caught.value) == f"'ip -json addr' נכשל: {error}"
    assert caught.value.__cause__ is error


def test_an_error_that_is_not_about_running_ip_is_not_turned_into_a_lookup_error(monkeypatch):
    def failing(cmd, **kwargs):
        raise ValueError("bug")
    monkeypatch.setattr(subprocess, "run", failing)
    with pytest.raises(ValueError):
        ifaddr._run_ip([])


# ---- read_ipv4 ---------------------------------------------------------------------------------------------------------

def test_the_address_is_asked_for_the_card_by_name_and_read_from_the_json():
    seen = []

    def run(args):
        seen.append(args)
        return json.dumps([nic("ens18", inet("10.9.9.9"))])
    assert ifaddr.read_ipv4("ens18", run=run) == "10.9.9.9"
    assert seen == [["-4", "addr", "show", "dev", "ens18"]]


@pytest.mark.parametrize("out", ["", "[]", json.dumps([nic("eth0")])])
def test_nothing_printed_or_no_address_is_none_and_not_an_error(out):
    assert ifaddr.read_ipv4("eth0", run=lambda args: out) is None


def test_the_default_runner_is_the_real_one():
    assert inspect.signature(ifaddr.read_ipv4).parameters["run"].default is ifaddr._run_ip


@pytest.mark.parametrize("out", ["not json", "[{", "{'a': 1}"])
def test_output_that_is_not_json_is_a_lookup_error_naming_the_parse_error(out):
    with pytest.raises(ifaddr.AddressLookupError) as caught:
        ifaddr.read_ipv4("eth0", run=lambda args: out)
    assert str(caught.value).startswith("פלט 'ip -json addr' אינו JSON: ")
    assert isinstance(caught.value.__cause__, json.JSONDecodeError)


def test_an_error_from_the_runner_is_passed_on_untouched():
    def run(args):
        raise ifaddr.AddressLookupError("gone")
    with pytest.raises(ifaddr.AddressLookupError, match="gone"):
        ifaddr.read_ipv4("eth0", run=run)


# ---- AddressWatcher: check_once ------------------------------------------------------------------------------------------

def watcher(answers, *, current=None, on_change=None, on_error=None, **kwargs):
    asked = []
    changes = [] if on_change is None else None

    def lookup(name):
        asked.append(name)
        answer = answers.pop(0) if isinstance(answers, list) else answers
        if isinstance(answer, BaseException):
            raise answer
        return answer
    sink = changes.append if changes is not None else None
    w = ifaddr.AddressWatcher("eth7", current=current,
                              on_change=on_change or (lambda old, new: sink((old, new))),
                              lookup=lookup, on_error=on_error, **kwargs)
    return w, asked, changes


def test_a_new_watcher_remembers_its_card_and_known_address_and_the_default_interval():
    w, *_ = watcher(["10.0.0.1"], current="10.0.0.9")
    assert w.name == "eth7" and w.current == "10.0.0.9" and w.interval == ifaddr.POLL_SECONDS
    assert w._on_error("anything") is None
    assert w._thread is None and not w._stop.is_set()
    assert watcher(["x"], interval=0.25)[0].interval == 0.25


def test_the_default_lookup_is_read_ipv4():
    w = ifaddr.AddressWatcher("eth0", current=None, on_change=lambda old, new: None)
    assert w._lookup is ifaddr.read_ipv4


def test_the_same_address_is_no_change_and_asks_the_lookup_for_this_card():
    w, asked, changes = watcher(["10.0.0.1"], current="10.0.0.1")
    assert w.check_once() is False and changes == [] and asked == ["eth7"] and w.current == "10.0.0.1"


def test_two_equal_addresses_that_are_different_objects_are_no_change():
    known = ".".join(str(part) for part in (10, 0, 0, 1))
    read = ".".join(str(part) for part in (10, 0, 0, 1))
    assert known == read and known is not read
    w, _asked, changes = watcher([read], current=known)
    assert w.check_once() is False and changes == [] and w.current is known


@pytest.mark.parametrize("old, new", [(None, "10.0.0.1"), ("10.0.0.1", "10.0.0.2"), ("10.0.0.1", None)])
def test_a_different_address_is_reported_old_then_new_and_remembered(old, new):
    w, _asked, changes = watcher([new], current=old)
    assert w.check_once() is True
    assert changes == [(old, new)] and w.current == new


def test_a_handler_that_returns_nothing_or_true_counts_as_handled():
    for result in (None, True):
        w, *_ = watcher(["10.0.0.2"], current="10.0.0.1", on_change=lambda old, new, r=result: r)
        assert w.check_once() is True and w.current == "10.0.0.2"


def test_a_handler_that_says_false_leaves_the_old_address_so_the_next_sample_tries_again():
    calls = []

    def handler(old, new):
        calls.append((old, new))
        return len(calls) > 1
    w, *_ = watcher(["10.0.0.2", "10.0.0.2"], current="10.0.0.1", on_change=handler)
    assert w.check_once() is False and w.current == "10.0.0.1"
    assert w.check_once() is True and w.current == "10.0.0.2"
    assert calls == [("10.0.0.1", "10.0.0.2")] * 2


def test_a_handler_that_raises_restores_the_old_address_and_lets_the_error_out():
    def handler(old, new):
        raise RuntimeError("loop not up")
    w, *_ = watcher(["10.0.0.2"], current="10.0.0.1", on_change=handler)
    with pytest.raises(RuntimeError, match="loop not up"):
        w.check_once()
    assert w.current == "10.0.0.1"


def test_a_failed_lookup_goes_to_on_error_with_its_text_and_leaves_the_known_address():
    errors = []
    w, _asked, changes = watcher([ifaddr.AddressLookupError("ip is down")], current="10.0.0.1", on_error=errors.append)
    assert w.check_once() is False
    assert errors == ["ip is down"] and changes == [] and w.current == "10.0.0.1"


def test_a_failed_lookup_with_no_error_handler_is_silent():
    w, *_ = watcher([ifaddr.AddressLookupError("ip is down")], current="10.0.0.1")
    assert w.check_once() is False


def test_a_lookup_error_that_is_not_an_address_lookup_error_is_not_swallowed_by_check_once():
    w, *_ = watcher([RuntimeError("other")], current="10.0.0.1")
    with pytest.raises(RuntimeError, match="other"):
        w.check_once()


# ---- AddressWatcher: the thread -----------------------------------------------------------------------------------------

def test_start_makes_a_named_daemon_thread_running_the_loop_and_returns_the_watcher(monkeypatch):
    made = []

    class FakeThread:
        def __init__(self, **kwargs):
            self.kwargs, self.started = kwargs, False
            made.append(self)

        def start(self):
            self.started = True
    monkeypatch.setattr(threading, "Thread", FakeThread)
    w, *_ = watcher(["x"])
    assert w.start() is w
    (thread,) = made
    assert thread.started and w._thread is thread
    assert thread.kwargs == {"target": w._loop, "name": "ifaddr-eth7", "daemon": True}


def test_stop_sets_the_event():
    w, *_ = watcher(["x"])
    w.stop()
    assert w._stop.is_set()


class FakeStop:
    """`wait` answers False `rounds` times (sampling goes on) and then True (stopped), recording the intervals."""

    def __init__(self, rounds):
        self.rounds, self.waits = rounds, []

    def wait(self, interval):
        self.waits.append(interval)
        return len(self.waits) > self.rounds


def test_the_loop_samples_once_per_interval_until_stopped():
    w, asked, changes = watcher(["10.0.0.1", "10.0.0.1", "10.0.0.2"], interval=3.5)
    w._stop = FakeStop(3)
    w._loop()
    assert w._stop.waits == [3.5] * 4 and asked == ["eth7"] * 3
    assert changes == [(None, "10.0.0.1"), ("10.0.0.1", "10.0.0.2")]


def test_a_loop_that_is_stopped_at_once_never_samples():
    w, asked, _ = watcher(["10.0.0.1"])
    w._stop = FakeStop(0)
    w._loop()
    assert asked == []


def test_an_error_in_a_sample_is_reported_and_the_loop_goes_on():
    errors = []

    def handler(old, new):
        if new == "10.0.0.2":
            raise ValueError("handler broke")
    w, asked, _ = watcher(["10.0.0.1", "10.0.0.2", "10.0.0.2"], on_change=handler, on_error=errors.append)
    w._stop = FakeStop(3)
    w._loop()
    assert len(asked) == 3
    assert errors == [f"הדוגם של eth7 נפל ({ValueError('handler broke')!r}) — ממשיך לדגום"] * 2
    assert w.current == "10.0.0.1"


def test_a_real_thread_reports_a_change_and_stops_when_asked():
    reported = threading.Event()
    answers = ["10.0.0.1"]

    def lookup(name):
        return answers[0]
    w = ifaddr.AddressWatcher("eth7", current=None, on_change=lambda old, new: reported.set(), lookup=lookup,
                              interval=0.01)
    assert w.start() is w
    try:
        assert reported.wait(10), "the sampler never reported the first address"
    finally:
        w.stop()
        w._thread.join(10)
    assert not w._thread.is_alive() and w._thread.daemon and w._thread.name == "ifaddr-eth7"


# ---- the lease file ----------------------------------------------------------------------------------------------------

def lease_block(address="10.1.2.3", expire="4 2026/09/18 12:00:00", server="10.1.2.1", hostname=None, extra=""):
    lines = ['  interface "eth0";']
    if address is not None:
        lines.append(f"  fixed-address {address};")
    if hostname is not None:
        lines.append(f'  option host-name "{hostname}";')
    if server is not None:
        lines.append(f"  option dhcp-server-identifier {server};")
    if expire is not None:
        lines.append(f"  expire {expire};")
    return "lease {\n" + "\n".join(lines) + extra + "\n}\n"


def test_a_lease_has_defaults_and_cannot_be_changed():
    lease = ifaddr.Lease(address="10.0.0.1", expires=None)
    assert lease.server == "" and lease.hostname == ""
    with pytest.raises(AttributeError):
        lease.address = "x"


def test_expires_text_for_a_lease_that_never_expires():
    assert ifaddr.Lease("10.0.0.1", None).expires_text() == "ללא תוקף"


def test_expires_text_is_day_month_hour_minute_in_local_time():
    when = datetime(2026, 9, 18, 12, 5, 59, tzinfo=UTC)
    assert ifaddr.Lease("10.0.0.1", when).expires_text() == when.astimezone().strftime("%d/%m %H:%M")


@pytest.mark.skipif(os.name == "nt", reason="needs time.tzset")
def test_expires_text_converts_utc_to_the_machine_zone():
    old = os.environ.get("TZ")
    os.environ["TZ"] = "EST5"
    time.tzset()
    try:
        when = datetime(2026, 9, 18, 3, 5, 59, tzinfo=UTC)
        assert ifaddr.Lease("10.0.0.1", when).expires_text() == "17/09 22:05"
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


@pytest.mark.parametrize("text", [None, "", "no leases here", "lease {\n}\n", "lease { interface \"eth0\"; }"])
def test_no_lease_in_the_text_is_none(text):
    assert ifaddr.parse_dhclient_leases(text) is None


def test_a_lease_has_its_address_server_hostname_and_utc_expiry():
    got = ifaddr.parse_dhclient_leases(lease_block(hostname="srv-main"))
    assert got == ifaddr.Lease(address="10.1.2.3", server="10.1.2.1", hostname="srv-main",
                               expires=datetime(2026, 9, 18, 12, 0, 0, tzinfo=UTC))
    assert got.expires.tzinfo is UTC


def test_the_last_lease_in_the_file_is_the_one_that_counts():
    text = lease_block(address="10.0.0.1") + lease_block(address="10.0.0.2", server="10.0.0.254") + lease_block(address="10.0.0.3")
    got = ifaddr.parse_dhclient_leases(text)
    assert got.address == "10.0.0.3" and got.server == "10.1.2.1"


def test_a_field_of_an_earlier_lease_does_not_leak_into_a_later_one():
    text = lease_block(address="10.0.0.1", hostname="old-name", server="10.0.0.254") + lease_block(address="10.0.0.2", server=None)
    got = ifaddr.parse_dhclient_leases(text)
    assert got.address == "10.0.0.2" and got.hostname == "" and got.server == ""


def test_the_brace_may_follow_the_word_lease_with_no_space():
    assert ifaddr.parse_dhclient_leases("lease{\n  fixed-address 10.0.0.8;\n}\n").address == "10.0.0.8"


def test_a_field_name_inside_a_comment_or_a_longer_line_is_not_a_field():
    text = lease_block(address="10.0.0.1", extra="\n  # fixed-address 10.9.9.9;\n  xfixed-address 10.8.8.8;")
    assert ifaddr.parse_dhclient_leases(text).address == "10.0.0.1"


def test_a_block_with_no_address_between_two_leases_does_not_stop_the_reading():
    text = lease_block(address=None) + lease_block(address="10.0.0.2")
    assert ifaddr.parse_dhclient_leases(text).address == "10.0.0.2"


def test_a_block_with_no_address_is_skipped_and_does_not_replace_the_earlier_lease():
    text = lease_block(address="10.0.0.1") + lease_block(address=None)
    assert ifaddr.parse_dhclient_leases(text).address == "10.0.0.1"
    assert ifaddr.parse_dhclient_leases(lease_block(address=None)) is None


def test_quotes_and_spaces_around_a_value_are_removed():
    text = 'lease {\n  fixed-address   10.0.0.7  ;\n  option host-name "box 1";\n}\n'
    got = ifaddr.parse_dhclient_leases(text)
    assert got.address == "10.0.0.7" and got.hostname == "box 1"


def test_only_the_four_fields_are_read():
    text = lease_block(extra="\n  option domain-name \"x.local\";\n  renew 4 2026/09/18 06:00:00;\n  option routers 10.1.2.1;")
    got = ifaddr.parse_dhclient_leases(text)
    assert got.address == "10.1.2.3" and got.hostname == "" and got.server == "10.1.2.1"


def test_a_lease_without_server_or_hostname_has_empty_strings():
    got = ifaddr.parse_dhclient_leases(lease_block(server=None))
    assert got.server == "" and got.hostname == ""


@pytest.mark.parametrize("expire", ["never", None, "garbage", "4 2026/13/45 12:00:00", "4 2026/09/18"])
def test_an_expiry_that_is_never_missing_or_unreadable_is_no_expiry_but_the_lease_stays(expire):
    got = ifaddr.parse_dhclient_leases(lease_block(expire=expire))
    assert got is not None and got.address == "10.1.2.3" and got.expires is None


def test_a_field_must_be_on_its_own_line_and_end_with_a_semicolon():
    text = "lease {\n  fixed-address 10.0.0.1 ; junk\n  expire never\n}\n"
    assert ifaddr.parse_dhclient_leases(text) is None


@pytest.mark.parametrize("raw, expected", [
    ("", None), ("never", None),
    ("4 2026/09/18 12:00:00", datetime(2026, 9, 18, 12, 0, 0, tzinfo=UTC)),
    ("2026/09/18 12:00:00", datetime(2026, 9, 18, 12, 0, 0, tzinfo=UTC)),
    ("  4   2026/01/02   03:04:05 ", datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)),
    ("2026/09/18", None), ("a b c d", None), ("4 2026/09/18 25:00:00", None), ("never again", None),
])
def test_parse_expire(raw, expected):
    assert ifaddr._parse_expire(raw) == expected


# ---- dhclient_lease -----------------------------------------------------------------------------------------------------

def test_the_lease_of_a_card_is_read_from_its_own_file(tmp_path):
    (tmp_path / "dhclient.eth0.leases").write_text(lease_block(address="10.0.0.1"), encoding="utf-8")
    (tmp_path / "dhclient.eth1.leases").write_text(lease_block(address="10.0.0.2"), encoding="utf-8")
    assert ifaddr.dhclient_lease("eth1", tmp_path).address == "10.0.0.2"
    assert ifaddr.dhclient_lease("eth0", str(tmp_path)).address == "10.0.0.1"


def test_no_file_or_an_unreadable_one_is_none(tmp_path):
    assert ifaddr.dhclient_lease("eth0", tmp_path) is None
    (tmp_path / "dhclient.eth0.leases").mkdir()
    assert ifaddr.dhclient_lease("eth0", tmp_path) is None
    assert ifaddr.dhclient_lease("eth0", tmp_path / "missing-dir") is None


def test_an_empty_file_is_none(tmp_path):
    (tmp_path / "dhclient.eth0.leases").write_text("", encoding="utf-8")
    assert ifaddr.dhclient_lease("eth0", tmp_path) is None


def test_bytes_that_are_not_text_do_not_hide_the_lease(tmp_path):
    (tmp_path / "dhclient.eth0.leases").write_bytes(b"# \xff\xfe broken\n" + lease_block(hostname="srv").encode())
    got = ifaddr.dhclient_lease("eth0", tmp_path)
    assert got is not None and got.address == "10.1.2.3" and got.hostname == "srv"


def test_a_byte_that_is_not_text_inside_a_value_becomes_a_replacement_character_and_is_not_dropped(tmp_path):
    (tmp_path / "dhclient.eth0.leases").write_bytes(lease_block(hostname="srv-X").encode().replace(b"X", b"\xff"))
    assert ifaddr.dhclient_lease("eth0", tmp_path).hostname == "srv-\ufffd"


def test_the_file_is_read_as_utf8(tmp_path):
    (tmp_path / "dhclient.eth0.leases").write_bytes(lease_block(hostname="שרת-1").encode("utf-8"))
    assert ifaddr.dhclient_lease("eth0", tmp_path).hostname == "שרת-1"


# ---- servers_nic_status -------------------------------------------------------------------------------------------------

LEASE = ifaddr.Lease("10.0.0.5", None)


def test_a_failed_check_is_unknown_and_says_why():
    assert ifaddr.servers_nic_status("eth7", "10.0.0.5", LEASE, lookup_failed="ip is down") == (
        "unknown", "כתובת השרתים (eth7): לא נקראה — ip is down")
    assert ifaddr.servers_nic_status("eth7", None, None, lookup_failed="x")[0] == "unknown"


def test_a_failed_check_with_an_empty_reason_is_not_a_failure():
    assert ifaddr.servers_nic_status("eth7", "10.0.0.5", None, lookup_failed="")[0] == "ok"


@pytest.mark.parametrize("address", [None, ""])
def test_no_address_is_a_warning_about_loopback_only(address):
    assert ifaddr.servers_nic_status("eth7", address, LEASE) == (
        "warn", "כתובת השרתים (eth7): אין כתובת על הכרטיס — הקונסולה נגישה מ-127.0.0.1 בלבד עד שיגיע lease")


def test_an_address_with_no_lease_file_is_static_and_the_name_is_added_when_given():
    assert ifaddr.servers_nic_status("eth7", "10.0.0.5", None) == (
        "ok", "כתובת השרתים (eth7): 10.0.0.5 (סטטי או ללא קובץ חכירות)")
    assert ifaddr.servers_nic_status("eth7", "10.0.0.5", None, hostname="srv-main") == (
        "ok", "כתובת השרתים (eth7): 10.0.0.5 (סטטי או ללא קובץ חכירות; שם: srv-main)")


def test_a_lease_for_another_address_is_a_warning_naming_both():
    assert ifaddr.servers_nic_status("eth7", "10.0.0.9", LEASE) == (
        "warn", "כתובת השרתים (eth7): 10.0.0.9 (DHCP — החכירה שנקראה היא ל-10.0.0.5)")
    assert ifaddr.servers_nic_status("eth7", "10.0.0.9", LEASE, hostname="srv")[1] == (
        "כתובת השרתים (eth7): 10.0.0.9 (DHCP — החכירה שנקראה היא ל-10.0.0.5; שם: srv)")


def test_a_lease_for_this_address_is_ok_with_the_expiry_and_the_name():
    lease = ifaddr.Lease("10.0.0.5", datetime(2026, 9, 18, 12, 0, tzinfo=UTC))
    assert ifaddr.servers_nic_status("eth7", "10.0.0.5", lease) == (
        "ok", f"כתובת השרתים (eth7): 10.0.0.5 (DHCP, פג ב-{lease.expires_text()})")
    assert ifaddr.servers_nic_status("eth7", "10.0.0.5", ifaddr.Lease("10.0.0.5", None), hostname="n") == (
        "ok", "כתובת השרתים (eth7): 10.0.0.5 (DHCP, פג ב-ללא תוקף; שם: n)")


def test_the_helper_is_a_path_function_that_accepts_both_kinds_of_directory(tmp_path):
    (tmp_path / "dhclient.eth0.leases").write_text(lease_block(), encoding="utf-8")
    assert ifaddr.dhclient_lease("eth0", Path(tmp_path)) == ifaddr.dhclient_lease("eth0", str(tmp_path))
