"""#2531 (מקבץ A, פרוסה 4): בדיקת בחירת דיסקי היעד (`_validate_target_slots`) כ-leaf, כדי ש-`direct` לא ייבא את `room` בשבילה.

`direct` מייבא את `room` ברמת המודול, ו-`room` מייבא את `direct` בתוך פונקציות: מעגל. אחרי `_disks`/`active_round` (פרוסה 2) ו-`fail_wave`
(פרוסה 3) נשארה קשת אחת, `room._validate_target_slots`. הפונקציה תלויה ב-`RoundRefusal` וב-`_refuse_if_changed_since_shown` (עוברים איתה),
וב-`_is_awake` ← `_fresh` ← השעון (`datetime`) ו-`AWAKE_SECONDS`, שעוברים גם הם: אחרת ה-leaf היה צריך את `room` בשביל "האם המכונה ערה".

הגופים הועברו כפי שהם, בלי שינוי התנהגות. `room.py` מייבא את כל השמות בחזרה, ולכן `room.<שם>` (גם `room.RoundRefusal`, ש-`cloner_round` מייבא)
הוא אותו אובייקט. ⚠️ השעון: `monkeypatch.setattr(room, "datetime", ...)` אינו מגיע לכאן; מי שמזייף את `_fresh` מזייף גם את `room_targets.datetime`
(`tests/test_clock_jump_1947.py`). אין כאן ייבוא של `room` או של `direct`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from server.agent import registry
from server.brain import diskcolor
from server.core import unreadable
from server.db import SqlConnection
from server.disks import disk_rule, drawer_slots, model_slots
from server.rounds.room_state import _disks, target_disks

#: מכונה שדיברה עם השרת בטווח הזה נחשבת ערה — הסוכן דוגם כל ~2 שניות. (`room.AWAKE_SECONDS` הוא אותו ערך, מיובא משם.)
AWAKE_SECONDS = 30
#: #1554: חברי החדר — כל קבוצה בתפקיד cloner (ראו registry.ROOM_GROUPS). (`room._IN_ROOM` הוא אותו ערך, מיובא משם.)
_IN_ROOM = f"group_id IN {registry.ROOM_GROUPS}"


class RoundRefusal(ValueError):
    """#3891: סירוב ולידציה של `open_round`, בטקסט שלנו שנכתב למפעיל (מגירה אדומה, מלאי שהשתנה, חריץ בלי serial).
    ValueError כמו קודם -- הקונסולה עונה 400 כרגיל; מסך המשכפל מציג את `message`. ValueError אחר שעולה מכאן
    הוא טקסט של פייתון, ולא עובר ללקוח (CodeQL py/stack-trace-exposure)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _fresh(stamp: str | None) -> bool:
    if not stamp:
        return False
    try:
        seen = datetime.fromisoformat(stamp)
    except ValueError:
        unreadable.said("net_devices.last_seen", stamp)   # #3129 A-DB-13: unreadable is not "never seen"
        return False
    # #4252: חותמת בלי אזור זמן אינה ראיה שהמכונה דיברה עכשיו, וחיסור שלה
    # מ-aware זורק TypeError — לא טרייה, לא חריגה.
    if seen.tzinfo is None:
        return False
    # #774: חסם תחתון. חותמת בעתיד (סטיית שעון, DB מיובא) נותנת גיל
    # שלילי שמקיים `<= AWAKE_SECONDS` — והמכונה נראתה "ערה" לכל משך
    # הסטייה. חותמת עתידית אינה ראיה שהמכונה חיה עכשיו.
    age = datetime.now(timezone.utc) - seen
    return timedelta(0) <= age <= timedelta(seconds=AWAKE_SECONDS)


def _is_awake(*stamps: str | None) -> bool:
    """ערה אם דיברה איתנו בחלון האחרון — ב-hello **או** בדיווח progress.

    #449: ``last_seen`` מתעדכן מ-hello בלבד, אבל בזמן שחזור הכתיבה
    סינכרונית והסוכן חדל לפעום — לולאת הרקע מדווחת **progress** ולא
    hello. מכונה שכותבת בפועל דיווחה התקדמות לפני שניות, וזו ראיה
    חיובית שהיא חיה; סימונה כ"ישנה" קיפל "עסוקה בכתיבה" ו"נפלה/איבדה
    רשת" לאותו סימן (עיקרון 5). ``updated_at`` של חבר הסבב הוא הראיה
    השנייה — מספיקה אחת מהשתיים בחלון."""
    return any(_fresh(stamp) for stamp in stamps)


