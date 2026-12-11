"""#3991: שרת משנה שעולה לפני שלכרטיס יש כתובת אינו נופל.

באתחול הראשון מה-ISO הכתובת של כרטיס הניהול באה רק אחרי `setup-boot-server` (`networking.service`
נטען אחריו), וה-`start` של 7700 הבין-שרתי זרק `NoAddressYet` כבר בפתיחה ההתחלתית. `Listeners.serve`
ראה בזה bind שנכשל, השרת יצא ב-1, ובדיקת ה-health של ההתקנה נכשלה: `installer-failed`, בלי `state=done`
(נמדד מול ה-ISO של v0.105.1 ב-QEMU, 10/12). עכשיו המאזין נשאר סגור ורצוי, והדוגם של הכתובת פותח אותו.

בלי רשת: `start`/`stop` מזויפים ו-`Listeners` האמיתי. **בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import asyncio

import pytest

from server.net import ports

#: מול הקוד שלפני #3992 הסמל אינו קיים -- OSError רגיל, וכך הבדיקה נכשלת בהתנהגות.
NoAddressYet = getattr(ports, "NoAddressYet", OSError)


class _Server:
    port = 7700


def _run(body, first_start):
    async def run():
        mgr = ports.Listeners()
        started: list[str] = []

        def start_on(addr):
            def start():
                if addr is None:
                    raise NoAddressYet("אין כתובת עדיין")
                if addr == "busy":
                    raise OSError("Address already in use")
                started.append(addr)
                return _Server()
            return start

        mgr.add_threaded("interserver", start=start_on(first_start), stop=lambda s: None, port=7700, hosts=["ens33"])
        task = asyncio.ensure_future(mgr.serve())
        await asyncio.sleep(0.2)
        try:
            assert not task.done(), "serve() returned: the server would exit"
            await body(mgr, start_on, started)
        finally:
            mgr.stop()
            await task
    asyncio.run(run())


def test_boot_without_an_address_keeps_the_server_up_and_the_listener_closed():
    async def body(mgr, start_on, started):
        assert not mgr.is_open("interserver") and started == []
    _run(body, None)


def test_the_address_that_arrives_later_opens_the_listener():
    async def body(mgr, start_on, started):
        await mgr.rebind("interserver", hosts=["10.0.0.8"], start=start_on("10.0.0.8"))
        assert mgr.is_open("interserver") and started == ["10.0.0.8"]
    _run(body, None)


def test_a_bind_that_fails_at_boot_still_takes_the_server_down():
    """לא כל כשל פתיחה הוא "אין כתובת": פורט תפוס בעלייה נשאר כשל גלוי (עיקרון 4/5)."""
    async def run():
        mgr = ports.Listeners()

        def busy():
            raise OSError("Address already in use")
        mgr.add_threaded("interserver", start=busy, stop=lambda s: None, port=7700, hosts=["10.0.0.8"])
        with pytest.raises(OSError, match="already in use"):
            await asyncio.wait_for(mgr.serve(), 5)
    asyncio.run(run())
