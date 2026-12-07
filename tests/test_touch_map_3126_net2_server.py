"""#3126 (part of) -- the server's network touch points, second batch.

* A-NET-10: the readback / index / b3 lists of a partition -- one ``touch`` line a window, with calls, failed and bytes.
* A-NET-23: the sender's priority -- ``touch sender priority: lowered=true|false``, so a sender that runs at the normal
  priority (nice/ionice missing) is a line, not only a warning.
* C-NET-09: the firewall's drop rules carry a ``counter``, and the health page reads them (``touch firewall drops``).
* C-NET-10: whether the multicast ports the engine really takes are inside an ``accept`` rule
  (``touch firewall multicast ports``). Nothing about the firewall changes except the counters.

Not here: A-NET-35 (the wizard was removed, #3414), A-NET-13 / B-NET-21 / B-NET-22 (G19, another batch).
"""

from __future__ import annotations

import logging

import pytest

pytest.importorskip("fastapi")

from fastapi.responses import JSONResponse, PlainTextResponse

from server.agent import api
from server.core import touch
from server.net import ports
from server.system import health, priority
from test_nftables_rules import PRIMARY_ARGS, generate, needs_bash

TOUCH = "imagesrv.touch"

COUNTED = """table inet imagesrv {
	chain input {
		type filter hook input priority filter; policy drop;
		iifname "eth0" udp dport 47713-47714 ether saddr @known_macs counter packets 40 bytes 5000 accept
		iifname "eth0" udp dport 47713-47714 ether saddr @build_macs ether saddr != @hello_macs counter packets 2 bytes 300 drop
		iifname "eth0" udp dport 47713-47714 counter packets 7 bytes 900 drop
		counter packets 5 bytes 300 log prefix "imagesrv-drop " level info limit rate 5/minute
	}
}
"""
UNCOUNTED = COUNTED.replace(" counter packets 40 bytes 5000", "").replace(" counter packets 2 bytes 300", "") \
    .replace(" counter packets 7 bytes 900", "").replace("counter packets 5 bytes 300 ", "")


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def lines(caplog, name: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


def one(caplog, name: str) -> str:
    got = lines(caplog, name)
    assert len(got) == 1, f"expected exactly one 'touch {name}:' line, got {got}"
    return got[0]


# --- A-NET-10 ---------------------------------------------------------------------------------------------------


def test_a_list_answer_says_its_bytes_and_a_404_is_an_answer_not_a_failure(seen):
    meter = touch.Meter("image readback list served", every_s=0)
    got = api._measured(meter, lambda: PlainTextResponse("abcd"))
    assert got.status_code == 200
    line = one(seen, "image readback list served")
    assert "calls=1 failed=0" in line and "bytes=4" in line, line
    seen.clear()
    api._measured(meter, lambda: JSONResponse({"code": "no_list"}, status_code=404))
    assert "calls=1 failed=0" in one(seen, "image readback list served")


def test_a_list_answer_that_was_a_5xx_or_an_exception_is_counted_failed_and_still_raised(seen):
    meter = touch.Meter("image index served", every_s=0)
    api._measured(meter, lambda: JSONResponse({}, status_code=503))
    assert "calls=1 failed=1" in one(seen, "image index served")
    seen.clear()

    def boom():
        raise RuntimeError("boom")
    with pytest.raises(RuntimeError):
        api._measured(meter, boom)
    assert "calls=1 failed=1" in one(seen, "image index served")


@pytest.mark.parametrize("path, what, attr", [
    ("readback", "image readback list served", "_READBACK_METER"),
    ("index", "image index served", "_INDEX_METER"),
    ("b3", "image b3 list served", "_B3_METER"),
])
def test_each_list_route_is_measured_and_the_answer_is_unchanged(seen, server, monkeypatch, path, what, attr):
    monkeypatch.setattr(api, attr, touch.Meter(what, every_s=0))
    answer = server["anon"].get(f"/api/v1/images/img_none/{path}/1")
    assert answer.status_code < 500
    assert "calls=1 failed=0" in one(seen, what)


def test_a_list_route_that_raised_is_counted_failed_and_the_exception_goes_on(seen, server, monkeypatch):
    monkeypatch.setattr(api, "_READBACK_METER", touch.Meter("image readback list served", every_s=0))

    def boom(*_a, **_kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(api, "source_gate", boom)
    with pytest.raises(RuntimeError):
        server["anon"].get("/api/v1/images/img_none/readback/1")
    assert "calls=1 failed=1" in one(seen, "image readback list served")


# --- A-NET-23 ---------------------------------------------------------------------------------------------------


def test_the_sender_priority_says_it_was_lowered(seen):
    cmd = priority.background_cmd(["chunkcast", "send"], which=lambda name: f"/usr/bin/{name}")
    assert cmd[:3] == ["nice", "-n", "10"] and cmd[-2:] == ["chunkcast", "send"]
    line = one(seen, "sender priority")
    assert "lowered=true" in line and "tool=chunkcast" in line, line


def test_a_sender_that_runs_at_the_normal_priority_says_so_and_is_not_lowered(seen):
    cmd = priority.background_cmd(["chunkcast", "send"], which=lambda name: None)
    assert cmd == ["chunkcast", "send"]
    assert "lowered=false" in one(seen, "sender priority")


# --- C-NET-09 ---------------------------------------------------------------------------------------------------


def test_the_drop_counters_are_summed_from_the_drop_rules_only():
    assert ports.drop_counters(COUNTED) == (3, 14, 1500)        # the accept rule's 40 packets are not drops


def test_a_ruleset_without_counters_is_not_measured_and_not_zero_packets(seen):
    assert ports.drop_counters(UNCOUNTED) == (0, 0, 0)
    health._touch_firewall(UNCOUNTED, 47713)
    line = one(seen, "firewall drops")
    assert "counted_rules=0 packets=unknown bytes=unknown" in line, line


def test_an_unreadable_ruleset_and_a_missing_table_are_none(seen):
    assert ports.drop_counters(None) is None
    assert ports.drop_counters("table inet other {\n}\n") is None
    health._touch_firewall(None, 47713)
    assert "counted_rules=unknown" in one(seen, "firewall drops")


def test_the_health_page_says_how_many_packets_the_firewall_dropped(seen):
    health._touch_firewall(COUNTED, 47713)
    line = one(seen, "firewall drops")
    assert "counted_rules=3 packets=14 bytes=1500" in line, line


# --- C-NET-10 ---------------------------------------------------------------------------------------------------


def test_the_multicast_ports_inside_an_accept_rule_are_accepted(seen):
    assert ports.udp_range_accepted(COUNTED, 47713, 47714) is True
    health._touch_firewall(COUNTED, 47713)
    line = one(seen, "firewall multicast ports")
    assert "ports=47713-47714 accepted=true" in line, line


def test_a_sender_on_other_ports_than_the_rules_open_is_false_not_unknown(seen):
    assert ports.udp_range_accepted(COUNTED, 47813, 47814) is False         # --sender-portbase moved, the rules did not
    health._touch_firewall(COUNTED, 47813)
    assert "accepted=false" in one(seen, "firewall multicast ports")


def test_a_drop_rule_over_the_range_is_not_an_opening():
    only_drop = COUNTED.replace(" counter packets 40 bytes 5000 accept", " counter packets 40 bytes 5000 drop")
    assert ports.udp_range_accepted(only_drop, 47713, 47714) is False


def test_an_unreadable_ruleset_is_unknown_not_false(seen):
    assert ports.udp_range_accepted(None, 47713, 47714) is None
    health._touch_firewall(None, 47713)
    assert "accepted=unknown" in one(seen, "firewall multicast ports")


# --- the generator --------------------------------------------------------------------------------------------


@needs_bash
def test_every_drop_rule_the_generator_writes_has_a_counter():
    for extra in ((), ("--primary-ip", "10.10.10.8")):
        text = generate(*PRIMARY_ARGS, *extra)
        drops = [ln.strip() for ln in text.splitlines()
                 if ln.strip().endswith(" drop") and "dport" in ln and not ln.strip().startswith("#")]
        assert len(drops) == 2 and all(" counter drop" in ln for ln in drops), drops
        assert 'counter log prefix "imagesrv-drop "' in text
    per_nic = generate("--per-nic", "--service", "eth9:multicast", "--servers-if", "eth-srv")
    assert per_nic.count("counter drop") == 2, per_nic


# --- C-NET-13 ---------------------------------------------------------------------------------------------------


def test_the_boot_payload_gate_prints_how_long_each_answer_took(tmp_path):
    import re   # noqa: PLC0415
    from test_boot_payload_gate import BASH, BOOT_ASSETS, boot_dir, run_gate, serving   # noqa: PLC0415
    if not BASH:
        pytest.skip("no bash")
    directory = boot_dir(tmp_path, None)             # nothing on disk: the gate fails, and still says what it measured
    with serving(directory) as base:
        result = run_gate(directory, base)
    assert result.returncode != 0
    for name in BOOT_ASSETS:
        line = next(ln for ln in result.stdout.splitlines() if ln.strip().startswith(f"{name}:"))
        assert re.search(r"HTTP=404 · .* · ms=\d+$", line), line
