"""סבב חדר של מכונה אחת, שנפתח ממסך מחשב השיכפול עצמו (16/10).

נדב, 16/10: למסך הבחירה של מחשב השיכפול נוספת אפשרות שלישית — "שחזור
אימג' מהשרת": בוחרים אימג' ומגירות **של המחשב הזה**, מאשרים בכפתור
אדום, והמחשב ממשיך מהשרת בדיוק כמו בסבב חדר רגיל (hello → גל →
`do_restore_drawers` → כיבוי להחלפה). **בלי שם משתמש וסיסמה**: הנוכחות
הפיזית ליד המכונה היא ההרשאה (הכרעת נדב).

הנתיב הרסני ולכן צר, ו**נכשל סגור** (סקירת אבטחה, 16/10):

- **זהות, בלי פטור.** `identity_gate` של כל נתיב סוכן (#855/#997: MAC
  מוצהר שתואם לחכירת ה-DHCP של כתובת המקור) — וכאן גם **שומר שאינו מותקן
  או מתג שכבוי הם סירוב**, לא היתר: בלי התאמה חיובית בין MAC לכתובת אין
  פתיחה.
- **רק מחשב שיכפול רשום** (קבוצת מחשבי השיכפול, תפקיד `cloner`).
- **המסך פתוח עכשיו.** הסוכן מבקש אסימון (`POST …/cloner-round/nonce`)
  כשהוא מציג את מסך השחזור; הפתיחה דורשת אותו, הוא חד-פעמי (נצרך בכל
  ניסיון שעבר את הזהות) ופג אחרי `NONCE_TTL_S`. ⚠️ **האסימון אינו גורם
  הרשאה**: כל מי שעובר את שער הזהות מקבל אותו. הוא מעיד רק שהמסך הגיע
  לשלב "שחזור" (וחוסם שידור חוזר של בקשה ישנה). ההרשאה כאן היא זהות
  MAC↔חכירה + נוכחות ליד המכונה (הכרעת נדב 16/10), ואין גורם נוסף —
  אין למכונה אישור משלה (ראו interfaces.md).
- **קצב:** ניסיון אחד למכונה בכל `RATE_S` שניות (429).
- **הנתונים של השרת, לא של הבקשה.** הגוף נושא פורטים בלבד — לא MAC-ים, לא
  דיסקים. `target_slots` נבנה מה-MAC המאומת; החריצים נבדקים מול המיפוי
  הרשום (`drawer_slots`) והדיסקים מה-hello האחרון שנשמר בשרת
  (`_validate_target_slots`), והגודל נבדק מול אותם דיסקים שמורים
  (`disk_floor` של המגירות שנבחרו) — כל שדה אחר בגוף מתעלמים ממנו.
- אחר כך כל בדיקות `open_round`: אימג' קשור, גודל, 409 כשיש סבב פעיל.
  **הגודל הוא הכרעה אחת עם הקונסולה** (#1863): `fit_refusal` מול המגירה
  הקטנה שנבחרה, 409 `fit` עם המשפט של הקונסולה ("דיסק 3 במחשב 1 הוא 43GB,
  האימג' צריך 61GB"). המשפחה (256/500) אינה מכריעה.
- **אין כאן סגירה, עצירה, "התחל עכשיו" או כיבוי**: הנתיב פותח, ותו לא.

כל ניסיון נרשם ביומן: `room_open_cloner` כשנפתח ("נפתח ממחשב שיכפול
<שם>", היוזם = המכונה), `cloner_round_refused` עם הסיבה כשלא.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from boot.grub_menu import normalize_mac as lenient_mac

from server.agent import identity, registry
from server.agent.api import ServerContext, _error, identity_gate
from server.agent import body as agent_body   # #2410
from server.core import machine_names
from server.core.logtext import one_line
from server.db import journal
from server.rounds.room import FitRefusal, RoundRefusal, open_round
from server.rounds.sessions import SessionError

log = logging.getLogger("imagesrv.cloner_round")

#: הנתיב, על פורט הסוכן (`/api/v1/agent/*`, #824).
PATH = "/agent/cloner-round"
#: כמה זמן אסימון המסך תקף — כמו תקרת המסך בסוכן (LC_QUIET_S, 600) ועוד מרווח.
NONCE_TTL_S = 900
#: ניסיון פתיחה אחד למכונה בכל כמה שניות.
RATE_S = 10

#: השעון — מוחלף בבדיקות.
_now = time.monotonic


def _journal_image_id(image_id: str) -> str:
    return image_id.replace("\r", " ").replace("\n", " ")[:64]


def initiator(machine) -> str:
    """היוזם כפי שהוא נרשם ביומן וב-``opened_by`` של הסבב."""
    return _who(machine)


def _who(machine) -> str:
    """#3123: `משכפל-3` למשכפל ממוספר (השם כבר אומר שזה משכפל), אחרת `מחשב שיכפול <שם ישן>`."""
    suffix = machine["suffix"]
    if machine_names.number_of("cloner", suffix) is not None:
        return machine_names.label("cloner", suffix)
    return f"מחשב שיכפול {suffix or machine['mac']}"


