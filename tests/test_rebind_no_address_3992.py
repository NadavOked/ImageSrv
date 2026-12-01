"""#3992: מאזין threaded (ה-mTLS הבין-שרתי, 7700 בשרת משנה) שאיבד את כתובת הכרטיס חוזר לפעול כשהכתובת חוזרת.

הבאג: `rebind` קבע "היה פתוח" לפי `_wanted`, ו-`_close` מוריד משם את הפורט. פתיחה שנכשלה (אין כתובת, או bind שנכשל)
השאירה אותו מחוץ ל-`_wanted`, וה-rebind הבא ראה "המפעיל כיבה" -- החליף את ה-`start` ולא פתח. בשרת משנה: שמירת הגדרת
רשת -> restart -> הכתובת נעלמת לרגע וחוזרת -> 7700 למטה עד אתחול.

מה נבדק (בלי רשת: `start`/`stop` מזויפים, ו-`Listeners` האמיתי):

* כתובת שנעלמה (`NoAddressYet`) אינה כשל: ה-rebind חוזר, המאזין סגור; כשהכתובת חוזרת -- פתוח, גם אם היא אותה כתובת.
* bind שנכשל מגיע לקורא (`ListenerError`, לא נבלע), ו**הניסיון החוזר** של הדוגם פותח.
* מפעיל שכיבה (מתג) בזמן שהכתובת חסרה: הכתובת שחזרה אינה מדליקה אותו.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import asyncio

import pytest

from server.net import ports


#: מול הקוד שלפני התיקון הסמל אינו קיים: OSError רגיל, וכך הבדיקה נכשלת בהתנהגות ולא ב-AttributeError.
NoAddressYet = getattr(ports, "NoAddressYet", OSError)


class _Server:
    port = 7700


def _scenario(body):
    async def run():
        mgr = ports.Listeners()
        started: list[str] = []
        stopped: list[object] = []

        def start_on(addr: str | None):
            def start():
                if addr is None:
                    raise NoAddressYet("אין כתובת עדיין")
                if addr == "busy":
                    raise OSError("Address already in use")
                started.append(addr)
                return _Server()
            return start

        mgr.add_threaded("interserver", start=start_on("10.0.0.8"), stop=stopped.append,
                         port=7700, hosts=["10.0.0.8"])
        task = asyncio.ensure_future(mgr.serve())
        for _ in range(100):
            if mgr.is_open("interserver"):
                break
            await asyncio.sleep(0.01)
        assert mgr.is_open("interserver")
        try:
            await body(mgr, start_on, started, stopped)
        finally:
            mgr.stop()
            await task
    asyncio.run(run())


def test_address_vanishes_and_returns_the_same_address_reopens_the_listener():
    async def body(mgr, start_on, started, stopped):
        await mgr.rebind("interserver", hosts=["ens33"], start=start_on(None))   # ההאזנה נסגרת, בלי חריגה
        assert not mgr.is_open("interserver") and len(stopped) == 1
        await mgr.rebind("interserver", hosts=["10.0.0.8"], start=start_on("10.0.0.8"))
        assert mgr.is_open("interserver")
        assert started == ["10.0.0.8", "10.0.0.8"]
        assert mgr.bound("interserver") == [("10.0.0.8", 7700)]
    _scenario(body)


def test_the_watchers_retry_of_the_vanished_address_still_leaves_it_wanted():
    """הדוגם קורא ל-rebind(None) יותר מפעם אחת (הוא נכשל או חוזר על עצמו): הפעם השנייה אינה "שוכחת" שהמאזין רצוי."""
    async def body(mgr, start_on, started, stopped):
        await mgr.rebind("interserver", hosts=["ens33"], start=start_on(None))
        await mgr.rebind("interserver", hosts=["ens33"], start=start_on(None))
        await mgr.rebind("interserver", hosts=["10.0.0.9"], start=start_on("10.0.0.9"))
        assert mgr.is_open("interserver") and started[-1] == "10.0.0.9"
    _scenario(body)


def test_a_failed_bind_reaches_the_caller_and_the_retry_opens():
    async def body(mgr, start_on, started, stopped):
        with pytest.raises(ports.ListenerError):
            await mgr.rebind("interserver", hosts=["busy"], start=start_on("busy"))
        assert not mgr.is_open("interserver")
        await mgr.rebind("interserver", hosts=["10.0.0.9"], start=start_on("10.0.0.9"))   # הניסיון החוזר
        assert mgr.is_open("interserver") and started[-1] == "10.0.0.9"
    _scenario(body)


def test_an_operator_who_closed_it_while_the_address_was_missing_is_not_overridden():
    async def body(mgr, start_on, started, stopped):
        await mgr.rebind("interserver", hosts=["ens33"], start=start_on(None))
        await mgr.set_open("interserver", False)
        await mgr.rebind("interserver", hosts=["10.0.0.8"], start=start_on("10.0.0.8"))
        assert not mgr.is_open("interserver") and started == ["10.0.0.8"]
    _scenario(body)


def test_the_operator_can_open_it_by_the_switch_after_the_address_returned_late():
    async def body(mgr, start_on, started, stopped):
        await mgr.rebind("interserver", hosts=["ens33"], start=start_on(None))
        await mgr.set_open("interserver", False)
        await mgr.rebind("interserver", hosts=["10.0.0.8"], start=start_on("10.0.0.8"))
        await mgr.set_open("interserver", True)
        assert mgr.is_open("interserver")
    _scenario(body)
