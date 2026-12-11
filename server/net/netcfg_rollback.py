"""ההחזרה האוטומטית של תצורת רשת שלא אושרה (#56).

שינוי כתובת על הכרטיס שדרכו המנהל מחובר מנתק אותו מהקונסולה — ואז אין
דרך לבטל. הדפוס הוא של Cisco ו-MikroTik: מחילים, ואם לא אושר תוך דקה
שהחיבור עדיין חי — חוזרים.

**זה אינו תהליכון ב-uvicorn, ולא במקרה.** שינוי שהפיל את הרשת מפיל
לעיתים גם את השירות, ואז מי שאמור להחזיר כבר לא רץ. לכן:

* ההגדרה הקודמת נשמרת **לדיסק** בסמן `pending.json` — *הטקסט* הקודם
  של כל קובץ שנגענו בו, לא הפרשי-הגדרות.
* המודול הזה רץ כיחידת systemd עצמאית (`imagesrv-netrollback.service`)
  שטיימר מפעיל כל עשר שניות. הוא אינו מייבא FastAPI, אינו נוגע ב-DB,
  ורץ מצוין כשהשרת מת.
* הטיימר נורה גם ב-`OnBootSec=0`, ולכן **הבדיקה רצה גם בעלייה**.

`boot_id` הוא מה שהופך את בדיקת העלייה למדויקת: הסמן נושא את מזהה
האתחול שבו הוא נכתב. מזהה שונה פירושו שהמכונה אותחלה בזמן שהשינוי עוד
לא אושר — ואז מחזירים **מיד**, בלי לחכות לפקיעה, כי אתחול עם שינוי לא
מאושר הוא בדיוק התסמין של השינוי שהפיל הכל.

**היעדר ניתוק אינו אישור** (עיקרון 5). אם לא נאמר במפורש "החיבור חי" —
מחזירים. וכיוון שההחזרה קורית כשאיש לא מסתכל, היא משאירה **פירור** על
הדיסק; השרת ממיר אותו לשורת יומן בהפעלה הבאה, עם זמן ההחזרה האמיתי.
אירוע שקרה כשאיש לא הסתכל וגם לא השאיר ראיה שקול ללא-קרה.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from server.net import netcfg_host
from server.core.atomicfile import write_atomic

PENDING_NAME = "pending.json"
CRUMB_SUFFIX = ".rollback.json"
SCHEMA = 1

#: כמה זמן יש למפעיל לומר "אני עדיין רואה את הקונסולה".
WINDOW_SECONDS = 60

#: C-SYS-13 (#3127): מריצה של הזרוע שלקחה לפחות כך (שניות) נאמר כמה לקחה, גם כשלא היה מה להחזיר.
SLOW_RUN_S = 2.0

REASON_EXPIRED = "expired"
REASON_BOOT = "boot"
#: #3752: השעון חזר אחורה אחרי שהחלון נפתח — ראו `decide`.
REASON_CLOCK = "clock"
#: מרווח לסטיית שעון קטנה לפני שדדליין "רחוק מדי" נחשב קפיצה אחורה.
CLOCK_SLACK_SECONDS = 5
REASON_HE = {
    REASON_EXPIRED: "לא אושר בזמן",
    REASON_BOOT: "המכונה אותחלה לפני שהשינוי אושר",
    REASON_CLOCK: "שעון המכונה חזר אחורה לפני שהשינוי אושר",
}


def boot_id(path: str | Path = "/proc/sys/kernel/random/boot_id") -> str:
    """מזהה האתחול הנוכחי, או "" אם אי אפשר לקרוא.

    "" נשמר בסמן כמו כל ערך אחר, והשוואה בין שני "" אינה מפעילה החזרה
    בעלייה — במכונה בלי `/proc` (פיתוח, ווינדוס) נשארת רק הפקיעה.
    """
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


# --- הסמן --------------------------------------------------------------------


@dataclass(frozen=True)
class Pending:
    """מה שצריך כדי להחזיר, גם בלי DB וגם בלי השרת.

    `files` הוא [{"name": כרטיס, "text": הטקסט הקודם או None}]. None
    פירושו "לא היה קובץ" — והחזרה תמחק אותו, ולא תשאיר קובץ ריק שנראה
    מנוהל.
    """

    interface: str
    deadline: float
    armed_at: str
    boot: str
    files: list[dict]
    resolv: str | None
    #: ה-JSON של ההגדרה כפי שהייתה. הזרוע אינה נוגעת ב-DB, אבל היא
    #: מעבירה אותו הלאה בפירור — כדי שהשרת יחזיר גם את מה שהקונסולה
    #: מציגה, ולא רק את מה שעל הכרטיס.
    setting: str | None = None
    interfaces_dir: str = netcfg_host.INTERFACES_DIR
    resolv_path: str = netcfg_host.RESOLV_CONF
    #: #3771: סוף החלון ב-`CLOCK_MONOTONIC` של האתחול הזה. שעון ה-monotonic משותף לכל התהליכים
    #: באותו אתחול (השרת כותב, הזרוע קוראת), וקפיצת שעון הקיר אינה זזה בו. תקף **רק** כש-`boot`
    #: זהה; באתחול אחר, או בלי `boot`, נשאר הדדליין של שעון הקיר.
    deadline_mono: float | None = None

    def to_json(self) -> str:
        return json.dumps({"schema": SCHEMA, **self.__dict__}, ensure_ascii=False)


def pending_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / PENDING_NAME


def read_pending(state_dir: str | Path) -> Pending | None:
    """הסמן, או None — גם כשהוא לא קיים וגם כשאי אפשר לפענח אותו.

    סמן פגום אינו מפעיל החזרה: אין לנו את הטקסט הקודם, והחזרה שמנחשת
    גרועה מהעדר החזרה. הוא כן נמחק ומדווח כפירור בלתי-קריא, כדי שלא
    יישאר בשקט לנצח.
    """
    try:
        data = json.loads(pending_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        return Pending(
            interface=str(data["interface"]),
            deadline=float(data["deadline"]),
            armed_at=str(data.get("armed_at", "")),
            boot=str(data.get("boot", "")),
            files=list(data["files"]),
            resolv=data.get("resolv"),
            setting=data.get("setting"),
            interfaces_dir=str(data.get("interfaces_dir",
                                        netcfg_host.INTERFACES_DIR)),
            resolv_path=str(data.get("resolv_path", netcfg_host.RESOLV_CONF)),
            deadline_mono=(None if data.get("deadline_mono") is None
                           else float(data["deadline_mono"])),
        )
    except (KeyError, TypeError, ValueError):
        return None


def write_pending(state_dir: str | Path, marker: Pending) -> str | None:
    path = pending_path(state_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # #2160: הסמן מעתיק את טקסט ההגדרה ואת resolv.conf — 0600, לא 0644 של קובץ חדש.
        write_atomic(path, marker.to_json(), mode=0o600)
    except OSError as exc:
        return f"לא ניתן לכתוב את סמן ההחזרה {path}: {exc.strerror or exc}"
    return None


def clear_pending(state_dir: str | Path) -> None:
    try:
        pending_path(state_dir).unlink(missing_ok=True)
    except OSError:
        # לא נבלע: מי שמדווח "אושר" בודק `pending_path().exists()` אחרי
        # הקריאה (#291); `run_once` שנכשל כאן פשוט מחזיר שוב בסבב הבא.
        pass


def corrupt_pending(state_dir: str | Path) -> bool:
    """קובץ סמן קיים שאי אפשר לפענח. שני מצבים שאסור לקפל לאחד."""
    return pending_path(state_dir).exists() and read_pending(state_dir) is None


# --- ההחלטה (טהורה) ----------------------------------------------------------


def mono_left(marker: Pending | None, mono: float | None, boot: str) -> float | None:
    """כמה שניות נשארו לפי ה-monotonic, או None כשאי אפשר לסמוך עליו (#3771).

    סומכים עליו רק כשהסמן נושא `deadline_mono`, שני הצדדים יודעים באיזה אתחול הם, והאתחול זהה:
    שעון monotonic של אתחול אחר הוא מספר שאין לו קשר לסמן. אחרת — שעון הקיר, עם הגדר של #3752.
    """
    if marker is None or mono is None:
        return None
    deadline = getattr(marker, "deadline_mono", None)
    if deadline is None or not marker.boot or not boot or marker.boot != boot:
        return None
    return deadline - mono


def seconds_left(marker: Pending, now: float, mono: float | None = None, boot: str = "") -> float:
    left = mono_left(marker, mono, boot)
    return marker.deadline - now if left is None else left


def decide(marker: Pending | None, now: float, boot: str, mono: float | None = None) -> str | None:
    """למה להחזיר עכשיו — או None. **זו כל הלוגיקה**, והיא טהורה.

    סדר הבדיקות מכוון: אתחול קודם לפקיעה, כדי שהפירור יסביר את הסיבה
    האמיתית גם כשגם הזמן עבר.
    """
    if marker is None:
        return None
    if marker.boot and boot and marker.boot != boot:
        return REASON_BOOT
    left = mono_left(marker, mono, boot)
    if left is not None:
        # #3771: באותו אתחול ה-monotonic הוא המשך — שעון הקיר שקפץ (קדימה או אחורה) אינו פוקע
        # ואינו מאריך את החלון, ואין צורך בגדר של #3752.
        return REASON_EXPIRED if left <= 0 else None
    if now >= marker.deadline:
        return REASON_EXPIRED
    # #3752: חלון האישור הוא `WINDOW_SECONDS`. תפוגה רחוקה מזה = השעון חזר אחורה, והמפעיל
    # שנחתך היה מחכה שעות (ושל nic_services, שה-tick שלו לא נקבע מחדש, לא היה מחזיר עד
    # אתחול). מחזירים עכשיו — החזרה היא הכיוון הבטוח. בלי `deadline_mono` (סמן ישן, או אתחול
    # שאינו ידוע) קפיצה קדימה פוקעת מוקדם, גם היא בכיוון הבטוח (#3771 סוגר אותה כשיש monotonic).
    if marker.deadline - now > WINDOW_SECONDS + CLOCK_SLACK_SECONDS:
        return REASON_CLOCK
    return None


def expired(marker: Pending | None, now: float, mono: float | None = None, boot: str = "") -> bool:
    """האם חלון האישור נסגר. אישור אחרי הרגע הזה אינו מבטל החזרה."""
    if marker is None:
        return False
    left = mono_left(marker, mono, boot)
    if left is not None:
        return left <= 0
    return (now >= marker.deadline
            or marker.deadline - now > WINDOW_SECONDS + CLOCK_SLACK_SECONDS)


# --- הפירור ------------------------------------------------------------------


def write_crumb(state_dir: str | Path, interface: str, reason: str,
                at: str, errors: list[str], setting: str | None = None) -> None:
    """מה שקרה, לקריאה בהפעלה הבאה של השרת. כישלון בכתיבה אינו עוצר
    את ההחזרה עצמה — עדיף רשת שחזרה בלי שורת יומן מאשר ההפך."""
    path = Path(state_dir) / f"{at.replace(':', '-')}{CRUMB_SUFFIX}"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(
            {"schema": SCHEMA, "interface": interface, "reason": reason,
             "at": at, "errors": errors, "setting": setting},
            ensure_ascii=False))
    except OSError:
        # מכוון (ה-docstring): ההחזרה כבר קרתה, ו-`main` מדפיס אותה ליומן
        # של systemd גם כשהפירור לא נכתב.
        pass


def read_crumbs(state_dir: str | Path) -> list[dict | None]:
    """הפירורים, ישן→חדש. `None` = פירור שלא ניתן לפענח — הוא מדווח
    ככזה ולא נבלע בשקט."""
    root = Path(state_dir)
    if not root.is_dir():
        return []
    found = []
    for path in sorted(root.glob(f"*{CRUMB_SUFFIX}")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found.append(None)
            continue
        found.append(data if isinstance(data, dict) else None)
    return found


def clear_crumbs(state_dir: str | Path) -> None:
    for path in Path(state_dir).glob(f"*{CRUMB_SUFFIX}"):
        try:
            path.unlink()
        except OSError:
            # פירור שלא נמחק נקרא שוב ב-`drain_crumbs` הבא — כפילות גלויה ביומן,
            # לא אירוע שנעלם.
            pass


# --- ההחזרה עצמה -------------------------------------------------------------


def restore(marker: Pending, hooks: dict | None = None) -> list[str]:
    """מחזיר את הקבצים הקודמים ומרים את הכרטיס. מחזיר רשימת שגיאות.

    הכתיבה קודמת לכל `ifup`: תצורה שחזרה לדיסק שורדת גם אתחול שיקרה
    מיד אחרי, גם אם ההרמה כאן נכשלה.
    """
    hooks = {**netcfg_host.default_hooks(), **(hooks or {})}
    errors = []
    # #2855: כרטיס שלא היה לו קובץ — ifdown **לפני** שהקובץ נמחק, כשה-stanza
    # עוד מספר ל-ifupdown מה להוריד. קוד היציאה אינו קובע (כרטיס שלא עלה הוא
    # "not configured"); מה שקובע הוא הקריאה החוזרת שבסוף.
    unmanaged = [entry.get("name", marker.interface) for entry in marker.files
                 if entry.get("text") is None]
    for name in unmanaged:
        hooks["netcfg_down"](name)
    for entry in marker.files:
        error = hooks["netcfg_write_conf"](entry.get("name", marker.interface),
                                           entry.get("text"),
                                           marker.interfaces_dir)
        if error:
            errors.append(error)
    if marker.resolv is not None:
        error = hooks["netcfg_write_resolv"](marker.resolv, marker.resolv_path)
        if error:
            errors.append(error)
    if (marker.interface in unmanaged
            and hooks["netcfg_main_defines"](marker.interface) is False):
        errors.extend(_release(marker.interface, hooks))
        return errors
    error = hooks["netcfg_apply"](marker.interface)
    if error:
        errors.append(error)
    return errors


def _release(name: str, hooks: dict) -> list[str]:
    """#2855: כרטיס שחזר ל"לא מנוהל" — בלי ifup (ifupdown כבר לא מכיר אותו:
    "unknown interface" בשרת העבודה, 11/11). הכתובת יורדת, ו"ירדה" נקבע רק
    מקריאה חוזרת שנקראה ואינה מראה כתובת על הכרטיס (עיקרון 5)."""
    error = hooks["netcfg_release"](name)
    state = hooks["netcfg_state"]()
    if not state.checked:
        why = f"{name}: הקובץ הוחזר (אין קובץ), אבל לא נקרא אם הכתובת ירדה: {state.reason}"
    elif state.addresses.get(name):
        why = (f"{name}: הקובץ הוחזר (אין קובץ), אבל הכרטיס עדיין נושא "
               f"{', '.join(state.addresses[name])}")
    else:
        return []
    return [f"{why} ({error})" if error else why]


def run_once(state_dir: str | Path, hooks: dict | None = None,
             now: float | None = None, boot: str | None = None,
             mono: float | None = None) -> str | None:
    """סבב אחד של הזרוע: להחליט, להחזיר, לנקות, להשאיר פירור.

    מחזיר את סיבת ההחזרה או None. הסמן נמחק **אחרי** ההחזרה: אם המכונה
    מתה באמצע, הסבב הבא (או האתחול הבא) יראה סמן פתוח ויחזור שוב —
    החזרה חוזרת על עצמה היא בטוחה, החזרה שלא קרתה אינה.
    """
    if now is None:
        # #3771: הזרוע (בלי `now`) קוראת גם את ה-monotonic; בדיקה שמזריקה `now` מזריקה גם `mono`.
        now = time.time()
        mono = time.monotonic() if mono is None else mono
    boot = boot_id() if boot is None else boot
    if corrupt_pending(state_dir):
        stamp = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        write_crumb(state_dir, "", "", stamp, ["סמן ההחזרה לא ניתן לפענוח"])
        clear_pending(state_dir)
        return None
    marker = read_pending(state_dir)
    if marker is not None and not boot:
        # #3118 (A-CFG-07): "" is also what `boot_id` answers when /proc cannot be read -- with an armed marker that is
        # said, once per tick of the 60 s window, and only the deadline decides.
        print("imagesrv: netrollback could not read the boot id -- an armed marker is decided by its deadline only",
              flush=True)
    reason = decide(marker, now, boot, mono)
    if reason is None or marker is None:
        return None
    errors = restore(marker, hooks)
    stamp = datetime.fromtimestamp(now, timezone.utc).astimezone().isoformat(
        timespec="seconds")
    write_crumb(state_dir, marker.interface, reason, stamp, errors,
                marker.setting)
    clear_pending(state_dir)
    return reason


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ImageSrv: restore an unconfirmed network change (#56)")
    parser.add_argument("--state-dir", default=netcfg_host.STATE_DIR)
    args = parser.parse_args(argv)
    started = time.monotonic()
    reason = run_once(args.state_dir)
    took = time.monotonic() - started
    if reason:
        print(f"imagesrv: network configuration rolled back ({reason}) in {took:.1f} s",
              flush=True)
    elif took >= SLOW_RUN_S:
        # C-SYS-13 (#3127): the timer fires every ten seconds, so a quick tick says nothing (a line per tick would bury
        # the journal); one that took this long says how long, because a stalled disk or a slow `ifup` is the cue.
        print(f"imagesrv: netrollback tick took {took:.1f} s, nothing to roll back",
              flush=True)
    return 0


if __name__ == "__main__":                                # pragma: no cover
    raise SystemExit(main())