def _refuse_if_changed_since_shown(mac: str, now: list[dict] | None, displayed: object) -> None:
    """#3092 (owner 15/11, option a): the console sends, per chosen slot, the serial and size it DREW
    (`displayed`); the server refuses when the stored inventory of this moment says otherwise -- a drawer
    swapped and re-reported (hello) between the console's last refresh and the POST was never seen by the
    operator, and #2458's `shown` would have recorded it as "what the console showed". No `displayed` = a path
    with no browser (the cloner's own screen, a direct deploy): nothing was drawn, `shown` stays the inventory
    of this moment as before. A `displayed` that is not the contract's shape is refused, not ignored."""
    if displayed is None:
        return
    bad = RoundRefusal("בחירת דיסקי היעד אינה תקינה")
    if not isinstance(displayed, list) or not all(isinstance(x, dict) for x in displayed):
        raise bad
    drawn: dict[int | str, dict] = {}
    for x in displayed:
        slot = drawer_slots.slot_of(x)      # #3561: `port` (SATA), or `key` (NVMe/SAS)
        if slot is None or slot in drawn:
            raise bad
        drawn[slot] = x
    if now is None or set(drawn) != {drawer_slots.slot_of(d) for d in now}:
        raise bad
    for d in now:
        slot = drawer_slots.slot_of(d)
        if slot is None:
            raise bad
        was = drawn[slot]
        size = was.get("size_bytes")
        if (was.get("serial"), None if isinstance(size, bool) else size) != (d["serial"], d["size_bytes"]):
            raise RoundRefusal(f"אי אפשר לפתוח סבב: המלאי של {mac} השתנה מאז שהוצג (חריץ {drawer_slots.slot_text(slot)}) — בחרו שוב")


