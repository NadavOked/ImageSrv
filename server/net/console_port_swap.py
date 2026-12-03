"""#2445 (שלב 2): החלפת פורט הקונסולה עם חזרה אוטומטית -- **המצב וההחלטה בלבד**, בלי לפתוח ובלי לסגור מאזין.

הדפוס הוא של #56 (`netcfg_rollback`): מחליפים, ואם לא אושר מהכתובת **החדשה** בתוך החלון -- חוזרים לישנה. הפורט החדש נפתח
לצד הישן, ולכן המפעיל שלא מצליח להגיע לחדש עדיין רואה את הקונסולה בישן.

* **אישור הוא בקשה שהגיעה בפורט החדש.** בקשה בפורט הישן אינה אישור, וגם בקשה שלא ידוע באיזה פורט הגיעה (עיקרון 5: היעדר ניתוק
  אינו אישור). אישור שהגיע אחרי החלון אינו אישור: החזרה כבר מגיעה.
* **הדדליין ב-`monotonic`**, כמו `Pending.deadline_mono` של #56 (#3771): קפיצת שעון הקיר לא מזיזה אותו. הוא תקף רק באותו
  `boot`; מכונה שאותחלה לפני האישור מחזירה **מיד** (אתחול עם שינוי לא מאושר הוא התסמין).
* **סמן שלא נקרא אינו "אושר"**: `from_json` מחזיר `None`, והקורא מחזיר לפורט הישן שהוא יודע (`current`), לא מנחש.
* **N לא הוכרע.** `WINDOW_S` הוא ערך #56 (60 ש'), לפי ההמלצה בתגובת 15/11 ב-#2445 ("אותו ערך כמו ההחזרה של #56"), והוא
  מחכה לנדב. הוא פרמטר, לא קבוע בתוך ההחלטה.

**לא כאן (נשאר ב-#2445):** ה-endpoint, פתיחת המאזין השני ויחידת ההחזרה העצמאית (כמו `imagesrv-netrollback`), חומת האש,
`imagesrv.server` בקרנל וב-grub.cfg, המסך (מוקאפ מאושר), ובדיקה על ברזל.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from server.net import console_port

#: ראו המסמך: ערך #56, לא הכרעה.
WINDOW_S = 60

KEEP, COMMIT, ROLLBACK = "KEEP", "COMMIT", "ROLLBACK"
REASON_EXPIRED, REASON_BOOT = "expired", "boot"
REASON_HE = {REASON_EXPIRED: "לא אושר מהכתובת החדשה בזמן", REASON_BOOT: "המכונה אותחלה לפני שהפורט החדש אושר"}
SCHEMA = 1


@dataclass(frozen=True)
class Swap:
    old: int
    new: int
    deadline: float       # ב-`time.monotonic()` של האתחול הזה
    boot: str


@dataclass(frozen=True)
class Decision:
    action: str           # KEEP / COMMIT / ROLLBACK
    reason: str = ""      # קוד (`REASON_*`) כש-ROLLBACK; הסבר בעברית כש-KEEP


def begin(port: object, *, current: int, round_active: bool, in_use, now: float, boot: str,
          window: float = WINDOW_S) -> Swap | console_port.Verdict:
    """הכללים של `console_port.check`, ואם עברו -- ההחלפה הממתינה. סירוב מוחזר כמו שהוא (`Verdict` עם `ok=False`)."""
    verdict = console_port.check(port, current=current, round_active=round_active, in_use=in_use)
    if not verdict.ok:
        return verdict
    assert isinstance(port, int)          # `check` כבר דחה כל דבר אחר
    return Swap(old=current, new=port, deadline=now + window, boot=boot)


def decide(swap: Swap, *, now: float, boot: str, arrived_on: int | None = None) -> Decision:
    """מה עושים עכשיו. `arrived_on`: הפורט שבו הגיעה בקשת האישור של המפעיל, או `None` כשזו בדיקת טיימר בלבד."""
    if boot != swap.boot:
        return Decision(ROLLBACK, REASON_BOOT)
    if now >= swap.deadline:
        return Decision(ROLLBACK, REASON_EXPIRED)
    if arrived_on == swap.new:
        return Decision(COMMIT)
    if arrived_on is not None:
        return Decision(KEEP, f"הבקשה הגיעה בפורט {arrived_on}: אישור הוא בקשה בפורט החדש {swap.new}")
    return Decision(KEEP, f"ממתין לאישור בפורט {swap.new} עד {swap.deadline - now:.0f} ש'")


def to_json(swap: Swap) -> str:
    return json.dumps({"schema": SCHEMA, **swap.__dict__}, ensure_ascii=False)


def from_json(text: object) -> Swap | None:
    """הסמן, או `None` כשאינו קריא או שאינו בצורה: אין "אושר" מסמן פגום."""
    try:
        data = json.loads(text)  # type: ignore[arg-type]
        if data["schema"] != SCHEMA:
            return None
        old, new, deadline, boot = data["old"], data["new"], data["deadline"], data["boot"]
    except (TypeError, ValueError, KeyError):
        return None
    if (any(isinstance(n, bool) or not isinstance(n, int) for n in (old, new)) or isinstance(deadline, bool)
            or not isinstance(deadline, (int, float)) or not isinstance(boot, str)):
        return None
    return Swap(old, new, float(deadline), boot)
