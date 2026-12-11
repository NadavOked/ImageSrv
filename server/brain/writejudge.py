"""#3655 (אפיק #3653, סעיף 4, A5): "דיסק איטי" נקבע במוח -- הסוכן מדווח מדידה והשרת פוסק.

עד כאן ההשוואה "המדידה מול הרצפה, ומול חצי החציון של שאר המגירות מאותו סוג" ישבה בסוכן (`agent/lib/restore/writecheck.sh`,
`_wc_slow_why`) והשרת רק העתיק את ההכרעה ליומן. עכשיו הסוכן שואל (`POST /api/v1/agent/write-verdict`) והשרת מחזיר פסק לדיסק, עם
אותה סיבה בעברית. **אותם מספרים ואותה השוואה**: הרצפה כבר החלטה של המוח (`floorrule`, בהגדרה ובמניפסט), וחצי החציון הוא הכלל של הסוכן
שהועתק כמו שהוא. הסוכן הוא מקור העובדות (המדידה, סוג הדיסק, מתג ה-HDD, הרצפה שחלה על הדיסק הזה); הפסק כאן.

**הכרעה (10/12, ללא נדב): מה קורה כשהשרת שותק.** "אין החלטה = ברירת המחדל הבטוחה שקיימת היום" (#3653) -- ההשוואה המקומית
**נשארת בסוכן כברירת המחדל**, ורק כשאין תשובה קריאה (שרת ישן, 404, שרת שנפל, פסק שאינו ``OK``/``SLOW`` או ``SLOW`` בלי סיבה).
כשיש פסק, הסוכן **אינו משווה כלל**: אין חישוב מקביל לצד הפסק. "לא קיבלנו תשובה" אינו "תקין" (עיקרון 5): דיסק איטי נשאר איטי.

**מצב (כמו שאר K-FLOOR, `brain_veto_mode`).** ``shadow`` (ברירת מחדל): נרשמת שורה לכל דיסק ב-``brain_decisions`` והתשובה ריקה, כלומר הסוכן
פוסק בעצמו -- שום דבר לא השתנה. ``enforce``: אותה שורה, והפסק חוזר ומבוצע. ``off``: לא מחושב, לא נרשם, תשובה ריקה.
**לא נבדק על ברזל** (needs:metal): סבב על משכפל עם דיסק איטי ב-``enforce``.
"""

import logging
import re
from dataclasses import dataclass
from typing import Iterable, TypeGuard

from server.brain import memory, veto

log = logging.getLogger("imagesrv.brain")

RULE, POINT, ACTION = "K-FLOOR", "A5", "WRITE_VERDICT"
OK, SLOW = "OK", "SLOW"
#: עד כמה דיסקים בבקשה אחת (משכפל עם מגירות), אורך שם, תקרת מהירות והערה. עודף נזנח בשמו, ללא פגיעה בשאר.
MAX_DISKS, MAX_NAME, MAX_MBPS, MAX_NOTE = 32, 32, 100_000, 120
KINDS = ("מוצק", "מכני", "?")
#: ``off``: המכונה אינה מקבלת פסק. ``on``: הרצפה של דיסק מכני היא של ה-HDD שלו. ``""``: התשובה לא אמרה (כמו קודם).
HDD_STATES = ("on", "off", "")
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,%d}" % MAX_NAME)


@dataclass(frozen=True)
class Disk:
    """דיסק אחד שהסוכן מדד. ``floor`` = הרצפה שחלה עליו (ל-HDD במתג דלוק: הציפייה שנלמדה, או 0 כשאין)."""
    dev: str
    mbps: int
    kind: str
    floor: int
    note: str = ""
    serial: str = ""


def _count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MAX_MBPS


def _text(value: object) -> str:
    """טקסט חיצוני לשורה אחת בלי `|` (תו המפריד בסוכן) ובלי תווי בקרה."""
    return re.sub(r"[\x00-\x1f\x7f|]", " ", value)[:MAX_NOTE] if isinstance(value, str) else ""   # בלי strip: ההערה של הסוכן נפתחת ברווח


def one(item: object) -> Disk | None:
    """דיסק תקין אחד, או ``None``: שם לא תקין, מהירות שאינה מספר חיובי, סוג לא מוכר או רצפה שאינה מספר שלם. לא מומצא דבר."""
    if not isinstance(item, dict):
        return None
    dev, mbps, kind, floor = item.get("dev"), item.get("mbps"), item.get("kind"), item.get("floor", 0)
    if (not isinstance(dev, str) or not _NAME.fullmatch(dev) or not _count(mbps) or kind not in KINDS
            or isinstance(floor, bool) or not isinstance(floor, int) or not 0 <= floor <= MAX_MBPS):
        return None
    serial = item.get("serial")
    return Disk(dev, mbps, kind, floor, _text(item.get("note")), serial if isinstance(serial, str) and _NAME.fullmatch(serial) else "")


def peers_of(raw: object, disk: Disk) -> list[Disk]:
    """שאר המגירות שנמדדו: תקינות בלבד, בלי הדיסק עצמו ובלי שם כפול. עודף מעל ``MAX_DISKS`` נזנח."""
    out: list[Disk] = []
    seen = {disk.dev}
    for item in (raw[:MAX_DISKS] if isinstance(raw, list) else []):
        peer = one(item)
        if peer is not None and peer.dev not in seen:
            seen.add(peer.dev)
            out.append(peer)
    return out