def _validate_target_slots(conn: SqlConnection, raw) -> list[dict]:
    """#695: מאמת את בחירת דיסקי היעד ומחזיר צורה קנונית. דוחה בגלוי כל
    קלט פגום — MAC זר, פורט מחוץ ל-drawer_count, פורט כפול, או פורט שאינו
    מחובר כרגע — כדי שלעולם לא ייכתב דיסק לא-נכון (עיקרון 4/5/7). אין
    fallback ל"כל הדיסקים": בחירה ריקה נדחית."""
    if not isinstance(raw, list) or not raw:
        raise RoundRefusal("יש לבחור לפחות דיסק יעד אחד")
    selected = []
    seen_macs = set()
    for item in raw:
        if not isinstance(item, dict):
            raise RoundRefusal("בחירת דיסקי היעד אינה תקינה")
        mac = registry.normalize_mac(item.get("mac", ""))
        ports = item.get("ports")
        keys = item.get("keys")                  # #3561: the NVMe/SAS drawers (`nvme:...`, `scsi:...`), next to the SATA `ports`
        if ports is None and keys:
            ports = []
        if keys is None:
            keys = []
        displayed = item.get("displayed")        # #3092: what the console drew in each chosen slot (optional)
        if mac is None or mac in seen_macs or not isinstance(ports, list) or not isinstance(keys, list):
            raise RoundRefusal("בחירת דיסקי היעד אינה תקינה")
        row = conn.execute(
            f"SELECT drawer_count, drawer_slots FROM machines WHERE mac = ? AND {_IN_ROOM}",
            (mac,),
        ).fetchone()
        if row is None:
            raise RoundRefusal("נבחר מחשב שאינו שייך לחדר השכפול")
        model_map = model_slots.for_mac(conn, mac)   # #2001
        mapped = drawer_slots.effective(
            row["drawer_count"], row["drawer_slots"], model_map["slots"] if model_map else None)
        allowed_ports = drawer_slots.sata_ports(mapped)
        disks = [d for d in _disks(conn, mac) if isinstance(d, dict)]
        # #3561: NVMe/SAS הוא מגירה כמו SATA -- מפתח החיבור חייב להיות במיפוי (אחרי `nvme#n` -> `nvme:<PCI>`).
        allowed_keys = set(drawer_slots.target_keys(drawer_slots.resolve_ordinals(mapped, disks)))
        if (not (ports or keys) or not all(isinstance(k, str) for k in keys)
                or len(set(ports)) != len(ports) or len(set(keys)) != len(keys) or any(
                isinstance(p, bool) or not isinstance(p, int)
                or p not in allowed_ports for p in ports) or any(k not in allowed_keys for k in keys)):
            raise RoundRefusal(f"בחירת המגירות של {mac} אינה תקינה")
        chosen = [*ports, *keys]
        live = {drawer_slots.slot_of(d) for d in disks if d.get("serial")}
        # #105: כונן מחובר בלי serial אינו "אינה מחוברת" — זה שולח את
        # הטכנאי לבדוק כבל תקין. הוא נדחה, ובשם הנכון.
        unidentified = sorted(
            {s for d in disks if not d.get("serial") and (s := drawer_slots.slot_of(d)) is not None}
            & set(chosen) - live, key=drawer_slots.slot_order)
        if unidentified:
            raise RoundRefusal(
                f"אי אפשר לפתוח סבב: לא ניתן לזהות את הכונן בחריץ "
                f"{drawer_slots.slot_text(unidentified[0])} ב־{mac} (הכונן לא דיווח serial)")
        if not set(chosen) <= live:
            raise RoundRefusal(
                f"אי אפשר לפתוח סבב: אחת המגירות שנבחרו ב־{mac} אינה מחוברת")
        # #1732 (נדב 18/10): דיסק אדום לעולם אינו יעד — בכל מסלול שעובר כאן (סבב חדר, סבב
        # ממסך משכפל, הפצה ישירה), גם כשהמסך לא סינן אותו. #2848 (נדב 11/11): "אדום" הוא
        # הכלל האחד (`disk_rule`) — SMART נכשל, קישור SATA איטי, בעיית SATA — באותו טקסט
        # שהמסכים כותבים. "איטי בסבב הזה" אינו כאן: סבב שעוד לא נפתח לא מדד דבר.
        failures = disk_rule.machine_failures(conn, mac, disks)
        judged = {s: diskcolor.decide(conn, d, failures, point="open_round", mac=mac) for d in disks
                  if d.get("serial") and (s := drawer_slots.slot_of(d)) is not None and s in chosen}   # #3666: המוח מסווג, וההרשאה (`target`) היא שלו
        red = sorted((p for p, v in judged.items() if not v["target"]), key=drawer_slots.slot_order)
        if red:
            port, why = red[0], judged[red[0]]
            raise RoundRefusal(
                f"אי אפשר לפתוח סבב: דיסק {drawer_slots.slot_text(port)} ב־{mac} — {why['target_reason_he']}")
        item = {"mac": mac, "ports": sorted(ports)}
        if keys:
            item["keys"] = sorted(keys)      # #3561: only when there is one -- a SATA-only round is stored as it always was
        # #2458: מה שהקונסולה מציגה עכשיו בכל חריץ שנבחר — המלאי השמור שהיא מציירת ממנו
        # (`_disks`). בגל הראשון הסוכן משווה למה **שהוצג**, ולא למלאי של ה-hello שאחרי
        # הבחירה (`shown_disks`, `session.target_disks`): מגירה שהוחלפה בינתיים נכשלת בשמה.
        item["shown"] = target_disks(item["ports"], disks, keys=item.get("keys"))
        _refuse_if_changed_since_shown(mac, item["shown"], displayed)   # #3092
        # #1954 (נדב 22/10): משכפל כבוי — הבחירה היא לפי הדיווח האחרון שלו, ולכן היא
        # נקשרת ל-serial של כל דיסק שנבחר. כשהוא עולה (`wake_check`) — אותו דיסק נכתב,
        # דיסק אחר או חריץ ריק מדולג בגלוי. משכפל ער: כמו קודם, לפי פורט.
        seen = conn.execute("SELECT last_seen FROM net_devices WHERE mac = ?", (mac,)).fetchone()
        if (ports or keys) and not _is_awake(seen["last_seen"] if seen else None):
            bound = {*ports, *keys}          # #3561: an NVMe/SAS drawer is bound to its serial like a SATA one (its key, not a port)
            item["expect"] = {str(drawer_slots.slot_of(d)): d["serial"] for d in disks
                              if d.get("serial") and drawer_slots.slot_of(d) in bound}
        selected.append(item)
        seen_macs.add(mac)
    return sorted(selected, key=lambda item: item["mac"])
