"""#1920 -- תשתית ← דיסק-און-קי: הדיסק-און-קי של השיכפול כשהוא מחובר פיזית לשרת.

למנהל בלבד (`admin_only`); משתמש הפצה מקבל 403 גם מ-`console_only` ב-app.py. אין קליטה אוטומטית
בחיבור: `GET /usb-stick` רק קורא (ההתקן מעוגן לקריאה בלבד), ו-`POST /usb-stick/sync` כותב — ורק עם
ה-`digest` של הסיכום שהמנהל ראה ואישר, ורק אם ההתקן והנתונים עדיין כפי שהוצגו. מה זה מזהה, איך זה
נקרא ומה נכתב: `server/usbstick/`.

ההורדה של קובץ ה-USB (#1914) נשארת ב-`console_usb` (`/usb-clone*`); העמוד הזה רק מציג את הכפתור.

#2219: `GET /usb-stick` אומר גם איזו גרסה על הדיסק-און-קי ומה עדכון היה עושה (`software.update`, בקריאה
בלבד), ו-`POST /usb-stick/update` מעדכן — באותו חוזה כמו הסנכרון: ה-`digest` של התוכנית שהמנהל ראה,
ואישור מפורש. מה נכתב ובאיזה סדר: `server/usbstick/update.py`. הכפתור "עדכן את התוכנה…" בעמוד הדיסק-און-קי (`usbstick.js`, `usbStickUpdate`) קורא ל-GET ואחר כך מציג את התוכנית ומחכה לאישור.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from server.agent.api import ServerContext
from server.console import auth
from server.usbstick import device, records, software, sync, update

log = logging.getLogger("imagesrv.console_usb_stick")


class SyncBody(BaseModel):
    digest: str
    confirm: bool = False


def _refuse(status: int, message: str, code: str) -> JSONResponse:
    return JSONResponse({"detail": message, "code": code}, status_code=status)


#: the hooks that reach the stick's software partition (#2219)
BOOT_HOOKS = ("open_boot", "open_slots", "read_sector", "write_sector")


def create_usb_stick_router(ctx: ServerContext, hooks: dict | None = None,
                            version: Callable[[], str] = lambda: "", data_dir: Path | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/console")
    _current_user, admin_only = auth.dependencies(ctx.conn)
    h = {**device.default_hooks(), **(hooks or {})}
    data_root = Path(data_dir) if data_dir is not None else None
    for name in BOOT_HOOKS:
        if hooks is not None and name not in hooks:
            h[name] = None      # an injected stick (tests) has no real partition to mount: never this host's

    def stick_software(stick) -> dict:
        """#2219: which ImageSrv is on the stick against this server. Read-only; what could not be
        read is ``unread`` with the reason -- never "the same version"."""
        if h["open_boot"] is None:
            return {**software.Software(software.UNREAD, None, version() or None, None, False,
                                        "מחיצת התוכנה של הדיסק-און-קי לא נפתחה — הגרסה שלו לא נקראה").public(),
                    "update": None}
        # one read-only look at the software partition: the manifest, and for a format-2 stick its
        # slots and pointers -- what an update would do is part of the same answer
        plan = update.plan(h, stick, version() or "", data_root)
        if plan.manifest is None:
            log.warning("usb stick %s software: %s", stick.device_id, plan.reason)
            return {**software.Software(software.UNREAD, None, version() or None, None, False, plan.reason).public(),
                    "update": None}
        return {**software.judge(plan.manifest, version() or "", plan.layout).public(), "update": plan.public()}

    def status() -> dict:
        # #2693: Hyper-V -- the sentence instead of the option, and no scan (a SCSI disk is not accepted anyway)
        why = device.platform_refusal(h["virt"])
        scan = device.Scan(device.UNSUPPORTED, reason=why) if why else h["scan"]()
        out: dict = {"state": scan.state, "reason": scan.reason, "notes": scan.notes, "device": None,
                     "plan": None, "rows": [], "read_error": None, "last_sync": sync.last_sync(ctx.conn),
                     "software": None}
        if scan.state != device.CONNECTED or scan.stick is None:
            return out
        out["device"] = scan.stick.public()
        out["software"] = stick_software(scan.stick)   # before the log: its own mount, its own answer
        try:
            plan = sync.plan(ctx.conn, h, scan.stick, version() or "")
        except (device.StickError, records.ReadError) as exc:
            log.warning("usb stick %s: %s", scan.stick.device_id, exc)
            out["read_error"] = str(exc)
            return out
        out["plan"], out["rows"] = plan.public(), plan.rows()
        return out

    @router.get("/usb-stick")
    def usb_stick(user=Depends(admin_only)):
        if not sync.LOCK.acquire(blocking=False):
            return {"state": "busy", "reason": "ההתקן בשימוש כרגע (קריאה או סנכרון) — נסו שוב בעוד רגע",
                    "notes": [], "device": None, "plan": None, "rows": [], "read_error": None,
                    "last_sync": sync.last_sync(ctx.conn), "software": None}
        try:
            return status()
        finally:
            sync.LOCK.release()

    @router.post("/usb-stick/sync")
    def usb_stick_sync(body: SyncBody, user=Depends(admin_only)):
        if body.confirm is not True:
            return _refuse(400, "הסנכרון נכתב רק אחרי אישור המנהל על הסיכום", "confirm_required")
        why = device.platform_refusal(h["virt"])
        if why:
            return _refuse(409, why, "usb_stick_" + device.UNSUPPORTED)
        scan = h["scan"]()
        if scan.state != device.CONNECTED or scan.stick is None:
            return _refuse(409, scan.reason or "הדיסק-און-קי כבר אינו מחובר", "usb_stick_" + scan.state)
        try:
            summary = sync.run(ctx.conn, h, scan.stick, body.digest, user[0], version() or "")
        except sync.Busy:
            return _refuse(409, "סנכרון אחר רץ עכשיו — המתינו שיסתיים", "usb_stick_busy")
        except sync.PlanChanged:
            return _refuse(409, "ההתקן או הנתונים השתנו מאז הסיכום — לא כתבתי כלום. לחצו \"סנכרן\" שוב וקראו את הסיכום החדש",
                           "usb_stick_plan_changed")
        except sync.VersionRefused as exc:   # #2862: before the generic one -- it is a StickError too
            return _refuse(409, str(exc), "usb_stick_version")
        except (device.StickError, records.ReadError) as exc:
            return _refuse(409, str(exc), "usb_stick_unreadable")
        return summary

    @router.post("/usb-stick/update")
    def usb_stick_update(body: SyncBody, user=Depends(admin_only)):
        """#2219: the one update of the stick's software the admin approved -- by the digest of its plan."""
        if body.confirm is not True:
            return _refuse(400, "הדיסק-און-קי מתעדכן רק אחרי אישור המנהל על הסיכום", "confirm_required")
        if any(h[name] is None for name in BOOT_HOOKS):
            return _refuse(409, "מחיצת התוכנה של הדיסק-און-קי אינה נגישה כאן — לא עודכן דבר", "usb_stick_unreadable")
        scan = h["scan"]()
        if scan.state != device.CONNECTED or scan.stick is None:
            return _refuse(409, scan.reason or "הדיסק-און-קי כבר אינו מחובר", "usb_stick_" + scan.state)
        try:
            return update.run(ctx.conn, h, scan.stick, body.digest, user[0], version() or "", data_root)
        except sync.Busy:
            return _refuse(409, "ההתקן בשימוש כרגע (קריאה או סנכרון) — המתינו שיסתיים", "usb_stick_busy")
        except sync.PlanChanged:
            return _refuse(409, "הדיסק-און-קי או התוכנה שבשרת השתנו מאז הסיכום — לא כתבתי כלום. קראו את הסיכום החדש",
                           "usb_stick_plan_changed")
        except update.UpdateError as exc:
            return _refuse(409, str(exc), "usb_stick_no_update")

    return router
