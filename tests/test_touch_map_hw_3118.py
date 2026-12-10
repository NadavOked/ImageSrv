"""מפת המגע (#3118), תחום החומרה -- שרת וסוכן: נקודות שנמדדות או נאמרות.

כל טסט מריץ את הקוד האמיתי על קלט מזויף וקורא את **השורה** (``touch <ID>: rc= ms=`` בסוכן, שורת
log בשרת), לא את קוד היציאה.

* שרת: A-HW-01 (קישור ``unknown`` נאמר ביומן והחבילה יוצאת), A-HW-04 (ספריית by-id שלא נקראה).
* סוכן: B-HW-03 (hwclock), B-HW-04 (MSDM), B-HW-05 (Secure Boot), B-HW-06 (קריאות השרת בשער
  ה-SMART), B-HW-08 (smartctl -H בכלי הבריאות).
"""

from __future__ import annotations

import logging
import re
import socket

import pytest

from native import requires_native
from server.usbstick import device
from test_agent import BASH
from test_touch_map_wave2_agent import Room, ok

needs_bash = requires_native(("bash", BASH))


@pytest.fixture()
def room(tmp_path):
    return Room(tmp_path)


# --- A-HW-04: ספריית by-id ---------------------------------------------------------------------


def test_an_unreadable_by_id_directory_is_said_not_folded_into_no_links(tmp_path, caplog):
    gone = tmp_path / "no-such-dir"
    with caplog.at_level(logging.WARNING, logger="imagesrv.usbstick"):
        assert device._by_id_links(str(gone)) == {}          # unchanged: still no links
    assert "by-id links unreadable" in caplog.text and str(gone) in caplog.text, caplog.text


def test_a_readable_by_id_directory_says_nothing(tmp_path, caplog):
    (tmp_path / "ata-other").write_text("x")
    with caplog.at_level(logging.WARNING, logger="imagesrv.usbstick"):
        assert device._by_id_links(str(tmp_path)) == {}      # no usb-* link: an answer, not a failure
    assert caplog.text == ""


# --- A-HW-01: קישור שלא ידוע ------------------------------------------------------------------


class _Sock:
    sent: list = []

    def __init__(self, *_):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def setsockopt(self, *_):
        pass

    def sendto(self, packet, address):
        _Sock.sent.append(packet)
        return len(packet)


def test_a_link_that_could_not_be_read_is_said_in_the_log_and_the_packet_still_goes(tmp_path, monkeypatch, caplog):
    pytest.importorskip("fastapi")
    from server.net import wol
    monkeypatch.setattr(socket, "SO_BINDTODEVICE", 25, raising=False)    # Windows has none; the sender only passes it on
    entry = tmp_path / "sys" / "eth0"
    entry.mkdir(parents=True)
    (entry / "carrier").mkdir()                                          # exists, cannot be read: what EINVAL looks like
    (entry / "operstate").mkdir()
    _Sock.sent = []
    send = wol.broadcast_sender("eth0", socket_factory=_Sock, sysfs=tmp_path / "sys")
    with caplog.at_level(logging.WARNING, logger="imagesrv.wol"):
        send(wol.magic_packet("b4:2e:99:07:1a:c4"))
    assert len(_Sock.sent) == 1                                          # sent: an unknown link never blocks WoL
    assert "link-unverified" in caplog.text and "eth0" in caplog.text, caplog.text


# --- הסוכן ------------------------------------------------------------------------------------


HWCLOCK_SRC = 'PROBE_STUBS=1; HWCLOCK="{bin}/hwclock"; . "$LIB_DIR/probe.sh"; probe_rtc'


@needs_bash
def test_hwclock_is_measured_and_its_failure_keeps_its_rc(room):
    src = HWCLOCK_SRC.format(bin=room.bin.as_posix())
    room.stub("hwclock", 'echo "Fri 04 Dec 2026 10:00:00 AM IST  .5 seconds"')
    ok(room.sh(src))
    assert re.search(r"touch B-HW-03: rc=0 ms=\d+", room.one("B-HW-03")), room.log
    room.stub("hwclock", "exit 3")
    out = ok(room.sh(src))
    assert '"error"' in out and "hwclock -r" in out                      # unchanged: the hello's answer
    assert re.search(r"touch B-HW-03: rc=3 ms=\d+", room.one("B-HW-03", last=True)), room.log