def _median(values: list[int]) -> int | None:
    """חציון של לפחות שניים (חציון של אחד הוא מצב רוח של דיסק אחד); זוגי = ממוצע שני האמצעיים, שלם (כמו awk בסוכן)."""
    if len(values) < 2:
        return None
    ordered = sorted(values)
    n = len(ordered)
    return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) // 2


def judge(disk: Disk, everyone: Iterable[Disk], hdd: str) -> tuple[str, str]:
    """טהור. (פסק, סיבה) לדיסק אחד; הסיבה ריקה כשהוא תקין. התאום של `_wc_slow_why` בסוכן: אותה סדרת בדיקות, אותו נוסח."""
    if hdd == "off" and disk.kind == "מכני":
        return SLOW, f"איטי — דיסק מכני (HDD), נמדד {disk.mbps} MB/s: נתמך כמקור בלבד (תמיכה ב-HDD כבויה)"
    if disk.mbps < disk.floor:
        return SLOW, f"איטי — {disk.mbps} MB/s, מתחת לסף {disk.floor} MB/s{disk.note}"
    peers = [d.mbps for d in everyone if d.dev != disk.dev and d.kind == disk.kind] if disk.kind != "?" else []
    median = _median(peers)
    if median is not None and disk.mbps * 2 < median:
        return SLOW, f"איטי — {disk.mbps} MB/s, פחות מחצי מ-{median} MB/s של שאר המגירות מאותו סוג ({disk.kind})"
    return OK, ""


def decide(conn, mac: str, raw_disk: object, raw_peers: object, hdd: object) -> dict[str, str] | None:
    """``{"verdict", "reason"}`` לדיסק, כשהמוח פוסק **עכשיו** (``enforce``); ``None`` = אין פסק: צל, כבוי, בקשה פגומה, או שהכלל נפל, והסוכן
    נשאר עם ההשוואה שלו. ב-``shadow`` וב-``enforce`` נרשמת שורה אחת לדיסק. לעולם אינו זורק."""
    try:
        mode = veto.mode(conn)
        disk = one(raw_disk)
        if mode == veto.OFF or disk is None:
            return None
        state = hdd if hdd in HDD_STATES else ""
        peers = peers_of(raw_peers, disk)
        verdict, reason = judge(disk, peers, state)
        same = sum(1 for d in peers if d.kind == disk.kind and disk.kind != "?")
        memory.record(conn, mode=mode, rule=RULE, point=POINT, action=ACTION, verdict=verdict, reason=reason or f"{disk.mbps} MB/s: תקין",
                      evidence=[f"mac={mac}", f"dev={disk.dev}", f"mbps={disk.mbps}", f"kind={disk.kind}", f"floor={disk.floor}",
                                f"hdd={state or 'unread'}", f"peers_same_kind={same}"],
                      entity=("disk", disk.serial) if disk.serial else ("machine", mac),
                      outcome="הפסק נשלח לסוכן והוא מבצע" if mode == veto.ENFORCE else "צל: הסוכן פסק בעצמו, הפסק של המוח נרשם בלבד")
        return {"verdict": verdict, "reason": reason} if mode == veto.ENFORCE else None
    except Exception:                       # noqa: BLE001 -- המוח אינו מפיל בקשה: אין פסק, והסוכן נשאר עם ההשוואה שלו
        log.exception("brain: %s %s failed for %s", RULE, ACTION, mac)
        return None


def create_agent_router(ctx):
    from fastapi import APIRouter, Request                       # noqa: PLC0415 -- כמו `ask_api`
    from fastapi.concurrency import run_in_threadpool            # noqa: PLC0415
    from fastapi.responses import JSONResponse                   # noqa: PLC0415
    from server.agent import registry                            # noqa: PLC0415
    from server.agent.api import _error, _read_body, identity_gate, lenient_mac   # noqa: PLC0415
    router = APIRouter(prefix="/api/v1/agent")

    @router.post("/write-verdict")
    async def write_verdict(request: Request) -> JSONResponse:
        """``{"mac", "hdd": "on"|"off"|"", "disk": {"dev", "mbps", "kind", "floor", "note", "serial"}, "peers": [{"dev", "mbps", "kind"}]}``
        -> ``{"ok": true, "verdict": {"verdict": "OK"|"SLOW", "reason"} | null}``. ``null`` = אין פסק (צל, כבוי, או כשל): ההשוואה של הסוכן."""
        body, refused = await _read_body(request)
        if refused is not None:
            return refused
        if not isinstance(body, dict):
            return _error(400, "body is not an object", "bad_json")
        return await run_in_threadpool(_ask, request, body)

    def _ask(request: Request, body: dict) -> JSONResponse:
        mac = lenient_mac(body.get("mac"))
        if mac is None:
            return _error(400, "missing or malformed mac", "bad_mac")
        refused = identity_gate(ctx, mac, request, "write-verdict")
        if refused is not None:
            return refused
        if registry.lookup(ctx.conn, mac) is None:
            return _error(403, "this mac is not registered", "unknown_mac")
        return JSONResponse({"ok": True, "verdict": decide(ctx.conn, mac, body.get("disk"), body.get("peers"), body.get("hdd"))})

    return router
