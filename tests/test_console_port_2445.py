"""#2445 (שלב 1): `server/net/console_port.check` -- מתי מותר להחליף את פורט הקונסולה.

נבדק, לפי הכללים שנקבעו ב-Issue (נדב 20/11, "רק הקונסולה"): מספר חוקי בלבד; לא הפורט הנוכחי; לא באמצע סבב; לא טווח המוצר
(`server/core/ports.py`, כולל השמורים) ולא DHCP/TFTP/NTP/proxy; פורט תפוס מסורב, גם מתחת ל-1024; **"לא הצלחנו לבדוק" מסורב**
(עיקרון 5) ולא מאושר. ו-`probe_in_use` על סוקט אמיתי: תפוס, פנוי, ושגיאה שאינה "בשימוש" = לא נבדק.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import errno
import socket

import pytest

from server.core import ports as product_ports
from server.net import console_port


def free(_port: int) -> bool:
    return False


def check(port, *, round_active=False, in_use=free, current=product_ports.CONSOLE):
    return console_port.check(port, current=current, round_active=round_active, in_use=in_use)


def test_a_free_port_is_allowed():
    assert check(8443) == console_port.Verdict(True, "")


@pytest.mark.parametrize("bad", [None, "8443", 8443.0, True, 0, -1, 65536])
def test_only_a_whole_number_in_range_is_a_port(bad):
    assert not check(bad).ok


def test_the_current_port_is_not_a_change():
    assert not check(product_ports.CONSOLE).ok


def test_a_round_in_progress_refuses_by_saying_why():
    v = check(8443, round_active=True)
    assert not v.ok and "סבב" in v.reason


@pytest.mark.parametrize("port", [product_ports.INTERSERVER, product_ports.AGENT, product_ports.BOOT, product_ports.MONITOR,
                                  product_ports.TRIDENT_DATA, product_ports.TRIDENT_CONTROL, 7715, 7716, 7719,
                                  product_ports.PEER_FIRST, product_ports.DIRECT_FIRST, product_ports.DIRECT_FIRST + 9, 7735])
def test_a_port_the_product_uses_or_reserves_is_refused_even_if_nothing_listens(port):
    v = check(port)
    assert not v.ok and str(port) in v.reason


@pytest.mark.parametrize("port,name", [(67, "DHCP"), (69, "TFTP"), (123, "NTP"), (4011, "proxy-DHCP")])
def test_a_port_of_another_service_on_this_machine_is_refused(port, name):
    v = check(port)
    assert not v.ok and name in v.reason


def test_a_busy_port_is_refused_and_a_busy_low_port_says_so():
    assert not check(8443, in_use=lambda p: True).ok
    low = check(444, in_use=lambda p: True)
    assert not low.ok and "1024" in low.reason


def test_a_port_that_could_not_be_checked_is_refused_not_allowed():
    v = check(8443, in_use=lambda p: None)
    assert not v.ok and "לא הצלחנו לבדוק" in v.reason


def test_the_probe_sees_a_listening_port_as_busy_and_a_closed_one_as_free():
    with socket.socket() as sock:
        sock.bind(("0.0.0.0", 0))
        sock.listen(1)
        taken = sock.getsockname()[1]
        assert console_port.probe_in_use(taken) is True
    assert console_port.probe_in_use(taken) is False


def test_a_bind_error_that_is_not_in_use_is_not_checked(monkeypatch):
    class Sock:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def bind(self, addr):
            raise OSError(errno.EACCES, "denied")

    monkeypatch.setattr(console_port.socket, "socket", lambda *a, **k: Sock())
    assert console_port.probe_in_use(444) is None