def _origin(machine) -> str:
    """"ממחשב שיכפול 1" (שם ישן) או "על ידי משכפל-3" — המשפט שביומן."""
    who = _who(machine)
    return f"על ידי {who}" if who.startswith("משכפל-") else f"מ{who}"


def create_cloner_round_router(ctx: ServerContext) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    lock = threading.Lock()
    nonces: dict[str, tuple[str, float]] = {}     # mac -> (nonce, expires at)
    last_try: dict[str, float] = {}               # mac -> the last attempt past the role check

    def refuse(mac: str, status: int, message: str, code: str, why: str = "") -> JSONResponse:
        journal(ctx.conn, "cloner_round_refused", f"{mac} — {why or message} ({code})",
                machine=None if mac == "?" else mac)
        return _error(status, message, code)

    async def caller(request: Request, where: str):
        """(body, mac, machine) או (None, None, תשובת-סירוב). הזהות נכשלת סגור."""
        try:                                   # #2410/#2416: תקרה, עומק, surrogate
            body = await agent_body.read_json(request)
        except agent_body.BodyError as exc:
            return None, None, await run_in_threadpool(refuse, "?", exc.status, exc.message, exc.code)
        # #2750: כמו #2748 — הגוף נקרא על הלולאה, עבודת ה-sqlite בתהליכון מהמאגר.
        return await run_in_threadpool(_caller_checks, body, request, where)

    def _caller_checks(body: object, request: Request, where: str):
        if not isinstance(body, dict):
            return None, None, refuse("?", 400, "body is not an object", "bad_json")
        mac = lenient_mac(body.get("mac"))
        if mac is None:
            return None, None, refuse("?", 400, "missing or malformed mac", "bad_mac")
        if ctx.leases is None or not identity.enabled(ctx.conn):
            return None, None, refuse(
                mac, 403, "זהות המחשב אינה נבדקת בשרת הזה — פתיחת סבב מהמכונה סגורה",
                identity.UNVERIFIABLE, "identity check is off")
        refused = identity_gate(ctx, mac, request, where)
        if refused is not None:
            journal(ctx.conn, "cloner_round_refused", f"{mac} — זהות ({where})")
            return None, None, refused
        machine = registry.lookup(ctx.conn, mac)
        if machine is None:
            return None, None, refuse(mac, 403, "המחשב אינו רשום במערכת", "unknown_mac")
        if machine["role"] != "cloner":   # #1554: כל קבוצת משכפלים, לא רק grp_CLONERS
            return None, None, refuse(mac, 403, "רק מחשב שיכפול פותח סבב מהמסך שלו", "not_a_cloner",
                                      f"אינו מחשב שיכפול ({machine['role']})")
        return body, mac, machine

    @router.post(PATH + "/nonce")
    async def screen_nonce(request: Request) -> JSONResponse:
        """אסימון חד-פעמי למסך השחזור שעל המכונה — מבקשים אותו כשהמסך עולה
        ואחרי כל ניסיון. ``{"ok": true, "nonce", "ttl_s"}``."""
        _body, mac, machine = await caller(request, "cloner-round-nonce")
        if mac is None:
            return machine
        nonce = secrets.token_hex(16)
        with lock:
            nonces[mac] = (nonce, _now() + NONCE_TTL_S)
        return JSONResponse({"ok": True, "nonce": nonce, "ttl_s": NONCE_TTL_S})

    @router.post(PATH)
    async def cloner_round(request: Request) -> JSONResponse:
        """פתיחת סבב חדר על המגירות של המכונה הפונה בלבד.

        גוף: ``{"mac", "nonce", "image_id", "ports": [int, ...]}``, ו-`"keys": [str, ...]` (#3561, מגירות NVMe/SAS) כשיש. תשובה: 200
        ``{"ok": true, "id", "wave_session_id"}``; כל סירוב הוא
        ``{"ok": false, "error": <עברית>, "code"}`` (ממשק, interfaces.md).
        """
        body, mac, machine = await caller(request, "cloner-round")
        if mac is None:
            return machine
        return await run_in_threadpool(_cloner_round_body, body, mac, machine)   # #2750

    def _cloner_round_body(body: dict, mac: str, machine) -> JSONResponse:
        now = _now()
        with lock:
            if now - last_try.get(mac, -RATE_S) < RATE_S:
                limited = True
            else:
                limited = False
                last_try[mac] = now
            held = nonces.pop(mac, None) if not limited else None   # single-use: any attempt spends it
        if limited:
            return refuse(mac, 429, "ניסיון פתיחה אחד בכל כמה שניות — נסו שוב בעוד רגע", "rate_limited")
        sent = body.get("nonce")
        if (held is None or not isinstance(sent, str) or held[1] < now
                or not secrets.compare_digest(sent, held[0])):
            return refuse(mac, 403, "מסך השחזור במחשב אינו פתוח מול השרת — חזרו ובחרו שוב", "bad_nonce")

        ports, keys = body.get("ports"), body.get("keys")   # #3561: `keys` = the NVMe/SAS drawers (`nvme:...`, `scsi:...`), next to the SATA `ports`
        if ports is None and keys:
            ports = []
        if keys is None:
            keys = []
        if (not isinstance(ports, list) or not isinstance(keys, list) or not (ports or keys) or any(
                isinstance(p, bool) or not isinstance(p, int) for p in ports) or not all(isinstance(k, str) for k in keys)):
            return refuse(mac, 400, "יש לבחור לפחות מגירת יעד אחת", "bad_ports")
        image_id = body.get("image_id")
        if not isinstance(image_id, str) or not image_id:
            return refuse(mac, 400, "לא נבחר אימג'", "bad_image")
        # #1863: כאן רק "אימג' שמוצע למכונות בכלל" (קיים, זמין, ברירת המחדל
        # של השושלת, #1334) — **לא** הגודל. הגודל מוכרע ב-`open_round` מול
        # המגירות שנבחרו, אותה `fit_refusal` של הקונסולה (FitRefusal למטה).
        if image_id not in ctx.library.allowed_for_disks(None):
            return refuse(mac, 403, "האימג' הזה אינו מותר למחשב הזה", "image_not_allowed",
                          f"האימג' {_journal_image_id(image_id)} אינו מותר למחשב הזה")

        who = initiator(machine)
        try:
            opened = open_round(ctx, image_id, len(ports) + len(keys), who,
                                [{"mac": machine["mac"], "ports": ports, **({"keys": keys} if keys else {})}])
        except FitRefusal as exc:            # לפני SessionError — הוא יורש ממנו
            return refuse(mac, 409, exc.message, "fit")
        except SessionError as exc:          # לפני ValueError — הוא יורש ממנו
            return refuse(mac, 409, exc.message, "round_conflict")
        except RoundRefusal as exc:          # ולידציה שלנו (SECURITY.md, #595); לפני ValueError — הוא יורש ממנו
            return refuse(mac, 400, exc.message or "בקשה לא תקינה", "bad_round")
        except (ValueError, TypeError) as exc:   # #2510 (CodeQL #859), #3891: טקסט של פייתון — ליומן השרת
            log.warning("cloner round from %s: %s", one_line(mac), one_line(exc))
            return refuse(mac, 400, "בקשה לא תקינה", "bad_round")
        journal(ctx.conn, "room_open_cloner",
                f"{opened['id']} — נפתח {_origin(machine)}"
                f" ({mac}), {_journal_image_id(image_id)}, מגירות {','.join(str(p) for p in sorted(ports))}",
                who, machine=mac, round_id=opened["id"])
        return JSONResponse({"ok": True, **opened})

    @router.post(PATH + "/system-partition")
    async def system_partition(request: Request) -> JSONResponse:
        """#1896 (הכרעת נדב 22/10): מסך המשכפל מסמן איזו מחיצה היא C: באימג'
        ישן שבו שתי מחיצות windows שוות — באותו שער של פתיחת הסבב (זהות, משכפל
        רשום, אסימון המסך החד-פעמי), **ורק באימג' שעוד לא סומן**: שינוי סימון —
        מהקונסולה. גוף ``{"mac", "nonce", "image_id", "index"}``."""
        body, mac, machine = await caller(request, "cloner-system-partition")
        if mac is None:
            return machine
        return await run_in_threadpool(_system_partition_body, body, mac, machine)   # #2750

    def _system_partition_body(body: dict, mac: str, machine) -> JSONResponse:
        now = _now()
        with lock:
            held = nonces.pop(mac, None)   # single-use, like the open
        sent = body.get("nonce")
        if (held is None or not isinstance(sent, str) or held[1] < now
                or not secrets.compare_digest(sent, held[0])):
            return refuse(mac, 403, "מסך השחזור במחשב אינו פתוח מול השרת — חזרו ובחרו שוב", "bad_nonce")
        image_id, index = body.get("image_id"), body.get("index")
        if not isinstance(image_id, str) or ctx.library.get(image_id) is None:
            return refuse(mac, 404, "האימג' לא נמצא בספרייה", "bad_image")
        why = ctx.library.record_system_partition(image_id, index, only_unmarked=True)
        if why is not None:
            return refuse(mac, 409, why, "not_marked")
        journal(ctx.conn, "image_system_partition",
                f"{_journal_image_id(image_id)} system={index} ({_origin(machine)})", initiator(machine),
                machine=mac)
        return JSONResponse({"ok": True, "index": index})

    return router
