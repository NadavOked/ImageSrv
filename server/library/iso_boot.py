"""#404: בקשת אתחול חד-פעמית מ-ISO, עם תפוגה.

הקונסולה יוצרת בקשה (MAC + ISO). בפעם הבאה ש-GRUB של המחשב הזה מבקש תפריט, המשיב (`claim`) מציב
`iso_boot` בתשובה ו"מפעיל" את הבקשה: מאותו רגע היא לא תוצב שוב (חד-פעמית), וה-MAC הזה רשאי למשוך את
תסריט ה-iPXE ואת ה-ISO עצמו, ורק למשך חלון קצר (`ARMED_SECONDS`).

הכול ב-`settings` (מפתח לכל MAC), בלי טבלה חדשה. מצב שאינו `pending`/`armed` הוא סוף הדרך: `failed`
נושא סיבה בעברית שהקונסולה מציגה. כשל אינו משנה את מה שהמחשב מקבל: התשובה נשארת כמו היום.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path

from server.db import SqlConnection, get_setting, journal, set_setting

KEY = "iso_boot:"
#: כמה זמן בקשה שלא נוצלה ממתינה למחשב. אחרי זה היא פגה, ומחשב שעולה אחר כך מקבל את ההחלטה הרגילה.
PENDING_SECONDS = 900
#: כמה זמן אחרי שהתפריט הוגש המחשב רשאי למשוך את ה-ISO (ISO של Windows ב-100Mbps: כעשר דקות).
ARMED_SECONDS = 3600
#: מה שהמחשב צריך מתיקיית ה-boot: משכפל (BIOS) `ipxe.lkrn`, כל השאר `ipxe.efi`. ראו `boot/grub_menu.py`.
LOADER_EFI = "ipxe.efi"
LOADER_BIOS = "ipxe.lkrn"
#: מה שנכתב לצד הבינארי כשנבנה (`tools/ipxe-build.sh`): `boot_port=N` הוא הפורט שנאפה בתוכו.
BUILD_INFO = "ipxe.build-info"
MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")
_STATES = ("pending", "armed", "failed", "cancelled")


def _key(mac: str) -> str:
    return KEY + mac


def _load(conn: SqlConnection, mac: str) -> dict | None:
    try:
        record = json.loads(get_setting(conn, _key(mac)) or "null")
    except ValueError:
        return None
    if isinstance(record, dict) and record.get("state") in _STATES and isinstance(record.get("iso"), str):
        return record
    return None


def _save(conn: SqlConnection, mac: str, record: dict) -> None:
    set_setting(conn, _key(mac), json.dumps(record, ensure_ascii=False))


def loader_name(role: object) -> str:
    return LOADER_BIOS if role == "cloner" else LOADER_EFI


def loader_problem(boot_dir: str | Path | None, loader: str, boot_port: int) -> str | None:
    """None = ה-iPXE שהמחשב צריך קיים, ונבנה לפורט שהשרת מגיש בו את `/boot`; אחרת הסיבה בעברית.

    ה-iPXE כללי: הוא פונה ל-`http://<שרת>:<פורט>/boot/ipxe`, והפורט נאפה בו בבנייה (`ipxe-build.sh --boot-port`).
    שרת שרץ עם `--boot-port` אחר מהבינארי היה מקבל מחשב שפונה לפורט שאיש לא מאזין בו, ושואל את עצמו למה
    הוא מאותחל מחדש. `ipxe.build-info` שלא נקרא או בלי `boot_port` הוא "לא ידוע", לא "תקין" (עיקרון 5)."""
    try:
        present = boot_dir is not None and (Path(boot_dir) / loader).is_file()
    except OSError:
        present = False
    if not present:
        return f"הקובץ {loader} (iPXE) לא נמצא בתיקיית ה-boot של השרת"
    assert boot_dir is not None         # `present` is False for None, so it returned above
    try:
        info = (Path(boot_dir) / BUILD_INFO).read_text(encoding="utf-8")
    except OSError as exc:
        return f"לא ניתן לדעת על איזה פורט נבנה ה-iPXE: {BUILD_INFO} לא נקרא ({exc.__class__.__name__})"
    built = next((line.partition("=")[2].strip() for line in info.splitlines() if line.startswith("boot_port=")), "")
    if not built.isdigit():
        return f"לא ניתן לדעת על איזה פורט נבנה ה-iPXE: ב-{BUILD_INFO} אין boot_port תקין"
    if int(built) != boot_port:
        return (f"ה-iPXE נבנה לפורט {built}, והשרת מגיש את /boot בפורט {boot_port} (--boot-port): המחשב היה פונה לפורט "
                f"שאין בו שרת. בנו iPXE לפורט {boot_port} (tools/ipxe-build.sh --boot-port {boot_port}) או הריצו את השרת עם --boot-port {built}")
    return None


def refuse(conn: SqlConnection, mac: str, iso_id: str, user: str, reason: str) -> None:
    """בקשה שנדחתה כבר כשביקשו אותה: נראית בקונסולה כ-`failed` עם הסיבה, ובשורת יומן, ולא רק בתשובת ה-POST."""
    _fail(conn, mac, {"iso": iso_id, "by": user, "created": time.time()}, reason)


def create(conn: SqlConnection, mac: str, iso_id: str, user: str, *, now: float | None = None) -> dict:
    """בקשה חדשה למחשב. מחליפה בקשה קודמת שלו. הקורא כבר בדק שה-ISO והמחשב קיימים."""
    now = time.time() if now is None else now
    record = {"iso": iso_id, "state": "pending", "by": user, "created": now,
              "expires": now + PENDING_SECONDS}
    _save(conn, mac, record)
    journal(conn, "iso_boot_request", f"{iso_id} {mac}", user, machine=mac)
    return record


def cancel(conn: SqlConnection, mac: str, user: str) -> bool:
    record = _load(conn, mac)
    if record is None or record["state"] not in ("pending", "armed"):
        return False
    _save(conn, mac, {**record, "state": "cancelled", "at": time.time()})
    journal(conn, "iso_boot_cancel", f'{record["iso"]} {mac}', user, machine=mac)
    return True


def status(conn: SqlConnection, mac: str, *, now: float | None = None) -> dict | None:
    """מה שהקונסולה מציגה: מצב, ISO וסיבה. בקשה שפגה מוצגת `expired`, בלי לכתוב."""
    now = time.time() if now is None else now
    record = _load(conn, mac)
    if record is None:
        return None
    state = record["state"]
    if state == "pending" and now >= record["expires"]:
        state = "expired"
    elif state == "armed" and now >= record["armed_until"]:
        state = "done"
    return {"mac": mac, "iso": record["iso"], "state": state, "reason": record.get("reason", ""),
            "expires": record.get("expires"), "armed_until": record.get("armed_until"), "at": record.get("at")}


def listing(conn: SqlConnection, *, now: float | None = None) -> list[dict]:
    rows = conn.execute("SELECT key FROM settings WHERE key LIKE ?", (KEY + "%",)).fetchall()
    found = (status(conn, row["key"][len(KEY):], now=now) for row in rows)
    return [s for s in found if s is not None]


def _fail(conn: SqlConnection, mac: str, record: dict, reason: str) -> None:
    """הכשל גלוי: מצב `failed` עם סיבה בקונסולה, ושורה ביומן. המחשב ממשיך כמו היום."""
    _save(conn, mac, {**record, "state": "failed", "reason": reason, "at": time.time()})
    journal(conn, "iso_boot_refused", f'{record["iso"]} {mac}: {reason}', machine=mac)


def claim(conn: SqlConnection, mac: str, answer: dict, *, boot_dir: str | Path | None, boot_port: int,
          iso_ok: Callable[[str], str | None], would_boot: Callable[[dict], bool],
          now: float | None = None) -> dict | None:
    """`{"id": ...}` לשים ב-`answer["iso_boot"]`, או None. מפעילה את הבקשה רק כשכל התנאים התקיימו.

    `iso_ok(iso_id)` מחזיר None כשה-ISO קיים, שלם וניתן לאתחול, אחרת סיבה בעברית ("לא נבדק" אינו "תקין").
    `would_boot(candidate)` שואל את `boot.grub_menu.decide` אם התשובה עם המפתח אכן מגיעה לערך ה-ISO: מחשב
    עם משימה או סבב אינו מועבר למתקין, והבקשה שלו ממתינה עד שתפוג, ולא נשרפת."""
    now = time.time() if now is None else now
    record = _load(conn, mac)
    if record is None or record["state"] != "pending":
        return None
    if now >= record["expires"]:
        _fail(conn, mac, record, "הבקשה פגה לפני שהמחשב עלה")
        return None
    candidate = {**answer, "iso_boot": {"id": record["iso"]}}
    if not would_boot(candidate):
        return None
    reason = iso_ok(record["iso"])
    if reason is None:
        reason = loader_problem(boot_dir, loader_name(answer.get("role")), boot_port)
    if reason is not None:
        _fail(conn, mac, record, reason)
        return None
    _save(conn, mac, {**record, "state": "armed", "armed_at": now, "armed_until": now + ARMED_SECONDS})
    journal(conn, "iso_boot_armed", f'{record["iso"]} {mac}', machine=mac)
    return {"id": record["iso"]}


def armed_iso(conn: SqlConnection, mac: str, *, now: float | None = None) -> str | None:
    """ה-ISO שהמחשב הזה רשאי למשוך עכשיו, או None."""
    now = time.time() if now is None else now
    record = _load(conn, mac)
    if record is None or record["state"] != "armed" or now >= record["armed_until"]:
        return None
    return record["iso"]


def iso_problem(store, iso_id: str) -> str | None:
    """None = ה-ISO קיים, שלם וניתן לאתחול; אחרת הסיבה בעברית. `store` הוא `isos.IsoStore`.

    `bootable is None` (לא הצלחנו לקרוא) נחשב כשל, לא כהצלחה: עיקרון 5."""
    meta = store.get(iso_id)
    if meta is None:
        return "ה-ISO נמחק מהספרייה"
    if not meta.get("present"):
        return "קובץ ה-ISO חסר או חלקי בדיסק"
    if meta.get("bootable") is None:
        return "לא הצלחנו לבדוק אם ה-ISO ניתן לאתחול"
    if meta["bootable"] is not True:
        return "ב-ISO אין רשומת אתחול (El Torito): זה ISO של נתונים"
    return None