@needs_bash
def test_the_msdm_read_is_measured(room):
    msdm = room.sysroot / "sys" / "firmware" / "acpi" / "tables" / "MSDM"
    msdm.parent.mkdir(parents=True)
    msdm.write_bytes(b"\0" * 56 + b"AAAAA-BBBBB-CCCCC-DDDDD-EEEEE" + b"\n")
    out = ok(room.sh('. "$LIB_DIR/probe.sh"; probe_oem_key'))
    assert out == '"AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"', out
    assert re.search(r"touch B-HW-04: rc=0 ms=\d+", room.one("B-HW-04")), room.log


@needs_bash
def test_an_msdm_that_cannot_be_read_is_an_error_with_its_rc_in_the_log(room):
    (room.sysroot / "sys" / "firmware" / "acpi" / "tables" / "MSDM").mkdir(parents=True)   # readable path, a read that fails
    out = ok(room.sh('. "$LIB_DIR/probe.sh"; probe_oem_key'))
    assert '"error"' in out, out
    assert re.search(r"touch B-HW-04: rc=[1-9]", room.one("B-HW-04")), room.log


def _efivar(room, payload):
    var = room.sysroot / "sys" / "firmware" / "efi" / "efivars" / "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
    var.parent.mkdir(parents=True, exist_ok=True)
    if payload is None:
        var.mkdir()                                                       # present and readable path, the read fails
    else:
        var.write_bytes(payload)


@needs_bash
@pytest.mark.parametrize("payload,answer,value", [(b"\x07\0\0\0\x01", "true", "1"), (b"\x07\0\0\0\x00", "false", "0")])
def test_secure_boot_read_says_the_value_it_read(room, payload, answer, value):
    _efivar(room, payload)
    out = ok(room.sh('. "$LIB_DIR/sysinfo.sh"; detect_secure_boot')).strip()
    assert out == answer
    assert re.search(rf"touch B-HW-05: rc=0 ms=\d+ value={value}$", room.one("B-HW-05")), room.log


@needs_bash
@pytest.mark.parametrize("payload,value", [(None, "unread"), (b"\x07\0\0\0\x09", "9")])
def test_secure_boot_that_was_not_read_or_not_understood_is_null_and_the_log_says_which(room, payload, value):
    _efivar(room, payload)
    out = ok(room.sh('. "$LIB_DIR/sysinfo.sh"; detect_secure_boot')).strip()
    assert out == "null"                                                  # unchanged: unknown, never false
    assert re.search(rf"touch B-HW-05: rc=1 ms=\d+ value={value}$", room.one("B-HW-05")), room.log


@needs_bash
def test_the_smart_health_tool_measures_smartctl_per_disk(room):
    (room.sysroot / "sys" / "block" / "sda").mkdir(parents=True)
    room.stub("smartctl", 'echo "SMART overall-health self-assessment test result: PASSED"; exit 0')
    out = ok(room.sh('tools_core_smart_health', "tools"))
    assert "sda" in out and "PASSED" in out, out                          # unchanged: the screen's verdict
    assert re.search(r"touch B-HW-08\.sda: rc=0 ms=\d+", room.one("B-HW-08.sda")), room.log
    room.stub("smartctl", "exit 8")
    proc = room.sh('tools_core_smart_health; echo "rc=$?"', "tools")
    assert "rc=1" in proc.stdout, proc.stdout                             # a failed disk is still 1
    assert "rc=8" in room.one("B-HW-08.sda", last=True), room.log


@needs_bash
def test_the_smart_gate_measures_its_two_reads_of_the_servers_memory(tmp_path):
    from agentlib import flat_lib
    from test_agent import posix
    from test_smart import HEALTH_OK, full, preflight    # the same harness the gate's own tests use
    # that harness loads common.sh without LIB_DIR, so touch.sh is its silent fallback: load the real one
    real = f'. {posix(flat_lib())}/touch.sh; disk_failures_refresh() {{ return 1; }}; '
    (tmp_path / "sysro" / "proc").mkdir(parents=True)                    # the clock touch.sh reads (a frozen one: ms=0)
    (tmp_path / "sysro" / "proc" / "uptime").write_text("100.00 1.0\n", newline="\n")
    _written, run, err = preflight(tmp_path, full(HEALTH_OK), extra=real)
    log = (run / "agent.log").read_text(encoding="utf-8") if (run / "agent.log").exists() else ""
    line = [ln for ln in log.splitlines() if "touch B-HW-06.failures:" in ln]
    assert line and re.search(r"rc=1 ms=\d+", line[0]), (log, err)
    assert "disk_failures_refresh failed" in err                          # the warning of #3128 stays
